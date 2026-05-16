"""Endpoint registry runtime state."""

from __future__ import annotations

from datetime import UTC, datetime

from udemy_downloader.db.engine import Database
from udemy_downloader.db.models import EndpointRegistryState


class EndpointStateRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def record_success(
        self, endpoint_name: str, *, status_code: int, parser_version: str | None = None
    ) -> None:
        async with self._db.write_scope() as session:
            row = await session.get(EndpointRegistryState, endpoint_name)
            now = datetime.now(UTC)
            if row is None:
                row = EndpointRegistryState(
                    endpoint_name=endpoint_name,
                    last_success_at=now,
                    last_status_code=status_code,
                    consecutive_failures=0,
                    current_parser_version=parser_version,
                )
                session.add(row)
                return
            row.last_success_at = now
            row.last_status_code = status_code
            row.consecutive_failures = 0
            if parser_version is not None:
                row.current_parser_version = parser_version

    async def record_failure(self, endpoint_name: str, *, status_code: int | None) -> int:
        async with self._db.write_scope() as session:
            row = await session.get(EndpointRegistryState, endpoint_name)
            now = datetime.now(UTC)
            if row is None:
                row = EndpointRegistryState(
                    endpoint_name=endpoint_name,
                    last_failure_at=now,
                    last_status_code=status_code,
                    consecutive_failures=1,
                )
                session.add(row)
                return 1
            row.last_failure_at = now
            row.last_status_code = status_code
            row.consecutive_failures += 1
            return row.consecutive_failures

    async def get(self, endpoint_name: str) -> EndpointRegistryState | None:
        async with self._db.session_scope() as session:
            return await session.get(EndpointRegistryState, endpoint_name)
