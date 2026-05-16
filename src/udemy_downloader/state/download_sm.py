"""Download attempt lifecycle (spec §12.3) — forward-only pipeline.

Three terminal states: completed (success), failed (retryable error), stream_only
(non-retryable: DRM/AES-128 detection). Failure may occur at any non-terminal
stage; success requires walking the full pipeline.

The DECRYPTING stage exists in the SM but is not invoked in MVP — Manifest
refuses AES-128 directly with `drm_detected → STREAM_ONLY`. The trigger is
present so M2.10 can enable AES-128 without changing the SM.
"""

from __future__ import annotations

from enum import StrEnum

from udemy_downloader.state.machine import StateMachine, Transition


class DownloadStates(StrEnum):
    ANALYZING = "analyzing"
    MANIFEST = "manifest"
    SEGMENTING = "segmenting"
    DECRYPTING = "decrypting"
    MERGING = "merging"
    FINALIZING = "finalizing"
    COMPLETED = "completed"
    FAILED = "failed"
    STREAM_ONLY = "stream_only"


_NON_TERMINAL = (
    DownloadStates.ANALYZING,
    DownloadStates.MANIFEST,
    DownloadStates.SEGMENTING,
    DownloadStates.DECRYPTING,
    DownloadStates.MERGING,
    DownloadStates.FINALIZING,
)


class DownloadSM(StateMachine[DownloadStates]):
    transitions = frozenset(
        {
            # Forward pipeline
            Transition(DownloadStates.ANALYZING, DownloadStates.MANIFEST, "needs_manifest"),
            Transition(DownloadStates.ANALYZING, DownloadStates.SEGMENTING, "skip_manifest"),
            Transition(DownloadStates.ANALYZING, DownloadStates.STREAM_ONLY, "drm_detected"),
            Transition(DownloadStates.MANIFEST, DownloadStates.SEGMENTING, "manifest_ready"),
            Transition(DownloadStates.MANIFEST, DownloadStates.STREAM_ONLY, "drm_detected"),
            Transition(DownloadStates.SEGMENTING, DownloadStates.DECRYPTING, "needs_decrypt"),
            Transition(DownloadStates.SEGMENTING, DownloadStates.MERGING, "skip_decrypt"),
            Transition(DownloadStates.DECRYPTING, DownloadStates.MERGING, "decrypted"),
            Transition(DownloadStates.MERGING, DownloadStates.FINALIZING, "merged"),
            Transition(DownloadStates.FINALIZING, DownloadStates.COMPLETED, "finalized"),
        }
        # Failure from any non-terminal stage
        | {Transition(s, DownloadStates.FAILED, "fail") for s in _NON_TERMINAL}
    )

    terminal = frozenset(
        {DownloadStates.COMPLETED, DownloadStates.FAILED, DownloadStates.STREAM_ONLY}
    )
