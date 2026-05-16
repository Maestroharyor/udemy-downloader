"""KeystoreService: encrypted-at-rest KID:key store, normalization,
JSON + line-pair import, lookup-or-None.

Plan §M2.10 Decision A: flat file `${STORAGE_ROOT}/.app/keys.dat` encrypted
with the same session_box keyfile mechanism. The plaintext text the user
maintains externally (a `kid:key` line list from the L3 Decrypter, or a
JSON map) is imported via `import_from_text()` — we don't keep a plaintext
file on disk.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from udemy_downloader.config.paths import keyfile_path, keystore_path
from udemy_downloader.crypto import ensure_keyfile
from udemy_downloader.services.keystore_service import (
    KeystoreFormatError,
    KeystoreService,
)


@pytest.fixture
def storage(tmp_path: Path) -> Path:
    """A fresh storage root with the keyfile already in place."""
    storage = tmp_path / "storage"
    (storage / ".app").mkdir(parents=True)
    ensure_keyfile(keyfile_path(storage))
    return storage


def test_keystore_path_helper_resolves_under_app_dir(storage: Path) -> None:
    assert keystore_path(storage) == storage / ".app" / "keys.dat"


def test_empty_keystore_returns_none_for_any_lookup(storage: Path) -> None:
    service = KeystoreService(storage)
    assert service.lookup("0" * 32) is None
    assert service.is_empty() is True


def test_add_and_lookup_round_trips(storage: Path) -> None:
    service = KeystoreService(storage)
    service.add("abcdef0123456789abcdef0123456789", "fedcba9876543210fedcba9876543210")
    assert service.lookup("abcdef0123456789abcdef0123456789") == (
        "fedcba9876543210fedcba9876543210"
    )
    assert service.is_empty() is False


def test_lookup_normalises_kid_dashes_and_case(storage: Path) -> None:
    """KIDs are stored canonical (lowercase, no dashes). Lookup tolerates any form."""
    service = KeystoreService(storage)
    service.add("abcdef0123456789abcdef0123456789", "00" * 16)
    # Same KID with dashes (UUID style) and uppercase
    assert service.lookup("ABCDEF01-2345-6789-ABCD-EF0123456789") == "00" * 16
    assert service.lookup("ABCDEF0123456789ABCDEF0123456789") == "00" * 16
    assert service.lookup("abcdef01-2345-6789-abcd-ef0123456789") == "00" * 16


def test_keystore_persists_across_instances(storage: Path) -> None:
    a = KeystoreService(storage)
    a.add("11" * 16, "22" * 16)
    # Re-construct against the same storage root — should load the persisted cache.
    b = KeystoreService(storage)
    assert b.lookup("11" * 16) == "22" * 16


def test_keystore_file_is_encrypted_not_plaintext(storage: Path) -> None:
    """The on-disk artefact must not contain raw key material."""
    service = KeystoreService(storage)
    service.add("aa" * 16, "bb" * 16)
    raw = keystore_path(storage).read_bytes()
    # The hex string should not appear verbatim in the encrypted blob.
    assert b"aa" * 16 not in raw
    assert b"bb" * 16 not in raw


def test_keystore_file_mode_is_0600_on_unix(storage: Path) -> None:
    service = KeystoreService(storage)
    service.add("ab" * 16, "cd" * 16)
    if sys.platform != "win32":
        mode = keystore_path(storage).stat().st_mode & 0o777
        assert mode == 0o600


def test_import_from_text_accepts_json_map(storage: Path) -> None:
    service = KeystoreService(storage)
    n = service.import_from_text(
        '{"abcdef0123456789abcdef0123456789": "fedcba9876543210fedcba9876543210"}'
    )
    assert n == 1
    assert service.lookup("abcdef0123456789abcdef0123456789") == (
        "fedcba9876543210fedcba9876543210"
    )


def test_import_from_text_accepts_line_pair_format(storage: Path) -> None:
    """Widevine L3 Decrypter outputs `KID:KEY` one-per-line. Accept verbatim."""
    text = """
# captured from L3 Decrypter v1.0.7
abcdef0123456789abcdef0123456789:fedcba9876543210fedcba9876543210
# blank lines and comments OK

11111111111111111111111111111111:22222222222222222222222222222222
"""
    service = KeystoreService(storage)
    n = service.import_from_text(text)
    assert n == 2
    assert service.lookup("abcdef0123456789abcdef0123456789") == (
        "fedcba9876543210fedcba9876543210"
    )
    assert service.lookup("11111111111111111111111111111111") == "22" * 16


def test_import_from_text_accepts_dashed_kids(storage: Path) -> None:
    text = "abcdef01-2345-6789-abcd-ef0123456789:fedcba9876543210fedcba9876543210\n"
    service = KeystoreService(storage)
    service.import_from_text(text)
    assert service.lookup("abcdef0123456789abcdef0123456789") == (
        "fedcba9876543210fedcba9876543210"
    )


def test_import_rejects_malformed_kid(storage: Path) -> None:
    service = KeystoreService(storage)
    with pytest.raises(KeystoreFormatError):
        service.import_from_text("not-a-kid:also-not-a-key")


def test_import_rejects_wrong_length_kid(storage: Path) -> None:
    service = KeystoreService(storage)
    with pytest.raises(KeystoreFormatError):
        service.import_from_text("abc:def")  # too short


def test_import_rejects_non_hex_key(storage: Path) -> None:
    service = KeystoreService(storage)
    with pytest.raises(KeystoreFormatError):
        service.import_from_text("0" * 32 + ":" + "Z" * 32)


def test_add_is_idempotent(storage: Path) -> None:
    service = KeystoreService(storage)
    service.add("aa" * 16, "bb" * 16)
    service.add("aa" * 16, "bb" * 16)
    # Verifies we don't crash; lookup still returns the same value.
    assert service.lookup("aa" * 16) == "bb" * 16


def test_add_overwrites_existing_key(storage: Path) -> None:
    """If the user re-adds with a new key value, the new one wins."""
    service = KeystoreService(storage)
    service.add("aa" * 16, "bb" * 16)
    service.add("aa" * 16, "cc" * 16)
    assert service.lookup("aa" * 16) == "cc" * 16


def test_reload_picks_up_external_modifications(storage: Path) -> None:
    """If a sibling process (or test) updates the file, reload() refreshes
    our in-memory state.
    """
    a = KeystoreService(storage)
    b = KeystoreService(storage)
    a.add("aa" * 16, "11" * 16)
    # b doesn't see the new key until reload — its in-memory cache is stale.
    assert b.lookup("aa" * 16) is None
    b.reload()
    assert b.lookup("aa" * 16) == "11" * 16


def test_known_kids_returns_canonical_set(storage: Path) -> None:
    service = KeystoreService(storage)
    service.add("AB" * 16, "01" * 16)
    service.add("cd" * 16, "02" * 16)
    kids = service.known_kids()
    assert kids == frozenset({"ab" * 16, "cd" * 16})


def test_lookup_with_unknown_kid_returns_none(storage: Path) -> None:
    service = KeystoreService(storage)
    service.add("aa" * 16, "bb" * 16)
    assert service.lookup("00" * 16) is None
