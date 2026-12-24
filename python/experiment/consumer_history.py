"""Owner-backed detached traversal of preselected immutable trace history."""
from __future__ import annotations

from pathlib import Path

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_evidence import RecordedTraceSelection
from echelon_forge_sdk.contracts.consumer_history import (
    TRACE_HISTORY_SERVICE,
    RecordedTraceHistory,
    RecordedTransitionReferenceRow,
)
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason, ConsumerServiceSelection
from python.experiment.consumer_evidence import _load_selected_trace
from python.experiment.reference_session import REFERENCE_BACKEND


class RecordedTraceHistoryConsumerService:
    """Read one selected reference-evidence branch, not general World history.

    The existing trace gate validates raw/semantic/branch identities and actual
    owner document rules on each read. Only reference backend's declared toy or
    synthetic records are admitted here. Declaration labels are not attestation
    of how the file was produced. Return solely detached reference rows; local
    pagination happens after reading this whole selected branch, never an owner
    cursor, stream, retention lease, playback, or execution handle.
    """

    def __init__(
        self, selection: RecordedTraceSelection, *, manifest_path: Path, contract: ConsumerServiceSelection,
    ) -> None:
        if type(contract) is not ConsumerServiceSelection or contract != TRACE_HISTORY_SERVICE:
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        if type(selection) is not RecordedTraceSelection:
            raise TypeError("expected RecordedTraceSelection")
        self._source: tuple[RecordedTraceSelection, Path] | None = (selection, Path(manifest_path).absolute())

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return TRACE_HISTORY_SERVICE.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return TRACE_HISTORY_SERVICE.contract_ref

    @property
    def contract_version(self) -> str:
        return TRACE_HISTORY_SERVICE.contract_version

    @property
    def closed(self) -> bool:
        return self._source is None

    def read(self) -> RecordedTraceHistory:
        source = self._source
        if source is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        selection, path = source
        manifest, trace, _ = _load_selected_trace(selection, path)
        if manifest.session.backend != REFERENCE_BACKEND or manifest.session.evidence_label not in ("toy", "synthetic"):
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "reference trace history profile required")
        return RecordedTraceHistory(
            selection=selection, session_digest=manifest.session.digest, policy_ref=manifest.policy_ref,
            evidence_label=manifest.session.evidence_label, branch_label=trace.branch.label,
            parent_branch_digest=trace.branch.parent_digest, branch_depth=trace.branch.depth,
            origin_step=trace.branch.origin_step,
            origin_snapshot_digest=trace.branch.origin_snapshot_digest,
            transitions=tuple(RecordedTransitionReferenceRow(
                step=item.step, transition_digest=item.digest,
                source_snapshot_digest=item.source_snapshot_digest, target_snapshot_digest=item.target_snapshot_digest,
                declared_terminated=item.terminated, observation_provenance=item.observation_provenance,
            ) for item in trace.transitions),
        )

    def close(self) -> None:
        self._source = None
