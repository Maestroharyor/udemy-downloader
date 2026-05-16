"""Session DTOs — bridge between adapter and crypto/storage."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class SessionDTO:
    """In-memory session — never persisted as-is. Encrypted before storage."""

    provider: str
    access_token: str
    account_email: str | None = None
    expires_at_estimate: datetime | None = None


@dataclass(frozen=True, slots=True)
class AccountInfoDTO:
    account_email: str
    display_name: str | None = None


@dataclass(frozen=True, slots=True)
class SessionValidation:
    """Result of adapter.validate_session()."""

    ok: bool
    account_email: str | None = None
    reason: str | None = None
