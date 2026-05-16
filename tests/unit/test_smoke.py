"""M1.1 smoke test: the app boots, the home page renders, healthz returns ok."""

from __future__ import annotations

from fastapi.testclient import TestClient

from udemy_downloader.app import create_app
from udemy_downloader.web.strings import (
    BADGE_DRM_USE_MOBILE_APP,
    BADGE_TEXT_BY_ERROR_CODE,
    BADGE_WIDEVINE_NO_KEY,
)


def test_app_factory_returns_fastapi_instance() -> None:
    app = create_app()
    assert app.title == "udemy-downloader"


def test_home_route_renders() -> None:
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert "udemy-downloader" in response.text


def test_healthz() -> None:
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/healthz")
    assert response.status_code == 200
    assert response.text == "ok"


def test_static_mount_exists() -> None:
    app = create_app()
    with TestClient(app) as client:
        # Path doesn't exist but the mount must — 404 not 500.
        response = client.get("/static/css/does-not-exist.css")
    assert response.status_code == 404


def test_scope_strings_have_canonical_text() -> None:
    """The user-facing scope strings are the entire scope statement of the tool.
    They must remain stable — changing them is a README-coordinated change.

    Plan M2.10 Decision #6: Widevine now has a 'supply a key' message instead
    of the legacy 'use mobile app' message. SAMPLE-AES keeps the mobile pointer.
    """
    assert BADGE_DRM_USE_MOBILE_APP == (
        "Stream-only — open in the Udemy mobile app for offline access"
    )
    assert BADGE_WIDEVINE_NO_KEY == (
        "Widevine DRM — supply a key in storage/.app/keys.dat to download"
    )


def test_badge_map_covers_expected_error_codes() -> None:
    """Plan M2.10: badge map now includes Widevine/AES-128 key-missing paths
    and tool/manifest error codes.
    """
    keys = set(BADGE_TEXT_BY_ERROR_CODE.keys())
    expected = {
        "sample_aes",
        "widevine_no_key",
        "aes128_no_key",
        "drm_pipeline_not_wired",
        "mp4decrypt_missing",
        "mpd_shape_unsupported",
        "dash_non_drm_not_implemented",
    }
    assert expected <= keys, f"missing: {expected - keys}"
    assert BADGE_TEXT_BY_ERROR_CODE["sample_aes"] == BADGE_DRM_USE_MOBILE_APP
    # Widevine no longer shares the mobile-app text — it has its own.
    assert BADGE_TEXT_BY_ERROR_CODE["widevine_no_key"] != BADGE_DRM_USE_MOBILE_APP
