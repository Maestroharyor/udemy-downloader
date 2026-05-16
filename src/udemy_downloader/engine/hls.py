"""HLS-specific helpers used by the Manifest stage.

`classify_master_playlist` lives here (rather than under
`providers/udemy/parsers/`) because the engine cannot import from the
provider's adapter module (spec §5 layering). The function itself has no
provider-specific knowledge — it's a pure scan of HLS playlist text — so
relocating it keeps the dependency graph clean.
"""

from __future__ import annotations

from udemy_downloader.dtos import DrmStatus


def classify_master_playlist(playlist_text: str) -> DrmStatus:
    """Refine an HLS classification by scanning for `EXT-X-KEY` directives.

    - `METHOD=NONE` — clear segment, ignore the line.
    - `METHOD=AES-128` — supported architecturally but refused at this stage
      until M2.10 wires the decryption path.
    - `METHOD=SAMPLE-AES` — unconditionally refused (out of scope).
    - No EXT-X-KEY at all → CLEAR.
    """
    for raw_line in playlist_text.splitlines():
        line = raw_line.strip()
        if not line.startswith("#EXT-X-KEY"):
            continue
        if "METHOD=NONE" in line:
            continue
        if "METHOD=AES-128" in line:
            return DrmStatus.AES128_UNSUPPORTED
        if "METHOD=SAMPLE-AES" in line:
            return DrmStatus.SAMPLE_AES
    return DrmStatus.CLEAR
