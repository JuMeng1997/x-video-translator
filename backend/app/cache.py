import hashlib
import json
import time
from pathlib import Path

from .models import SubtitleSegment


class SubtitleCache:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def key_for(self, url: str, target_language: str) -> str:
        value = f"{url}\n{target_language}".encode("utf-8")
        return hashlib.sha256(value).hexdigest()

    def get(self, url: str, target_language: str) -> list[SubtitleSegment] | None:
        path = self._path(url, target_language)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return [SubtitleSegment.model_validate(item) for item in data.get("segments", [])]
        except Exception:
            return None

    def set(self, url: str, target_language: str, segments: list[SubtitleSegment]) -> None:
        path = self._path(url, target_language)
        tmp = path.with_suffix(".tmp")
        payload = {
            "url": url,
            "target_language": target_language,
            "updated_at": time.time(),
            "segments": [segment.model_dump() for segment in segments],
        }
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    def _path(self, url: str, target_language: str) -> Path:
        return self.root / f"{self.key_for(url, target_language)}.json"
