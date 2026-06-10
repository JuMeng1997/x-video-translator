from functools import lru_cache
from pathlib import Path
import threading
from typing import Callable

from .config import Settings
from .models import SubtitleSegment


class ASRError(RuntimeError):
    pass


class FasterWhisperASR:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._model = None
        self._model_lock = threading.Lock()

    def transcribe(self, media_path: Path, log: Callable[[str], None] | None = None) -> list[SubtitleSegment]:
        result = list(self.iter_segments(media_path, log))
        if not result:
            raise ASRError("ASR produced no subtitle segments.")
        if log:
            log(f"Transcription completed with {len(result)} segments")
        return result

    def warmup(self, log: Callable[[str], None] | None = None) -> None:
        self._ensure_model(log)

    def iter_segments(self, media_path: Path, log: Callable[[str], None] | None = None):
        model = self._ensure_model(log)
        language = None if self.settings.asr_language == "auto" else self.settings.asr_language
        for vad_filter in (True, False):
            if log:
                suffix = "" if vad_filter else " without VAD"
                log(f"Starting transcription{suffix}: {media_path.name}")
            segments, _info = model.transcribe(
                str(media_path),
                language=language,
                vad_filter=vad_filter,
                beam_size=1,
                best_of=1,
                condition_on_previous_text=False,
            )

            count = 0
            for item in segments:
                text = item.text.strip()
                if not text:
                    continue
                count += 1
                if log and count % 5 == 1:
                    log(f"Transcribed {count} segments")
                yield SubtitleSegment(
                    start=max(0, float(item.start)),
                    end=max(float(item.end), float(item.start)),
                    text=text,
                )
            if count:
                break
            if log and vad_filter:
                log("No speech detected with VAD; retrying without VAD")

    def _ensure_model(self, log: Callable[[str], None] | None = None):
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise ASRError("faster-whisper is not installed. Run pip install -r requirements.txt.") from exc

        if self._model is not None:
            return self._model

        with self._model_lock:
            if self._model is not None:
                return self._model
            if log:
                log(f"Loading faster-whisper model: {self.settings.asr_model}")
            device = None if self.settings.asr_device == "auto" else self.settings.asr_device
            compute_type = None if self.settings.asr_compute_type == "auto" else self.settings.asr_compute_type
            kwargs = {}
            if device:
                kwargs["device"] = device
            if compute_type:
                kwargs["compute_type"] = compute_type
            self._model = WhisperModel(self.settings.asr_model, **kwargs)
            if log:
                log("ASR model loaded")
            return self._model


@lru_cache
def get_asr(settings_key: tuple[str, str, str, str]) -> FasterWhisperASR:
    model, device, compute_type, language = settings_key
    settings = Settings(
        asr_model=model,
        asr_device=device,
        asr_compute_type=compute_type,
        asr_language=language,
    )
    return FasterWhisperASR(settings)
