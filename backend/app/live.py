import asyncio
import base64
import time
import uuid
from pathlib import Path

from .asr import FasterWhisperASR
from .config import Settings
from .models import LiveChunkRequest, SubtitleSegment
from .provider_settings import ProviderSettingsStore
from .sub2api_client import Sub2APIClient


class LiveProcessor:
    def __init__(
        self,
        settings: Settings,
        asr: FasterWhisperASR | None = None,
        provider_store: ProviderSettingsStore | None = None,
    ):
        self.settings = settings
        self._asr = asr or FasterWhisperASR(settings)
        self._translator = Sub2APIClient(settings, provider_store)
        self._chunk_dir = Path(settings.data_dir) / "live"
        self._chunk_dir.mkdir(parents=True, exist_ok=True)

    async def process_chunk(self, request: LiveChunkRequest) -> list[SubtitleSegment]:
        suffix = _suffix_for_mime(request.mime_type)
        path = self._chunk_dir / f"{int(time.time() * 1000)}-{uuid.uuid4().hex}{suffix}"
        audio_bytes = base64.b64decode(request.audio_base64)
        path.write_bytes(audio_bytes)
        try:
            segments = await asyncio.to_thread(lambda: list(self._asr.iter_segments(path)))
            if not segments:
                return []
            return await self._translator.translate_segments(segments, request.target_language)
        finally:
            try:
                path.unlink()
            except OSError:
                pass


def _suffix_for_mime(mime_type: str) -> str:
    normalized = mime_type.split(";")[0].strip().lower()
    if normalized == "audio/mp4":
        return ".m4a"
    if normalized in {"audio/wav", "audio/x-wav"}:
        return ".wav"
    return ".webm"
