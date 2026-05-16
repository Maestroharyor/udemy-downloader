"""mp4decrypt subprocess wrapper — Plan M2.10.2.

Mirrors `engine/ffmpeg.py` shape (function signatures, missing-tool sentinel
class) but with one explicit divergence: absence is NOT a queue-startup
block. Only the affected lecture fails at dispatch time.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from udemy_downloader.engine.mp4decrypt import (
    Mp4DecryptMissing,
    find_mp4decrypt,
)


def test_find_mp4decrypt_returns_none_when_not_on_path() -> None:
    with patch("shutil.which", return_value=None):
        assert find_mp4decrypt() is None


def test_find_mp4decrypt_returns_path_from_which() -> None:
    with patch("shutil.which", return_value="/usr/local/bin/mp4decrypt"):
        assert find_mp4decrypt() == "/usr/local/bin/mp4decrypt"


def test_find_mp4decrypt_honors_explicit_path(tmp_path: Path) -> None:
    """`MP4DECRYPT_PATH` env override path, paralleling FFMPEG_PATH."""
    explicit = tmp_path / "fake_mp4decrypt"
    explicit.write_text("#!/bin/sh\nexit 0\n")
    assert find_mp4decrypt(str(explicit)) == str(explicit)


def test_find_mp4decrypt_returns_none_for_nonexistent_explicit() -> None:
    assert find_mp4decrypt("/nonexistent/path") is None


def test_mp4decrypt_missing_is_runtime_error() -> None:
    """Sanity: callers can `except RuntimeError` to handle missing tool."""
    assert issubclass(Mp4DecryptMissing, RuntimeError)
