"""Disk-space guard service (spec §13.3, plan M2.9).

Sampler that pauses the queue when free space drops below a threshold and
resumes when it recovers. Events flow over the bus; UI surfaces the banner.

For MVP the sampler runs once per check; production wires a 60-second
background loop in the lifespan.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from udemy_downloader.dtos.events import DiskLowEvent, DiskRecoveredEvent
from udemy_downloader.events.bus import EventBus
from udemy_downloader.events.topics import DISK_LOW, DISK_RECOVERED


@dataclass(frozen=True)
class DiskThresholds:
    pause_below_bytes: int = 500 * 1024 * 1024  # 500 MB
    warn_below_bytes: int = 2 * 1024 * 1024 * 1024  # 2 GB


class DiskGuard:
    def __init__(
        self,
        storage_root: Path,
        bus: EventBus,
        thresholds: DiskThresholds | None = None,
    ) -> None:
        self._root = storage_root
        self._bus = bus
        self._thresholds = thresholds or DiskThresholds()
        self._was_low = False

    def free_bytes(self) -> int:
        try:
            return shutil.disk_usage(self._root).free
        except OSError:
            return 0

    def sample(self) -> tuple[int, bool]:
        """Returns (free_bytes, is_low). Emits state-change events."""
        free = self.free_bytes()
        is_low = free < self._thresholds.pause_below_bytes
        if is_low and not self._was_low:
            self._bus.publish(
                DISK_LOW,
                DiskLowEvent(
                    free_bytes=free,
                    threshold_bytes=self._thresholds.pause_below_bytes,
                ),
            )
        elif not is_low and self._was_low:
            self._bus.publish(DISK_RECOVERED, DiskRecoveredEvent(free_bytes=free))
        self._was_low = is_low
        return free, is_low

    def preflight(self, estimated_bytes: int) -> bool:
        """Pre-flight check before queueing a large download.

        Returns False (block) if free < 1.1x estimated; True otherwise.
        Spec §13.3 also recommends warning when free < 2x estimated; the
        caller can use `free_bytes()` directly to surface that.
        """
        free = self.free_bytes()
        return free >= int(estimated_bytes * 1.1)
