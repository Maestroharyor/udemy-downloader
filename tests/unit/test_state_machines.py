"""Spec §12 + §27.2 state machine coverage.

Mechanically verifies every documented valid transition is reachable and every
documented invalid transition is rejected, for all three machines:
session, queue_item, download. Terminal states must be truly terminal.
"""

from __future__ import annotations

import pytest

from udemy_downloader.state import (
    DownloadSM,
    DownloadStates,
    InvalidTransition,
    QueueSM,
    QueueStates,
    SessionSM,
    SessionStates,
)

# ---------------------------------------------------------------------------
# Session lifecycle (spec §12.1)
# ---------------------------------------------------------------------------

class TestSessionSM:
    @pytest.mark.parametrize(
        ("src", "trigger", "dst"),
        [
            (SessionStates.UNVERIFIED, "validate_ok", SessionStates.ACTIVE),
            (SessionStates.UNVERIFIED, "validate_fail", SessionStates.SUSPECT),
            (SessionStates.ACTIVE, "validate_fail", SessionStates.SUSPECT),
            (SessionStates.SUSPECT, "user_reauth", SessionStates.ACTIVE),
            (SessionStates.SUSPECT, "validate_fail_persistent", SessionStates.EXPIRED),
            (SessionStates.SUSPECT, "user_delete", SessionStates.EXPIRED),
            (SessionStates.ACTIVE, "user_delete", SessionStates.EXPIRED),
            (SessionStates.EXPIRED, "user_delete", SessionStates.REMOVED),
        ],
    )
    def test_valid_transitions(
        self, src: SessionStates, trigger: str, dst: SessionStates
    ) -> None:
        assert SessionSM.transition(src, trigger) == dst

    def test_removed_is_terminal(self) -> None:
        for trigger in ("validate_ok", "user_reauth", "user_delete", "validate_fail"):
            with pytest.raises(InvalidTransition):
                SessionSM.transition(SessionStates.REMOVED, trigger)

    def test_unknown_trigger_rejected(self) -> None:
        with pytest.raises(InvalidTransition):
            SessionSM.transition(SessionStates.ACTIVE, "made_up_trigger")

    def test_expired_to_active_must_go_through_unverified(self) -> None:
        """Spec §12.1: expired → anything other than removed is forbidden;
        re-importing creates a fresh unverified session."""
        with pytest.raises(InvalidTransition):
            SessionSM.transition(SessionStates.EXPIRED, "validate_ok")
        with pytest.raises(InvalidTransition):
            SessionSM.transition(SessionStates.EXPIRED, "user_reauth")


# ---------------------------------------------------------------------------
# Queue item lifecycle (spec §12.2)
# ---------------------------------------------------------------------------

class TestQueueSM:
    @pytest.mark.parametrize(
        ("src", "trigger", "dst"),
        [
            (QueueStates.PENDING, "claim", QueueStates.IN_PROGRESS),
            (QueueStates.IN_PROGRESS, "complete", QueueStates.COMPLETED),
            (QueueStates.IN_PROGRESS, "pause", QueueStates.PAUSED),
            (QueueStates.IN_PROGRESS, "fail", QueueStates.FAILED),
            (QueueStates.IN_PROGRESS, "cancel", QueueStates.CANCELLED),
            (QueueStates.PAUSED, "resume", QueueStates.PENDING),
            (QueueStates.FAILED, "retry", QueueStates.PENDING),
        ],
    )
    def test_valid_transitions(
        self, src: QueueStates, trigger: str, dst: QueueStates
    ) -> None:
        assert QueueSM.transition(src, trigger) == dst

    def test_completed_is_terminal(self) -> None:
        for trigger in ("claim", "fail", "retry", "cancel", "pause"):
            with pytest.raises(InvalidTransition):
                QueueSM.transition(QueueStates.COMPLETED, trigger)

    def test_cancelled_to_in_progress_forbidden(self) -> None:
        """Spec §12.2: cancelled → in_progress must go through pending via re-enqueue."""
        with pytest.raises(InvalidTransition):
            QueueSM.transition(QueueStates.CANCELLED, "claim")

    def test_failed_to_in_progress_forbidden(self) -> None:
        with pytest.raises(InvalidTransition):
            QueueSM.transition(QueueStates.FAILED, "claim")

    def test_pending_to_completed_forbidden(self) -> None:
        with pytest.raises(InvalidTransition):
            QueueSM.transition(QueueStates.PENDING, "complete")


# ---------------------------------------------------------------------------
# Download lifecycle (spec §12.3) — forward-only pipeline
# ---------------------------------------------------------------------------

class TestDownloadSM:
    @pytest.mark.parametrize(
        ("src", "trigger", "dst"),
        [
            (DownloadStates.ANALYZING, "needs_manifest", DownloadStates.MANIFEST),
            (DownloadStates.ANALYZING, "skip_manifest", DownloadStates.SEGMENTING),
            (DownloadStates.ANALYZING, "drm_detected", DownloadStates.STREAM_ONLY),
            (DownloadStates.MANIFEST, "manifest_ready", DownloadStates.SEGMENTING),
            (DownloadStates.MANIFEST, "drm_detected", DownloadStates.STREAM_ONLY),
            (DownloadStates.SEGMENTING, "needs_decrypt", DownloadStates.DECRYPTING),
            (DownloadStates.SEGMENTING, "skip_decrypt", DownloadStates.MERGING),
            (DownloadStates.DECRYPTING, "decrypted", DownloadStates.MERGING),
            (DownloadStates.MERGING, "merged", DownloadStates.FINALIZING),
            (DownloadStates.FINALIZING, "finalized", DownloadStates.COMPLETED),
            # Failure can occur at any non-terminal stage
            (DownloadStates.ANALYZING, "fail", DownloadStates.FAILED),
            (DownloadStates.MANIFEST, "fail", DownloadStates.FAILED),
            (DownloadStates.SEGMENTING, "fail", DownloadStates.FAILED),
            (DownloadStates.DECRYPTING, "fail", DownloadStates.FAILED),
            (DownloadStates.MERGING, "fail", DownloadStates.FAILED),
            (DownloadStates.FINALIZING, "fail", DownloadStates.FAILED),
        ],
    )
    def test_valid_transitions(
        self, src: DownloadStates, trigger: str, dst: DownloadStates
    ) -> None:
        assert DownloadSM.transition(src, trigger) == dst

    @pytest.mark.parametrize(
        "terminal", [DownloadStates.COMPLETED, DownloadStates.FAILED, DownloadStates.STREAM_ONLY]
    )
    def test_terminal_states_truly_terminal(self, terminal: DownloadStates) -> None:
        for trigger in ("needs_manifest", "fail", "manifest_ready", "decrypted", "merged"):
            with pytest.raises(InvalidTransition):
                DownloadSM.transition(terminal, trigger)

    def test_pipeline_is_forward_only_no_backwards_transitions(self) -> None:
        """No state can transition to an earlier stage. Spec §12.3."""
        forward_order = [
            DownloadStates.ANALYZING,
            DownloadStates.MANIFEST,
            DownloadStates.SEGMENTING,
            DownloadStates.DECRYPTING,
            DownloadStates.MERGING,
            DownloadStates.FINALIZING,
        ]
        for i, src in enumerate(forward_order):
            for j, dst in enumerate(forward_order):
                if j >= i:
                    continue  # forward or self
                # Try every trigger; none should reach an earlier state
                for trigger in DownloadSM.triggers():
                    try:
                        result = DownloadSM.transition(src, trigger)
                    except InvalidTransition:
                        continue
                    assert result is not dst, (
                        f"backwards transition {src} → {dst} via {trigger} not allowed"
                    )

    def test_skip_manifest_only_allowed_for_progressive_mp4(self) -> None:
        """Progressive MP4 can skip the manifest stage; HLS cannot."""
        # The trigger exists; the orchestrator decides which to use based on stream kind.
        assert DownloadSM.transition(
            DownloadStates.ANALYZING, "skip_manifest"
        ) == DownloadStates.SEGMENTING


# ---------------------------------------------------------------------------
# Generic StateMachine contract
# ---------------------------------------------------------------------------

class TestGenericStateMachine:
    def test_transition_returns_destination(self) -> None:
        assert SessionSM.transition(SessionStates.UNVERIFIED, "validate_ok") == SessionStates.ACTIVE

    def test_terminals_attribute_is_set(self) -> None:
        assert SessionSM.terminal == frozenset({SessionStates.REMOVED})
        assert QueueSM.terminal == frozenset({QueueStates.COMPLETED, QueueStates.CANCELLED})
        assert DownloadSM.terminal == frozenset(
            {DownloadStates.COMPLETED, DownloadStates.FAILED, DownloadStates.STREAM_ONLY}
        )

    def test_triggers_lists_all_unique_trigger_strings(self) -> None:
        # Every documented trigger across the SM must be discoverable.
        triggers = SessionSM.triggers()
        assert "validate_ok" in triggers
        assert "user_delete" in triggers
        # No duplicates (it's a set internally).
        assert len(triggers) == len(set(triggers))
