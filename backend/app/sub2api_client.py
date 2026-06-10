import json
import re
from typing import Callable, Iterable

import httpx

from .config import Settings
from .models import SubtitleSegment, TranslationProviderSettings
from .provider_settings import ProviderSettingsStore, normalize_openai_base_url


class Sub2APIError(RuntimeError):
    pass


class Sub2APIClient:
    def __init__(
        self,
        settings: Settings,
        provider_store: ProviderSettingsStore | None = None,
        provider_override: TranslationProviderSettings | None = None,
    ):
        self.settings = settings
        self.provider_store = provider_store
        self.provider_override = provider_override

    async def translate_segments(
        self,
        segments: Iterable[SubtitleSegment],
        target_language: str = "zh-CN",
        log: Callable[[str], None] | None = None,
    ) -> list[SubtitleSegment]:
        source_segments = list(segments)
        if not source_segments:
            return []
        provider = self._provider()
        self._validate_provider(provider)

        translated: list[SubtitleSegment] = []
        batches = list(_batch_segments(source_segments))
        for index, batch in enumerate(batches, start=1):
            if log:
                log(f"Translating batch {index}/{len(batches)} ({len(batch)} segments)")
            if len(batch) == 1:
                translations = [await self._translate_one(batch[0].text, target_language, provider)]
            else:
                try:
                    translations = await self._translate_texts(
                        [segment.text for segment in batch],
                        target_language,
                        provider,
                    )
                except Sub2APIError as exc:
                    if log:
                        log(f"Batch translation failed, retrying one by one: {exc}")
                    translations = [
                        await self._translate_one(segment.text, target_language, provider)
                        for segment in batch
                    ]
            for segment, translation in zip(batch, translations):
                translated.append(segment.model_copy(update={"translation": translation}))
        if log:
            log(f"Translation completed with {len(translated)} segments")
        return translated

    async def translate_sample(
        self,
        sample_text: str,
        target_language: str = "zh-CN",
    ) -> str:
        provider = self._provider()
        self._validate_provider(provider)
        return await self._translate_one(sample_text, target_language, provider)

    async def _translate_one(
        self,
        text: str,
        target_language: str,
        provider: TranslationProviderSettings,
    ) -> str:
        url = self._chat_completions_url(provider)
        headers = self._headers(provider)
        payload = {
            "model": provider.model,
            "temperature": 0,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Translate the subtitle into the requested target language. "
                        "Return only the translation, with no explanation."
                    ),
                },
                {
                    "role": "user",
                    "content": f"target_language={target_language}\n{text}",
                },
            ],
        }

        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(url, headers=headers, json=payload)
        if response.status_code >= 400:
            raise Sub2APIError(f"translation API returned {response.status_code}: {response.text[:500]}")

        content = _extract_chat_content(response)
        if content.startswith("```"):
            content = content.strip("`").strip()
        return content

    async def _translate_texts(
        self,
        texts: list[str],
        target_language: str,
        provider: TranslationProviderSettings,
    ) -> list[str]:
        url = self._chat_completions_url(provider)
        headers = self._headers(provider)
        payload = {
            "model": provider.model,
            "temperature": 0,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You translate video subtitles. Return only a valid JSON array of strings. "
                        "Keep the same item count and order. Use the requested target language. "
                        "Do not add explanations or markdown."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "target_language": target_language,
                            "subtitles": texts,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
        }

        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(url, headers=headers, json=payload)
        if response.status_code >= 400:
            raise Sub2APIError(f"translation API returned {response.status_code}: {response.text[:500]}")

        content = _extract_chat_content(response)
        parsed = _parse_json_array(content, expected_count=len(texts))
        if len(parsed) != len(texts):
            raise Sub2APIError(f"Translation count mismatch: expected {len(texts)}, got {len(parsed)}")
        return parsed

    def _provider(self) -> TranslationProviderSettings:
        if self.provider_override:
            return self.provider_override.model_copy(
                update={"base_url": normalize_openai_base_url(self.provider_override.base_url)}
            )
        if self.provider_store:
            return self.provider_store.get()
        return TranslationProviderSettings(
            provider="sub2api",
            base_url=normalize_openai_base_url(self.settings.sub2api_base_url),
            api_key=self.settings.sub2api_api_key,
            model=self.settings.sub2api_model,
            target_language="zh-CN",
        )

    def _validate_provider(self, provider: TranslationProviderSettings) -> None:
        if not provider.base_url:
            raise Sub2APIError("Translation API base URL is not configured.")
        if not provider.model:
            raise Sub2APIError("Translation model is not configured.")

    def _chat_completions_url(self, provider: TranslationProviderSettings) -> str:
        return f"{provider.base_url.rstrip('/')}/chat/completions"

    def _headers(self, provider: TranslationProviderSettings) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if provider.api_key:
            headers["Authorization"] = f"Bearer {provider.api_key}"
        return headers


def _batch_segments(segments: list[SubtitleSegment], max_items: int = 24, max_chars: int = 2500):
    batch: list[SubtitleSegment] = []
    total_chars = 0
    for segment in segments:
        length = len(segment.text)
        if batch and (len(batch) >= max_items or total_chars + length > max_chars):
            yield batch
            batch = []
            total_chars = 0
        batch.append(segment)
        total_chars += length
    if batch:
        yield batch


def _extract_chat_content(response: httpx.Response) -> str:
    try:
        data = response.json()
        content = data["choices"][0]["message"]["content"]
    except Exception as exc:
        raise Sub2APIError(f"Translation API returned an invalid chat response: {response.text[:300]}") from exc
    if not isinstance(content, str):
        raise Sub2APIError("Translation API returned an empty or invalid message content.")
    return content.strip()


def _parse_json_array(content: str, expected_count: int | None = None) -> list[str]:
    text = content.strip()
    if text.startswith("```"):
        text = text.strip()
        text = text.removeprefix("```").removesuffix("```").strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()
    candidates = [text]
    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])

    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            return value

    lines = [
        re.sub(r"^\s*(?:[-*]|\d+[.)]|[\"'“”])\s*", "", line).strip(" \"'“”")
        for line in text.splitlines()
        if line.strip()
    ]
    if expected_count and len(lines) == expected_count:
        return lines
    if expected_count == 1 and text:
        return [text]

    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise Sub2APIError(f"Model did not return JSON: {content[:300]}") from exc
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise Sub2APIError("Model response is not a JSON string array.")
    return value
