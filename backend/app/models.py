from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    queued = "queued"
    extracting = "extracting"
    transcribing = "transcribing"
    translating = "translating"
    completed = "completed"
    failed = "failed"


class SubtitleSegment(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str
    translation: str = ""


class CreateJobRequest(BaseModel):
    url: str
    target_language: str = "zh-CN"
    source_language: str = "auto"
    force: bool = False


class TranslateSegmentsRequest(BaseModel):
    segments: list[SubtitleSegment]
    target_language: str = "zh-CN"


class LiveChunkRequest(BaseModel):
    audio_base64: str
    mime_type: str = "audio/webm"
    target_language: str = "zh-CN"


class ProviderPreset(BaseModel):
    id: str
    label: str
    base_url: str
    model: str
    description: str = ""


class TranslationProviderSettings(BaseModel):
    provider: str = "sub2api"
    base_url: str = "http://127.0.0.1:8080/v1"
    api_key: str = ""
    model: str = "gpt-5.4-mini"
    target_language: str = "zh-CN"


class ProviderSettingsPublic(BaseModel):
    provider: str
    base_url: str
    model: str
    target_language: str
    api_key_configured: bool = False
    api_key_hint: str = ""


class ProviderSettingsUpdate(BaseModel):
    provider: str = "sub2api"
    base_url: str = "http://127.0.0.1:8080/v1"
    api_key: str = ""
    model: str = "gpt-5.4-mini"
    target_language: str = "zh-CN"
    clear_api_key: bool = False


class TestProviderRequest(BaseModel):
    provider: str = ""
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    target_language: str = "zh-CN"
    sample_text: str = "Hello, this is a subtitle translation test."
    use_saved_api_key: bool = True


class TestProviderResult(BaseModel):
    ok: bool
    translation: str = ""
    error: str = ""


class SubtitleJob(BaseModel):
    id: str
    url: str
    status: JobStatus
    message: str = ""
    progress: float = Field(default=0, ge=0, le=1)
    segments: list[SubtitleSegment] = Field(default_factory=list)
    error: Optional[str] = None
    media_path: Optional[str] = None
    created_at: float = 0
    updated_at: float = 0
    logs: list[str] = Field(default_factory=list)


class DiagnosticsResult(BaseModel):
    backend: str = "ok"
    sub2api_health: str
    sub2api_models: str
    provider_health: str = ""
    provider_models: str = ""
    ytdlp: str
    faster_whisper: str
    settings: dict[str, str]
