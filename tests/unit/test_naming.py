"""File naming sanitization (spec §13.2)."""

from __future__ import annotations

import pytest

from udemy_downloader.engine.naming import (
    lecture_filename,
    sanitize,
    section_dirname,
)


@pytest.mark.parametrize(
    ("dirty", "clean"),
    [
        ("Hello World", "Hello World"),
        ("File: with bad? chars*", "File with bad chars"),
        ("path/with/separator", "path-with-separator"),
        ("a" * 500, "a" * 200),
        ("  surrounding spaces  ", "surrounding spaces"),
        ("...trailing dots...", "trailing dots"),
        ("", "untitled"),
    ],
)
def test_sanitize(dirty: str, clean: str) -> None:
    assert sanitize(dirty) == clean


def test_lecture_filename_format() -> None:
    name = lecture_filename(section_position=1, lecture_position=2, title="Intro")
    assert name == "01-02 - Intro"


def test_lecture_filename_pads_section_and_lecture() -> None:
    name = lecture_filename(section_position=12, lecture_position=345, title="x")
    assert name == "12-345 - x"


def test_section_dirname() -> None:
    assert section_dirname(3, "Setup tools / things") == "03 - Setup tools - things"


def test_unicode_normalised() -> None:
    # NFC: 'é' (composed) and 'é' (decomposed) both yield 'é'
    assert sanitize("Café") == sanitize("Café")
