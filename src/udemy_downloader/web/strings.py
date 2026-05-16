"""User-facing scope-statement strings — single source of truth.

After Plan Decision #6 (M2.10), the scope expanded: Widevine and AES-128
are decryptable with user-supplied keys. The badge text reflects that.

These strings appear in:
  - the DRM badge template (web/templates/partials/_drm_badge.html)
  - the README's "What this tool does and doesn't do" section

Do not duplicate them anywhere else, and do not change them without updating
the README at the same time.
"""

from __future__ import annotations

from typing import Final

# Shown for SAMPLE-AES content — explicitly out of scope. The mobile-app
# pointer remains the right answer for this DRM family.
BADGE_DRM_USE_MOBILE_APP: Final = (
    "Stream-only — open in the Udemy mobile app for offline access"
)

# Shown for Widevine lectures when the keystore has no matching KID.
# After M2.10.4 the manifest stage emits this error code on key miss.
BADGE_WIDEVINE_NO_KEY: Final = (
    "Widevine DRM — supply a key in storage/.app/keys.dat to download"
)

# Shown for AES-128 lectures when the bearer token can't fetch the key URL
# (unusual; usually means the lecture was migrated mid-session).
BADGE_AES128_NO_KEY: Final = "AES-128 — could not fetch decryption key"

# Intermediate badge between M2.10.3 (schema landed) and M2.10.4 (pipeline
# wired). Grep-able. M2.10.4 removes the corresponding error_code entirely.
BADGE_DRM_PIPELINE_NOT_WIRED: Final = (
    "DRM pipeline not wired yet (intermediate M2.10.3 state)"
)

# Shown when mp4decrypt isn't on PATH and a DRM lecture is dispatched.
BADGE_MP4DECRYPT_MISSING: Final = (
    "mp4decrypt missing — install Bento4 (`apt install bento4`) to enable DRM downloads"
)

# Shown when the DASH manifest uses a feature we don't parse ($Time$, etc).
BADGE_MPD_SHAPE_UNSUPPORTED: Final = (
    "DASH manifest uses an unsupported feature — see temp/{id}/mpd.xml"
)

# Shown when a DASH variant arrives without encryption metadata.
BADGE_DASH_NON_DRM_NOT_IMPLEMENTED: Final = (
    "Non-DRM DASH is not supported (no use case observed on Udemy)"
)


# Mapping from `error_code` on the downloads ledger row to the badge text.
# Templates render via this map; nothing renders raw strings.
BADGE_TEXT_BY_ERROR_CODE: Final = {
    # SAMPLE-AES: the only remaining mobile-app-pointer case
    "sample_aes": BADGE_DRM_USE_MOBILE_APP,
    # Widevine paths
    "widevine_no_key": BADGE_WIDEVINE_NO_KEY,
    # AES-128 paths
    "aes128_no_key": BADGE_AES128_NO_KEY,
    # Intermediate state during M2.10.3 → M2.10.4
    "drm_pipeline_not_wired": BADGE_DRM_PIPELINE_NOT_WIRED,
    # Tool-missing
    "mp4decrypt_missing": BADGE_MP4DECRYPT_MISSING,
    # DASH edges
    "mpd_shape_unsupported": BADGE_MPD_SHAPE_UNSUPPORTED,
    "dash_non_drm_not_implemented": BADGE_DASH_NON_DRM_NOT_IMPLEMENTED,
}
