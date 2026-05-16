"""PSSH (Protection System Specific Header) box walker.

Plan M2.10 Decision E. Pure stdlib `struct.unpack`. Walks ISO BMFF boxes
shallowly to find `pssh` boxes (inside `moov` and at top level), filters
by the Widevine system ID, extracts the KID.

PSSH wire format (ISO/IEC 23001-7 §8.1):
    Box header (8 bytes):   size(4) + 'pssh'(4)
    Full box (4 bytes):     version(1) + flags(3)
    System ID (16 bytes)
    If version == 1:
        kid_count (4 bytes)
        kids[kid_count] of 16 bytes each
    data_size (4 bytes)
    data (data_size bytes)

For Widevine v0 PSSH the `data` payload is a protobuf-encoded
`WidevineCencHeader` whose `key_id` field (field number 2, wire type 2)
carries the KID bytes. We don't full-protobuf-decode — we scan for the
single field we need.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

WIDEVINE_SYSTEM_ID = bytes.fromhex("edef8ba979d64acea3c827dcd51d21ed")


@dataclass(frozen=True, slots=True)
class PsshBox:
    """One parsed PSSH box."""

    system_id: bytes              # 16 bytes
    kids: tuple[bytes, ...]       # 16 bytes each; () for v0
    data: bytes                   # protobuf-encoded payload


def _iter_top_boxes(buf: bytes) -> Iterator[tuple[bytes, bytes]]:
    """Yield (box_type, payload) over a top-level box stream. Truncated/invalid
    inputs stop iteration cleanly — never raise.
    """
    i = 0
    while i + 8 <= len(buf):
        size = int.from_bytes(buf[i : i + 4], "big")
        btype = buf[i + 4 : i + 8]
        if size == 0:
            # "to end of file"
            yield btype, buf[i + 8 :]
            return
        if size == 1:
            # 64-bit largesize
            if i + 16 > len(buf):
                return
            size = int.from_bytes(buf[i + 8 : i + 16], "big")
            header = 16
        else:
            header = 8
        end = i + size
        if size < header or end > len(buf):
            return  # truncated — bail
        yield btype, buf[i + header : end]
        i = end


def _parse_pssh_payload(payload: bytes) -> PsshBox | None:
    """Parse the body of a pssh box (everything after `size + type`)."""
    if len(payload) < 4 + 16:
        return None
    version = payload[0]
    sid = payload[4:20]
    offset = 20
    if version == 0:
        if offset + 4 > len(payload):
            return None
        data_size = int.from_bytes(payload[offset : offset + 4], "big")
        offset += 4
        data = payload[offset : offset + data_size]
        return PsshBox(system_id=sid, kids=(), data=data)
    if version == 1:
        if offset + 4 > len(payload):
            return None
        kid_count = int.from_bytes(payload[offset : offset + 4], "big")
        offset += 4
        if offset + kid_count * 16 > len(payload):
            return None
        kids = tuple(
            payload[offset + i * 16 : offset + (i + 1) * 16] for i in range(kid_count)
        )
        offset += kid_count * 16
        if offset + 4 > len(payload):
            return PsshBox(system_id=sid, kids=kids, data=b"")
        data_size = int.from_bytes(payload[offset : offset + 4], "big")
        offset += 4
        return PsshBox(system_id=sid, kids=kids, data=payload[offset : offset + data_size])
    return None  # unknown version


def find_pssh_boxes(init_segment: bytes) -> list[PsshBox]:
    """Walk an init segment's top-level boxes plus `moov` children, return all
    PSSH boxes found.
    """
    out: list[PsshBox] = []
    for btype, payload in _iter_top_boxes(init_segment):
        if btype == b"pssh":
            parsed = _parse_pssh_payload(payload)
            if parsed is not None:
                out.append(parsed)
        elif btype == b"moov":
            for inner_type, inner_payload in _iter_top_boxes(payload):
                if inner_type == b"pssh":
                    parsed = _parse_pssh_payload(inner_payload)
                    if parsed is not None:
                        out.append(parsed)
    return out


def _scan_proto_for_key_id(data: bytes) -> bytes | None:
    """Find a protobuf field with tag=2, wire-type=2 (length-delimited) of
    exactly 16 bytes — that's the Widevine `key_id` field. Returns the bytes
    or None.
    """
    i = 0
    while i < len(data):
        # protobuf tag byte: (field_number << 3) | wire_type
        tag = data[i]
        i += 1
        wire_type = tag & 0x07
        field_number = tag >> 3
        if wire_type == 2:
            # length-delimited; next byte(s) are varint length
            length = 0
            shift = 0
            while i < len(data):
                b = data[i]
                i += 1
                length |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
            if field_number == 2 and length == 16 and i + 16 <= len(data):
                return data[i : i + 16]
            i += length
        elif wire_type == 0:
            # varint; skip
            while i < len(data) and (data[i] & 0x80):
                i += 1
            i += 1
        elif wire_type == 1:
            i += 8
        elif wire_type == 5:
            i += 4
        else:
            return None  # unknown wire type, bail
    return None


def widevine_kid(init_segment: bytes) -> str | None:
    """Return the canonical (32-char lowercase hex) KID for the Widevine PSSH
    box in `init_segment`, or None if there isn't one.

    Multi-KID v1 PSSH: returns the first KID. Plan M2.10 §3.
    """
    for box in find_pssh_boxes(init_segment):
        if box.system_id != WIDEVINE_SYSTEM_ID:
            continue
        if box.kids:
            return box.kids[0].hex()
        # v0: scan protobuf data for field-2 key_id
        kid = _scan_proto_for_key_id(box.data)
        if kid:
            return kid.hex()
    return None
