"""DRM classifier — the gate that decides scope-in vs scope-out.

Spec §10.1 + plan correction #3. Widevine and SAMPLE-AES are refused; AES-128
is also refused at the manifest stage; clear HLS and progressive MP4 proceed.
The classifier here works on the JSON-only inputs from `lecture_detail`. The
manifest-stage refinement (parsing m3u8 text) is tested separately.
"""

from __future__ import annotations

import pytest

from udemy_downloader.dtos import DrmStatus
from udemy_downloader.providers.udemy.parsers.drm_detect import (
    classify_lecture_asset,
    classify_master_playlist,
)


class TestClassifyLectureAsset:
    def test_course_is_drmed_flag_means_widevine(self) -> None:
        asset = {
            "course_is_drmed": True,
            "media_sources": [],
            "stream_urls": {"Video": []},
        }
        assert classify_lecture_asset(asset) == DrmStatus.WIDEVINE

    def test_course_is_drmed_string_true_also_widevine(self) -> None:
        # Some Udemy responses serialize bool as "true"
        asset = {"course_is_drmed": "true", "media_sources": []}
        assert classify_lecture_asset(asset) == DrmStatus.WIDEVINE

    def test_dash_with_license_token_is_widevine(self) -> None:
        asset = {
            "course_is_drmed": False,
            "media_license_token": "abc.def.ghi",
            "media_sources": [
                {"type": "application/dash+xml", "src": "https://x/manifest.mpd"}
            ],
        }
        assert classify_lecture_asset(asset) == DrmStatus.WIDEVINE

    def test_dash_without_license_token_is_widevine_too(self) -> None:
        # We don't try to download DASH at all in MVP; treat as out of scope.
        asset = {
            "course_is_drmed": False,
            "media_sources": [
                {"type": "application/dash+xml", "src": "https://x/manifest.mpd"}
            ],
        }
        # Both paths surface as stream_only; classifier returns WIDEVINE-equivalent
        # (the badge logic only cares about `error_code`, which is set later).
        assert classify_lecture_asset(asset) == DrmStatus.WIDEVINE

    def test_progressive_mp4_only_is_clear(self) -> None:
        asset = {
            "course_is_drmed": False,
            "media_sources": [],
            "stream_urls": {
                "Video": [
                    {
                        "type": "video/mp4",
                        "label": "720",
                        "file": "https://cdn/720.mp4",
                    }
                ]
            },
        }
        assert classify_lecture_asset(asset) == DrmStatus.CLEAR

    def test_hls_only_is_pending_manifest_inspection(self) -> None:
        asset = {
            "course_is_drmed": False,
            "media_sources": [
                {"type": "application/x-mpegURL", "src": "https://cdn/master.m3u8"}
            ],
            "stream_urls": {"Video": []},
        }
        assert classify_lecture_asset(asset) == DrmStatus.AES128_PENDING_MANIFEST

    def test_no_streams_returns_no_stream(self) -> None:
        asset = {"course_is_drmed": False, "media_sources": [], "stream_urls": {"Video": []}}
        assert classify_lecture_asset(asset) == DrmStatus.NO_STREAM

    def test_missing_keys_treated_as_no_stream(self) -> None:
        # Defensive: malformed responses don't crash.
        assert classify_lecture_asset({}) == DrmStatus.NO_STREAM

    def test_progressive_plus_hls_is_clear(self) -> None:
        # When both are present, classifier still reaches CLEAR via stream_urls.
        asset = {
            "course_is_drmed": False,
            "media_sources": [
                {"type": "application/x-mpegURL", "src": "https://cdn/x.m3u8"}
            ],
            "stream_urls": {
                "Video": [{"type": "video/mp4", "label": "720", "file": "https://cdn/720.mp4"}]
            },
        }
        assert classify_lecture_asset(asset) == DrmStatus.CLEAR


class TestClassifyMasterPlaylist:
    """Manifest-stage refinement: scan the master playlist text for EXT-X-KEY."""

    def test_playlist_with_no_ext_x_key_is_clear(self) -> None:
        playlist = (
            "#EXTM3U\n"
            "#EXT-X-VERSION:3\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=1280000,RESOLUTION=1280x720\n"
            "v720/index.m3u8\n"
        )
        assert classify_master_playlist(playlist) == DrmStatus.CLEAR

    def test_method_none_treated_as_clear(self) -> None:
        playlist = '#EXTM3U\n#EXT-X-KEY:METHOD=NONE\n#EXTINF:5,\nseg1.ts\n'
        assert classify_master_playlist(playlist) == DrmStatus.CLEAR

    def test_method_aes128_is_unsupported_in_mvp(self) -> None:
        """Plan correction #3: AES-128 refused with badge until M2.10."""
        playlist = (
            '#EXTM3U\n'
            '#EXT-X-KEY:METHOD=AES-128,URI="https://x/key.bin"\n'
            "#EXTINF:5,\nseg1.ts\n"
        )
        assert classify_master_playlist(playlist) == DrmStatus.AES128_UNSUPPORTED

    def test_method_sample_aes_is_widevine_class_refusal(self) -> None:
        playlist = (
            "#EXTM3U\n"
            '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://x"\n'
            "#EXTINF:5,\nseg1.ts\n"
        )
        assert classify_master_playlist(playlist) == DrmStatus.SAMPLE_AES

    @pytest.mark.parametrize(
        "playlist",
        [
            "",
            "garbage that is not m3u8 at all",
        ],
    )
    def test_empty_or_garbage_playlist_treated_as_clear(self, playlist: str) -> None:
        # Manifest-stage classifier is conservative: it only refuses on explicit
        # EXT-X-KEY signals. Garbled playlists fail later in actual parsing.
        assert classify_master_playlist(playlist) == DrmStatus.CLEAR
