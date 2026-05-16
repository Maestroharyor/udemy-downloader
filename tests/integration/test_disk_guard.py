"""Disk guard sampler emits low/recovered events on state change (M2.9)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from udemy_downloader.dtos.events import DiskLowEvent, DiskRecoveredEvent
from udemy_downloader.events.bus import EventBus
from udemy_downloader.events.topics import DISK_LOW, DISK_RECOVERED
from udemy_downloader.services.disk_service import DiskGuard, DiskThresholds


async def test_guard_emits_disk_low_when_first_sampling_low(tmp_path: Path) -> None:
    bus = EventBus()
    received: list[DiskLowEvent] = []

    async def handler(payload: DiskLowEvent) -> None:
        received.append(payload)

    bus.subscribe(DISK_LOW, handler)

    guard = DiskGuard(
        tmp_path,
        bus,
        thresholds=DiskThresholds(pause_below_bytes=10**18),  # always-low
    )
    free, is_low = guard.sample()
    await bus.drain()
    assert is_low is True
    assert len(received) == 1
    assert received[0].free_bytes == free


async def test_guard_does_not_re_emit_when_still_low(tmp_path: Path) -> None:
    bus = EventBus()
    counter = 0

    async def handler(_: DiskLowEvent) -> None:
        nonlocal counter
        counter += 1

    bus.subscribe(DISK_LOW, handler)
    guard = DiskGuard(
        tmp_path,
        bus,
        thresholds=DiskThresholds(pause_below_bytes=10**18),
    )
    guard.sample()
    guard.sample()
    guard.sample()
    await bus.drain()
    assert counter == 1


async def test_guard_emits_recovered_on_transition(tmp_path: Path) -> None:
    bus = EventBus()
    recovered: list[DiskRecoveredEvent] = []

    async def handler(payload: DiskRecoveredEvent) -> None:
        recovered.append(payload)

    bus.subscribe(DISK_RECOVERED, handler)

    # Mock free_bytes: low first, then high.
    guard = DiskGuard(tmp_path, bus, thresholds=DiskThresholds(pause_below_bytes=1000))
    with patch.object(guard, "free_bytes", side_effect=[500, 2000]):
        guard.sample()
        guard.sample()
    await bus.drain()
    assert len(recovered) == 1


async def test_preflight_blocks_when_insufficient(tmp_path: Path) -> None:
    bus = EventBus()
    guard = DiskGuard(tmp_path, bus)
    with patch.object(guard, "free_bytes", return_value=1000):
        # Need 2000 * 1.1 = 2200, only 1000 free → blocked
        assert guard.preflight(estimated_bytes=2000) is False
        # Need 500 * 1.1 = 550, 1000 free → ok
        assert guard.preflight(estimated_bytes=500) is True
