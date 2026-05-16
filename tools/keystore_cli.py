"""Tiny CLI for managing the Widevine keystore.

Usage:
  # Inside the container:
  python /app/tools/keystore_cli.py import < keys.txt
  python /app/tools/keystore_cli.py list
  python /app/tools/keystore_cli.py add <kid_hex> <key_hex>

  # Outside (with the venv):
  .venv/bin/python tools/keystore_cli.py import < keys.txt

Input formats accepted by `import`:
  - JSON map: {"kid_hex": "key_hex", ...}
  - Line pairs (Widevine L3 Decrypter output): kid_hex:key_hex per line;
    `#` comments and blank lines OK.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from udemy_downloader.services.keystore_service import (
    KeystoreFormatError,
    KeystoreService,
)


def _storage_root() -> Path:
    raw = os.environ.get("STORAGE_ROOT", "./storage")
    return Path(raw).resolve()


def _service() -> KeystoreService:
    return KeystoreService(_storage_root())


def cmd_import() -> int:
    text = sys.stdin.read()
    if not text.strip():
        print("error: no input on stdin", file=sys.stderr)
        return 2
    try:
        n = _service().import_from_text(text)
    except KeystoreFormatError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"imported {n} key{'s' if n != 1 else ''}")
    return 0


def cmd_add(kid: str, key: str) -> int:
    try:
        _service().add(kid, key)
    except KeystoreFormatError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"added KID {kid}")
    return 0


def cmd_list() -> int:
    service = _service()
    kids = sorted(service.known_kids())
    if not kids:
        print("(keystore is empty)")
        return 0
    for kid in kids:
        print(kid)
    print(f"\n{len(kids)} key{'s' if len(kids) != 1 else ''} configured")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print(__doc__, file=sys.stderr)
        return 2
    cmd, rest = args[0], args[1:]
    if cmd == "import":
        return cmd_import()
    if cmd == "list":
        return cmd_list()
    if cmd == "add":
        if len(rest) != 2:
            print("usage: keystore_cli.py add <kid_hex> <key_hex>", file=sys.stderr)
            return 2
        return cmd_add(rest[0], rest[1])
    print(f"unknown command: {cmd}", file=sys.stderr)
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
