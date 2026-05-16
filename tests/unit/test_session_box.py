"""SessionBox: AES-256-GCM encryption with keyfile at $STORAGE_ROOT/.app/keyfile.

Plan M1.9: keyfile written with mode 0600 on Unix; Windows ACL deferred per
locked decision (no PIN in MVP, filesystem permissions are the only protection).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from udemy_downloader.crypto.session_box import (
    KEYFILE_MODE_UNIX,
    KeyfileMissing,
    SessionBox,
    ensure_keyfile,
)


def test_ensure_keyfile_creates_with_unix_mode_0600(tmp_path: Path) -> None:
    keyfile = tmp_path / ".app" / "keyfile"
    keyfile.parent.mkdir()
    ensure_keyfile(keyfile)
    assert keyfile.exists()
    if sys.platform != "win32":
        # Mode bits should match exactly: owner-only read+write.
        actual = keyfile.stat().st_mode & 0o777
        assert actual == KEYFILE_MODE_UNIX
        assert oct(actual) == oct(0o600)


def test_ensure_keyfile_idempotent_does_not_regenerate(tmp_path: Path) -> None:
    keyfile = tmp_path / ".app" / "keyfile"
    keyfile.parent.mkdir()
    ensure_keyfile(keyfile)
    first = keyfile.read_bytes()
    ensure_keyfile(keyfile)
    assert keyfile.read_bytes() == first


def test_session_box_round_trips(tmp_path: Path) -> None:
    keyfile = tmp_path / ".app" / "keyfile"
    keyfile.parent.mkdir()
    ensure_keyfile(keyfile)

    box = SessionBox(keyfile)
    plaintext = b'{"access_token": "secret-value"}'
    ciphertext = box.encrypt(plaintext)
    assert ciphertext != plaintext
    assert box.decrypt(ciphertext) == plaintext


def test_session_box_uses_random_nonce_per_encrypt(tmp_path: Path) -> None:
    keyfile = tmp_path / ".app" / "keyfile"
    keyfile.parent.mkdir()
    ensure_keyfile(keyfile)

    box = SessionBox(keyfile)
    a = box.encrypt(b"same plaintext")
    b = box.encrypt(b"same plaintext")
    assert a != b


def test_session_box_decrypt_with_wrong_key_fails(tmp_path: Path) -> None:
    """Tamper-detect: GCM tag fails if the keyfile is replaced."""
    keyfile = tmp_path / ".app" / "keyfile"
    keyfile.parent.mkdir()
    ensure_keyfile(keyfile)

    box1 = SessionBox(keyfile)
    ciphertext = box1.encrypt(b"hello")

    # Replace keyfile with a fresh one
    keyfile.unlink()
    ensure_keyfile(keyfile)
    box2 = SessionBox(keyfile)

    from cryptography.exceptions import InvalidTag

    with pytest.raises(InvalidTag):
        box2.decrypt(ciphertext)


def test_session_box_raises_if_keyfile_missing(tmp_path: Path) -> None:
    keyfile = tmp_path / ".app" / "missing"
    with pytest.raises(KeyfileMissing):
        SessionBox(keyfile).encrypt(b"x")
