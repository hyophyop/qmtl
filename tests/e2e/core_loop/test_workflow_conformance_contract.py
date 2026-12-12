"""Executable reference cases for cross-service workflow semantics.

The fixture is intentionally test-local.  It normalizes evidence from future
service adapters without turning the distinct Gateway, DAG Manager, and
WorldService state machines into one production enum or storage layer.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import pytest


pytestmark = pytest.mark.contract

_ACCEPTED = "accepted"
_COMMITTED = "committed"
_PROPAGATED = "propagated"
_EXECUTION_SAFE = "execution-safe/reconciled"
_UNKNOWN = "unknown"


class IdempotencyConflict(Exception):
    """Same workflow identity was reused with another request fingerprint."""


class InsufficientEvidence(Exception):
    """A requested completion claim is not yet supported by owner evidence."""


@dataclass(frozen=True)
class WorkflowIdentity:
    """Identity shared by retries inside one authorization scope."""

    workflow: str
    authorization_scope: str
    idempotency_key: str


@dataclass(frozen=True)
class ControlEvent:
    """A versioned event that a relay may apply only in contiguous order."""

    event_id: str
    sequence: int


@dataclass(frozen=True)
class WorkflowObservation:
    """Normalized evidence returned to a caller or conformance harness."""

    identity: WorkflowIdentity
    fingerprint: str
    stage: str
    evidence: frozenset[str]
    duplicate: bool = False
    reconciliation_required: bool = False
    action_gate_open: bool = False
    acknowledged_events: tuple[str, ...] = ()


@dataclass(frozen=True)
class RecoveryRecord:
    """The minimum owner evidence a restart needs to restore a workflow claim."""

    identity: WorkflowIdentity
    fingerprint: str
    stage: str
    evidence: frozenset[str]
    last_sequence: int | None
    pending_events: tuple[ControlEvent, ...]
    seen_event_ids: tuple[str, ...]
    reconciliation_required: bool
    snapshot_sequence: int | None
    snapshot_state_hash: str | None
    owner_record_present: bool
    idempotency_record_present: bool
    relay_checkpoint_present: bool


@dataclass
class _WorkflowRecord:
    identity: WorkflowIdentity
    fingerprint: str
    stage: str = _ACCEPTED
    evidence: set[str] = field(default_factory=lambda: {"request-normalized"})
    effect_count: int = 1
    last_sequence: int | None = None
    pending_events: dict[int, ControlEvent] = field(default_factory=dict)
    seen_event_ids: set[str] = field(default_factory=set)
    reconciliation_required: bool = False
    snapshot_sequence: int | None = None
    snapshot_state_hash: str | None = None


class WorkflowConformanceFixture:
    """Small reference model for retry, relay, and restart obligations."""

    def __init__(self) -> None:
        self._records: dict[WorkflowIdentity, _WorkflowRecord] = {}

    def transport_success(
        self,
        identity: WorkflowIdentity,
        fingerprint: str,
        *,
        transport: str,
    ) -> WorkflowObservation:
        """A raw HTTP/gRPC success has no claim beyond accepted."""

        if transport not in {"http-2xx", "grpc-ok"}:
            raise ValueError(f"unsupported transport acknowledgement: {transport}")
        return self.submit(identity, fingerprint)

    def submit(
        self, identity: WorkflowIdentity, fingerprint: str
    ) -> WorkflowObservation:
        """Create one effect or return its prior evidence for the same request."""

        record = self._records.get(identity)
        if record is None:
            record = _WorkflowRecord(identity=identity, fingerprint=fingerprint)
            self._records[identity] = record
            return self._observation(record)
        self._ensure_same_fingerprint(record, fingerprint)
        return self._observation(record, duplicate=True)

    def commit_owner_record(self, identity: WorkflowIdentity) -> WorkflowObservation:
        """Record the owner's atomic retry identity and authoritative state."""

        record = self._require_record(identity)
        record.stage = _COMMITTED
        record.evidence.update({"authoritative-record", "idempotency-record"})
        return self._observation(record)

    def timeout(
        self, identity: WorkflowIdentity, fingerprint: str
    ) -> WorkflowObservation:
        """Represent ambiguous client-visible completion without changing owner state."""

        record = self._records.get(identity)
        if record is not None:
            self._ensure_same_fingerprint(record, fingerprint)
        return WorkflowObservation(
            identity=identity,
            fingerprint=fingerprint,
            stage=_UNKNOWN,
            evidence=frozenset({"transport-ambiguous"}),
            reconciliation_required=True,
        )

    def recover(
        self, identity: WorkflowIdentity, fingerprint: str
    ) -> WorkflowObservation:
        """Query the same identity rather than emit another effect after timeout."""

        record = self._records.get(identity)
        if record is None:
            return self.timeout(identity, fingerprint)
        self._ensure_same_fingerprint(record, fingerprint)
        return self._observation(record, duplicate=True)

    def apply_control_event(
        self, identity: WorkflowIdentity, event: ControlEvent
    ) -> WorkflowObservation:
        """Relay only contiguous events and withhold ACKs across a sequence gap."""

        record = self._require_committed_record(identity)
        if event.event_id in record.seen_event_ids:
            return self._observation(record, duplicate=True)
        record.seen_event_ids.add(event.event_id)

        expected = (
            event.sequence if record.last_sequence is None else record.last_sequence + 1
        )
        if event.sequence != expected:
            if event.sequence > expected:
                record.pending_events[event.sequence] = event
            record.reconciliation_required = True
            return self._observation(record)

        acknowledged = self._apply_contiguous_events(record, event)
        return self._observation(record, acknowledged_events=acknowledged)

    def require_snapshot_reconciliation(
        self, identity: WorkflowIdentity
    ) -> WorkflowObservation:
        """Close the action gate after a persistent gap or invalid ordering."""

        record = self._require_record(identity)
        record.reconciliation_required = True
        return self._observation(record)

    def reconcile_snapshot(
        self, identity: WorkflowIdentity, state_hash: str, *, sequence: int
    ) -> WorkflowObservation:
        """Use an authoritative snapshot/version instead of a forced reorder."""

        if not state_hash:
            raise ValueError("state_hash is required for reconciliation")
        if sequence < 0:
            raise ValueError("snapshot sequence must be non-negative")
        record = self._require_record(identity)
        if record.last_sequence is not None and sequence < record.last_sequence:
            raise InsufficientEvidence("snapshot sequence cannot move relay state backward")
        record.pending_events = {
            pending_sequence: event
            for pending_sequence, event in record.pending_events.items()
            if pending_sequence > sequence
        }
        record.last_sequence = sequence
        record.reconciliation_required = bool(record.pending_events)
        record.snapshot_sequence = sequence
        record.snapshot_state_hash = state_hash
        record.evidence.update({"authoritative-snapshot", "state-hash"})
        return self._observation(record)

    def mark_execution_safe(self, identity: WorkflowIdentity) -> WorkflowObservation:
        """Open the action gate only after propagation and snapshot evidence."""

        record = self._require_record(identity)
        if record.stage != _PROPAGATED or record.reconciliation_required:
            raise InsufficientEvidence(
                "propagation must converge before the action gate opens"
            )
        required = {"authoritative-snapshot", "state-hash"}
        if not required.issubset(record.evidence) or not self._snapshot_is_current(
            record
        ):
            raise InsufficientEvidence(
                "execution-safe requires a current authoritative snapshot"
            )
        record.stage = _EXECUTION_SAFE
        record.evidence.add("action-gate")
        return self._observation(record)

    def recovery_record(self, identity: WorkflowIdentity) -> RecoveryRecord:
        """Expose only the durable evidence a new process may use for recovery."""

        record = self._require_record(identity)
        return RecoveryRecord(
            identity=record.identity,
            fingerprint=record.fingerprint,
            stage=record.stage,
            evidence=frozenset(record.evidence),
            last_sequence=record.last_sequence,
            pending_events=tuple(
                record.pending_events[sequence]
                for sequence in sorted(record.pending_events)
            ),
            seen_event_ids=tuple(sorted(record.seen_event_ids)),
            reconciliation_required=record.reconciliation_required,
            snapshot_sequence=record.snapshot_sequence,
            snapshot_state_hash=record.snapshot_state_hash,
            owner_record_present="authoritative-record" in record.evidence,
            idempotency_record_present="idempotency-record" in record.evidence,
            relay_checkpoint_present="delivery-checkpoint" in record.evidence,
        )

    def recover_after_restart(
        self,
        identity: WorkflowIdentity,
        fingerprint: str,
        recovery: RecoveryRecord | None,
    ) -> WorkflowObservation:
        """Restore only a complete owner/idempotency/checkpoint record."""

        if recovery is None:
            return self.timeout(identity, fingerprint)
        if recovery.identity != identity:
            raise IdempotencyConflict(
                "recovery record belongs to another workflow identity"
            )
        if recovery.fingerprint != fingerprint:
            raise IdempotencyConflict("recovery fingerprint conflicts with the retry")
        complete = (
            recovery.owner_record_present
            and recovery.idempotency_record_present
            and recovery.relay_checkpoint_present
        )
        if not complete:
            return self.timeout(identity, fingerprint)

        record = _WorkflowRecord(
            identity=identity,
            fingerprint=fingerprint,
            stage=recovery.stage,
            evidence=set(recovery.evidence),
            effect_count=0,
            last_sequence=recovery.last_sequence,
            pending_events={event.sequence: event for event in recovery.pending_events},
            seen_event_ids=set(recovery.seen_event_ids),
            reconciliation_required=recovery.reconciliation_required,
            snapshot_sequence=recovery.snapshot_sequence,
            snapshot_state_hash=recovery.snapshot_state_hash,
        )
        self._records[identity] = record
        return self._observation(record, duplicate=True)

    def effect_count(self, identity: WorkflowIdentity) -> int:
        """Return effects emitted by this fixture instance for one identity."""

        record = self._records.get(identity)
        return 0 if record is None else record.effect_count

    def _apply_contiguous_events(
        self, record: _WorkflowRecord, event: ControlEvent
    ) -> tuple[str, ...]:
        acknowledged: list[str] = []
        current = event
        while True:
            record.last_sequence = current.sequence
            acknowledged.append(current.event_id)
            next_sequence = current.sequence + 1
            next_event = record.pending_events.pop(next_sequence, None)
            if next_event is None:
                break
            current = next_event
        record.stage = _PROPAGATED
        record.evidence.add("delivery-checkpoint")
        record.reconciliation_required = bool(record.pending_events)
        return tuple(acknowledged)

    @staticmethod
    def _ensure_same_fingerprint(record: _WorkflowRecord, fingerprint: str) -> None:
        if record.fingerprint != fingerprint:
            raise IdempotencyConflict(
                "idempotency key was reused with a different request fingerprint"
            )

    @staticmethod
    def _snapshot_is_current(record: _WorkflowRecord) -> bool:
        return (
            record.snapshot_state_hash is not None
            and record.snapshot_sequence == record.last_sequence
        )

    def _require_record(self, identity: WorkflowIdentity) -> _WorkflowRecord:
        try:
            return self._records[identity]
        except KeyError as exc:
            raise InsufficientEvidence("workflow has not been accepted") from exc

    def _require_committed_record(self, identity: WorkflowIdentity) -> _WorkflowRecord:
        record = self._require_record(identity)
        if record.stage not in {_COMMITTED, _PROPAGATED, _EXECUTION_SAFE}:
            raise InsufficientEvidence(
                "control events require a committed owner record"
            )
        return record

    @staticmethod
    def _observation(
        record: _WorkflowRecord,
        *,
        duplicate: bool = False,
        acknowledged_events: tuple[str, ...] = (),
    ) -> WorkflowObservation:
        return WorkflowObservation(
            identity=record.identity,
            fingerprint=record.fingerprint,
            stage=record.stage,
            evidence=frozenset(record.evidence),
            duplicate=duplicate,
            reconciliation_required=record.reconciliation_required,
            action_gate_open=record.stage == _EXECUTION_SAFE
            and not record.reconciliation_required
            and WorkflowConformanceFixture._snapshot_is_current(record),
            acknowledged_events=acknowledged_events,
        )


@pytest.fixture
def identity() -> WorkflowIdentity:
    return WorkflowIdentity(
        workflow="strategy-submission",
        authorization_scope="world:research:operator",
        idempotency_key="submit-001",
    )


@pytest.mark.parametrize("transport", ["http-2xx", "grpc-ok"])
def test_transport_success_is_at_most_accepted(
    identity: WorkflowIdentity, transport: str
) -> None:
    fixture = WorkflowConformanceFixture()

    observation = fixture.transport_success(
        identity,
        "fingerprint-a",
        transport=transport,
    )

    assert observation.stage == _ACCEPTED
    assert observation.action_gate_open is False
    assert "authoritative-record" not in observation.evidence


def test_same_key_reuses_one_effect_and_rejects_fingerprint_conflict(
    identity: WorkflowIdentity,
) -> None:
    fixture = WorkflowConformanceFixture()

    first = fixture.submit(identity, "fingerprint-a")
    duplicate = fixture.submit(identity, "fingerprint-a")

    assert first.identity == duplicate.identity
    assert duplicate.duplicate is True
    assert fixture.effect_count(identity) == 1

    with pytest.raises(IdempotencyConflict, match="different request fingerprint"):
        fixture.submit(identity, "fingerprint-b")
    assert fixture.effect_count(identity) == 1


def test_timeout_and_partial_failure_recover_the_same_owner_record(
    identity: WorkflowIdentity,
) -> None:
    fixture = WorkflowConformanceFixture()
    fixture.submit(identity, "fingerprint-a")
    committed = fixture.commit_owner_record(identity)

    ambiguous = fixture.timeout(identity, "fingerprint-a")
    recovered = fixture.recover(identity, "fingerprint-a")

    assert ambiguous.stage == _UNKNOWN
    assert ambiguous.action_gate_open is False
    assert committed.stage == _COMMITTED
    assert recovered.stage == _COMMITTED
    assert recovered.duplicate is True
    assert fixture.effect_count(identity) == 1


def test_reordered_control_events_withhold_ack_until_contiguous_and_reconcile_gaps(
    identity: WorkflowIdentity,
) -> None:
    fixture = WorkflowConformanceFixture()
    fixture.submit(identity, "fingerprint-a")
    fixture.commit_owner_record(identity)

    first = fixture.apply_control_event(identity, ControlEvent("event-10", 10))
    delayed = fixture.apply_control_event(identity, ControlEvent("event-12", 12))
    contiguous = fixture.apply_control_event(identity, ControlEvent("event-11", 11))

    assert first.acknowledged_events == ("event-10",)
    assert delayed.acknowledged_events == ()
    assert delayed.reconciliation_required is True
    assert contiguous.acknowledged_events == ("event-11", "event-12")
    assert contiguous.reconciliation_required is False
    assert contiguous.action_gate_open is False

    fixture.apply_control_event(identity, ControlEvent("event-14", 14))
    persistent_gap = fixture.require_snapshot_reconciliation(identity)
    assert persistent_gap.reconciliation_required is True
    with pytest.raises(InsufficientEvidence, match="propagation must converge"):
        fixture.mark_execution_safe(identity)

    reconciled = fixture.reconcile_snapshot(
        identity,
        "world-state-hash-v7",
        sequence=14,
    )
    safe = fixture.mark_execution_safe(identity)

    assert "authoritative-snapshot" in reconciled.evidence
    assert safe.stage == _EXECUTION_SAFE
    assert safe.action_gate_open is True


def test_restart_requires_owner_idempotency_and_relay_evidence(
    identity: WorkflowIdentity,
) -> None:
    original = WorkflowConformanceFixture()
    original.submit(identity, "fingerprint-a")
    original.commit_owner_record(identity)
    original.apply_control_event(identity, ControlEvent("event-1", 1))
    checkpoint = original.recovery_record(identity)

    restarted = WorkflowConformanceFixture()
    restored = restarted.recover_after_restart(identity, "fingerprint-a", checkpoint)

    assert restored.stage == _PROPAGATED
    assert restored.duplicate is True
    assert restarted.effect_count(identity) == 0

    incomplete = replace(checkpoint, relay_checkpoint_present=False)
    lost = WorkflowConformanceFixture().recover_after_restart(
        identity,
        "fingerprint-a",
        incomplete,
    )
    assert lost.stage == _UNKNOWN
    assert lost.action_gate_open is False


def test_restart_preserves_an_unresolved_gap_and_stale_snapshot_gate(
    identity: WorkflowIdentity,
) -> None:
    original = WorkflowConformanceFixture()
    original.submit(identity, "fingerprint-a")
    original.commit_owner_record(identity)
    original.apply_control_event(identity, ControlEvent("event-10", 10))
    original.reconcile_snapshot(
        identity,
        "world-state-hash-v10",
        sequence=10,
    )
    original.apply_control_event(identity, ControlEvent("event-12", 12))
    stale_snapshot = original.reconcile_snapshot(
        identity,
        "world-state-hash-v10-rechecked",
        sequence=10,
    )
    checkpoint = original.recovery_record(identity)

    assert stale_snapshot.reconciliation_required is True
    restarted = WorkflowConformanceFixture()
    restored = restarted.recover_after_restart(identity, "fingerprint-a", checkpoint)

    assert restored.reconciliation_required is True
    assert restored.action_gate_open is False
    with pytest.raises(InsufficientEvidence, match="propagation must converge"):
        restarted.mark_execution_safe(identity)


def test_execution_safe_requires_a_snapshot_at_the_latest_applied_sequence(
    identity: WorkflowIdentity,
) -> None:
    fixture = WorkflowConformanceFixture()
    fixture.submit(identity, "fingerprint-a")
    fixture.commit_owner_record(identity)
    fixture.apply_control_event(identity, ControlEvent("event-10", 10))
    fixture.reconcile_snapshot(identity, "world-state-hash-v10", sequence=10)
    fixture.apply_control_event(identity, ControlEvent("event-11", 11))

    with pytest.raises(InsufficientEvidence, match="current authoritative snapshot"):
        fixture.mark_execution_safe(identity)

    fixture.reconcile_snapshot(identity, "world-state-hash-v11", sequence=11)
    assert fixture.mark_execution_safe(identity).action_gate_open is True
