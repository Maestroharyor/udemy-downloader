"""DASH MPD parser — pure stdlib xml.etree.

Plan M2.10 Decision D. Supported features:
  - SegmentTemplate + SegmentTimeline
  - $Number$ and $RepresentationID$ substitution
  - ContentProtection with Widevine PSSH at AdaptationSet or Representation
Explicitly unsupported (raise MpdShapeError):
  - $Time$ substitution
  - SegmentList / SegmentBase variants
  - Multi-segment BaseURL
"""

from __future__ import annotations

import pytest

from udemy_downloader.engine.dash import (
    MpdShapeError,
    parse_mpd,
)

_TYPICAL_MPD = """<?xml version="1.0" encoding="UTF-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011"
     xmlns:cenc="urn:mpeg:cenc:2013"
     type="static"
     mediaPresentationDuration="PT15S"
     minBufferTime="PT2S"
     profiles="urn:mpeg:dash:profile:isoff-live:2011">
  <Period>
    <AdaptationSet mimeType="video/mp4" contentType="video" segmentAlignment="true">
      <ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed">
        <cenc:pssh>AAAAW3Bzc2gAAAAA7e+LqXnWSs6jyCfc1R0h7QAAADs=</cenc:pssh>
      </ContentProtection>
      <SegmentTemplate initialization="init_$RepresentationID$.m4s"
                       media="seg_$RepresentationID$_$Number$.m4s"
                       startNumber="1"
                       timescale="1000">
        <SegmentTimeline>
          <S t="0" d="5000" r="2"/>
        </SegmentTimeline>
      </SegmentTemplate>
      <Representation id="video_720" bandwidth="1500000" width="1280" height="720" codecs="avc1.640028"/>
      <Representation id="video_1080" bandwidth="3000000" width="1920" height="1080" codecs="avc1.640028"/>
    </AdaptationSet>
    <AdaptationSet mimeType="audio/mp4" contentType="audio">
      <SegmentTemplate initialization="init_$RepresentationID$.m4s"
                       media="seg_$RepresentationID$_$Number$.m4s"
                       startNumber="1"
                       timescale="1000">
        <SegmentTimeline>
          <S t="0" d="5000" r="2"/>
        </SegmentTimeline>
      </SegmentTemplate>
      <Representation id="audio_eng" bandwidth="128000" codecs="mp4a.40.2"/>
    </AdaptationSet>
  </Period>
</MPD>
"""


def test_typical_mpd_extracts_video_and_audio_representations() -> None:
    manifest = parse_mpd(_TYPICAL_MPD, base_url="https://cdn.example.com/course/")
    assert len(manifest.video_representations) == 2
    assert len(manifest.audio_representations) == 1

    video_720 = manifest.video_representations[0]
    assert video_720.id == "video_720"
    assert video_720.bandwidth == 1500000
    assert video_720.width == 1280
    assert video_720.height == 720
    assert video_720.codecs == "avc1.640028"
    assert video_720.mime_type == "video/mp4"

    audio = manifest.audio_representations[0]
    assert audio.id == "audio_eng"
    assert audio.codecs == "mp4a.40.2"


def test_init_segment_url_resolves_against_base_url() -> None:
    manifest = parse_mpd(_TYPICAL_MPD, base_url="https://cdn.example.com/course/")
    video_720 = manifest.video_representations[0]
    assert video_720.init_segment_url == "https://cdn.example.com/course/init_video_720.m4s"


def test_segment_urls_expand_timeline() -> None:
    """`<S t=0 d=5000 r=2/>` → 3 segments (the original + 2 repeats), numbered 1, 2, 3."""
    manifest = parse_mpd(_TYPICAL_MPD, base_url="https://cdn.example.com/course/")
    video_720 = manifest.video_representations[0]
    assert video_720.segment_urls == (
        "https://cdn.example.com/course/seg_video_720_1.m4s",
        "https://cdn.example.com/course/seg_video_720_2.m4s",
        "https://cdn.example.com/course/seg_video_720_3.m4s",
    )


def test_widevine_pssh_extracted_from_adaptation_set_level() -> None:
    manifest = parse_mpd(_TYPICAL_MPD, base_url="https://cdn.example.com/course/")
    assert manifest.pssh_b64 is not None
    assert manifest.pssh_b64.startswith("AAAAW3Bzc2g")  # base64-encoded PSSH box


def test_time_substitution_raises_mpd_shape_error() -> None:
    """Plan §M2.10 Decision D — $Time$ explicitly unsupported."""
    mpd = _TYPICAL_MPD.replace("$Number$", "$Time$")
    with pytest.raises(MpdShapeError, match="Time"):
        parse_mpd(mpd, base_url="https://cdn.example.com/course/")


def test_missing_segment_template_raises() -> None:
    """No SegmentTemplate → can't enumerate segments."""
    mpd = """<?xml version="1.0" encoding="UTF-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT15S" minBufferTime="PT2S">
  <Period>
    <AdaptationSet mimeType="video/mp4">
      <Representation id="video_720" bandwidth="1500000" codecs="avc1.640028"/>
    </AdaptationSet>
  </Period>
</MPD>
"""
    with pytest.raises(MpdShapeError, match="SegmentTemplate"):
        parse_mpd(mpd, base_url="https://cdn.example.com/course/")


def test_representation_level_pssh_overrides_adaptation_set_pssh() -> None:
    """When ContentProtection is at the Representation level, use that PSSH for
    that representation specifically.
    """
    pssh_set_level = "AAAAW3Bzc2gAAAAA7e+LqXnWSs6jyCfc1R0h7QAAADs="
    pssh_rep_level = "BBBBW3Bzc2gAAAAA7e+LqXnWSs6jyCfc1R0h7QAAADs="
    mpd = f"""<?xml version="1.0" encoding="UTF-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" xmlns:cenc="urn:mpeg:cenc:2013" type="static" mediaPresentationDuration="PT15S" minBufferTime="PT2S">
  <Period>
    <AdaptationSet mimeType="video/mp4">
      <ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed">
        <cenc:pssh>{pssh_set_level}</cenc:pssh>
      </ContentProtection>
      <SegmentTemplate initialization="init_$RepresentationID$.m4s" media="seg_$RepresentationID$_$Number$.m4s" startNumber="1" timescale="1000">
        <SegmentTimeline><S t="0" d="5000"/></SegmentTimeline>
      </SegmentTemplate>
      <Representation id="video_720" bandwidth="1500000" codecs="avc1.640028">
        <ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed">
          <cenc:pssh>{pssh_rep_level}</cenc:pssh>
        </ContentProtection>
      </Representation>
    </AdaptationSet>
  </Period>
</MPD>
"""
    manifest = parse_mpd(mpd, base_url="https://cdn.example.com/course/")
    assert manifest.video_representations[0].pssh_b64 == pssh_rep_level
    # Set-level still falls back if a representation doesn't have its own
    assert manifest.pssh_b64 == pssh_set_level


def test_segment_template_at_adaptation_set_level_inherits_to_representations() -> None:
    """SegmentTemplate at AdaptationSet level applies to all Reps without their own."""
    manifest = parse_mpd(_TYPICAL_MPD, base_url="https://cdn.example.com/course/")
    # Both video reps share the same set-level SegmentTemplate; their URLs differ
    # only by $RepresentationID$.
    v720 = manifest.video_representations[0]
    v1080 = manifest.video_representations[1]
    assert v720.init_segment_url.endswith("init_video_720.m4s")
    assert v1080.init_segment_url.endswith("init_video_1080.m4s")


def test_higher_bandwidth_video_representation_is_first_or_last_known_order() -> None:
    """Reps come in document order. We do NOT sort them in the parser;
    the Manifest stage picks the highest-bandwidth one explicitly.
    """
    manifest = parse_mpd(_TYPICAL_MPD, base_url="https://cdn.example.com/course/")
    bw = [r.bandwidth for r in manifest.video_representations]
    assert bw == [1500000, 3000000]  # document order preserved


def test_period_missing_raises() -> None:
    mpd = '<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT15S" minBufferTime="PT2S"></MPD>'
    with pytest.raises(MpdShapeError, match="Period"):
        parse_mpd(mpd, base_url="https://cdn.example.com/course/")


def test_segment_repeat_count_zero_yields_single_segment() -> None:
    """`<S t=0 d=5000/>` (no r) → exactly one segment numbered 1."""
    mpd = _TYPICAL_MPD.replace('<S t="0" d="5000" r="2"/>', '<S t="0" d="5000"/>')
    manifest = parse_mpd(mpd, base_url="https://cdn.example.com/course/")
    assert len(manifest.video_representations[0].segment_urls) == 1
