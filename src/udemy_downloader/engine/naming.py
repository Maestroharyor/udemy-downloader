"""Filename sanitization (spec §13.2).

Pattern: `{section_position:02d}-{lecture_position:02d} - {sanitized_title}{ext}`

Sanitization rules:
- Strip illegal characters across all target OSes: < > : " / \\ | ? *
- Replace path separators with hyphen
- Truncate to 200 chars before extension
- Unicode-normalize to NFC
- Strip leading/trailing dots and spaces
- Empty → "untitled"
"""

from __future__ import annotations

import re
import unicodedata

_ILLEGAL = set('<>:"|?*')
_MAX_LENGTH = 200


def sanitize(name: str) -> str:
    if not name:
        return "untitled"
    # Replace path separators with hyphen first.
    cleaned = name.replace("/", "-").replace("\\", "-")
    # Strip illegal characters.
    cleaned = "".join(ch if ch not in _ILLEGAL else " " for ch in cleaned)
    # Unicode normalize to NFC.
    cleaned = unicodedata.normalize("NFC", cleaned)
    # Collapse runs of whitespace.
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    # Strip leading/trailing dots and whitespace.
    cleaned = cleaned.strip(" .")
    if not cleaned:
        return "untitled"
    # Truncate.
    return cleaned[:_MAX_LENGTH]


def lecture_filename(
    *, section_position: int, lecture_position: int, title: str, ext: str = ""
) -> str:
    """`01-02 - Sanitized Title.mp4`."""
    base = f"{section_position:02d}-{lecture_position:02d} - {sanitize(title)}"
    return f"{base}{ext}" if ext else base


def section_dirname(position: int, title: str) -> str:
    return f"{position:02d} - {sanitize(title)}"
