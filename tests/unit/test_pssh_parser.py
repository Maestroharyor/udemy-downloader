"""PSSH box parser — finds Widevine PSSH boxes in fragmented-MP4 init
segments and extracts the KID.

Plan M2.10 Decision E. Pure stdlib `struct.unpack` walker. Supports
PSSH v0 (KID inside the protobuf data payload) and v1 (explicit KID array).
"""

from __future__ import annotations

import struct

from udemy_downloader.engine.pssh import (
    WIDEVINE_SYSTEM_ID,
    find_pssh_boxes,
    widevine_kid,
)

# ---------------------------------------------------------------------------
# Helpers to assemble synthetic init segments
# ---------------------------------------------------------------------------


def _box(box_type: bytes, payload: bytes) -> bytes:
    """ISO BMFF box: size(4) + type(4) + payload."""
    size = 8 + len(payload)
    return struct.pack(">I", size) + box_type + payload


def _pssh_v0(system_id: bytes, data: bytes) -> bytes:
    """PSSH v0: version(1)+flags(3) + system_id(16) + data_size(4) + data."""
    body = b"\x00\x00\x00\x00" + system_id + struct.pack(">I", len(data)) + data
    return _box(b"pssh", body)


def _pssh_v1(system_id: bytes, kids: list[bytes], data: bytes = b"") -> bytes:
    """PSSH v1: version(1=0x01)+flags(3=0) + system_id(16) + kid_count(4) + kids* + data_size(4) + data."""
    body = (
        b"\x01\x00\x00\x00"
        + system_id
        + struct.pack(">I", len(kids))
        + b"".join(kids)
        + struct.pack(">I", len(data))
        + data
    )
    return _box(b"pssh", body)


def _moov_containing(*inner_boxes: bytes) -> bytes:
    return _box(b"moov", b"".join(inner_boxes))


def _make_init_segment(*pssh_boxes: bytes) -> bytes:
    """ftyp + moov(pssh boxes inside)."""
    ftyp = _box(b"ftyp", b"iso6\x00\x00\x00\x01iso6mp41")
    return ftyp + _moov_containing(*pssh_boxes)


def _wv_v0_with_proto_kid(kid_hex: str) -> bytes:
    """A v0 Widevine PSSH whose protobuf data carries one `key_id` field (tag 2,
    wire-type 2). Real Shaka Packager output looks like this.
    """
    kid_bytes = bytes.fromhex(kid_hex)
    # protobuf: field 2 (key_id), wire type 2 (length-delimited), length 16, value
    proto = b"\x12" + bytes([len(kid_bytes)]) + kid_bytes
    return _pssh_v0(WIDEVINE_SYSTEM_ID, proto)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_widevine_system_id_is_canonical() -> None:
    """Sanity: documented Widevine PSSH UUID."""
    assert WIDEVINE_SYSTEM_ID.hex() == "edef8ba979d64acea3c827dcd51d21ed"


def test_widevine_kid_extracts_v1_pssh_kid_array() -> None:
    kid = bytes.fromhex("abcdef0123456789abcdef0123456789")
    init = _make_init_segment(_pssh_v1(WIDEVINE_SYSTEM_ID, [kid]))
    assert widevine_kid(init) == "abcdef0123456789abcdef0123456789"


def test_widevine_kid_extracts_v0_pssh_protobuf_kid() -> None:
    init = _make_init_segment(_wv_v0_with_proto_kid("11223344556677889900aabbccddeeff"))
    assert widevine_kid(init) == "11223344556677889900aabbccddeeff"


def test_widevine_kid_returns_none_when_no_widevine_pssh() -> None:
    """An init segment with only PlayReady PSSH returns None — we filter strictly."""
    playready_system_id = bytes.fromhex("9a04f07998404286ab92e65be0885f95")
    init = _make_init_segment(_pssh_v1(playready_system_id, [b"\x00" * 16]))
    assert widevine_kid(init) is None


def test_widevine_kid_returns_none_when_no_pssh_box_at_all() -> None:
    init = _box(b"ftyp", b"iso6\x00\x00\x00\x01iso6mp41")
    assert widevine_kid(init) is None


def test_find_pssh_boxes_returns_multiple() -> None:
    """An init segment can carry both Widevine and PlayReady PSSH boxes."""
    playready = bytes.fromhex("9a04f07998404286ab92e65be0885f95")
    kid = bytes.fromhex("0000000000000000000000000000aaaa")
    init = _make_init_segment(
        _pssh_v1(WIDEVINE_SYSTEM_ID, [kid]),
        _pssh_v1(playready, [b"\xff" * 16]),
    )
    boxes = find_pssh_boxes(init)
    assert len(boxes) == 2
    # The Widevine one is first; we filter by system_id, not order
    widevine_box = next(b for b in boxes if b.system_id == WIDEVINE_SYSTEM_ID)
    assert widevine_box.kids == (kid,)


def test_widevine_kid_first_kid_wins_on_multi_kid_v1() -> None:
    """Plan M2.10 §3 says 'extract the KID' (singular). Multi-KID v1 PSSH:
    take the first."""
    k1 = bytes.fromhex("aa" * 16)
    k2 = bytes.fromhex("bb" * 16)
    init = _make_init_segment(_pssh_v1(WIDEVINE_SYSTEM_ID, [k1, k2]))
    assert widevine_kid(init) == "aa" * 16


def test_widevine_kid_handles_pssh_at_top_level_outside_moov() -> None:
    """Some encoders emit PSSH at top level (sibling of moov), not inside. Allow it."""
    kid = bytes.fromhex("0123456789abcdef0123456789abcdef")
    ftyp = _box(b"ftyp", b"iso6\x00\x00\x00\x01iso6mp41")
    init = ftyp + _pssh_v1(WIDEVINE_SYSTEM_ID, [kid])
    assert widevine_kid(init) == "0123456789abcdef0123456789abcdef"


def test_widevine_kid_returns_none_for_empty_buffer() -> None:
    assert widevine_kid(b"") is None


def test_widevine_kid_returns_none_for_truncated_box() -> None:
    """An MP4 with a declared size larger than its actual bytes shouldn't crash."""
    bad = b"\x00\x00\x10\x00ftyp"  # claims 4096 bytes, only 8 present
    assert widevine_kid(bad) is None
