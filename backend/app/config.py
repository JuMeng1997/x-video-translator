from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    sub2api_base_url: str = "http://127.0.0.1:8080"
    sub2api_api_key: str = ""
    sub2api_model: str = "gpt-5.4-mini"

    backend_host: str = "127.0.0.1"
    backend_port: int = 8766

    asr_model: str = "tiny"
    asr_device: str = "cpu"
    asr_compute_type: str = "int8"
    asr_language: str = "auto"

    ytdlp_cookies_from_browser: str = "edge"
    ytdlp_cookies_file: str = ""
    ytdlp_format: str = "bestaudio[abr<=64]/worstaudio/bestaudio/worst*[acodec!=none]/best[acodec!=none]/best"
    ytdlp_prefer_browser_cookies: bool = False
    preview_seconds: int = 25
    data_dir: Path = Field(default=Path("./data"))

    @property
    def normalized_sub2api_base_url(self) -> str:
        return self.sub2api_base_url.rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings()
