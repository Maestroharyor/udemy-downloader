"""Application settings loaded from environment + .env.

Spec §20 precedence: env > .env > app_settings table > defaults.
The runtime overlay (app_settings table) is wired in M1.3; the MVP UI does
not edit settings (deferred to Phase 5).
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ProviderMode(StrEnum):
    LIVE = "live"
    REPLAY = "replay"


class Quality(StrEnum):
    HIGHEST = "highest"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    DATA_SAVER = "data-saver"


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Server
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    app_log_level: str = "INFO"

    # Storage — single root for everything the app owns. See docs/architecture.md.
    storage_root: Path = Field(default=Path("./storage"))

    # Provider mode
    provider_mode: ProviderMode = ProviderMode.LIVE

    # Download engine
    download_workers: int = 3
    segment_concurrency: int = 4
    default_quality: Quality = Quality.HIGHEST
    default_subtitle_langs: str = "en"  # comma-separated

    # FFmpeg — empty means autodetect from PATH at startup.
    ffmpeg_path: str = ""
    # Bento4 mp4decrypt — empty means autodetect. Only needed for DRM lectures
    # (Widevine via DASH). Absence is NOT a startup-time error; the specific
    # DRM lecture fails cleanly when dispatched. Plan M2.10 Decision B.
    mp4decrypt_path: str = ""


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """Cached singleton. Tests can clear the cache via `get_settings.cache_clear()`."""
    return AppSettings()
