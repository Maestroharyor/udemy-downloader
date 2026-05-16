"""Settings load defaults; env vars override; storage layout creates required dirs."""

from __future__ import annotations

from pathlib import Path

import pytest

from udemy_downloader.config.paths import (
    app_dir,
    courses_dir,
    db_path,
    ensure_storage_layout,
    keyfile_path,
    logs_dir,
    temp_dir,
)
from udemy_downloader.config.settings import ProviderMode, Quality, get_settings


def test_defaults() -> None:
    settings = get_settings()
    assert settings.app_host == "127.0.0.1"
    assert settings.app_port == 8000
    assert settings.download_workers == 3
    assert settings.segment_concurrency == 4
    assert settings.default_quality == Quality.HIGHEST
    # conftest forces replay mode for tests.
    assert settings.provider_mode == ProviderMode.REPLAY


def test_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_PORT", "9999")
    monkeypatch.setenv("DOWNLOAD_WORKERS", "5")
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.app_port == 9999
    assert settings.download_workers == 5


def test_storage_layout_creates_all_required_dirs(storage_root: Path) -> None:
    ensure_storage_layout(storage_root)
    assert storage_root.is_dir()
    assert app_dir(storage_root).is_dir()
    assert temp_dir(storage_root).is_dir()
    assert courses_dir(storage_root).is_dir()
    assert logs_dir(storage_root).is_dir()


def test_keyfile_and_db_paths_inside_app_dir(storage_root: Path) -> None:
    """Path resolution: never platform config dirs, always under STORAGE_ROOT/.app/."""
    assert keyfile_path(storage_root) == storage_root / ".app" / "keyfile"
    assert db_path(storage_root) == storage_root / ".app" / "app.db"
