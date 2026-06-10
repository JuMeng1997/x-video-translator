import asyncio
import queue
import time
import uuid
from pathlib import Path

from .asr import FasterWhisperASR
from .cache import SubtitleCache
from .config import Settings
from .extractor import download_media, download_media_preview
from .models import CreateJobRequest, JobStatus, SubtitleJob, SubtitleSegment
from .provider_settings import ProviderSettingsStore
from .sub2api_client import Sub2APIClient


class JobManager:
    def __init__(
        self,
        settings: Settings,
        asr: FasterWhisperASR | None = None,
        provider_store: ProviderSettingsStore | None = None,
    ):
        self.settings = settings
        self.jobs: dict[str, SubtitleJob] = {}
        self._lock = asyncio.Lock()
        self._asr = asr or FasterWhisperASR(settings)
        self._translator = Sub2APIClient(settings, provider_store)
        self._cache = SubtitleCache(Path(settings.data_dir) / "cache")

    async def create(self, request: CreateJobRequest) -> SubtitleJob:
        now = time.time()
        cached = None if request.force else self._cache.get(request.url, request.target_language)
        job = SubtitleJob(
            id=str(uuid.uuid4()),
            url=request.url,
            status=JobStatus.completed if cached else JobStatus.queued,
            message="Loaded from cache" if cached else "Queued",
            progress=1 if cached else 0,
            segments=cached or [],
            created_at=now,
            updated_at=now,
            logs=["Loaded subtitles from cache"] if cached else ["Queued subtitle job"],
        )
        async with self._lock:
            self.jobs[job.id] = job
        if not cached:
            asyncio.create_task(self.process(job.id, request))
        return job

    async def get(self, job_id: str) -> SubtitleJob | None:
        async with self._lock:
            return self.jobs.get(job_id)

    async def translate_existing(
        self,
        segments: list[SubtitleSegment],
        target_language: str,
    ) -> list[SubtitleSegment]:
        return await self._translator.translate_segments(segments, target_language)

    async def process(self, job_id: str, request: CreateJobRequest) -> None:
        try:
            work_dir = Path(self.settings.data_dir) / "jobs" / job_id
            log = self._log_sync(job_id)

            preview_segments: list[SubtitleSegment] = []
            await self._update(job_id, status=JobStatus.extracting, message="Extracting media", progress=0.08)
            full_download = asyncio.create_task(
                asyncio.to_thread(
                    download_media,
                    request.url,
                    work_dir,
                    self.settings,
                    log,
                )
            )
            preview_task = asyncio.create_task(self._prepare_preview(job_id, request, work_dir))
            try:
                preview_segments = await preview_task
            except Exception as exc:
                log(f"Fast preview skipped: {str(exc)[:220]}")

            await self._update(job_id, status=JobStatus.extracting, message="Extracting full media", progress=0.15)
            media_path = await full_download
            await self._update(job_id, media_path=str(media_path))

            await self._update(
                job_id,
                status=JobStatus.transcribing,
                message="Transcribing and translating audio",
                progress=0.35,
                segments=preview_segments,
            )
            translated = await self._transcribe_and_translate_incrementally(
                job_id,
                media_path,
                request.target_language,
                display_fallback=preview_segments,
            )

            await self._update(
                job_id,
                status=JobStatus.completed,
                message="Completed",
                progress=1,
                segments=translated,
            )
            self._cache.set(request.url, request.target_language, translated)
        except Exception as exc:
            self._log_sync(job_id)(f"Error: {exc}")
            await self._update(
                job_id,
                status=JobStatus.failed,
                message="Failed",
                progress=1,
                error=str(exc),
            )

    async def _prepare_preview(
        self,
        job_id: str,
        request: CreateJobRequest,
        work_dir: Path,
    ) -> list[SubtitleSegment]:
        preview_path = await self._try_preview_download(job_id, request, work_dir)
        if not preview_path:
            return []
        return await self._preview_segments(job_id, preview_path, request.target_language)

    async def _try_preview_download(
        self,
        job_id: str,
        request: CreateJobRequest,
        work_dir: Path,
    ) -> Path | None:
        if self.settings.preview_seconds <= 0:
            return None
        preview_dir = work_dir / "preview"
        try:
            return await asyncio.to_thread(
                download_media_preview,
                request.url,
                preview_dir,
                self.settings,
                self._log_sync(job_id),
            )
        except Exception as exc:
            self._log_sync(job_id)(f"Fast preview skipped: {str(exc)[:220]}")
            return None

    async def _preview_segments(
        self,
        job_id: str,
        media_path: Path,
        target_language: str,
    ) -> list[SubtitleSegment]:
        await self._update(
            job_id,
            status=JobStatus.transcribing,
            message="Preparing first subtitles",
            progress=0.22,
        )
        detected = await asyncio.to_thread(self._first_segments, media_path, 1, self._log_sync(job_id))
        if not detected:
            return []
        await self._update(
            job_id,
            status=JobStatus.translating,
            message=f"Translating first {len(detected)} subtitle segments",
            progress=0.3,
            segments=detected,
        )
        try:
            translated = await self._translator.translate_segments(
                detected,
                target_language,
                self._log_sync(job_id),
            )
        except Exception as exc:
            self._log_sync(job_id)(f"Fast preview translation skipped: {str(exc)[:220]}")
            translated = detected
        await self._update(
            job_id,
            status=JobStatus.transcribing,
            message=f"First subtitles ready ({len(translated)})",
            progress=0.32,
            segments=translated,
        )
        return translated

    def _first_segments(self, media_path: Path, count: int, log) -> list[SubtitleSegment]:
        result: list[SubtitleSegment] = []
        for segment in self._asr.iter_segments(media_path, log):
            result.append(segment)
            if len(result) >= count:
                break
        return result

    async def _transcribe_and_translate_incrementally(
        self,
        job_id: str,
        media_path: Path,
        target_language: str,
        display_fallback: list[SubtitleSegment] | None = None,
    ) -> list[SubtitleSegment]:
        items: queue.Queue[SubtitleSegment | BaseException | object] = queue.Queue()
        sentinel = object()

        def worker() -> None:
            try:
                for segment in self._asr.iter_segments(media_path, self._log_sync(job_id)):
                    items.put(segment)
            except BaseException as exc:
                items.put(exc)
            finally:
                items.put(sentinel)

        worker_task = asyncio.create_task(asyncio.to_thread(worker))
        segments: list[SubtitleSegment] = []
        pending: list[SubtitleSegment] = []
        pending_start = 0

        def display_segments() -> list[SubtitleSegment]:
            if any(segment.translation for segment in segments):
                return segments
            return display_fallback or segments

        async def translate_pending(final: bool = False) -> None:
            nonlocal pending, pending_start, segments
            if not pending:
                return
            batch = pending
            start_index = pending_start
            pending = []
            await self._update(
                job_id,
                status=JobStatus.translating,
                message=f"Translating {len(segments)} detected subtitle segments",
                progress=0.55 if not final else 0.75,
                segments=display_segments(),
            )
            translated_batch = await self._translator.translate_segments(
                batch,
                target_language,
                self._log_sync(job_id),
            )
            segments[start_index:start_index + len(translated_batch)] = translated_batch
            await self._update(
                job_id,
                status=JobStatus.transcribing,
                message=f"Prepared {len([s for s in segments if s.translation])}/{len(segments)} subtitle segments",
                progress=0.6,
                segments=segments,
            )

        try:
            while True:
                item = await asyncio.to_thread(items.get)
                if item is sentinel:
                    break
                if isinstance(item, BaseException):
                    raise item
                if not pending:
                    pending_start = len(segments)
                segments.append(item)
                pending.append(item)
                await self._update(
                    job_id,
                    status=JobStatus.transcribing,
                    message=f"Detected {len(segments)} subtitle segments",
                    progress=0.45,
                    segments=display_segments(),
                )
                if len(segments) == 1 or len(pending) >= 3 or sum(len(segment.text) for segment in pending) >= 420:
                    await translate_pending()

            await worker_task
            if not segments:
                raise RuntimeError("ASR produced no subtitle segments.")
            await translate_pending(final=True)
            return segments
        finally:
            if not worker_task.done():
                worker_task.cancel()

    async def _update(self, job_id: str, **changes) -> None:
        async with self._lock:
            job = self.jobs[job_id]
            changes["updated_at"] = time.time()
            self.jobs[job_id] = job.model_copy(update=changes)

    def _log_sync(self, job_id: str):
        def log(message: str) -> None:
            timestamp = time.strftime("%H:%M:%S")
            entry = f"{timestamp} {message}"
            try:
                job = self.jobs[job_id]
                logs = [*job.logs, entry][-120:]
                self.jobs[job_id] = job.model_copy(update={"logs": logs, "updated_at": time.time()})
            except KeyError:
                pass

        return log
