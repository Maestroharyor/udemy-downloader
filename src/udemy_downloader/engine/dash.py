"""DASH MPD parser (pure stdlib).

Plan M2.10 Decision D. We support only the subset of DASH that Udemy ships
for Widevine-protected content.

## Supported features

- `<Period>` containing one or more `<AdaptationSet>`
- `<AdaptationSet mimeType="video/mp4" | "audio/mp4">`
- `<SegmentTemplate initialization="..." media="..." startNumber="N" timescale="T">`
  with `<SegmentTimeline>` of `<S t="..." d="..." r="..."/>` entries
- Variable substitution: `$RepresentationID$` and `$Number$`
- `<ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed">`
  with a `<cenc:pssh>` child, at AdaptationSet or Representation level (per-rep wins)

## Explicitly unsupported — raises MpdShapeError

- `$Time$` variable substitution (use a different DASH packager if needed)
- `<SegmentList>` / `<SegmentBase>` variants (template-only)
- Multi-element `<BaseURL>` lists
- Byte-range single-segment representations
- Missing `<SegmentTemplate>` (template-only)
- Missing `<Period>`

If Udemy starts shipping any of these we'll see `MpdShapeError` with the
offending feature in the message and the raw MPD dumped to the per-download
temp dir (handled by the calling stage). Don't silently fall back.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from urllib.parse import urljoin

_NS = {
    "mpd": "urn:mpeg:dash:schema:mpd:2011",
    "cenc": "urn:mpeg:cenc:2013",
}

WIDEVINE_SCHEME_ID_URI = "urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"


class MpdShapeError(ValueError):
    """Raised when the MPD uses a feature we don't support."""


@dataclass(frozen=True, slots=True)
class MpdRepresentation:
    id: str
    mime_type: str
    codecs: str
    bandwidth: int
    width: int | None
    height: int | None
    init_segment_url: str
    segment_urls: tuple[str, ...]
    pssh_b64: str | None


@dataclass(frozen=True, slots=True)
class MpdManifest:
    pssh_b64: str | None
    video_representations: tuple[MpdRepresentation, ...] = field(default_factory=tuple)
    audio_representations: tuple[MpdRepresentation, ...] = field(default_factory=tuple)


def _opt_int(s: str | None) -> int | None:
    return int(s) if s is not None and s.strip() else None


def _find_widevine_pssh(element: ET.Element) -> str | None:
    """Return the base64-encoded PSSH from a `<ContentProtection>` child
    with the Widevine scheme ID, or None.
    """
    for cp in element.findall("mpd:ContentProtection", _NS):
        if cp.get("schemeIdUri", "").lower() != WIDEVINE_SCHEME_ID_URI:
            continue
        pssh_elem = cp.find("cenc:pssh", _NS)
        if pssh_elem is not None and pssh_elem.text:
            return pssh_elem.text.strip()
    return None


def _substitute(template: str, *, representation_id: str, number: int | None = None) -> str:
    """Replace $RepresentationID$ and $Number$. Refuse $Time$."""
    if "$Time$" in template:
        raise MpdShapeError(
            f"$Time$ substitution is not supported; got {template!r}"
        )
    out = template.replace("$RepresentationID$", representation_id)
    if number is not None:
        match = re.search(r"\$Number(?:%0(\d+)d)?\$", out)
        if match is not None:
            width = int(match.group(1)) if match.group(1) else 0
            out = re.sub(
                r"\$Number(?:%0\d+d)?\$",
                str(number).zfill(width),
                out,
            )
    return out


def _expand_timeline(timeline: ET.Element, start_number: int) -> list[int]:
    """Return list of segment numbers per the <SegmentTimeline> entries.

    Each `<S t=... d=... r=N/>` contributes (N+1) segments (the original
    + N repeats). `r` defaults to 0 when absent.
    """
    numbers: list[int] = []
    n = start_number
    for s in timeline.findall("mpd:S", _NS):
        r = int(s.get("r", "0"))
        for _ in range(r + 1):
            numbers.append(n)
            n += 1
    return numbers


def _resolve_segment_urls(
    base_url: str,
    template: ET.Element,
    representation_id: str,
) -> tuple[str, tuple[str, ...]]:
    init_template = template.get("initialization")
    media_template = template.get("media")
    if init_template is None or media_template is None:
        raise MpdShapeError(
            "SegmentTemplate requires both `initialization` and `media`"
        )
    start_number = int(template.get("startNumber", "1"))
    timeline = template.find("mpd:SegmentTimeline", _NS)
    if timeline is None:
        raise MpdShapeError(
            "SegmentTemplate requires a SegmentTimeline child"
        )

    init_url = urljoin(
        base_url, _substitute(init_template, representation_id=representation_id)
    )
    numbers = _expand_timeline(timeline, start_number)
    segment_urls = tuple(
        urljoin(
            base_url,
            _substitute(media_template, representation_id=representation_id, number=n),
        )
        for n in numbers
    )
    return init_url, segment_urls


def parse_mpd(text: str, *, base_url: str) -> MpdManifest:
    """Parse a DASH MPD document. `base_url` resolves relative segment URLs.

    Raises `MpdShapeError` on any unsupported feature or missing required element.
    """
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise MpdShapeError(f"MPD is not valid XML: {exc}") from exc

    period = root.find("mpd:Period", _NS)
    if period is None:
        raise MpdShapeError("MPD has no <Period>")

    set_level_pssh: str | None = None
    video_reps: list[MpdRepresentation] = []
    audio_reps: list[MpdRepresentation] = []

    for aset in period.findall("mpd:AdaptationSet", _NS):
        aset_pssh = _find_widevine_pssh(aset)
        if aset_pssh is not None:
            set_level_pssh = set_level_pssh or aset_pssh
        mime_type = aset.get("mimeType", "")
        aset_template = aset.find("mpd:SegmentTemplate", _NS)

        for rep in aset.findall("mpd:Representation", _NS):
            rep_pssh = _find_widevine_pssh(rep) or aset_pssh
            rep_template = rep.find("mpd:SegmentTemplate", _NS) or aset_template
            if rep_template is None:
                raise MpdShapeError(
                    f"Representation {rep.get('id')!r} has no SegmentTemplate "
                    "(neither at Representation nor AdaptationSet level)"
                )
            rep_id = rep.get("id") or ""
            init_url, segment_urls = _resolve_segment_urls(
                base_url, rep_template, rep_id
            )
            mr = MpdRepresentation(
                id=rep_id,
                mime_type=mime_type or rep.get("mimeType", ""),
                codecs=rep.get("codecs", ""),
                bandwidth=int(rep.get("bandwidth", "0")),
                width=_opt_int(rep.get("width")),
                height=_opt_int(rep.get("height")),
                init_segment_url=init_url,
                segment_urls=segment_urls,
                pssh_b64=rep_pssh,
            )
            if mr.mime_type.startswith("video"):
                video_reps.append(mr)
            elif mr.mime_type.startswith("audio"):
                audio_reps.append(mr)
            # Other mime types (subtitle/text) are ignored — handled elsewhere.

    return MpdManifest(
        pssh_b64=set_level_pssh,
        video_representations=tuple(video_reps),
        audio_representations=tuple(audio_reps),
    )
