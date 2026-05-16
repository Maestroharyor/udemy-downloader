"""Subtitle conversion: WebVTT → SRT (M2.6)."""

from __future__ import annotations

from udemy_downloader.engine.stages.subtitles import vtt_to_srt


def test_vtt_to_srt_basic_cue() -> None:
    vtt = (
        "WEBVTT\n"
        "\n"
        "00:00:01.000 --> 00:00:04.000\n"
        "Hello world\n"
    )
    srt = vtt_to_srt(vtt)
    assert "00:00:01,000 --> 00:00:04,000" in srt
    assert srt.startswith("1\n")
    assert "Hello world" in srt


def test_vtt_to_srt_drops_existing_numeric_cue_ids() -> None:
    vtt = (
        "WEBVTT\n"
        "\n"
        "5\n"
        "00:00:01.000 --> 00:00:02.000\n"
        "First\n"
        "\n"
        "6\n"
        "00:00:03.000 --> 00:00:04.000\n"
        "Second\n"
    )
    srt = vtt_to_srt(vtt)
    # Renumbered to 1, 2; original 5/6 dropped.
    assert srt.startswith("1\n")
    assert "\n2\n" in srt
    assert "First" in srt
    assert "Second" in srt


def test_vtt_to_srt_preserves_multi_line_cues() -> None:
    vtt = (
        "WEBVTT\n\n"
        "00:00:01.500 --> 00:00:05.000\n"
        "First line\n"
        "Second line\n"
    )
    srt = vtt_to_srt(vtt)
    assert "First line\nSecond line" in srt
