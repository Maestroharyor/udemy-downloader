"""Session at-rest encryption (spec §8.3, plan M1.9).

AES-256-GCM with a per-installation keyfile at `${STORAGE_ROOT}/.app/keyfile`,
mode `0600` on Unix; Windows ACL hardening deferred (see the plan: MVP relies
on filesystem permissions, no PIN). 32 random bytes generated on first launch.

A PIN-derived KDF wrap is Phase 4 work — for MVP the keyfile *is* the key.
"""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# 0o600 — owner read+write only. Non-negotiable per plan M1.9.
KEYFILE_MODE_UNIX = 0o600
NONCE_SIZE = 12  # GCM standard
KEY_SIZE = 32  # AES-256


class KeyfileMissing(FileNotFoundError):
    """The keyfile must exist before SessionBox can encrypt/decrypt."""


def _restrict_windows_acl(path: Path) -> None:
    """Best-effort restrictive ACL on Windows. icacls is shipped with all
    supported Windows. If it isn't available, we leave the default ACL —
    the plan acknowledges Windows hardening is best-effort.
    """
    try:
        import subprocess

        username = os.environ.get("USERNAME") or os.getlogin()
        # Remove inherited permissions, then grant only the current user F (full).
        subprocess.run(["icacls", str(path), "/inheritance:r"], check=False, timeout=10)
        subprocess.run(
            ["icacls", str(path), "/grant:r", f"{username}:F"], check=False, timeout=10
        )
    except Exception:
        pass  # Best-effort; do not fail keyfile creation.


def ensure_keyfile(path: Path) -> None:
    """Create the keyfile if missing. Idempotent. Sets restrictive permissions."""
    if path.exists():
        if sys.platform != "win32":
            os.chmod(path, KEYFILE_MODE_UNIX)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    # Open with strict mode flags so the file is created with the right bits.
    fd = os.open(
        str(path),
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        KEYFILE_MODE_UNIX,
    )
    try:
        os.write(fd, secrets.token_bytes(KEY_SIZE))
    finally:
        os.close(fd)
    # Belt-and-suspenders chmod (umask may have masked bits).
    if sys.platform != "win32":
        os.chmod(path, KEYFILE_MODE_UNIX)
    else:
        _restrict_windows_acl(path)


class SessionBox:
    """Tiny AES-GCM wrapper. Format: 12-byte nonce ‖ ciphertext+tag."""

    def __init__(self, keyfile_path: Path) -> None:
        self._keyfile_path = keyfile_path

    def _aead(self) -> AESGCM:
        if not self._keyfile_path.exists():
            raise KeyfileMissing(self._keyfile_path)
        key = self._keyfile_path.read_bytes()
        if len(key) < KEY_SIZE:
            raise ValueError(
                f"keyfile {self._keyfile_path} is {len(key)} bytes; expected {KEY_SIZE}"
            )
        return AESGCM(key[:KEY_SIZE])

    def encrypt(self, plaintext: bytes) -> bytes:
        aead = self._aead()
        nonce = secrets.token_bytes(NONCE_SIZE)
        ciphertext = aead.encrypt(nonce, plaintext, associated_data=None)
        return nonce + ciphertext

    def decrypt(self, packed: bytes) -> bytes:
        if len(packed) < NONCE_SIZE + 16:
            raise ValueError("ciphertext too short")
        aead = self._aead()
        nonce, body = packed[:NONCE_SIZE], packed[NONCE_SIZE:]
        return aead.decrypt(nonce, body, associated_data=None)
