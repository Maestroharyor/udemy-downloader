#!/usr/bin/env bash
# Boot the dev server with reload.
set -euo pipefail
cd "$(dirname "$0")/.."
exec python -m udemy_downloader --reload "$@"
