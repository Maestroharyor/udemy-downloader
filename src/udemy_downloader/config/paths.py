"""Path resolution.

Single rule: everything the app owns lives under ${STORAGE_ROOT}.
Never platform config dirs. See docs/architecture.md.
"""

from __future__ import annotations

from pathlib import Path


def app_dir(storage_root: Path) -> Path:
    """${STORAGE_ROOT}/.app — keyfile, db, endpoint registry, config.json."""
    return storage_root / ".app"


def temp_dir(storage_root: Path) -> Path:
    """${STORAGE_ROOT}/temp — per-download segment scratch."""
    return storage_root / "temp"


def courses_dir(storage_root: Path) -> Path:
    """${STORAGE_ROOT}/courses — final video output, organized by provider/slug."""
    return storage_root / "courses"


def logs_dir(storage_root: Path) -> Path:
    return storage_root / "logs"


def keyfile_path(storage_root: Path) -> Path:
    """${STORAGE_ROOT}/.app/keyfile — AES-256-GCM key for session encryption.

    Created in M1.9 with mode 0600 on Unix; restrictive ACL on Windows. See plan
    M1.9 for the exact creation contract.
    """
    return app_dir(storage_root) / "keyfile"


def db_path(storage_root: Path) -> Path:
    return app_dir(storage_root) / "app.db"


def endpoint_registry_path(storage_root: Path) -> Path:
    return app_dir(storage_root) / "endpoint_registry.json"


def keystore_path(storage_root: Path) -> Path:
    """${STORAGE_ROOT}/.app/keys.dat — encrypted-at-rest Widevine/AES-128 keystore.

    Plan M2.10 Decision A: flat file, encrypted with the same session_box
    keyfile mechanism. The user does not edit this file directly — they
    `import_from_text()` via `KeystoreService` which encrypts and writes.
    """
    return app_dir(storage_root) / "keys.dat"


def ensure_storage_layout(storage_root: Path) -> None:
    """Create the storage tree at startup. Idempotent."""
    storage_root.mkdir(parents=True, exist_ok=True)
    for directory in (
        app_dir(storage_root),
        temp_dir(storage_root),
        courses_dir(storage_root),
        logs_dir(storage_root),
    ):
        directory.mkdir(parents=True, exist_ok=True)
