import json
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from .config import Settings
from .models import (
    ProviderPreset,
    ProviderSettingsPublic,
    ProviderSettingsUpdate,
    TranslationProviderSettings,
)


PROVIDER_PRESETS = [
    ProviderPreset(
        id="sub2api",
        label="sub2api / NewAPI (local)",
        base_url="http://127.0.0.1:8080/v1",
        model="gpt-5.4-mini",
        description="Use a local OpenAI-compatible sub2api or NewAPI service.",
    ),
    ProviderPreset(
        id="openai",
        label="OpenAI compatible",
        base_url="https://api.openai.com/v1",
        model="",
        description="Use an OpenAI-compatible chat completions endpoint.",
    ),
    ProviderPreset(
        id="deepseek",
        label="DeepSeek compatible",
        base_url="https://api.deepseek.com/v1",
        model="",
        description="Use DeepSeek's OpenAI-compatible API.",
    ),
    ProviderPreset(
        id="openrouter",
        label="OpenRouter compatible",
        base_url="https://openrouter.ai/api/v1",
        model="",
        description="Use OpenRouter or another model router with OpenAI-compatible calls.",
    ),
    ProviderPreset(
        id="custom",
        label="Custom OpenAI-compatible",
        base_url="",
        model="",
        description="Use any service that supports /chat/completions.",
    ),
]


class ProviderSettingsStore:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.path = Path(settings.data_dir) / "settings.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def get(self) -> TranslationProviderSettings:
        if not self.path.exists():
            return self._from_env()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return self._normalize(TranslationProviderSettings.model_validate(data))
        except Exception:
            return self._from_env()

    def public(self) -> ProviderSettingsPublic:
        current = self.get()
        return ProviderSettingsPublic(
            provider=current.provider,
            base_url=current.base_url,
            model=current.model,
            target_language=current.target_language,
            api_key_configured=bool(current.api_key),
            api_key_hint=_mask_key(current.api_key),
        )

    def update(self, update: ProviderSettingsUpdate) -> TranslationProviderSettings:
        current = self.get()
        api_key = ""
        if update.clear_api_key:
            api_key = ""
        elif update.api_key.strip():
            api_key = update.api_key.strip()
        else:
            api_key = current.api_key

        next_settings = self._normalize(
            TranslationProviderSettings(
                provider=update.provider.strip() or "custom",
                base_url=update.base_url.strip(),
                api_key=api_key,
                model=update.model.strip(),
                target_language=update.target_language.strip() or "zh-CN",
            )
        )
        self.path.write_text(
            json.dumps(next_settings.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return next_settings

    def _from_env(self) -> TranslationProviderSettings:
        return self._normalize(
            TranslationProviderSettings(
                provider="sub2api",
                base_url=self.settings.sub2api_base_url,
                api_key=self.settings.sub2api_api_key,
                model=self.settings.sub2api_model,
                target_language="zh-CN",
            )
        )

    def _normalize(self, value: TranslationProviderSettings) -> TranslationProviderSettings:
        provider = value.provider.strip() or "custom"
        base_url = normalize_openai_base_url(value.base_url)
        model = value.model.strip()
        return value.model_copy(update={"provider": provider, "base_url": base_url, "model": model})


def list_provider_presets() -> list[ProviderPreset]:
    return PROVIDER_PRESETS


def normalize_openai_base_url(base_url: str) -> str:
    normalized = base_url.strip().rstrip("/")
    if not normalized:
        return normalized
    if normalized.endswith("/chat/completions"):
        normalized = normalized[: -len("/chat/completions")]
    parsed = urlsplit(normalized)
    path = parsed.path.rstrip("/")
    if not path:
        normalized = urlunsplit((parsed.scheme, parsed.netloc, "/v1", parsed.query, parsed.fragment)).rstrip("/")
    return normalized


def _mask_key(api_key: str) -> str:
    if not api_key:
        return ""
    if len(api_key) <= 12:
        return "*" * len(api_key)
    return f"{api_key[:4]}...{api_key[-4:]}"
