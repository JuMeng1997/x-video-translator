import asyncio
import importlib.util
import shutil

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .asr import FasterWhisperASR
from .config import get_settings
from .jobs import JobManager
from .live import LiveProcessor
from .models import (
    CreateJobRequest,
    DiagnosticsResult,
    LiveChunkRequest,
    ProviderSettingsPublic,
    ProviderSettingsUpdate,
    ProviderPreset,
    SubtitleJob,
    TestProviderRequest,
    TestProviderResult,
    TranslationProviderSettings,
    TranslateSegmentsRequest,
)
from .provider_settings import ProviderSettingsStore, list_provider_presets, normalize_openai_base_url
from .sub2api_client import Sub2APIClient

settings = get_settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="X Video Translator Backend", version="0.1.0")
asr = FasterWhisperASR(settings)
provider_store = ProviderSettingsStore(settings)
manager = JobManager(settings, asr, provider_store)
live_processor = LiveProcessor(settings, asr, provider_store)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^(chrome-extension://.*|ms-browser-extension://.*|http://localhost(:\d+)?|http://127\.0\.0\.1(:\d+)?)$",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup_warmup():
    asyncio.create_task(asyncio.to_thread(asr.warmup, print))


@app.get("/health")
async def health():
    provider = provider_store.get()
    return {
        "status": "ok",
        "provider": provider.provider,
        "translator_base_url": provider.base_url,
        "translator_model": provider.model,
        "asr_model": settings.asr_model,
    }


@app.get("/api/diagnostics", response_model=DiagnosticsResult)
async def diagnostics():
    provider = provider_store.get()
    provider_health = "not checked"
    provider_models = "unknown"
    headers = {}
    if provider.api_key:
        headers["Authorization"] = f"Bearer {provider.api_key}"
    models_url = f"{provider.base_url.rstrip('/')}/models" if provider.base_url else ""
    health_base = provider.base_url.removesuffix("/v1") if provider.base_url.endswith("/v1") else provider.base_url

    async with httpx.AsyncClient(timeout=8) as client:
        if health_base.startswith(("http://127.0.0.1", "http://localhost")):
            try:
                response = await client.get(f"{health_base.rstrip('/')}/health")
                provider_health = f"{response.status_code} {response.text[:80]}"
            except Exception as exc:
                provider_health = f"error: {exc}"

        if models_url:
            try:
                response = await client.get(models_url, headers=headers)
                provider_models = f"{response.status_code}"
                if response.status_code == 200:
                    data = response.json()
                    ids = [item.get("id", "") for item in data.get("data", [])[:8]]
                    provider_models += " " + ", ".join(ids)
            except Exception as exc:
                provider_models = f"error: {exc}"

    return DiagnosticsResult(
        sub2api_health=provider_health,
        sub2api_models=provider_models,
        provider_health=provider_health,
        provider_models=provider_models,
        ytdlp="found" if shutil.which("yt-dlp") or importlib.util.find_spec("yt_dlp") else "missing",
        faster_whisper="found" if importlib.util.find_spec("faster_whisper") else "missing",
        settings={
            "provider": provider.provider,
            "translator_base_url": provider.base_url,
            "translator_model": provider.model,
            "translator_api_key": "configured" if provider.api_key else "missing",
            "asr_model": settings.asr_model,
            "asr_device": settings.asr_device,
            "cookies_from_browser": settings.ytdlp_cookies_from_browser,
            "ytdlp_format": settings.ytdlp_format,
            "data_dir": str(settings.data_dir),
            "cache_dir": str(settings.data_dir / "cache"),
        },
    )


@app.get("/api/providers", response_model=list[ProviderPreset])
async def providers():
    return list_provider_presets()


@app.get("/api/settings", response_model=ProviderSettingsPublic)
async def get_provider_settings():
    return provider_store.public()


@app.put("/api/settings", response_model=ProviderSettingsPublic)
async def update_provider_settings(request: ProviderSettingsUpdate):
    if not request.base_url.strip():
        raise HTTPException(status_code=400, detail="API base URL is required.")
    if not request.model.strip():
        raise HTTPException(status_code=400, detail="Model is required.")
    provider_store.update(request)
    return provider_store.public()


@app.post("/api/test-provider", response_model=TestProviderResult)
async def test_provider(request: TestProviderRequest):
    current = provider_store.get()
    provider = TranslationProviderSettings(
        provider=request.provider.strip() or current.provider,
        base_url=normalize_openai_base_url(request.base_url or current.base_url),
        api_key=request.api_key.strip() or (current.api_key if request.use_saved_api_key else ""),
        model=request.model.strip() or current.model,
        target_language=request.target_language.strip() or current.target_language,
    )
    try:
        translation = await Sub2APIClient(settings, provider_override=provider).translate_sample(
            request.sample_text,
            provider.target_language,
        )
        return TestProviderResult(ok=True, translation=translation)
    except Exception as exc:
        return TestProviderResult(ok=False, error=str(exc)[:500])


@app.post("/api/jobs", response_model=SubtitleJob)
async def create_job(request: CreateJobRequest):
    if not request.url.startswith(("https://x.com/", "https://twitter.com/", "file:///")):
        raise HTTPException(status_code=400, detail="Only x.com/twitter.com URLs are supported in the MVP.")
    return await manager.create(request)


@app.get("/api/jobs", response_model=list[SubtitleJob])
async def list_jobs():
    return sorted(manager.jobs.values(), key=lambda job: job.created_at, reverse=True)[:20]


@app.get("/api/jobs/{job_id}", response_model=SubtitleJob)
async def get_job(job_id: str):
    job = await manager.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@app.post("/api/translate/segments")
async def translate_segments(request: TranslateSegmentsRequest):
    segments = await manager.translate_existing(request.segments, request.target_language)
    return {"segments": segments}


@app.post("/api/live/chunk")
async def live_chunk(request: LiveChunkRequest):
    segments = await live_processor.process_chunk(request)
    return {"segments": segments}
