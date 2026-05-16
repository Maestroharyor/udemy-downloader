"""Udemy auth — bearer-token paste (MVP method, spec §8.2 Method B).

Header construction only. The session payload is a JSON-serialised
`{"access_token": "..."}` blob; encryption + storage live in the crypto +
session_service layers.
"""

from __future__ import annotations

import json

from udemy_downloader.dtos import SessionDTO

# Honest UA per §11.6. Both Authorization headers because some endpoints
# accept one or the other (matches youtube-dl's known-working approach).
HONEST_USER_AGENT = "udemy-offline-manager/0.1.0 (+local-only)"

DEFAULT_HEADERS = {
    "User-Agent": HONEST_USER_AGENT,
    "X-Udemy-Snail-Case": "true",
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "application/json, text/plain, */*",
}


def headers_for(session: SessionDTO) -> dict[str, str]:
    """Return the request headers for an authenticated Udemy call."""
    token = session.access_token
    return {
        **DEFAULT_HEADERS,
        "Authorization": f"Bearer {token}",
        "X-Udemy-Authorization": f"Bearer access_token={token}",
    }


def session_payload(session: SessionDTO) -> bytes:
    """The bytes we hand to the crypto layer for at-rest encryption."""
    return json.dumps({"access_token": session.access_token}).encode("utf-8")


def session_from_payload(payload: bytes, *, provider: str = "udemy") -> SessionDTO:
    """Inverse of `session_payload`."""
    data = json.loads(payload.decode("utf-8"))
    return SessionDTO(provider=provider, access_token=str(data["access_token"]))
