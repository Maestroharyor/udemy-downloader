"""Entry point: `python -m udemy_downloader`."""

from __future__ import annotations

import argparse

import uvicorn

from udemy_downloader.config.settings import get_settings


def main() -> None:
    parser = argparse.ArgumentParser(prog="udemy-downloader")
    parser.add_argument("--host", help="override APP_HOST")
    parser.add_argument("--port", type=int, help="override APP_PORT")
    parser.add_argument("--reload", action="store_true", help="enable auto-reload (dev)")
    args = parser.parse_args()

    settings = get_settings()
    host = args.host or settings.app_host
    port = args.port or settings.app_port

    uvicorn.run(
        "udemy_downloader.app:create_app",
        host=host,
        port=port,
        reload=args.reload,
        factory=True,
        log_level=settings.app_log_level.lower(),
    )


if __name__ == "__main__":
    main()
