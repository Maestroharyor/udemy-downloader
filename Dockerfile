# Multi-stage Dockerfile for udemy-downloader.
# Builds a slim image with Python 3.12 + FFmpeg + Bento4 mp4decrypt baked in,
# so the user doesn't have to install any of those on their host machine.

# ─────────────────────────────────────────────────────────────────────────────
# Stage 1: build the application wheel
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build
RUN pip install --no-cache-dir build

COPY pyproject.toml README.md ./
COPY src ./src

RUN python -m build --wheel


# ─────────────────────────────────────────────────────────────────────────────
# Stage 2: runtime image
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.12-slim

# System dependencies:
#   - ffmpeg: HLS remux + Widevine pre-decrypt mux
#   - curl + unzip: needed to fetch + extract Bento4
#   - ca-certificates: for HTTPS to udemy.com
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg \
        curl \
        unzip \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Install Bento4 mp4decrypt for Widevine decryption.
# Bento4 isn't in apt; we fetch the precompiled SDK from the official GitHub
# releases. The user can pin a different version via build-arg:
#   docker build --build-arg BENTO4_VERSION=1-6-0-641 .
ARG BENTO4_VERSION=1-6-0-641
ARG BENTO4_URL=https://github.com/axiomatic-systems/Bento4/releases/download/v${BENTO4_VERSION}/Bento4-SDK-${BENTO4_VERSION}.x86_64-unknown-linux.zip

RUN set -eux; \
    curl -fsSL "${BENTO4_URL}" -o /tmp/bento4.zip; \
    unzip -j /tmp/bento4.zip "Bento4-SDK-${BENTO4_VERSION}/bin/mp4decrypt" -d /usr/local/bin/; \
    chmod +x /usr/local/bin/mp4decrypt; \
    rm /tmp/bento4.zip; \
    mp4decrypt --help >/dev/null 2>&1 || mp4decrypt 2>&1 | head -1

# Install the application wheel from the builder stage.
WORKDIR /app
COPY --from=builder /build/dist/*.whl /tmp/
RUN pip install --no-cache-dir /tmp/*.whl && rm /tmp/*.whl

# Copy the keystore CLI script (small helper for importing Widevine keys).
COPY tools/keystore_cli.py /app/tools/keystore_cli.py

# Storage is a bind-mounted volume in compose so course downloads and the
# encrypted session/keystore survive container rebuilds.
VOLUME ["/app/storage"]

# Defaults: bind 0.0.0.0 so the container is reachable from the host (and
# from other devices on the LAN via the published port). Storage lives
# inside the volume mount.
ENV APP_HOST=0.0.0.0 \
    APP_PORT=8000 \
    STORAGE_ROOT=/app/storage \
    PROVIDER_MODE=live \
    APP_LOG_LEVEL=INFO

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsSL http://127.0.0.1:8000/healthz || exit 1

CMD ["python", "-m", "udemy_downloader"]
