"""Session service — auth import flow + decrypted-session retrieval.

Routes call this; never the SessionRepo or SessionBox directly. (Spec §5.)
"""

from __future__ import annotations

from dataclasses import dataclass

from udemy_downloader.config.paths import keyfile_path
from udemy_downloader.config.settings import AppSettings
from udemy_downloader.crypto import SessionBox, ensure_keyfile
from udemy_downloader.db.engine import Database
from udemy_downloader.db.models import Session as SessionRow
from udemy_downloader.db.repositories import SessionRepo
from udemy_downloader.dtos import SessionDTO, SessionValidation
from udemy_downloader.providers.udemy.auth import (
    session_from_payload,
    session_payload,
)
from udemy_downloader.services.registry_service import ProviderRegistry
from udemy_downloader.state import SessionSM, SessionStates


@dataclass
class ImportResult:
    ok: bool
    reason: str | None
    session_id: int | None


class SessionService:
    def __init__(
        self, settings: AppSettings, db: Database, registry: ProviderRegistry
    ) -> None:
        self._settings = settings
        self._db = db
        self._registry = registry
        self._box: SessionBox | None = None

    def _get_box(self) -> SessionBox:
        if self._box is None:
            kp = keyfile_path(self._settings.storage_root)
            ensure_keyfile(kp)
            self._box = SessionBox(kp)
        return self._box

    async def import_bearer_token(self, token: str) -> ImportResult:
        token = token.strip()
        if not token:
            return ImportResult(ok=False, reason="empty token", session_id=None)
        candidate = SessionDTO(provider="udemy", access_token=token)
        validation: SessionValidation = await self._registry.adapter.validate_session(candidate)
        if not validation.ok:
            return ImportResult(ok=False, reason=validation.reason, session_id=None)

        # Validated → encrypt + persist with state=active.
        encrypted = self._get_box().encrypt(session_payload(candidate))
        row = await SessionRepo(self._db).create(
            provider_id=self._registry.provider_id,
            encrypted_payload=encrypted,
            account_email=validation.account_email,
            expires_at_estimate=None,
            state=SessionStates.ACTIVE.value,
        )
        return ImportResult(ok=True, reason=None, session_id=row.id)

    async def list_sessions(self) -> list[SessionRow]:
        return await SessionRepo(self._db).list_active(self._registry.provider_id)

    async def get_active_session_dto(self) -> SessionDTO | None:
        rows = await SessionRepo(self._db).list_active(self._registry.provider_id)
        if not rows:
            return None
        # Most recent active session (already ordered desc by created_at).
        row = rows[0]
        plaintext = self._get_box().decrypt(row.encrypted_payload)
        return session_from_payload(plaintext, provider="udemy")

    async def delete(self, session_id: int) -> None:
        repo = SessionRepo(self._db)
        row = await repo.get(session_id)
        if row is None:
            return
        new_state = SessionSM.transition(SessionStates(row.state), "user_delete")
        await repo.set_state(session_id, new_state.value)
