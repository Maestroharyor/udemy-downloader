"""Udemy adapter capability matrix (spec §16.4 + plan M2.10 Decision H).

UI hides actions for capabilities marked False; the engine refuses operations
declared as False. After plan Decision #6:
- `stream.drm_widevine: True` — Widevine via DASH supported when user supplies
  a KID:key pair in the keystore. The Manifest stage downgrades to stream_only
  with `error_code=widevine_no_key` if the keystore lookup misses.
- `stream.dash: True` — only as Widevine transport. Non-encrypted DASH fails
  cleanly with `error_code=dash_non_drm_not_implemented` (dispatcher guard).
- `stream.hls_aes128: True` — fully wired in M2.10.5; key fetched from URL
  with bearer auth, decrypt in-process with `cryptography`.
- `stream.hls_sample_aes` stays False — SAMPLE-AES, PlayReady, FairPlay out
  of scope, surfaced with the mobile-app badge.
"""

from __future__ import annotations

from types import MappingProxyType

UDEMY_CAPABILITIES: MappingProxyType[str, bool | str] = MappingProxyType(
    {
        "catalog.list": True,
        "catalog.differential_sync": False,        # Phase 3
        "course.structure": True,
        "lecture.detail": True,
        "stream.progressive_mp4": True,
        "stream.hls_unencrypted": True,
        "stream.hls_aes128": True,                 # M2.10.5 wires native decrypt
        "stream.hls_sample_aes": False,
        "stream.dash": True,                       # M2.10: Widevine transport only
        "stream.drm_widevine": True,               # M2.10: user-supplied keystore
        "subtitles.embedded_in_hls": True,
        "subtitles.separate_endpoint": True,
        "resources.download": True,
        "auth.cookie_db_read": False,              # Phase 4
        "auth.manual_paste": True,
        "auth.playwright_login": False,            # Phase 4
        "rate_limit.profile": "udemy_default",
        "quality.variants_available": True,
        "progress.read": False,                    # Phase 3
        "progress.write": False,
    }
)
