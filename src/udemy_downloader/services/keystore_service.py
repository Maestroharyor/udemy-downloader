"""Keystore service — encrypted-at-rest KID:key store.

Plan M2.10 Decision A:
- **Flat** file at `${STORAGE_ROOT}/.app/keys.dat` — no per-course overlay
  subdirectory in MVP.
- Encrypted at rest with the same `crypto/session_box.py` AES-256-GCM
  mechanism used for sessions. The same keyfile decrypts both. No PIN.
- Threat model: filesystem leak. A stolen `keys.dat` plus a stolen `keys.json`
  plaintext copy elsewhere is exactly what the encryption protects against —
  so we don't keep a plaintext file. The user maintains plaintext externally
  (e.g. their notes), and uses `import_from_text()` to load it into the
  encrypted store.
- `import_from_text()` accepts BOTH a JSON map (`{"kid_hex": "key_hex"}`) AND
  the line-pair format the Widevine L3 Decrypter Chrome extension outputs
  (`kid_hex:key_hex` one per line; `#` comments allowed). Both are normalised
  to lowercase no-dash 32-char hex on store.

Lookup is canonical: callers may pass KIDs in any common form (dashed UUID,
uppercase, with leading `0x`); `_normalize_kid()` returns the canonical
32-char lowercase hex string.

Workers go through this service; never read the file directly. (Spec §5.)
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from udemy_downloader.config.paths import keyfile_path, keystore_path
from udemy_downloader.crypto import SessionBox, ensure_keyfile

_HEX_32 = re.compile(r"^[0-9a-f]{32}$")
_KEYS_FILE_MODE_UNIX = 0o600


class KeystoreFormatError(ValueError):
    """Raised when import text contains malformed KIDs or keys."""


def _normalize_kid(raw: str) -> str:
    """Canonical: 32-char lowercase hex, no dashes, no 0x prefix.

    Accepts dashed UUID, uppercase, optional 0x prefix. Raises
    KeystoreFormatError on anything that isn't 16 bytes of hex.
    """
    s = raw.strip().lower()
    if s.startswith("0x"):
        s = s[2:]
    s = s.replace("-", "")
    if not _HEX_32.match(s):
        raise KeystoreFormatError(
            f"KID must be 32 hex chars (16 bytes); got {raw!r} → {s!r}"
        )
    return s


def _normalize_key(raw: str) -> str:
    """Same shape as KID — content keys are 128-bit, 32 hex chars."""
    s = raw.strip().lower()
    if s.startswith("0x"):
        s = s[2:]
    s = s.replace("-", "")
    if not _HEX_32.match(s):
        raise KeystoreFormatError(
            f"key must be 32 hex chars (16 bytes); got {raw!r} → {s!r}"
        )
    return s


def _parse_text(text: str) -> dict[str, str]:
    """Try JSON first; fall back to line-pair format. Returns canonical map."""
    text = text.strip()
    if not text:
        return {}
    parsed: dict[str, str] = {}
    if text.startswith("{"):
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise KeystoreFormatError(f"keystore text is not valid JSON: {exc}") from exc
        if not isinstance(raw, dict):
            raise KeystoreFormatError("keystore JSON must be an object")
        for k, v in raw.items():
            if not isinstance(v, str):
                raise KeystoreFormatError(f"key for {k!r} must be a string")
            parsed[_normalize_kid(k)] = _normalize_key(v)
        return parsed
    # Line-pair format: kid:key per line, # comments
    for line_num, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            raise KeystoreFormatError(
                f"line {line_num}: expected 'kid:key', got {line!r}"
            )
        kid_raw, _, key_raw = line.partition(":")
        parsed[_normalize_kid(kid_raw)] = _normalize_key(key_raw)
    return parsed


class KeystoreService:
    """Per-installation keystore. One file under ${STORAGE_ROOT}/.app/keys.dat,
    encrypted with the session keyfile. In-memory cache loaded on construction
    and on `reload()`.
    """

    def __init__(self, storage_root: Path) -> None:
        self._path = keystore_path(storage_root)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # Ensure the keyfile exists — same one used by SessionBox for sessions.
        ensure_keyfile(keyfile_path(storage_root))
        self._box = SessionBox(keyfile_path(storage_root))
        self._cache: dict[str, str] = {}
        self.reload()

    def reload(self) -> None:
        """Re-read the encrypted file from disk. Quietly returns if missing."""
        if not self._path.exists():
            self._cache = {}
            return
        encrypted = self._path.read_bytes()
        if not encrypted:
            self._cache = {}
            return
        plaintext = self._box.decrypt(encrypted)
        loaded = json.loads(plaintext.decode("utf-8"))
        if not isinstance(loaded, dict):
            raise KeystoreFormatError("keystore.dat decrypted to a non-dict")
        self._cache = {str(k): str(v) for k, v in loaded.items()}

    def lookup(self, kid: str) -> str | None:
        """Return the canonical key hex for `kid`, or None.

        Accepts KIDs in any common form (dashed UUID, upper/lower case).
        """
        try:
            canonical = _normalize_kid(kid)
        except KeystoreFormatError:
            return None
        return self._cache.get(canonical)

    def add(self, kid: str, key: str) -> None:
        """Add or replace a KID:key pair. Persists to disk encrypted."""
        canonical_kid = _normalize_kid(kid)
        canonical_key = _normalize_key(key)
        self._cache[canonical_kid] = canonical_key
        self._write()

    def import_from_text(self, text: str) -> int:
        """Parse `text` (JSON map or line-pair format), merge into the keystore.
        Returns the number of pairs added. Last-write-wins on conflict.
        """
        new_pairs = _parse_text(text)
        if not new_pairs:
            return 0
        self._cache.update(new_pairs)
        self._write()
        return len(new_pairs)

    def known_kids(self) -> frozenset[str]:
        return frozenset(self._cache.keys())

    def is_empty(self) -> bool:
        return not self._cache

    def _write(self) -> None:
        plaintext = json.dumps(self._cache, sort_keys=True).encode("utf-8")
        encrypted = self._box.encrypt(plaintext)
        # Atomic-ish write: write to temp then rename.
        tmp = self._path.with_suffix(self._path.suffix + ".tmp")
        # Open with restrictive mode so the file is created with the right bits.
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        fd = os.open(str(tmp), flags, _KEYS_FILE_MODE_UNIX)
        try:
            os.write(fd, encrypted)
        finally:
            os.close(fd)
        if sys.platform != "win32":
            os.chmod(tmp, _KEYS_FILE_MODE_UNIX)
        os.replace(tmp, self._path)
        if sys.platform != "win32":
            os.chmod(self._path, _KEYS_FILE_MODE_UNIX)
