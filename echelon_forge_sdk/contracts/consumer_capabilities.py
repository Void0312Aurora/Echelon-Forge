"""Consumer target inventory and the exact maintained detached-read capability.

The inventory describes accountable target scope, not a Host advertisement,
provider registry, session grant, or a runtime feature probe. Qualification
applies only to the cited bounded evidence. Missing owner capabilities remain
held and cannot be turned into successful operations by selecting a family.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from echelon_forge_sdk.contracts.runtime_identity_projection import (
  RuntimeIdentityProjectionError,
  RuntimeIdentityReadContract,
  negotiate_runtime_identity_read_contract,
  runtime_identity_read_contract,
)


class ConsumerCapabilityFamily(str, Enum):
  """Stable concern names for the full Consumer SDK target envelope."""

  PLATFORM_DISCOVERY = "platform_discovery"
  SESSION_LIFECYCLE = "session_lifecycle"
  WORLD_AUTHORING = "world_authoring"
  WORLD_ENTITY_ACCESS = "world_entity_access"
  ENVIRONMENT = "environment"
  DYNAMICS_TIME = "dynamics_time"
  INFORMATION_VIEWS = "information_views"
  AGENCY_POLICY_TASKING = "agency_policy_tasking"
  RESOURCES_CONTENT = "resources_content"
  SNAPSHOT_EVENTS_STREAMING = "snapshot_events_streaming"
  STATE_TRANSFER = "state_transfer"
  REPLAY_OFFLINE = "replay_offline"
  EXPERIMENT_RESEARCH = "experiment_research"
  BATCH_LEARNING = "batch_learning"
  DIAGNOSTICS_EVIDENCE = "diagnostics_evidence"
  ADMINISTRATION_SECURITY = "administration_security"
  EXTENSIBILITY_TOOLING = "extensibility_tooling"


class ConsumerDeploymentMode(str, Enum):
  """Target deployment modes, not a promise that a corresponding Host exists."""

  EMBEDDED = "embedded"
  REMOTE = "remote"
  OFFLINE = "offline"


class ConsumerCapabilityStatus(str, Enum):
  HELD = "held"
  QUALIFIED = "qualified"


class ConsumerCapabilityRefusalCode(str, Enum):
  UNKNOWN_FAMILY = "unknown_family"
  UNKNOWN_MODE = "unknown_mode"
  HELD_SCOPE = "held_scope"
  UNSUPPORTED_OPERATION = "unsupported_operation"
  UNSUPPORTED_MODE = "unsupported_mode"
  INCOMPATIBLE_CONTRACT = "incompatible_contract"


class ConsumerCapabilityRefusal(ValueError):
  """A requested contract selection was not established; never an owner result."""

  def __init__(self, code: ConsumerCapabilityRefusalCode, detail: str):
    self.code = code
    super().__init__(detail)


@dataclass(frozen=True)
class ConsumerCapabilityEvidence:
  """Bounded source/contract qualification, not an active capability grant.

  A value-only distribution or a pre-deployment interoperability candidate
  has no deployment mode; neither is a qualified Host. Evidence names maintained
  checks, not a live test result or
  a certificate for other builds/releases.
  """

  scope: str
  mode: ConsumerDeploymentMode | None
  evidence_references: tuple[str, ...]
  limitations: str
  status: ConsumerCapabilityStatus = ConsumerCapabilityStatus.QUALIFIED


@dataclass(frozen=True)
class ConsumerCapabilityFamilyInventory:
  """Full target responsibility and explicit remaining owner dependencies."""

  family: ConsumerCapabilityFamily
  target_scope: str
  owner_references: tuple[str, ...]
  prerequisites: tuple[str, ...]
  held_reason: str
  qualified_slices: tuple[ConsumerCapabilityEvidence, ...] = ()
  status: ConsumerCapabilityStatus = ConsumerCapabilityStatus.HELD


RUNTIME_IDENTITY_READ_OPERATION = "runtime_identity_read"


@dataclass(frozen=True)
class DetachedIdentityCapability:
  """Source-level availability of the existing local passive reader contract."""

  family: ConsumerCapabilityFamily
  operation: str
  mode: ConsumerDeploymentMode
  contract: RuntimeIdentityReadContract


def detached_identity_capability() -> DetachedIdentityCapability:
  """Describe the one exact negotiated reader without inspecting an artifact."""
  return DetachedIdentityCapability(
    ConsumerCapabilityFamily.REPLAY_OFFLINE,
    RUNTIME_IDENTITY_READ_OPERATION,
    ConsumerDeploymentMode.OFFLINE,
    runtime_identity_read_contract(),
  )


_DETACHED_PREFLIGHT = ConsumerCapabilityEvidence(
  scope="Explicit local detached identity kind, schema and digest-profile preflight.",
  mode=ConsumerDeploymentMode.OFFLINE,
  evidence_references=(
    "tests/architecture/runtime_contracts/test_runtime_identity_projection.py",
    "tests/architecture/runtime_contracts/test_runtime_identity_offline_consumer.py",
  ),
  limitations="Source-based format selection only, not endpoint discovery or live admission.",
)
_DETACHED_READ = ConsumerCapabilityEvidence(
  scope="Independent expected identity selection, exact local pair verification and byte handoff.",
  mode=ConsumerDeploymentMode.OFFLINE,
  evidence_references=(
    "tests/architecture/runtime_contracts/test_runtime_identity_offline_consumer.py",
    "tests/architecture/runtime_contracts/test_runtime_identity_artifacts.py",
  ),
  limitations=(
    "Local detached maintenance artifact only; no recorded state/event history, executable replay, "
    "live truth, authenticity, path confinement, concurrency or installed SDK guarantee."
  ),
)
_NATIVE_VALUE_DISTRIBUTION = ConsumerCapabilityEvidence(
  scope="Existing v1 identity value shapes, standalone source-built C++20 static package, exact "
        "installed inventory, version refusal and relocated native consumer.",
  mode=None,
  evidence_references=(
    "tests/architecture/build_system/runtime_contracts_distribution_probe.py",
    "src/tests/test_runtime_identity_contracts.cpp",
  ),
  limitations="Value-only distribution; not live identity issuance, Host access or cross-release ABI.",
)


_SELECTED_LOCAL_WORLD_READ = ConsumerCapabilityEvidence(
  scope="Selected ordinary-room World read, runtime.ordinary_room_temperature 1.0, actual "
        "native owner identity/current publication and optional exact result; local adapter close.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=(
    "tests/runtime/bindings/test_consumer_room_service.py",
    "tests/runtime/bindings/test_runtime_public_owner_identity.py",
    "tests/runtime/bindings/test_room_temperature_policy_observation.py",
  ),
  limitations=(
    "Trusted local caller-serialized owner access, historical immutable readout only; no Host "
    "session/lease, authorization, general World query, agent view, concurrency or remote support."
  ),
)


_SELECTED_LOCAL_HOST_SESSIONS = ConsumerCapabilityEvidence(
  scope="Trusted local exact selected read Host, attach-only connection, independent session "
        "and reader close across two actual ordinary-room and neutral-record providers in one Host.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=(
    "tests/runtime/bindings/test_embedded_consumer_host.py",
    "tests/runtime/bindings/test_embedded_consumer_client.py",
    "tests/runtime/bindings/test_multi_service_consumer_host.py",
    "tests/architecture/runtime_contracts/test_consumer_client_transport.py",
  ),
  limitations=(
    "Caller-serialized prebound multi-service Host with one exact service per session, no dynamic registry/discovery, principal "
    "authorization, world lease, control, concurrent access, remote transport or operation ledger."
  ),
)


_SELECTED_LOCAL_RECORD_READ = ConsumerCapabilityEvidence(
  scope="Selected actual neutral record, echelon_forge.neutral_text_record 1, exact admitted "
        "resource/member, fixed record revision and World state/attachment, detached readout.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=(
    "tests/runtime/bindings/test_consumer_record_service.py",
    "tests/runtime/bindings/test_embedded_consumer_client.py",
  ),
  limitations=(
    "Trusted caller-serialized local record selection only; caller-recorded text is not World "
    "truth or role-visible Information admission, no automatic refresh, write or state transfer."
  ),
)


_LOCAL_SELECTION_INVENTORY = ConsumerCapabilityEvidence(
  scope="Exact prebound local Host selector inventory and connection-scoped discovery/refusal.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=(
    "tests/runtime/bindings/test_consumer_read_operations.py",
    "tests/architecture/runtime_contracts/test_consumer_client_transport.py",
  ),
  limitations=(
    "Trusted caller-serialized inventory only; no Host search, owner liveness, discovery across providers, "
    "admission, authentication, dynamic registration or remote transport."
  ),
)
_SELECTED_LOCAL_READ_ATTEMPTS = ConsumerCapabilityEvidence(
  scope="Opt-in bounded local selected read attempts: prepare, execute, retained status, duplicate refusal "
        "to re-execute and cancellation before invocation.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=(
    "tests/architecture/runtime_contracts/test_consumer_read_operations_contract.py",
    "tests/runtime/bindings/test_consumer_read_operations.py",
  ),
  limitations=(
    "Caller-serialized session-local read bookkeeping; no authoritative Runtime operation admission/outcome, "
    "durable status, async dispatch, global quota, mutation cancellation or lease."
  ),
)
_SELECTED_INLINE_AUTHORING = ConsumerCapabilityEvidence(
  scope="ef.scenario.inline_compiled_inspection 1: independently pinned inline source and actual "
        "ScenarioCompiler detached inspection with semantic digest and diagnostics.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=(
    "tests/architecture/runtime_contracts/test_consumer_authoring_resources.py",
    "tests/runtime/bindings/test_selected_authoring_resource_services.py",
  ),
  limitations=(
    "Trusted caller-serialized selected inline compile; no imports/groups, dependency or asset closure, "
    "World generation/materialization, write or execution authority."
  ),
)
_SELECTED_STATIC_WORLD_MATERIALIZATION = ConsumerCapabilityEvidence(
  scope="ef.scenario.selected_static_world_materialization 1: actual pinned compiler-to-fresh Native World static "
        "setup with independently verified selected rectangular geometry readback.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_prebound_prefab_consumer_authoring.py",
                       "tests/architecture/runtime_contracts/test_consumer_authoring_resources.py"),
  limitations=("Trusted caller-serialized EF assembly, optional maintained NumPy materializer, exact inline/prefab pins "
               "and independent product pin; static empty flat landscape only, no external assets, general spatial query, "
               "full settings/layer closure, generic W4/U3-W closure, arbitrary Host operation or portable state."),
)
_SELECTED_PRESENTATION_RESOURCE = ConsumerCapabilityEvidence(
  scope="ef.presentation-resource.v1.selected_read 1: exact descriptor and payload pins, actual "
        "Content owner verification and detached bytes and declared metadata.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=(
    "tests/architecture/runtime_contracts/test_consumer_authoring_resources.py",
    "tests/runtime/bindings/test_selected_authoring_resource_services.py",
  ),
  limitations=(
    "Trusted caller-serialized static prebound presentation resource read; no registry, authorization/rights, "
    "cache, streaming, resource publication or general acquisition."
  ),
)
_SDK_PRESENTATION_RESOURCE_FILES = ConsumerCapabilityEvidence(
  scope="Independent SDK-only selected presentation resource descriptor and content files using the Content v1 codec.",
  mode=ConsumerDeploymentMode.OFFLINE,
  evidence_references=("tests/content/test_presentation_resource_authoring.py",
                       "tests/runtime/bindings/installed_consumer_owner_probe.py"),
  limitations=("Explicit independent raw descriptor/body pins and positive local byte budgets; no locator, trust "
               "bootstrap, format/rendering validation, rights, cache, publication or general resource acquisition."),
)
_SELECTED_INPUT_LOCK = ConsumerCapabilityEvidence(
  scope="echelon_forge.experiment.input_lock_artifacts 1: actual InputLock pair owner validation, "
        "independent projection/native raw pins and detached declared status.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/experiment/test_consumer_evidence.py", "python/experiment/input_lock_artifacts.py"),
  limitations=(
    "Trusted caller-serialized selected local artifact read, not execution, durable job/receipt issuance, "
    "authorization, concurrent filesystem transaction or reproducibility guarantee."
  ),
)
_SELECTED_RECORDED_TRACE = ConsumerCapabilityEvidence(
  scope="echelon_forge.experiment.recorded_trace_manifest 1: exact owner-validated recorded manifest "
        "and explicit branch reference endpoints and count from maintained reference evidence.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/experiment/test_consumer_evidence.py", "python/experiment/trace.py"),
  limitations=(
    "Trusted caller-serialized selected recorded manifest; original evidence label retained, no live state, "
    "historical snapshot/stream, visibility admission, production execution, playback or restoration."
  ),
)



_BOUNDED_INPUT_LOCK = ConsumerCapabilityEvidence(
  scope="echelon_forge.experiment.input_lock_artifacts 2: independent exact raw pins and sizes, "
        "per-artifact budgets and actual canonical owner validation of one captured pair.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/experiment/test_consumer_evidence.py", "tests/runtime/bindings/installed_consumer_owner_probe.py"),
  limitations="Trusted caller-serialized bounded local files, no durable job, execution, receipt, authorization or atomic pair publication.",
)
_BOUNDED_RECORDED_TRACE = ConsumerCapabilityEvidence(
  scope="echelon_forge.experiment.recorded_trace_manifest 2: selected exact size and raw/semantic pins "
        "with actual owner interpretation of captured manifest bytes.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/experiment/test_consumer_evidence.py", "tests/runtime/bindings/installed_consumer_owner_probe.py"),
  limitations="Trusted caller-serialized bounded local file, declared branch references only, no playback, live history or execution.",
)
_SDK_EXPERIMENT_EVIDENCE_FILES = ConsumerCapabilityEvidence(
  scope="SDK-only exact bounded InputLock and recorded trace file-byte reopening from independent pins.",
  mode=ConsumerDeploymentMode.OFFLINE,
  evidence_references=("tests/experiment/test_consumer_evidence.py", "tests/runtime/bindings/installed_consumer_owner_probe.py"),
  limitations="Raw byte verification only, no Experiment owner admission, semantic branch validation, trust, execution or replay.",
)
_ACKNOWLEDGED_RECORD_DELIVERY = ConsumerCapabilityEvidence(
  scope="ef.neutral_record.commit_delivery 1: selected actual byte-bounded journal, "
        "one-pending-page acknowledged direct pull, retained gap and explicit resume.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_consumer_record_history.py", "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations="Trusted caller-serialized selected actual owner, one local pending page; no durable acknowledgment, push, Remote, "
              "general Native event barrier or cross-owner concurrent authority.",
)

_DURABLE_LOCAL_READ_METADATA = ConsumerCapabilityEvidence(
  scope="Opt-in durable selected local read-attempt metadata with exact journal identity and recovery.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=(
    "tests/architecture/runtime_contracts/test_consumer_read_journal_contract.py",
    "tests/runtime/bindings/test_consumer_read_journal.py",
  ),
  limitations=(
    "Trusted caller-serialized local SQLite journal, metadata only; no retained read payload, authority, "
    "mutation, concurrent access, distributed operations, authentication or power-loss guarantee."
  ),
)
_PREBOUND_PREFAB_AUTHORING = ConsumerCapabilityEvidence(
  scope="ef.scenario.prebound_prefab_compiled_inspection 1: independently pinned source and "
        "top-level prefab closure through the actual ScenarioCompiler.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=(
    "tests/architecture/runtime_contracts/test_consumer_prebound_authoring.py",
    "tests/runtime/bindings/test_prebound_prefab_consumer_authoring.py",
  ),
  limitations=(
    "Trusted caller-serialized exact preselected top-level prefab imports only; no general resource "
    "dependency closure, groups, nested imports, generation, materialization, write or execution authority."
  ),
)
_SELECTED_RECORDED_TRACE_HISTORY = ConsumerCapabilityEvidence(
  scope="echelon_forge.experiment.recorded_trace_history 1: selected branch transition and snapshot "
        "reference paging, seeking and comparison through actual validated recorded evidence.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/experiment/test_consumer_history.py", "python/experiment/trace.py"),
  limitations=(
    "Trusted caller-serialized detached local history references; no snapshot state, raw action, live "
    "stream, restore, executable replay, authorization or transport."
  ),
)
_NATIVE_C_VALUE_CANDIDATE = ConsumerCapabilityEvidence(
  scope="Opt-in versioned standalone shared C11 detached identity value API candidate with "
        "relocated installed C and ctypes consumers.",
  mode=None,
  evidence_references=(
    "tests/architecture/build_system/runtime_contracts_distribution_probe.py",
    "native/runtime_contracts/consumer/identity_c.c",
  ),
  limitations="Same-build value-only candidate; not a frozen cross-release ABI, wire format or live owner API.",
)

_SELECTED_STATIC_ENVIRONMENT_PROJECTION = ConsumerCapabilityEvidence(
  scope="ef.environment_substrate.world_zone_projection_inspection 1: actual selected authored "
        "local-frame manifest and independently pinned projection setup product.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=(
    "tests/scenario/test_consumer_environment_projection.py",
    "python/scenario/environment_substrate/projection_setup.py",
  ),
  limitations=(
    "Trusted caller-serialized static rectangle surface projection; no map generation, geometry provider, "
    "GIS, materialization, physical environment facts or dynamic sampling."
  ),
)

_SCOPED_LOCAL_HOST_ACCESS = ConsumerCapabilityEvidence(
  scope="Exact prebound same-contract owner scope and access identities, independent selected local attachments and revocation.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=(
    "tests/runtime/bindings/test_scoped_consumer_host.py",
    "tests/architecture/runtime_contracts/test_consumer_host_contract.py",
    "tests/architecture/runtime_contracts/test_consumer_client_transport.py",
  ),
  limitations=(
    "Trusted caller-serialized and non-reentrant local selection; no principal admission, leases, "
    "concurrent access, World lifecycle or authoritative general operation status."
  ),
)
_SELECTED_LATEST_PUBLICATION = ConsumerCapabilityEvidence(
  scope="ef.runtime.ordinary_room_temperature.latest_publication 1: actual Native owner latest publication "
        "with exact source/epoch cursor, next, repeated index, gap and explicit refusal.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=(
    "tests/runtime/bindings/test_consumer_latest_publication.py",
    "tests/architecture/runtime_contracts/test_consumer_latest_publication_contract.py",
  ),
  limitations=(
    "Trusted caller-serialized selected latest pull only; no retained events, coherent general snapshots, "
    "delivery guarantees, subscription, replay, concurrency or remote stream."
  ),
)
_SELECTED_CHECKPOINT_METADATA = ConsumerCapabilityEvidence(
  scope="ef.neutral_record.checkpoint_evidence 1: actual owner-selected detached checkpoint metadata "
        "with independently pinned exact bytes and distinct historical and captured World identities.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=(
    "tests/runtime/bindings/test_consumer_checkpoint_evidence.py",
    "tests/architecture/runtime_contracts/test_consumer_checkpoint_contract.py",
    "python/simulation/neutral_record_transfer.py",
  ),
  limitations=(
    "Trusted caller-serialized passive metadata inspection; no private state bytes, restore handles, "
    "World state closure, state transfer, execution authority or general receipt."
  ),
)
_PRIVATE_PIPE_CANDIDATE = ConsumerCapabilityEvidence(
  scope="ef.consumer.selected_read.pipe.v1: exact selected resource private-pipe compatibility and "
        "actual independent SDK-only process to Content owner interoperation.",
  mode=None,
  evidence_references=(
    "tests/architecture/runtime_contracts/test_consumer_process_contract.py",
    "tests/runtime/bindings/test_consumer_process_owner.py",
    "tests/runtime/bindings/consumer_process_probe.py",
    "tests/runtime/bindings/installed_consumer_owner_probe.py",
  ),
  limitations=(
    "Trusted serialized caller-managed blocking binary pipes and one selected read; not a qualified "
    "Remote deployment, network/authentication/authorization, concurrency, retry, secure framing or "
    "cross-release wire compatibility."
  ),
)


_SELECTED_COMPLETION_STATUS = ConsumerCapabilityEvidence(
  scope="ef.runtime.ordinary_room_temperature.selected_completion_status 1: selected actual current Native completion status.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/architecture/runtime_contracts/test_consumer_completion_contract.py",
                       "tests/runtime/bindings/test_consumer_completion_status.py"),
  limitations=("Trusted caller-serialized selected successful current result only; no admission before effect, "
               "durable outcome, cancellation, recovery or general operation authority."),
)
_SAMPLED_PUBLICATION = ConsumerCapabilityEvidence(
  scope="ef.runtime.ordinary_room_temperature.sampled_publications 1: actual Native owner retention of explicitly sampled publications.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/architecture/runtime_contracts/test_consumer_sampled_publication_contract.py",
                       "tests/runtime/bindings/test_consumer_sampled_publication.py"),
  limitations=("Trusted caller-serialized bounded sampled pull with exact generation and cursor; no Native reliable events, "
               "atomic snapshot, asynchronous backpressure, durable replay or remote authority."),
)
_CHECKPOINT_ARTIFACT = ConsumerCapabilityEvidence(
  scope="Exact owner-published neutral record checkpoint metadata artifact, independently pinned and read offline.",
  mode=ConsumerDeploymentMode.OFFLINE,
  evidence_references=("tests/architecture/runtime_contracts/test_consumer_checkpoint_contract.py",
                       "tests/runtime/bindings/test_consumer_checkpoint_evidence.py"),
  limitations=("Detached metadata only, no authority, state bytes, durable power-loss acknowledgement, "
               "execution receipt or restore."),
)
_BINARY_TRANSPORT_CANDIDATE = ConsumerCapabilityEvidence(
  scope="ef.consumer.presentation_resource_read.binary_chunks.v1: bounded independent aggregate budget and exact pins.",
  mode=None,
  evidence_references=("tests/runtime/bindings/test_consumer_bulk_tls_owner.py",
                       "tests/runtime/bindings/consumer_process_probe.py",
                       "tests/runtime/bindings/installed_consumer_owner_probe.py"),
  limitations=("Selected resource only; no public incremental stream, generic bulk API, performance guarantee, "
               "or qualified Remote deployment."),
)
_TLS_ADMISSION_CANDIDATE = ConsumerCapabilityEvidence(
  scope="Selected resource on verified TLS 1.3 with independent leaf certificate and exact route before reader acquisition.",
  mode=None,
  evidence_references=("tests/runtime/bindings/test_consumer_bulk_tls_owner.py",
                       "python/simulation/consumer_process_tls.py"),
  limitations=("Trusted assembly provisions peer pins and exact route; not general principal admission, authorization, "
               "PKI lifecycle, quota/rate policy, deadlines or Remote Host."),
)


_ADMITTED_ROOM_STEP_STATUS = ConsumerCapabilityEvidence(
  scope="ef.runtime.ordinary_room_temperature.admitted_step_status 1: actual Native pre-effect request admission and retained terminal identity.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/architecture/runtime_contracts/test_consumer_completion_contract.py",
                       "tests/runtime/bindings/test_consumer_admitted_room_step.py"),
  limitations=("Trusted caller-serialized single selected Native step status and owner-only execution/cancel/release; "
               "no generic consumer effect grant, durable registry, concurrency or cross-process recovery."),
)
_RECORD_COMMIT_JOURNAL = ConsumerCapabilityEvidence(
  scope="ef.neutral_record.commit_journal 1: actual neutral record owner commit boundary with coherent snapshot cursor.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/architecture/runtime_contracts/test_consumer_record_journal_contract.py",
                       "tests/runtime/bindings/test_consumer_record_journal.py"),
  limitations=("Trusted caller-serialized one admitted record slot, 64 contiguous commits; not Native World snapshots, "
               "multi-owner barrier, durable log, push/ack or Remote streaming."),
)
_CHECKPOINT_TEXT_STATE_ARTIFACT = ConsumerCapabilityEvidence(
  scope="ef.neutral_record.checkpoint_text_state.v1: exact actual owner-published detached selected record text and metadata.",
  mode=ConsumerDeploymentMode.OFFLINE,
  evidence_references=("tests/architecture/runtime_contracts/test_consumer_checkpoint_contract.py",
                       "tests/runtime/bindings/test_consumer_checkpoint_evidence.py"),
  limitations=("Explicit inert selected record-owned state only; no private World state, native continuation, "
               "source authority or execution receipt."),
)
_CHECKPOINT_TEXT_STATE_IMPORT = ConsumerCapabilityEvidence(
  scope="Actual neutral record owner import of independently pinned checkpoint text into a separately admitted destination.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_consumer_checkpoint_evidence.py",
                       "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations=("Trusted caller-serialized actual empty selected destination and matching observed snapshot facts; "
               "ordinary WRITE, not World creation/restore, copied grant, complete Policy or execution equivalence."),
)
_SCOPED_TLS_PRINCIPAL_CANDIDATE = ConsumerCapabilityEvidence(
  scope="ef.consumer.selected_resource.scope.v1: verified certificate-principal exact Host scope admission, lease, revocation and read budget.",
  mode=None,
  evidence_references=("tests/runtime/bindings/test_consumer_scoped_tls.py",
                       "tests/runtime/bindings/consumer_process_probe.py",
                       "python/simulation/consumer_scoped_tls.py"),
  limitations=("Trusted fixed scoped selected Content read policy only; not general Remote Host, persistent or distributed "
               "principal policy, dynamic registry, request deadline, arbitrary RPC or cross-release wire qualification."),
)

_LOCAL_HOST_SESSION_CAPACITY = ConsumerCapabilityEvidence(
  scope="Actual selected local Host capacity admission before owner acquisition, with independent connection and scope accounting.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_consumer_scoped_tls.py",
                       "tests/runtime/bindings/test_consumer_process_owner.py",
                       "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations=("Trusted caller-serialized opt-in Host-wide and per-scope active-session quotas, local typed refusal and "
               "capacity release; no persistent lease, principal policy or concurrent/distributed admission guarantee."),
)

_LOCAL_HOST_LIFECYCLE_FENCE = ConsumerCapabilityEvidence(
  scope="Actual local Host overlapping-call refusal and bounded attachment lifetime before owner entry and result delivery.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_scoped_consumer_host.py", "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations="Trusted caller-serialized owner protocol; local fail-fast Host fence, opt-in monotonic lifetime and explicit reattach only, "
              "no cross-Host owner concurrency, authority lease, cancellation or distributed recovery.",
)
_TLS_EXCHANGE_DEADLINE_CANDIDATE = ConsumerCapabilityEvidence(
  scope="Actual selected TLS request deadline across complete framed resource exchanges, lock wait, and result verification.",
  mode=None,
  evidence_references=("tests/runtime/bindings/test_consumer_bulk_tls_owner.py",
                       "tests/runtime/bindings/test_consumer_scoped_tls.py",
                       "tests/runtime/bindings/consumer_process_probe.py"),
  limitations=("Opt-in local monotonic budget for selected read paths; no generalized Remote protocol, wire deadline "
               "negotiation, owner preemption/cancellation, guaranteed wall-clock completion or automatic retry."),
)

_DURABLE_RECORD_COMMITS = ConsumerCapabilityEvidence(
  scope="Actual selected neutral record owner durable commit history at the existing WRITE/TRANSFER/RESTORE boundary.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_consumer_record_history.py",
                       "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations=("Trusted caller-serialized one opt-in independently admitted empty generation, contiguous last 64 commits, "
               "committed before in-memory publication; fault quarantines owner; no Native World barrier or general event service."),
)
_DURABLE_RECORD_HISTORY = ConsumerCapabilityEvidence(
  scope="Independent SDK-only selected durable neutral record owner commit history and explicit retirement markers.",
  mode=ConsumerDeploymentMode.OFFLINE,
  evidence_references=("tests/runtime/bindings/test_consumer_record_history.py",
                       "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations=("Exact selected historical source, bounded commit retention, unknown lifetime without marker; no live publication "
               "proof, reset acknowledgment, restored owner, authenticated journal or general Native durable replay."),
)

_BYTE_BOUNDED_RECORD_COMMITS = ConsumerCapabilityEvidence(
  scope="ef.neutral_record.commit_journal 2: actual owner revision retention by count and canonical body bytes, bounded page pull.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_consumer_record_history.py",
                       "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations=("Trusted caller-serialized opt-in selected local owner generation; atomic retention watermark and "
               "typed gap/refusal, no general World event barrier, push/ack, database disk quota or physical power-loss claim."),
)
_BYTE_BOUNDED_RECORD_HISTORY = ConsumerCapabilityEvidence(
  scope="Independent SDK-only read of exact v2 neutral record history and byte-bounded contiguous pages.",
  mode=ConsumerDeploymentMode.OFFLINE,
  evidence_references=("tests/runtime/bindings/test_consumer_record_history.py",
                       "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations=("Independent historical source and retention bounds only; no live currentness, reconstructed owner, "
               "authenticated publication, executable replay or general Remote event stream."),
)

_SDK_READ_METADATA_RECOVERY = ConsumerCapabilityEvidence(
  scope="Independent SDK-only recovery of exact actual Host-owned local read-attempt journal v1 metadata.",
  mode=ConsumerDeploymentMode.OFFLINE,
  evidence_references=("tests/runtime/bindings/test_consumer_sdk_read_recovery.py",
                       "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations=("Trusted selected local file metadata only, no Owner attachment, replayed values, durable execution outcome "
               "or resumed invocation; interrupted invocation is indeterminate."),
)

_DURABLE_ROOM_STEP = ConsumerCapabilityEvidence(
  scope="Actual selected Native room step durable admission, pre-effect intent and actual terminal before release.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_consumer_durable_room_step.py",
                       "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations=("Trusted caller-serialized exclusive journal owner, SQLite local transaction, fixed source and bounded records; "
               "not generalized Native execution, persistent control lease, distributed recovery or RunReceipt."),
)
_DURABLE_ROOM_STEP_RECOVERY = ConsumerCapabilityEvidence(
  scope="ef.runtime.ordinary_room_temperature.durable_step_recovery 1: independently selected actual durable operation history.",
  mode=ConsumerDeploymentMode.OFFLINE,
  evidence_references=("tests/architecture/runtime_contracts/test_consumer_durable_steps_contract.py",
                       "tests/runtime/bindings/test_consumer_durable_room_step.py",
                       "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations=("Exact selected durable facts only; ambiguous interrupted intent is status unavailable, not automatic retry, "
               "effect determination, process reattachment, authenticated history or hardware power-loss qualification."),
)
_SELECTED_TIME_FACTS = ConsumerCapabilityEvidence(
  scope="ef.runtime.ordinary_room_temperature.time_facts 1: actual selected Native cadence, World elapsed clock and publication time facts.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/architecture/runtime_contracts/test_consumer_time_contract.py",
                       "tests/runtime/bindings/test_consumer_selected_time.py"),
  limitations=("Trusted caller-serialized selected healthy Flecs elapsed clock; authoritative World step index unavailable, "
               "no generalized time domain/barrier or backend parity."),
)
_SELECTED_TIME_FACTS_V2 = ConsumerCapabilityEvidence(
  scope="ef.runtime.ordinary_room_temperature.time_facts 2: actual Native committed World step position with exact source/currentness.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_consumer_selected_time.py",
                       "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations=("Trusted caller-serialized qualified ordinary-room provider and actual complete maintained step; unavailable "
               "after unqualified raw access or state restore; v1 unchanged. No general codec/branch step transfer or barrier."),
)

_SELECTED_TIME_CONTROL = ConsumerCapabilityEvidence(
  scope="ef.runtime.ordinary_room_temperature.fixed_step_control 1: actual exact pre-effect Native reservation and terminal control.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_consumer_selected_time.py",
                       "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations=("Trusted caller-serialized owner-admitted single whole-World step, actual competing reservation refusal; no general "
               "Window scheduling, pause/rate, persistent lease, concurrent arbitration, durable control or Remote authority."),
)
_SELECTED_AGENCY_ADMISSION = ConsumerCapabilityEvidence(
  scope="ef.agency.selected_member_admission 1: actual prebound neutral Agency member/role/Policy resource admission description.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/architecture/runtime_contracts/test_consumer_agency_contract.py",
                       "tests/runtime/bindings/test_consumer_agency_admission.py",
                       "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations=("Trusted caller-serialized actual selected member and bounded independently closeable read scope; "
               "declared fields/action interface only, no observation values, general visibility, participant grant, "
               "task submission or Policy execution."),
)
_SELECTED_CPU_BATCH = ConsumerCapabilityEvidence(
  scope="ef.runtime.ordinary_room_temperature.selected_batch 1: actual ordered selected multi-World Native observations and CPU buffer.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/architecture/runtime_contracts/test_consumer_batch_contract.py",
                       "tests/runtime/bindings/test_consumer_batch.py",
                       "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations=("Trusted caller-serialized actual selected room publications with individually masked owner refusal; detached owned "
               "binary64 rows only, no atomic multi-World barrier, batch mutation, device, learning or throughput guarantee."),
)
_PINNED_CPU_BUFFER = ConsumerCapabilityEvidence(
  scope="ef.consumer.owned_float64_rows.v1: independently pinned detached typed CPU numeric rows.",
  mode=ConsumerDeploymentMode.OFFLINE,
  evidence_references=("tests/architecture/runtime_contracts/test_consumer_batch_contract.py",
                       "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations=("Strict bounded canonical profile/layout/mask only; not source provenance or authority, general tensor/device "
               "interoperation, cross-release or zero-copy qualification."),
)


# This inventory is descriptive target/accountability metadata. It has no
# mutable registration, provider discovery, importing of domain owners, or
# dispatch table. The owner references are source navigation, not callable
# names. The explicit exact selection below delegates to its actual owner.
_SELECTED_STATIC_WORLD_FRAME = ConsumerCapabilityEvidence(
  scope="ef.scenario.selected_static_world_materialization 2: independently selected local-frame anchor and actual exact Native owner readback.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_prebound_prefab_consumer_authoring.py",
                       "tests/architecture/runtime_contracts/test_consumer_authoring_resources.py"),
  limitations="Trusted caller-serialized selected static empty flat scenario, optional NumPy; no generic GIS/transform, full settings, W4/U3-W or state closure.",
)
_SHARED_LOCAL_OWNER_ENTRY_FENCE = ConsumerCapabilityEvidence(
  scope="Actual participating selected Room, Time, Completion and Batch Host factories share explicit owner-local read entry fences.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_scoped_consumer_host.py", "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations="Trusted caller-serialized owner outside explicit participating local fences; Native mutation, cross-process, retained leases or general #613 concurrent authority are not covered.",
)
_DURABLE_RECORD_DELIVERY_CHECKPOINT = ConsumerCapabilityEvidence(
  scope="ef.neutral_record.commit_delivery 2: exact selected subscription and page ACK persists atomically in existing owner v2 history.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_consumer_record_history.py", "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations="Trusted caller-serialized actual record-only selected owner, bounded subscription checkpoints per generation; pending page, general multi-owner stream, Remote and live owner restart not qualified.",
)
_SDK_RECORD_DELIVERY_CHECKPOINT = ConsumerCapabilityEvidence(
  scope="SDK-only independently selected durable record delivery checkpoint reopening, including retired owner and process loss after actual ACK commit.",
  mode=ConsumerDeploymentMode.OFFLINE,
  evidence_references=("tests/runtime/bindings/test_consumer_record_history.py", "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations="Detached exact checkpoint is not currentness, live access, exactly-once effects, pending delivery reconstruction or a generalized durable subscription service.",
)
_INPUT_LOCK_TRANSPORT_CANDIDATE = ConsumerCapabilityEvidence(
  scope="Actual selected Experiment InputLock v2 artifact pair over shared canonical private-pipe/TLS peer-verified route with independent SDK pins.",
  mode=None,
  evidence_references=("tests/runtime/bindings/test_consumer_process_owner.py", "tests/runtime/bindings/installed_consumer_owner_probe.py"),
  limitations="Prebound fixed source, bounded frames, independent byte verification, no generic Remote, filesystem selection, semantic status, job authority, RunReceipt or principal registry.",
)

_OWNER_LOCAL_ATTACHMENT_CAPACITY = ConsumerCapabilityEvidence(
  scope="Opt-in shared exact-owner local attachment capacity across actual selected Room, Time, Completion and multi-owner Batch Host bindings.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_embedded_consumer_host.py", "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations="Trusted caller-serialized nonparticipating routes; in-process active attachment count only, not persistent lease, operation admission, general Native or cross-process arbitration.",
)
_SELECTED_STATIC_WORLD_AMBIENT = ConsumerCapabilityEvidence(
  scope="ef.scenario.selected_static_world_materialization 3: independently selected canonical base wind, illumination and optional explicit maritime settings versus actual exact Native provider.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_prebound_prefab_consumer_authoring.py",
                       "tests/architecture/runtime_contracts/test_consumer_authoring_resources.py"),
  limitations="Trusted caller-serialized selected static empty flat scenario with optional NumPy, not dynamic field sampling, thermocline, full provider/settings/zone closure, W4/U3-W or portable state.",
)
_RESUMABLE_RECORD_DELIVERY = ConsumerCapabilityEvidence(
  scope="ef.neutral_record.commit_delivery 3: explicit exact durable checkpoint resume on the same actual still-live writer and exclusive subscription access.",
  mode=ConsumerDeploymentMode.EMBEDDED,
  evidence_references=("tests/runtime/bindings/test_consumer_record_history.py", "tests/runtime/bindings/test_installed_consumer_owner_probe.py"),
  limitations="Trusted caller-serialized selected live v2 history writer; no native owner restart, historical owner reconstruction, exactly-once pending delivery, general multi-owner publication or Remote authority.",
)
_INPUT_LOCK_BINARY_TRANSPORT_CANDIDATE = ConsumerCapabilityEvidence(
  scope="Actual selected InputLock v2 independently pinned pair over separately selected bounded binary chunks on private pipe and mutually verified TLS.",
  mode=None,
  evidence_references=("tests/runtime/bindings/test_consumer_process_owner.py", "tests/runtime/bindings/installed_consumer_owner_probe.py"),
  limitations="Exact aggregate cap and detached byte handoff; not a streaming result, resume, generic Remote Host, execution/status or RunReceipt authority.",
)

_CATALOG = (
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.PLATFORM_DISCOVERY,
    "Discover endpoints and hosts, contracts, transport versions, deployment and runtime "
    "capabilities, admitted composition profiles, limits, fidelity, health and refusal reasons; "
    "explicit negotiation without raw-internal fallback.",
    (
      "echelon_forge_sdk/contracts/runtime_identity_projection.py",
      "src/runtime/facade/internal/world_batch_backend_provider.h",
      "python/simulation/backend.py",
      "docs/architecture/standards/python_runtime_facade_capability_admission.md",
    ),
    ("Public contract/profile review", "Admitted composition and actual owner capabilities",
     "Host discovery, authentication and transport qualification"),
    "Detached preflight, exact prebound local selectors and a trusted private-pipe candidate only; "
    "no general endpoint or live capability advertisement, remote authentication or admission.",
    (_DETACHED_PREFLIGHT, _LOCAL_SELECTION_INVENTORY, _PRIVATE_PIPE_CANDIDATE, _BINARY_TRANSPORT_CANDIDATE),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.SESSION_LIFECYCLE,
    "Create, attach, detach and close; distinguish host, incarnation, world, episode, branch and "
    "consumer session; ownership, leases, multi-client isolation, time-control authority, "
    "cancellation/recovery, transitions and invalidation on reset or replacement.",
    (
      "src/runtime/facade/runtime_facade.h",
      "src/runtime/facade/runtime_facade_native_owner.cpp",
      "python/simulation/facade_batch.py",
      "python/experiment/runtime_session_adapter.py",
      "python/simulation/consumer_host.py",
      "native/kernel/include/echelon_forge/kernel/lifecycle.h",
    ),
    ("Actual owner identity and currentness", "Separate consumer access and world lifecycles",
     "Owner-reviewed leases, arbitration, admission, operation outcome and concurrency"),
    "Exact prebound local read sessions qualify only trusted serialized reader lifetimes; "
    "exact same-contract owner scopes do not establish general multi-scope attachment, retained/concurrent "
    "leases, authoritative operation cancellation and recovery.",
    (_SELECTED_LOCAL_HOST_SESSIONS, _SELECTED_LOCAL_READ_ATTEMPTS, _DURABLE_LOCAL_READ_METADATA, _SCOPED_LOCAL_HOST_ACCESS, _SELECTED_COMPLETION_STATUS, _ADMITTED_ROOM_STEP_STATUS, _DURABLE_ROOM_STEP, _LOCAL_HOST_SESSION_CAPACITY, _LOCAL_HOST_LIFECYCLE_FENCE, _SHARED_LOCAL_OWNER_ENTRY_FENCE, _OWNER_LOCAL_ATTACHMENT_CAPACITY, _DURABLE_ROOM_STEP_RECOVERY, _SDK_READ_METADATA_RECOVERY),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.WORLD_AUTHORING,
    "Discover templates/catalogs; define, import, validate, resolve, generate and compile world or "
    "scenario definitions; dependency closure and provenance; materialize accepted specifications, "
    "configure and inspect diagnostics through EF's actual authoring, World and asset owners.",
    (
      "python/scenario/compiler/service.py",
      "python/scenario/runtime/world_setup.py",
      "python/scenario/environment_substrate/generator.py",
      "python/content/platform_blueprint.py",
    ),
    ("Reviewed World definition and materialization owner", "Exact asset/dependency closure",
     "Actual producer-to-adopter and materialized-result qualification"),
    "Existing selected compile and setup paths do not qualify a general generation/materialization "
    "service or the required World/asset consuming-owner handoff.",
    (_SELECTED_INLINE_AUTHORING, _PREBOUND_PREFAB_AUTHORING, _SELECTED_STATIC_WORLD_MATERIALIZATION, _SELECTED_STATIC_WORLD_FRAME, _SELECTED_STATIC_WORLD_AMBIENT),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS,
    "Enumerate and resolve identities; region/spatial queries, typed components/representations, "
    "domain extensions, coherent snapshots, lifecycle and tombstones, units, frames, reference "
    "systems and valid time; separate world truth, visible state and presentation.",
    (
      "include/echelon_forge/runtime_contracts/runtime_identity.h",
      "src/runtime/facade/runtime_facade_native_owner.cpp",
      "src/core/engine/simulation_kernel_observation_api.cpp",
      "python/simulation/room_temperature_observation.py",
      "python/simulation/consumer_room.py",
    ),
    ("Live owner-issued identities and currentness", "Qualified World representation and queries",
     "Actual coherent publication, generation/absence/visibility semantics"),
    "Value shapes and the selected ordinary-room owner path do not establish general live entity "
    "enumeration, spatial queries, tombstones, publication or consumer authority.",
    (_NATIVE_VALUE_DISTRIBUTION, _SELECTED_LOCAL_WORLD_READ),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.ENVIRONMENT,
    "Discover layers and query terrain/map geometry, weather, water, illumination and other "
    "supported environment semantics; point, bulk and region sampling, tiles/resolution, static "
    "and dynamic data, valid time, source, quality and explicit absence/unavailability.",
    (
      "src/core/interfaces/environment_model.h",
      "python/scenario/environment_substrate/catalog.py",
      "python/scenario/environment_substrate/derived_products.py",
      "python/scenario/environment_substrate/projection.py",
    ),
    ("Actual environment providers and declared layers", "World units/frames/datum/time semantics",
     "Provider-specific coverage, bulk/resolution and refusal qualification"),
    "Default/empty query methods and bounded candidate metadata cannot establish physical facts, "
    "navigation, general GIS or environment provider coverage.",
    (_SELECTED_STATIC_ENVIRONMENT_PROJECTION,),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.DYNAMICS_TIME,
    "Advance, step, run windows, plan and schedule execution; supported pause/resume and rate "
    "control; explicit clocks, steps, cadence, barriers, controller ownership, request admission "
    "and per-scope outcomes without unchecked competing time controllers.",
    (
      "src/runtime/facade/runtime_facade_packet.cpp",
      "src/core/engine/world_batch_runtime.h",
      "src/runtime/facade/runtime_facade_native_owner.cpp",
      "python/tasking_contracts/failure_domains.py",
    ),
    ("Reviewed actual Dynamics/time and Window owner semantics", "Controller admission and scope",
     "Authoritative completion, publication and failure facts"),
    "Selected synchronous execution paths do not establish generalized control arbitration, "
    "scheduling, cancellation, partial/unknown commitment or retained operation results.",
    (_SELECTED_TIME_FACTS, _SELECTED_TIME_FACTS_V2, _SELECTED_TIME_CONTROL),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.INFORMATION_VIEWS,
    "Role/scope-specific observation, organization information, truth, spectator, presentation and "
    "diagnostics projections; field definitions, provenance, validity, visibility and protection "
    "against truth leakage through data, events, errors or side channels.",
    (
      "python/tasking_contracts/policy.py",
      "python/tasking_contracts/common/agent_contracts.py",
      "python/simulation/room_temperature_observation.py",
      "python/simulation/consumer_record.py",
      "python/simulation/neutral_record_transfer.py",
      "docs/architecture/standards/spectator_presentation_boundary_adr.md",
    ),
    ("Actual Information/Agency view and role owner", "World representation and coherent revision",
     "Authorized scope, invalidation and non-leakage qualification"),
    "World truth, scoped observation admission and a selected neutral caller record are not "
    "general role-aware information, view discovery or visibility services.",
    (_SELECTED_LOCAL_RECORD_READ,),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.AGENCY_POLICY_TASKING,
    "Discover and bind authorized agents/roles; external policy and human participation, typed "
    "observation/action contracts, lifecycle callbacks, decision windows, intent/task/command "
    "submission, messaging and results; EF owns admission, action authorization, holding/cadence "
    "and information semantics.",
    (
      "python/tasking_contracts/policy.py",
      "python/tasking_contracts/common/agent_contracts.py",
      "python/tasking_contracts/common/decision_registry.py",
      "python/tasking_contracts/common/decision_runtime.py",
    ),
    ("Actual Agency/Information owner binding and visibility", "Typed action/admission and outcomes",
     "Exact Policy resource and consuming-owner qualification", "Applicable state closure"),
    "Bounded policy/decision paths do not provide general external or human role participation, "
    "task and message admission, access or lifecycle.",
    (_SELECTED_AGENCY_ADMISSION,),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.RESOURCES_CONTENT,
    "Discover, resolve, acquire and author resources through EF by exact version/pin and owner "
    "scope; metadata, variants, dependencies, provenance, rights/admission, bulk/chunked transfer, "
    "immutable verification, bounded client caches and independent consumer interpretation/rendering.",
    (
      "echelon_forge_sdk/composition/declarations.py",
      "echelon_forge_sdk/composition/byte_facts.py",
      "python/content/presentation_resource.py",
      "python/content/platform_blueprint.py",
    ),
    ("Asset identity/declaration and exact-byte closure", "Actual World/Policy consuming owners",
     "Owner-approved acquisition, access/rights and distribution/availability decisions"),
    "Exact declaration/pin mechanisms and selected resources do not establish an asset registry, "
    "general resource acquisition, rights, distribution or cache lifetime contract.",
    (_SELECTED_PRESENTATION_RESOURCE, _SDK_PRESENTATION_RESOURCE_FILES),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING,
    "Coherent snapshot and changes; separate event, telemetry, observation and diagnostic streams; "
    "scoped cursors and epochs, filters, retention, resume/reconnect, backpressure, gap handling "
    "and cancellation with explicit guarantees for sampled/coalesced versus reliable delivery.",
    (
      "src/runtime/facade/runtime_facade_native_owner.cpp",
      "src/runtime/facade/runtime_facade_packet.cpp",
      "examples/viz/app/session_manager.py",
      "docs/architecture/standards/spectator_presentation_boundary_adr.md",
    ),
    ("Actual owner snapshot/publication identity and revision", "Information visibility and access",
     "Bounded stream delivery/retention/resume and gap qualification"),
    "A selected owner publication is not a coherent general snapshot/cursor pair, durable event "
    "history, subscriber authority or reconnect/recovery contract.",
    (_SELECTED_LATEST_PUBLICATION, _SAMPLED_PUBLICATION, _RECORD_COMMIT_JOURNAL, _DURABLE_RECORD_COMMITS,
     _DURABLE_RECORD_HISTORY, _BYTE_BOUNDED_RECORD_COMMITS, _BYTE_BOUNDED_RECORD_HISTORY, _ACKNOWLEDGED_RECORD_DELIVERY, _DURABLE_RECORD_DELIVERY_CHECKPOINT, _RESUMABLE_RECORD_DELIVERY, _SDK_RECORD_DELIVERY_CHECKPOINT),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.STATE_TRANSFER,
    "Authoritative checkpoint, save, restore, fork and branch; closure of applicable state, RNG, "
    "clocks, resources, composition and Policy; generation/identity remapping; explicit "
    "compatibility, portability, failure semantics and operation receipts.",
    (
      "src/core/engine/native_world_state_codec.h",
      "src/runtime/facade/runtime_facade_native_owner.cpp",
      "python/experiment/runtime_facade_backend.py",
      "python/experiment/runtime_session_adapter.py",
    ),
    ("Actual World and Agency state/lifecycle closure", "Admitted exact resource and composition inputs",
     "Deterministic roundtrip/branch, remapping, failure and receipt qualification"),
    "Selected native state transfer does not qualify general checkpoint closure, compatible "
    "restore/branch, arbitrary host/domain portability or external execution admission.",
    (_SELECTED_CHECKPOINT_METADATA, _CHECKPOINT_ARTIFACT, _CHECKPOINT_TEXT_STATE_ARTIFACT, _CHECKPOINT_TEXT_STATE_IMPORT),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.REPLAY_OFFLINE,
    "Discover recorded sources; validate manifests; read snapshots, events and provenance; "
    "seek/time-align and compare; execute replay or branch only with qualified owner closure. "
    "Read-only historical access cannot mutate live World state; presentation history is not "
    "executable replay.",
    (
      "echelon_forge_sdk/contracts/runtime_identity_projection.py",
      "echelon_forge_sdk/contracts/runtime_identity_artifact_files.py",
      "python/rl/runtime/csg_replay.py",
      "python/experiment/runtime_facade_backend.py",
    ),
    ("Exact recorded-source and owner representation contracts", "Snapshot/event time and provenance",
     "Actual replay/branch execution and state closure where claimed"),
    "Exact detached identity, selected trace manifest and recorded branch reference traversal only; "
    "general recorded-source discovery, state history, time alignment/comparison and executable replay/branch remain held.",
    (_DETACHED_READ, _SELECTED_RECORDED_TRACE, _SELECTED_RECORDED_TRACE_HISTORY, _BOUNDED_RECORDED_TRACE, _SDK_EXPERIMENT_EVIDENCE_FILES),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.EXPERIMENT_RESEARCH,
    "Resolve definitions/inputs, submit, track and cancel experiments; repeat seeds, batch jobs, "
    "counterfactuals/branches, metrics, traces, artifacts, reproducibility evidence and RunReceipt "
    "bindings under the EF Experiment owner.",
    (
      "python/experiment/resolved_input_lock.py",
      "python/experiment/runtime_session_adapter.py",
      "python/experiment/runtime_facade_backend.py",
      "python/runtime_contracts/run_receipt.py",
    ),
    ("Admitted definitions/exact input lock and actual execution owner", "Job identity/outcome/receipt",
     "Applicable replay/branch state closure and repeatability qualification"),
    "Scoped Experiment sessions, locks and receipt validators do not establish a durable general "
    "consumer job service, cancellation/result recovery or reproducibility for every profile.",
    (_SELECTED_INPUT_LOCK, _BOUNDED_INPUT_LOCK, _INPUT_LOCK_TRANSPORT_CANDIDATE, _INPUT_LOCK_BINARY_TRANSPORT_CANDIDATE),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.BATCH_LEARNING,
    "Batch queries, commands and observations; vectorized worlds, typed bulk arrays and optional "
    "host/device views; lifetime/ownership, throughput controls and failure isolation; separate "
    "algorithm adapters without mandatory learning or rendering dependencies in SDK core.",
    (
      "src/core/engine/world_batch_runtime.h",
      "python/rl/runtime/world_batch/adapter.py",
      "python/simulation/facade_batch.py",
      "python/training",
    ),
    ("Actual selected batch owner and expected scope/outcome", "Typed bulk layout/lifetime/synchronization",
     "Measured throughput and independent CPU/device profile qualification"),
    "Existing batch and learner adapters are not a general admitted consumer bulk interface, "
    "device borrow contract or throughput/zero-copy qualification.",
    (_SELECTED_CPU_BATCH, _PINNED_CPU_BUFFER),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.DIAGNOSTICS_EVIDENCE,
    "Structured errors, per-scope faults, logs/traces and admitted evidence; provenance, "
    "build/plan/config identity, operation status, artifact and receipt retrieval with appropriate "
    "ordinary versus administrative visibility.",
    (
      "python/runtime_contracts/authority.py",
      "python/runtime_contracts/run_receipt.py",
      "python/tasking_contracts/failure_domains.py",
      "src/runtime/facade/runtime_facade_packet.cpp",
    ),
    ("Actual owner outcome/status and scoped evidence", "Provenance and receipt binding",
     "Information visibility, artifact verification and failure qualification"),
    "Exact detached bytes can be verified, but general authorized evidence, fault, receipt and "
    "operation status access are not established.",
    (_DETACHED_READ,),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.ADMINISTRATION_SECURITY,
    "Authenticate and authorize principals; bind capability/scope and access, audit, resource "
    "quotas, isolation, cancellation, Host health and service lifecycle; explicit trust models for "
    "embedded, remote and offline with refusal instead of fabricated inaccessible facts.",
    (
      "src/runtime/facade/runtime_facade.h",
      "python/tasking_contracts/policy.py",
      "echelon_forge_sdk/composition/byte_facts.py",
      "docs/specifications/engineering/release_and_dependency_policy.md",
    ),
    ("Reviewed principal/access and domain authority trust boundaries", "Actual Host/session owner",
     "Access, resource-limit, audit, abuse/isolation and supported deployment qualification"),
    "Detached integrity and package-version refusal grant no authenticity, authorization, quotas, "
    "audit or service administration; real admission/security owners are required.",
    (_TLS_ADMISSION_CANDIDATE, _SCOPED_TLS_PRINCIPAL_CANDIDATE, _TLS_EXCHANGE_DEADLINE_CANDIDATE),
  ),
  ConsumerCapabilityFamilyInventory(
    ConsumerCapabilityFamily.EXTENSIBILITY_TOOLING,
    "Formal versioned domain/consumer extension descriptors, approved registration/discovery, "
    "public schema inspection/generation, type-safe binding tooling, diagnostic/conformance "
    "utilities, examples and complete integration documentation; keep Provider SPI separate.",
    (
      "tools/maintenance/dto_schema",
      "native/runtime_contracts",
      "examples/consumer/read_runtime_identity_artifact.py",
      "docs/specifications/engineering/release_and_dependency_policy.md",
    ),
    ("Owner-approved extension and compatibility contracts", "Qualified public generation/bindings",
     "Actual installed developer tools and distinct adopter qualification"),
    "Independent value-package and detached examples do not establish general domain extension "
    "registration, supported cross-language bindings, release tooling or Provider SPI access.",
    (_DETACHED_READ, _NATIVE_VALUE_DISTRIBUTION, _NATIVE_C_VALUE_CANDIDATE),
  ),
)


def consumer_capability_catalog() -> tuple[ConsumerCapabilityFamilyInventory, ...]:
  """Return the static full target inventory, including every held family."""
  return _CATALOG


def consumer_capability_family(family: ConsumerCapabilityFamily) -> ConsumerCapabilityFamilyInventory:
  """Find a target responsibility, without implying that it can be invoked."""
  if type(family) is not ConsumerCapabilityFamily:
    raise ConsumerCapabilityRefusal(
      ConsumerCapabilityRefusalCode.UNKNOWN_FAMILY, "unsupported consumer capability family",
    )
  for entry in _CATALOG:
    if entry.family is family:
      return entry
  raise ConsumerCapabilityRefusal(
    ConsumerCapabilityRefusalCode.UNKNOWN_FAMILY, "consumer capability family not inventoried",
  )


def negotiate_detached_identity_capability(
  *, family: ConsumerCapabilityFamily, operation: str, mode: ConsumerDeploymentMode,
  kind: str, schema_version: str, digest_profile: str,
) -> RuntimeIdentityReadContract:
  """Select only the maintained offline identity reader, not any live service.

  Explicit family, operation, mode, kind, schema and digest profile are required.
  There is no fallback, dispatch or acceptance based on a catalog row or a
  caller-supplied offer. The existing canonical identity owner decides format
  compatibility. Its independent artifact selection and byte verification still
  apply; success does not grant a pin, authority, lease or runtime currentness.
  """
  entry = consumer_capability_family(family)
  offer = detached_identity_capability()
  if type(mode) is not ConsumerDeploymentMode:
    raise ConsumerCapabilityRefusal(
      ConsumerCapabilityRefusalCode.UNKNOWN_MODE, "unsupported consumer deployment mode",
    )
  if family is not offer.family:
    raise ConsumerCapabilityRefusal(
      ConsumerCapabilityRefusalCode.HELD_SCOPE, f"consumer capability scope held: {entry.held_reason}",
    )
  if type(operation) is not str or operation != offer.operation:
    raise ConsumerCapabilityRefusal(
      ConsumerCapabilityRefusalCode.UNSUPPORTED_OPERATION, "unsupported consumer capability operation",
    )
  if mode is not offer.mode:
    raise ConsumerCapabilityRefusal(
      ConsumerCapabilityRefusalCode.UNSUPPORTED_MODE, "consumer capability requires offline mode",
    )
  try:
    return negotiate_runtime_identity_read_contract(
      kind=kind, schema_version=schema_version, digest_profile=digest_profile,
    )
  except RuntimeIdentityProjectionError as exc:
    raise ConsumerCapabilityRefusal(ConsumerCapabilityRefusalCode.INCOMPATIBLE_CONTRACT, str(exc)) from exc
