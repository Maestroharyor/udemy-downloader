# udemy-downloader

A personal, local-first offline manager for Udemy courses **you have legitimately enrolled in** — both individually purchased courses and Personal Plan subscription enrollments. Runs on your own machine, stores everything locally, exposes a server-rendered web UI on `localhost`.

---

## What this tool does and doesn't do

This tool is the offline manager for the **non-DRM tail** of your Udemy library — progressive MP4 lectures, plain HLS, and (in a future milestone) AES-128-encrypted HLS where the key is fetched with your own session.

**It does not download DRM-protected content.** Most current Personal Plan subscription content is Widevine-protected. The official Udemy mobile app is the supported offline path for that content; this tool is a complement to it, not a replacement.

When the tool detects a lecture it cannot download, it surfaces it in the UI with one of two badges (these are the only two scope-statement strings in the entire app — kept verbatim in `src/udemy_downloader/web/strings.py`):

> **Stream-only — open in the Udemy mobile app for offline access**

— for Widevine and SAMPLE-AES protected content.

> **AES-128 — not yet supported in this build**

— for AES-128-encrypted HLS, until that path is enabled in a future milestone.

---

## Requirements

- **Python 3.12+** (uses PEP 695 type parameter syntax)
- **FFmpeg on `PATH`** — only needed when actually downloading HLS; the app boots and shows your catalog without it. Progressive-MP4 lectures don't invoke FFmpeg.
- **Linux / macOS / Windows** — tested on Linux. macOS should work; Windows likely works but the keyfile ACL hardening is best-effort.
- ~100 MB disk for the Python virtualenv. Course storage adds up — budget for whatever you plan to download.

### Optional: install FFmpeg

| Platform | Command |
|---|---|
| Debian / Ubuntu | `sudo apt install ffmpeg` |
| Fedora / RHEL | `sudo dnf install ffmpeg` |
| macOS (Homebrew) | `brew install ffmpeg` |
| Windows (winget) | `winget install Gyan.FFmpeg` |

After install, verify with `ffmpeg -version`.

---

## Quick start

```bash
# 1. Clone (or sit in the existing directory)
cd /path/to/udemy-downloader

# 2. Set up a virtual environment
python3 -m venv .venv
source .venv/bin/activate          # macOS/Linux
# .venv\Scripts\activate.bat       # Windows cmd
# .venv\Scripts\Activate.ps1       # Windows PowerShell

# 3. Install the project + dev dependencies
pip install --upgrade pip
pip install -e '.[dev]'

# 4. Boot the dev server
python -m udemy_downloader
```

The app binds to **`http://127.0.0.1:8000`** by default. Open it in your browser.

To stop the server, hit `Ctrl-C` in the terminal.

---

## Quick start (Docker — recommended for portability)

This is the easiest path. The container bundles Python 3.12 + FFmpeg + Bento4 `mp4decrypt` so you don't install any of them on the host. You only need Docker.

```bash
# 1. Clone (private repo)
git clone <your-private-url> udemy-downloader
cd udemy-downloader

# 2. Build + start in background
docker compose up -d

# 3. Watch logs
docker compose logs -f

# 4. Open the app
xdg-open http://127.0.0.1:8000     # Linux
open http://127.0.0.1:8000         # macOS
# Windows: open http://127.0.0.1:8000 in your browser

# 5. Stop (storage persists in ./storage/)
docker compose down

# 6. After pulling code updates, rebuild:
docker compose build --no-cache && docker compose up -d
```

**That's the entire setup.** No Python install, no FFmpeg install, no Bento4 install on the host. Everything's inside the container.

### Where storage lives

Compose bind-mounts `./storage` from the repo directory into the container. All app state — SQLite DB, encrypted session token, Widevine keystore, downloaded videos, temp scratch — lives there and survives container rebuilds. Copy the directory to back up everything, including the encrypted session/keystore.

### LAN access from other devices

By default the container only listens on `127.0.0.1`. To access from other devices on your LAN, edit `docker-compose.yml`:

```yaml
ports:
  - "0.0.0.0:8000:8000"   # was "127.0.0.1:8000:8000"
```

Then `docker compose up -d` again. Visit `http://<host-ip>:8000` from any device on the same network. **Only do this on a network you trust** — there's no auth on the web UI itself (the bearer-token paste is only required for catalog access).

### Importing Widevine keys (in Docker)

After capturing `KID:KEY` pairs externally (e.g. via the Widevine L3 Decrypter Chrome extension), pipe them into the keystore CLI inside the container:

```bash
# Line-pair format (one per line, # comments OK)
echo "abcdef0123456789abcdef0123456789:fedcba9876543210fedcba9876543210" | \
  docker compose exec -T udemy-downloader python /app/tools/keystore_cli.py import

# Or from a file
docker compose exec -T udemy-downloader python /app/tools/keystore_cli.py import < my-keys.txt

# List what's in the keystore
docker compose exec udemy-downloader python /app/tools/keystore_cli.py list

# Add one manually
docker compose exec udemy-downloader python /app/tools/keystore_cli.py add \
  abcdef0123456789abcdef0123456789 fedcba9876543210fedcba9876543210
```

The keystore is encrypted at rest at `./storage/.app/keys.dat`; the import command unlocks, merges, and re-encrypts.

### Moving to another machine

```bash
# Source machine
docker compose down
tar -czf udemy-state.tar.gz storage/

# Transfer (scp, rsync, USB, whatever)
scp udemy-state.tar.gz user@otherhost:~/

# Target machine
git clone <your-private-url> udemy-downloader
cd udemy-downloader
tar -xzf ~/udemy-state.tar.gz
chmod 600 storage/.app/keyfile storage/.app/keys.dat 2>/dev/null  # Unix only
docker compose up -d
```

Everything carries over — your session, your downloaded videos, your Widevine keystore. The `keyfile` is the master secret that decrypts the rest; if you lose it you'll need to re-paste your token and re-import keys.

---

## Quick start (non-Docker, install on host)

If you'd rather install Python + FFmpeg + Bento4 on your host directly, see the Quick start section above.

---

## Using the app

### 1. Get your Udemy `access_token`

The app uses the bearer-token-paste auth method (spec §8.2 Method B). To grab your token:

1. Sign in to [udemy.com](https://www.udemy.com) in your browser.
2. Open DevTools (F12 / Cmd+Option+I).
3. Go to **Application → Cookies → https://www.udemy.com**.
4. Find the cookie named **`access_token`**. Copy its value (a long opaque string).

> The app never stores your password and never automates login. The token is encrypted at rest with AES-256-GCM using a per-installation keyfile in `${STORAGE_ROOT}/.app/keyfile` (mode `0600` on Unix).

### 2. Paste the token

Visit **`http://127.0.0.1:8000/auth`** → paste the value into the form → submit.

You should see "Saved (session #1). Browse catalog →".

### 3. Refresh your catalog

Visit **`/courses`** → click "Refresh from Udemy".

The app pulls **both** `users/me/subscribed-courses` (purchased) and `users/me/subscription-course-enrollments` (Personal Plan) and dedupes by course id, so courses you both bought and have access to via subscription appear once.

### 4. Drill into a course

Click a course title. Click "Refresh structure" to populate sections + lectures.

DRM-protected lectures will show the yellow scope-statement badge from the moment they are queued and analyzed.

### 5. Queue and download

There's no "enqueue lecture" button in the MVP UI yet — the underlying service supports it (`POST /queue/lecture/{lecture_id}`, `/queue/section/{section_id}`, `/queue/course/{course_id}`); the buttons land in a later phase.

For now, enqueue a course via curl:

```bash
# Find course id from /courses page (the link target /courses/{id})
curl -X POST http://127.0.0.1:8000/queue/course/1
```

Then visit **`/queue`** → click "Drain queue (synchronous)".

After completion, find your videos under:

```
storage/courses/udemy/{course-slug}/videos/{section}/{section-pos}-{lecture-pos} - {title}.mp4
storage/courses/udemy/{course-slug}/subtitles/{section}/{lecture-base}.{lang}.srt
storage/courses/udemy/{course-slug}/resources/{section}/{lecture-base} - {filename}
```

DRM-protected lectures appear in `/queue` as `failed` with `error_message=refused: widevine`. They're recorded in the ledger so you have a clear list of what's not downloadable, and the badge surfaces on the course detail page.

---

## Configuration

All settings live in environment variables (or a `.env` file in the working directory). Defaults shown.

```bash
# Server
APP_HOST=127.0.0.1
APP_PORT=8000
APP_LOG_LEVEL=INFO

# Storage — everything the app owns lives under STORAGE_ROOT, including
# .app/keyfile, .app/app.db, courses/, temp/, logs/.
# Default is ./storage (working-directory relative). Set absolute for prod use.
STORAGE_ROOT=./storage

# Provider mode — `live` calls Udemy; `replay` serves from cassettes (tests only).
PROVIDER_MODE=live

# Download engine
DOWNLOAD_WORKERS=3
SEGMENT_CONCURRENCY=4
DEFAULT_QUALITY=highest          # highest|high|medium|low|data-saver
DEFAULT_SUBTITLE_LANGS=en

# FFmpeg — leave blank to autodetect from PATH at startup.
FFMPEG_PATH=
```

Copy `.env.example` to `.env` and edit, or export variables in your shell.

---

## Running tests

The test suite is **189 tests** (unit + integration + e2e) across 28 files, runs in ~6 seconds, fully offline (no live Udemy calls).

### Run everything

```bash
pytest                              # all 189 tests
pytest -v                           # verbose
pytest --cov=udemy_downloader       # with coverage
pytest --cov=udemy_downloader --cov-report=html   # then open htmlcov/index.html
```

### Run a specific layer

```bash
pytest tests/unit/                  # state machines, parsers, DRM, naming, crypto, DTOs, event bus
pytest tests/integration/           # DB layer, repos, services, adapter, pipeline, disk guard, crash-resume
pytest tests/e2e/                   # full FastAPI flow with TestClient
```

### Run a specific file or test

```bash
pytest tests/unit/test_drm_detect.py -v
pytest tests/integration/test_udemy_adapter.py::test_list_catalog_merges_both_endpoints_and_dedups -v
pytest tests/e2e/test_phase2_pipeline.py::test_phase2_progressive_completes_drm_streams_only
```

### Filter by name

```bash
pytest -k "drm"                     # all tests with "drm" in the name
pytest -k "phase2 and not badge"    # combine
```

### Cassette playback

Tests force `PROVIDER_MODE=replay` and point at `tests/cassettes/udemy/`. Any HTTP request whose URL doesn't match a cassette regex raises `CassetteMiss` immediately — there is no fall-through to the live network in tests **or** in dev (this is a deliberate footgun-prevention choice; see plan correction smaller-fix #3).

To add a cassette for a new endpoint, drop a `NN_name.json` file in `tests/cassettes/udemy/` with the format used by existing cassettes — see `tests/unit/test_http_replay.py` for the exact shape.

---

## Code-quality gates (CI)

The project enforces four gates. Run all of them before committing:

```bash
# Format + lint
ruff check src tests
ruff format src tests       # if you want it to rewrite formatting

# Static type checking (strict)
mypy src tests

# Architectural dependency rules (spec §5)
lint-imports

# Tests
pytest
```

A one-liner that runs everything:

```bash
ruff check src tests && mypy src tests && lint-imports && pytest
```

### What `lint-imports` enforces

Six contracts mapped to spec §5:

1. **Layered architecture** — `web → engine → services → providers/db → state/crypto/config → events → dtos/utils`. Higher layers may import lower layers; never the reverse.
2. **Adapters never touch repositories or services.** Adapters return DTOs.
3. **Repositories never reach into services or adapters.** Repos issue SQL, full stop.
4. **Workers go through services, never repositories or adapters directly.** Plan correction #2.
5. **Event bus depends only on DTOs.** Pure transport.
6. **DTOs depend on stdlib only.** Provider response shapes never leak above the adapter.

Violations fail CI.

---

## Manual smoke test (after each milestone)

Documented at `docs/manual-smoke.md` (or follow the steps in `tests/e2e/test_phase2_pipeline.py`):

1. `PROVIDER_MODE=live python -m udemy_downloader`
2. Open `http://127.0.0.1:8000/auth` → paste real `access_token` from DevTools.
3. Verify catalog at `/courses` shows both purchased AND Personal Plan courses.
4. Pick a 2–3 lecture course you don't mind redownloading. Open it, click "Refresh structure".
5. Enqueue: `curl -X POST http://127.0.0.1:8000/queue/course/{id}`
6. Visit `/queue` → "Drain queue".
7. After completion: open `storage/courses/udemy/{slug}/`. Confirm `videos/*.mp4` plays in mpv/VLC, `subtitles/*.srt` and `resources/*.pdf` exist where expected, DRM lectures show as `stream_only` with the mobile-app badge.
8. Kill app mid-download (Ctrl-C), restart, confirm orphan downloads are reported in logs and resume on next drain.

---

## Project layout

`src/` layout, strict layering enforced by `import-linter`:

```
udemy-downloader/
├── pyproject.toml                  # PEP 621, src layout, all deps + tooling
├── README.md                       # this file
├── .env.example
├── alembic.ini
├── docs/
│   ├── architecture.md             # layer rules, path resolution
│   ├── cookie-paste.md             # how to grab access_token (planned)
│   └── manual-smoke.md             # end-of-milestone smoke checklist (planned)
├── scripts/dev-server.sh
├── src/udemy_downloader/
│   ├── __main__.py                 # `python -m udemy_downloader`
│   ├── app.py                      # FastAPI factory + lifespan
│   ├── config/                     # pydantic-settings + path resolution
│   ├── dtos/                       # provider-agnostic, immutable, stdlib-only
│   ├── events/                     # in-process async pub/sub
│   ├── db/
│   │   ├── engine.py               # aiosqlite + WAL + write-lock
│   │   ├── models.py               # SQLAlchemy 2.x Mapped[]
│   │   ├── migrations/             # alembic
│   │   └── repositories/           # ONLY layer that issues SQL
│   ├── providers/
│   │   ├── base.py                 # ProviderAdapter ABC + capability matrix
│   │   ├── http/                   # plain httpx + cassette replay transport
│   │   ├── udemy/
│   │   │   ├── adapter.py          # the read-only flow
│   │   │   ├── parsers/            # versioned (v1) — catalog, structure, lecture, drm_detect
│   │   │   ├── auth.py             # bearer-token header builder
│   │   │   ├── capabilities.py     # MVP-scoped matrix
│   │   │   └── endpoint_registry.json
│   │   └── mock/adapter.py         # cassette-backed UdemyAdapter
│   ├── services/                   # orchestration; routes/workers call here
│   ├── engine/
│   │   ├── pipeline.py             # state-machine-driven stage orchestrator
│   │   ├── pool.py                 # asyncio worker pool
│   │   ├── stages/                 # analysis, manifest, segments, merge, subtitles, resources, finalize
│   │   ├── ffmpeg.py               # subprocess wrapper + PATH detection
│   │   ├── hls.py                  # master-playlist DRM scan
│   │   └── naming.py               # spec §13.2 file naming
│   ├── state/                      # generic SM + 3 concrete (session, queue, download)
│   ├── crypto/session_box.py       # AES-256-GCM keyfile
│   ├── web/
│   │   ├── routes/                 # auth, courses, queue, sse, home
│   │   ├── templates/
│   │   ├── static/
│   │   └── strings.py              # SINGLE source of user-facing scope strings
│   └── utils/
└── tests/
    ├── conftest.py                 # auto-isolated STORAGE_ROOT, replay mode, db fixture
    ├── unit/                       # 12 files: state machines, parsers, DRM, naming, crypto, ...
    ├── integration/                # 9 files: DB engine, repos, services, adapter, pipeline, disk, ...
    ├── e2e/                        # 2 files: Phase 1 + Phase 2 def-of-done flows
    └── cassettes/udemy/            # JSON request-response pairs + body sidecars
```

See **`docs/architecture.md`** for the dependency-rule details.

---

## Path resolution

Everything the app owns lives under **`${STORAGE_ROOT}`** (default `./storage`):

```
${STORAGE_ROOT}/
├── courses/
│   └── udemy/
│       └── {course-slug}/
│           ├── videos/{section-dir}/{NN-NN - title}.mp4
│           ├── subtitles/{section-dir}/{base}.{lang}.srt
│           └── resources/{section-dir}/{base} - {filename}
├── temp/{download_id}/                # scratch space — cleaned on success/shutdown
├── logs/
└── .app/
    ├── app.db                          # SQLite (WAL mode)
    ├── keyfile                         # mode 0600 on Unix
    ├── endpoint_registry.json          # provider endpoint definitions
    └── config.json
```

Single root keeps backup, uninstall, and "move my library to another disk" trivial — no platform config dirs (`~/.config/`, `~/Library/Application Support/`, `%APPDATA%`) involved.

---

## Architecture in one paragraph

A FastAPI app boots, opens a SQLite database with WAL mode and a write lock, copies the bundled endpoint registry to `${STORAGE_ROOT}/.app/`, builds a `ProviderRegistry` (which constructs an `UdemyAdapter` over either a live `httpx.AsyncClient` or a cassette transport), and assembles the service layer. The user pastes a bearer token at `/auth`; the session is encrypted with AES-256-GCM and stored. `/courses` triggers `CatalogService.refresh()` which iterates the adapter's async catalog (merging both endpoints, dedup'd) and upserts course rows. Drilling into a course triggers `CourseService.refresh_structure()`. Queueing a course creates `queue_items` rows. The `WorkerPool.drain_once()` claims items via `QueueService.claim_next()`, calls `DownloadService.start_attempt()` to create a `downloads` ledger row, and runs the `PipelineOrchestrator` which dispatches stages — Analysis → Manifest (HLS only) → Segments → Merge → Finalize — based on the row's current state. The Analysis stage classifies DRM and refuses Widevine/SAMPLE-AES with a `stream_only` transition; the Manifest stage refuses AES-128 the same way. Clear lectures complete with files on disk. Every stage transition goes through `DownloadSM.transition()` which is the only sanctioned mutation path. Workers never touch repositories or adapter modules directly — only services. Import-linter enforces this from M1.1.

---

## Troubleshooting

### "no active session" when refreshing catalog

You haven't pasted a token yet, or your token expired. Visit `/auth`.

### `CassetteMiss` in dev mode

You're running with `PROVIDER_MODE=replay` (the default for tests). For real Udemy traffic, set `PROVIDER_MODE=live` (or unset it; `live` is the default for `python -m udemy_downloader`).

### "ffmpeg not on PATH" in queue

Install FFmpeg per the table at the top of this README. Restart the server.

### `403 Forbidden` from Udemy on catalog refresh

Two likely causes:
1. **Token expired** — re-paste it from DevTools.
2. **Cloudflare or Udemy blocks the honest client.** Per spec §11.6 we don't add TLS impersonation as a workaround. If this happens consistently, check `app.log` and consider whether your account has any access restrictions. The diagnostics page (Phase 3) will surface this cleanly when implemented.

### `403` on a single lecture's segments mid-download

Signed CloudFront URLs expire (~10–15 min). The pipeline should re-fetch the lecture detail and retry. If it keeps failing, the lecture may have been migrated to DRM since you queued it.

### Permission denied on the keyfile

The keyfile is created with mode `0600`. If you copied your `storage/` directory across machines or filesystems, the bits may have been lost. Run:

```bash
chmod 600 ${STORAGE_ROOT}/.app/keyfile
```

---

## License & legal

**Personal use only.** This tool exists to manage offline access to courses *you have legitimately enrolled in* — both purchases and active Personal Plan subscriptions. It is not a content distribution platform and is not for redistributing course content.

Downloading content can be against Udemy's Terms of Service depending on jurisdiction and account type. You're responsible for compliance with those terms. The tool does not bypass DRM systems (Widevine, FairPlay, PlayReady) — those lectures are detected and surfaced as stream-only with a pointer to the official Udemy mobile app.

---

## Contributing / further reading

- Implementation plan: `/home/maestro/.claude/plans/okay-so-i-want-clever-alpaca.md`
- Architecture spec: `/home/maestro/Downloads/spec-v4.md`
- Layer rules: `docs/architecture.md`
- State machines: `src/udemy_downloader/state/` + `tests/unit/test_state_machines.py`
- The single source of user-facing scope strings: `src/udemy_downloader/web/strings.py`
