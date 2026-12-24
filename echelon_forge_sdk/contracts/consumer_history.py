"""Detached traversal of one owner-validated recorded Experiment trace.

These portable values expose recorded reference identities, not snapshot state,
World time, execution events, privileges, or a streaming/retention service.
Only the selected EF owner provides source validation. Local cursors index
already detached immutable rows; they are neither resume nor access tokens.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_evidence import RecordedTraceSelection, _sha256, _text
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection


TRACE_HISTORY_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.REPLAY_OFFLINE, "echelon_forge.experiment.recorded_trace_history", "1",
)


class RecordedHistoryKind(str, Enum):
    SNAPSHOT_REFERENCES = "snapshot_references"
    TRANSITION_RECORDS = "transition_records"


class RecordedHistoryErrorCode(str, Enum):
    INVALID_QUERY = "invalid_query"
    WRONG_CURSOR_SCOPE = "wrong_cursor_scope"
    OUTSIDE_RECORDED_RANGE = "outside_recorded_range"
    INCOMPATIBLE_SOURCE = "incompatible_source"


class RecordedHistoryError(ValueError):
    """Local detached-query refusal; not a runtime or owner operation result."""

    def __init__(self, code: RecordedHistoryErrorCode):
        if type(code) is not RecordedHistoryErrorCode:
            raise TypeError("expected RecordedHistoryErrorCode")
        self.code = code
        super().__init__(code.value)


def _step(value: int) -> None:
    if type(value) is not int or value < 0:
        raise ValueError("recorded step must be a nonnegative integer")


def _limit(value: int) -> None:
    if type(value) is not int or value < 1:
        raise RecordedHistoryError(RecordedHistoryErrorCode.INVALID_QUERY)


@dataclass(frozen=True)
class RecordedStepSpan:
    """Contiguous records in this selected manifest, not global history coverage.

    The owner refuses broken chains. Outside this half-open span there are
    no records *in this selection*, not proof of absence or missing runtime
    events. An empty span is valid; its exclusive end is an exhausted cursor.
    """

    first_step: int
    end_step_exclusive: int

    def __post_init__(self) -> None:
        _step(self.first_step)
        _step(self.end_step_exclusive)
        if self.end_step_exclusive < self.first_step:
            raise ValueError("reversed recorded span")

    def require_cursor_step(self, step: int) -> None:
        if type(step) is not int or step < 0:
            raise RecordedHistoryError(RecordedHistoryErrorCode.INVALID_QUERY)
        if not self.first_step <= step <= self.end_step_exclusive:
            raise RecordedHistoryError(RecordedHistoryErrorCode.OUTSIDE_RECORDED_RANGE)


@dataclass(frozen=True)
class RecordedSnapshotReferenceRow:
    step: int
    snapshot_digest: str

    def __post_init__(self) -> None:
        _step(self.step)
        _sha256(self.snapshot_digest, "snapshot_digest")


@dataclass(frozen=True)
class RecordedTransitionReferenceRow:
    """Reference to one recorded transition; not general event/action data."""

    step: int
    transition_digest: str
    source_snapshot_digest: str
    target_snapshot_digest: str
    declared_terminated: bool
    observation_provenance: str

    def __post_init__(self) -> None:
        _step(self.step)
        for name in ("transition_digest", "source_snapshot_digest", "target_snapshot_digest"):
            _sha256(getattr(self, name), name)
        if type(self.declared_terminated) is not bool:
            raise ValueError("declared_terminated must be bool")
        _text(self.observation_provenance, "observation_provenance")


@dataclass(frozen=True)
class RecordedHistoryCursor:
    """Exact source/manifest/branch and view-bound local position."""

    selection: RecordedTraceSelection
    kind: RecordedHistoryKind
    next_step: int

    def __post_init__(self) -> None:
        if type(self.selection) is not RecordedTraceSelection or type(self.kind) is not RecordedHistoryKind:
            raise ValueError("recorded history cursor requires exact selection and kind")
        _step(self.next_step)


@dataclass(frozen=True)
class RecordedHistoryPage:
    selection: RecordedTraceSelection
    kind: RecordedHistoryKind
    span: RecordedStepSpan
    start_step: int
    rows: tuple[RecordedSnapshotReferenceRow | RecordedTransitionReferenceRow, ...]
    next_cursor: RecordedHistoryCursor | None

    def __post_init__(self) -> None:
        if type(self.selection) is not RecordedTraceSelection or type(self.kind) is not RecordedHistoryKind:
            raise TypeError("expected exact recorded history selection and kind")
        if type(self.span) is not RecordedStepSpan:
            raise TypeError("expected recorded step span")
        _step(self.start_step)
        row_type = RecordedSnapshotReferenceRow if self.kind is RecordedHistoryKind.SNAPSHOT_REFERENCES else RecordedTransitionReferenceRow
        if type(self.rows) is not tuple or any(type(row) is not row_type for row in self.rows):
            raise TypeError("expected immutable typed recorded rows")
        if self.next_cursor is not None and type(self.next_cursor) is not RecordedHistoryCursor:
            raise TypeError("expected recorded history cursor")
        self.span.require_cursor_step(self.start_step)
        end = self.start_step + len(self.rows)
        if end > self.span.end_step_exclusive or any(
            row.step != self.start_step + index for index, row in enumerate(self.rows)
        ):
            raise ValueError("recorded page rows do not match span and position")
        expected = (RecordedHistoryCursor(self.selection, self.kind, end)
                    if end < self.span.end_step_exclusive else None)
        if self.next_cursor != expected or (not self.rows and expected is not None):
            raise ValueError("recorded page continuation does not match rows")


@dataclass(frozen=True)
class RecordedTraceHistory:
    """Detached immutable selected branch, with no live source/session access.

    The owner validates reachability, transition chain and exact manifest pins
    before producing these rows. This local query surface checks its own value
    shape/index only; arbitrary caller-constructed values never attest origin.
    """

    selection: RecordedTraceSelection
    session_digest: str
    policy_ref: str
    evidence_label: str
    branch_label: str
    parent_branch_digest: str | None
    branch_depth: int
    origin_step: int
    origin_snapshot_digest: str
    transitions: tuple[RecordedTransitionReferenceRow, ...]

    def __post_init__(self) -> None:
        if type(self.selection) is not RecordedTraceSelection:
            raise TypeError("expected RecordedTraceSelection")
        _sha256(self.session_digest, "session_digest")
        _text(self.policy_ref, "policy_ref")
        _text(self.evidence_label, "evidence_label")
        _text(self.branch_label, "branch_label")
        if self.parent_branch_digest is not None:
            _sha256(self.parent_branch_digest, "parent_branch_digest")
        _step(self.branch_depth)
        _step(self.origin_step)
        _sha256(self.origin_snapshot_digest, "origin_snapshot_digest")
        if type(self.transitions) is not tuple or any(
            type(row) is not RecordedTransitionReferenceRow or row.step != self.origin_step + index
            for index, row in enumerate(self.transitions)
        ):
            raise ValueError("expected contiguous immutable recorded transition references")
        # Keep locally constructed detached values internally consistent as
        # well; this is shape validation, not evidence of owner authenticity.
        current = self.origin_snapshot_digest
        for row in self.transitions:
            if row.source_snapshot_digest != current:
                raise ValueError("recorded transition source does not match preceding snapshot reference")
            current = row.target_snapshot_digest

    def span(self, kind: RecordedHistoryKind) -> RecordedStepSpan:
        if type(kind) is not RecordedHistoryKind:
            raise RecordedHistoryError(RecordedHistoryErrorCode.INVALID_QUERY)
        count = len(self.transitions) + (1 if kind is RecordedHistoryKind.SNAPSHOT_REFERENCES else 0)
        return RecordedStepSpan(self.origin_step, self.origin_step + count)

    def cursor_at(self, kind: RecordedHistoryKind, step: int) -> RecordedHistoryCursor:
        """Seek only within this view's recorded span, or its exhausted end."""
        self.span(kind).require_cursor_step(step)
        return RecordedHistoryCursor(self.selection, kind, step)

    def _snapshot_at(self, step: int) -> RecordedSnapshotReferenceRow:
        offset = step - self.origin_step
        return RecordedSnapshotReferenceRow(
            step, self.origin_snapshot_digest if offset == 0 else self.transitions[offset - 1].target_snapshot_digest,
        )

    def page(
        self, kind: RecordedHistoryKind, *, limit: int, cursor: RecordedHistoryCursor | None = None,
    ) -> RecordedHistoryPage:
        """Return at most limit local rows; no transport pagination implied."""
        _limit(limit)
        span = self.span(kind)
        if cursor is None:
            start = span.first_step
        else:
            if (type(cursor) is not RecordedHistoryCursor or cursor.selection != self.selection or cursor.kind is not kind):
                raise RecordedHistoryError(RecordedHistoryErrorCode.WRONG_CURSOR_SCOPE)
            start = cursor.next_step
        span.require_cursor_step(start)
        end = min(start + limit, span.end_step_exclusive)
        if kind is RecordedHistoryKind.SNAPSHOT_REFERENCES:
            rows = tuple(self._snapshot_at(step) for step in range(start, end))
        else:
            rows = self.transitions[start - self.origin_step:end - self.origin_step]
        next_cursor = self.cursor_at(kind, end) if end < span.end_step_exclusive else None
        return RecordedHistoryPage(self.selection, kind, span, start, rows, next_cursor)


@dataclass(frozen=True)
class RecordedComparisonCursor:
    """Ordered exact left/right selections and shared snapshot step."""

    left: RecordedTraceSelection
    right: RecordedTraceSelection
    next_step: int

    def __post_init__(self) -> None:
        if type(self.left) is not RecordedTraceSelection or type(self.right) is not RecordedTraceSelection:
            raise ValueError("comparison cursor requires exact left and right selections")
        _step(self.next_step)


@dataclass(frozen=True)
class RecordedSnapshotReferenceComparisonRow:
    """Two recorded refs at the same recorded step, not state equality."""

    step: int
    left_snapshot_digest: str
    right_snapshot_digest: str

    def __post_init__(self) -> None:
        _step(self.step)
        _sha256(self.left_snapshot_digest, "left_snapshot_digest")
        _sha256(self.right_snapshot_digest, "right_snapshot_digest")

    @property
    def same_reference(self) -> bool:
        return self.left_snapshot_digest == self.right_snapshot_digest


@dataclass(frozen=True)
class RecordedSnapshotComparisonPage:
    left: RecordedTraceSelection
    right: RecordedTraceSelection
    left_span: RecordedStepSpan
    right_span: RecordedStepSpan
    shared_span: RecordedStepSpan | None
    start_step: int | None
    rows: tuple[RecordedSnapshotReferenceComparisonRow, ...]
    next_cursor: RecordedComparisonCursor | None

    def __post_init__(self) -> None:
        if type(self.left) is not RecordedTraceSelection or type(self.right) is not RecordedTraceSelection:
            raise TypeError("expected exact left and right recorded selections")
        if type(self.left_span) is not RecordedStepSpan or type(self.right_span) is not RecordedStepSpan:
            raise TypeError("expected exact recorded spans")
        if self.shared_span is not None and type(self.shared_span) is not RecordedStepSpan:
            raise TypeError("expected shared recorded span")
        if self.start_step is not None:
            _step(self.start_step)
        if type(self.rows) is not tuple or any(type(row) is not RecordedSnapshotReferenceComparisonRow for row in self.rows):
            raise TypeError("expected immutable comparison rows")
        if self.next_cursor is not None and type(self.next_cursor) is not RecordedComparisonCursor:
            raise TypeError("expected recorded comparison cursor")
        first = max(self.left_span.first_step, self.right_span.first_step)
        stop = min(self.left_span.end_step_exclusive, self.right_span.end_step_exclusive)
        expected_span = RecordedStepSpan(first, stop) if first < stop else None
        if self.shared_span != expected_span:
            raise ValueError("comparison overlap does not match selected spans")
        if expected_span is None:
            if self.start_step is not None or self.rows or self.next_cursor is not None:
                raise ValueError("comparison without overlap has no rows or cursor")
            return
        if self.start_step is None:
            raise ValueError("comparison overlap requires position")
        expected_span.require_cursor_step(self.start_step)
        end = self.start_step + len(self.rows)
        if end > stop or any(row.step != self.start_step + index for index, row in enumerate(self.rows)):
            raise ValueError("comparison rows do not match shared span and position")
        expected = RecordedComparisonCursor(self.left, self.right, end) if end < stop else None
        if self.next_cursor != expected or (not self.rows and expected is not None):
            raise ValueError("comparison continuation does not match rows")


def compare_recorded_snapshot_references(
    left: RecordedTraceHistory, right: RecordedTraceHistory, *, limit: int,
    cursor: RecordedComparisonCursor | None = None,
) -> RecordedSnapshotComparisonPage:
    """Align recorded snapshot identities only within one exact manifest.

    Missing overlap is a distinct empty result; steps outside either selected
    branch's recorded extent are not filled or inferred. No inter-run semantic
    comparability or executable replay is claimed.
    """
    _limit(limit)
    if type(left) is not RecordedTraceHistory or type(right) is not RecordedTraceHistory:
        raise RecordedHistoryError(RecordedHistoryErrorCode.INVALID_QUERY)
    a, b = left.selection, right.selection
    if (
        (a.source_ref, a.manifest_sha256, a.manifest_digest) != (b.source_ref, b.manifest_sha256, b.manifest_digest)
        or left.session_digest != right.session_digest or left.policy_ref != right.policy_ref
        or left.evidence_label != right.evidence_label
    ):
        raise RecordedHistoryError(RecordedHistoryErrorCode.INCOMPATIBLE_SOURCE)
    if cursor is not None and (type(cursor) is not RecordedComparisonCursor or cursor.left != a or cursor.right != b):
        raise RecordedHistoryError(RecordedHistoryErrorCode.WRONG_CURSOR_SCOPE)
    left_span = left.span(RecordedHistoryKind.SNAPSHOT_REFERENCES)
    right_span = right.span(RecordedHistoryKind.SNAPSHOT_REFERENCES)
    first = max(left_span.first_step, right_span.first_step)
    stop = min(left_span.end_step_exclusive, right_span.end_step_exclusive)
    if first >= stop:
        if cursor is not None:
            raise RecordedHistoryError(RecordedHistoryErrorCode.OUTSIDE_RECORDED_RANGE)
        return RecordedSnapshotComparisonPage(a, b, left_span, right_span, None, None, (), None)
    shared = RecordedStepSpan(first, stop)
    start = first if cursor is None else cursor.next_step
    shared.require_cursor_step(start)
    end = min(start + limit, stop)
    rows = tuple(RecordedSnapshotReferenceComparisonRow(
        step, left._snapshot_at(step).snapshot_digest, right._snapshot_at(step).snapshot_digest,
    ) for step in range(start, end))
    next_cursor = RecordedComparisonCursor(a, b, end) if end < stop else None
    return RecordedSnapshotComparisonPage(a, b, left_span, right_span, shared, start, rows, next_cursor)
