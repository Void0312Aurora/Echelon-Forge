#pragma once

#include <array>

#include <cstddef>
#include <cstdint>
#include <memory>
#include <optional>
#include <string>
#include <vector>

#include "components/physics/instruments.h"
#include "components/systems/comm.h"
#include "core/interfaces/observation.h"
#include "runtime/contracts/engagement_contracts.h"
#include "runtime/contracts/policy_contracts.h"
#include "runtime/contracts/runtime_dto_contracts.h"
#include "runtime/contracts/runtime_composition_evidence_contract.h"
#include "runtime/contracts/world_batch_contracts.h"
#include "runtime/facade/runtime_facade_export.h"

// The shared batch/backend DTO header only declares the native branch return
// type. The actual facade owns the complete public identity vocabulary.
namespace echelon_forge::runtime_contracts::v1 {
struct RuntimeWorldRef;
}

class FlecsCpuBackend;
class RuntimeNativeSnapshotExpectationAccess;
struct RuntimeNativeBranchForkResult;
struct ObservationBatchPacket;
namespace runtime::facade::testing {
class RuntimeFacadeTestAccess;
}

struct RuntimeCapabilities {
#define EF_RUNTIME_CAPABILITIES_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/runtime/runtime_capabilities.inc"
};

struct RuntimeBatchConfig {
#define EF_RUNTIME_BATCH_CONFIG_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/runtime/runtime_batch_config.inc"
};

// Native-owned failure state for the active backend generation.  This is a
// diagnostic snapshot: it does not claim rollback or per-world commit truth.
struct RuntimeBatchFailureStatus {
    bool healthy = true;
    std::uint64_t generation = 0;
    bool requires_host_recreate = false;
    std::string failure_reason;
};

using RuntimeCompositionEvidence =
    runtime::composition_evidence_contracts::RuntimeCompositionEvidence;
using RuntimeCompositionEvidenceResult =
    runtime::composition_evidence_contracts::RuntimeCompositionEvidenceResult;
using RuntimeCompositionEvidenceComparison =
    runtime::composition_evidence_contracts::EvidenceComparisonResult;

// Explicit backend-selection preflight. This is deliberately separate from
// RuntimeBatchConfig so the maintained two-field CPU default keeps its bytes
// and behavior. Admission does not mutate or replace the active backend.
struct RuntimeBackendRequest {
    std::string backend_profile_id;
    std::string capability_manifest_id;
    std::string parity_budget_ref;
    std::vector<std::string> requested_feature_ids;
    bool allow_unmaintained_candidate = false;
};

struct RuntimeBackendAdmission {
    bool admitted = false;
    bool maintained_selection = false;
    bool experimental_selection = false;
    std::string backend_profile_id;
    std::string capability_manifest_id;
    std::string parity_budget_ref;
    std::vector<std::string> admitted_feature_ids;
    std::string rejection_reason;
    std::vector<std::string> errors;
};

struct RuntimeFidelityRequest {
#define EF_RUNTIME_FIDELITY_REQUEST_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/runtime/runtime_fidelity_request.inc"
};

struct RuntimeFidelityAdmission {
#define EF_RUNTIME_FIDELITY_ADMISSION_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/runtime/runtime_fidelity_admission.inc"
};

// Native identity facts are detached observations of the maintained engine
// owner.  The facade never derives these values from observation packet
// versions, entity references, or Python-side mirrors.
struct RuntimeNativeSnapshotFacts {
    std::uint64_t step = 0;
    std::string state_digest;
    std::uint64_t event_cursor = 0;
    std::string rng_digest;
    bool terminated = false;
    // Read from the exact serialized StableIdentityState used by state_digest.
    // Absence is distinct from the valid seed zero.
    std::optional<std::uint64_t> episode_seed;

    [[nodiscard]] EF_RUNTIME_FACADE_API bool well_formed() const noexcept;
    bool operator==(const RuntimeNativeSnapshotFacts &) const = default;
};

// Immutable, ephemeral expectation captured by the native owner. Unlike
// detached facts it is not a portable snapshot or a cross-owner equality key.
// It never retains a world and cannot be synthesized by callers.
class RuntimeNativeSnapshotExpectation {
  public:
    RuntimeNativeSnapshotExpectation(const RuntimeNativeSnapshotExpectation &) = default;
    RuntimeNativeSnapshotExpectation(RuntimeNativeSnapshotExpectation &&) noexcept = default;
    RuntimeNativeSnapshotExpectation &operator=(const RuntimeNativeSnapshotExpectation &) = default;
    RuntimeNativeSnapshotExpectation &
    operator=(RuntimeNativeSnapshotExpectation &&) noexcept = default;
    [[nodiscard]] const RuntimeNativeSnapshotFacts &facts() const noexcept { return facts_; }

  private:
    friend class RuntimeNativeSnapshotExpectationAccess;
    RuntimeNativeSnapshotExpectation() = default;
    std::weak_ptr<const void> incarnation_;
    RuntimeNativeSnapshotFacts facts_;
    std::string transfer_identity_;
};

// Detached CPU World history, retained as one indivisible batch. Logical
// selections survive, not source-local handles or currentness expectations.
class EF_RUNTIME_FACADE_API RuntimeNativeWorldCheckpoint {
  public:
    RuntimeNativeWorldCheckpoint(const RuntimeNativeWorldCheckpoint &) = default;
    RuntimeNativeWorldCheckpoint &operator=(const RuntimeNativeWorldCheckpoint &) = default;
    [[nodiscard]] std::size_t world_count() const noexcept;
    [[nodiscard]] bool same_state_as(const RuntimeNativeWorldCheckpoint &other) const noexcept;

  private:
    friend class FlecsCpuBackend;
    friend class RuntimeFacade;
    struct State;
    explicit RuntimeNativeWorldCheckpoint(std::shared_ptr<const State> state) noexcept;
    std::shared_ptr<const State> state_;
};

// Point-in-time owner query; a current result does not hold a lease,
// authorize a transfer, or supply the transferable payload.
enum class RuntimeNativeSnapshotCheckStatus : std::uint8_t {
    Current,
    RetiredExpectation,
    WrongOwner,
    StaleState,
    SourceRejected,
    InvalidRequest,
};

struct RuntimeNativeSnapshotCheckResult {
    RuntimeNativeSnapshotCheckStatus status = RuntimeNativeSnapshotCheckStatus::SourceRejected;
    std::string diagnostic{};
    [[nodiscard]] bool current() const noexcept {
        return status == RuntimeNativeSnapshotCheckStatus::Current;
    }
};

enum class RuntimeNativeBranchForkStatus : std::uint8_t {
    Forked,
    RetiredExpectation,
    WrongOwner,
    StaleState,
    SourceRejected,
    InvalidRequest,
    CloneFailed,
};

// Opaque, native-owned sibling branch.  The child owns an independent native
// world restored from the parent's complete native state bundle.
// No Python state or raw parent handle crosses this boundary.
class EF_RUNTIME_FACADE_API RuntimeFacadeNativeBranch {
  public:
    RuntimeFacadeNativeBranch(const RuntimeFacadeNativeBranch &) = delete;
    RuntimeFacadeNativeBranch &operator=(const RuntimeFacadeNativeBranch &) = delete;
    RuntimeFacadeNativeBranch(RuntimeFacadeNativeBranch &&) noexcept;
    RuntimeFacadeNativeBranch &operator=(RuntimeFacadeNativeBranch &&) noexcept;
    // State is shared/type-erased here: destroying an empty rejected backend
    // result must not require linking the CPU branch implementation image.
    ~RuntimeFacadeNativeBranch() = default;

    [[nodiscard]] bool valid() const noexcept;
    [[nodiscard]] std::string domain_profile() const;
    [[nodiscard]] std::string pipeline_phase_policy() const;
    [[nodiscard]] std::string composition_certification_status() const;
    [[nodiscard]] RuntimeNativeSnapshotFacts snapshot_facts() const;
    // Public values identify the actual local owner, not state freshness.
    [[nodiscard]] echelon_forge::runtime_contracts::v1::RuntimeWorldRef runtime_world_ref() const;
    [[nodiscard]] bool runtime_world_ref_is_current(
        const echelon_forge::runtime_contracts::v1::RuntimeWorldRef &expected) const;

    [[nodiscard]] RuntimeNativeSnapshotExpectation snapshot_expectation() const;
    [[nodiscard]] RuntimeNativeSnapshotCheckResult
    validate_snapshot_expectation(const RuntimeNativeSnapshotExpectation &expected) const;
    [[nodiscard]] RuntimeNativeBranchForkResult
    fork_native_branch_if_current(const RuntimeNativeSnapshotExpectation &expected,
                                  std::string intervention_digest, std::uint64_t horizon) const;
    [[nodiscard]] bool step_pilot_actions(const std::vector<WorldPilotActionAssignment> &actions);
    [[nodiscard]] ObservationBatchPacket
    read_observation_packet(const std::vector<WorldEntityRef> &refs) const;
    [[nodiscard]] std::unique_ptr<RuntimeFacadeNativeBranch> checkpoint() const;
    [[nodiscard]] std::unique_ptr<RuntimeFacadeNativeBranch>
    fork_native_branch(std::string intervention_digest, std::uint64_t horizon) const;

    // Construction is private to the facade implementation, which defines the
    // key type; consumers only ever receive a branch from the facade.
    struct ConstructionKey;
    struct State;
    RuntimeFacadeNativeBranch(const ConstructionKey &, std::shared_ptr<State> state) noexcept;

  private:
    friend class runtime::facade::testing::RuntimeFacadeTestAccess;
    std::shared_ptr<State> state_;
};

struct RuntimeNativeBranchForkResult {
    RuntimeNativeBranchForkStatus status = RuntimeNativeBranchForkStatus::SourceRejected;
    std::string diagnostic{};
    std::unique_ptr<RuntimeFacadeNativeBranch> branch{};
};

struct BatchResetRequest {
#define EF_BATCH_RESET_REQUEST_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/batch/batch_reset_request.inc"
};

struct BatchWorldSetupRequest {
#define EF_BATCH_WORLD_SETUP_REQUEST_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/batch/batch_world_setup_request.inc"
};

struct BatchWorldSetupResult {
#define EF_BATCH_WORLD_SETUP_RESULT_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/batch/batch_world_setup_result.inc"
};

struct RuntimeWorldLayoutRequest {
#define EF_RUNTIME_WORLD_LAYOUT_REQUEST_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/runtime/runtime_world_layout_request.inc"
};

struct RuntimeWorldLayoutResult {
#define EF_RUNTIME_WORLD_LAYOUT_RESULT_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/runtime/runtime_world_layout_result.inc"
};

struct ObservationBatchRequest {
#define EF_OBSERVATION_BATCH_REQUEST_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/batch/observation_batch_request.inc"
};

struct TaskingBatchRequest {
#define EF_TASKING_BATCH_REQUEST_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/batch/tasking_batch_request.inc"
};

struct EngagementBatchRequest {
#define EF_ENGAGEMENT_BATCH_REQUEST_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/batch/engagement_batch_request.inc"
};

struct DeviceResidentOutputDescriptor {
#define EF_RESIDENT_DEVICE_OUTPUT_DESCRIPTOR_FIELD(type, name, default_value)                      \
    type name = default_value;
#include "runtime/facade/detail/runtime/resident_device_output_descriptor.inc"
};

struct ObservationBatchPacket {
#define EF_OBSERVATION_BATCH_PACKET_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/batch/observation_batch_packet.inc"
};

// An immutable, process-local publication by the maintained observation owner.
// The packet is a value, not a World lease, command grant or checkpoint. Only
// RuntimeFacade can issue one; its currentness is checked by that actual owner.
// This selected path requires the existing default native snapshot closure.
class EF_RUNTIME_FACADE_API RuntimeObservationPublication {
  public:
    // Value copies remain valid even when passed through std::move. There is no
    // empty/moved-from receipt state for the read-only accessors to dereference.
    RuntimeObservationPublication(const RuntimeObservationPublication &) = default;
    RuntimeObservationPublication &operator=(const RuntimeObservationPublication &) = default;
    [[nodiscard]] const ObservationBatchPacket &packet() const noexcept;
    [[nodiscard]] const std::string &configuration_sha256() const noexcept;
    [[nodiscard]] std::uint64_t binding_generation() const noexcept;
    [[nodiscard]] std::uint64_t publication_index() const noexcept;
    [[nodiscard]] std::uint64_t source_step() const noexcept;
    [[nodiscard]] std::string process_id() const;
    [[nodiscard]] std::string implementation_id() const;

    struct State;

  private:
    friend class RuntimeFacade;
    explicit RuntimeObservationPublication(std::shared_ptr<const State> state) noexcept;
    std::shared_ptr<const State> state_;
};

struct EngagementEventPacket {
#define EF_ENGAGEMENT_EVENT_PACKET_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/batch/engagement_event_packet.inc"
};

struct TaskingBatchPacket {
#define EF_TASKING_BATCH_PACKET_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/batch/tasking_batch_packet.inc"
};

struct RuntimeWindowActionRequest {
    struct CadenceControl {
#define EF_RUNTIME_WINDOW_CADENCE_CONTROL_FIELD(type, name, default_value)                         \
    type name = default_value;
#include "runtime/facade/detail/window/runtime_window_cadence_control.inc"
    };

    ActionIntentPacket action_intent{};
    std::string source_layer = "facade";
    std::string input_snapshot_version;
    struct ClockDomainMetadata {
        std::string source_clock_domain = "outer_window";
        std::string relation = "nested";
        std::string clock_merge_policy;
        double source_time_s = 0.0;
        bool has_source_time = false;
        std::string source_snapshot_version;
        std::string target_window_id;
        std::vector<std::string> barrier_order;
        bool diagnostics_only = false;
        std::string diagnostics_reason;
    } clock_domain_metadata{};
    CadenceControl cadence_control{};
};

struct RuntimeWindowInputRecord {
#define EF_RUNTIME_WINDOW_INPUT_RECORD_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/window/runtime_window_input_record.inc"
};

struct RuntimeWindowSchedulingContext {
#define EF_RUNTIME_WINDOW_SCHEDULING_CONTEXT_FIELD(type, name, default_value)                      \
    type name = default_value;
#include "runtime/facade/detail/window/runtime_window_scheduling_context.inc"
};

struct RuntimeWindowBarrierRecord {
#define EF_RUNTIME_WINDOW_BARRIER_RECORD_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/window/runtime_window_barrier_record.inc"
};

struct RuntimeWindowVisibilityRecord {
#define EF_RUNTIME_WINDOW_VISIBILITY_RECORD_FIELD(type, name, default_value)                       \
    type name = default_value;
#include "runtime/facade/detail/window/runtime_window_visibility_record.inc"
};

struct RuntimeWindowNodeExecutionRecord {
#define EF_RUNTIME_WINDOW_NODE_EXECUTION_RECORD_FIELD(type, name, default_value)                   \
    type name = default_value;
#include "runtime/facade/detail/window/runtime_window_node_execution_record.inc"
};

struct RuntimeWindowCadence {
#define EF_RUNTIME_WINDOW_CADENCE_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/window/runtime_window_cadence.inc"
};

struct RuntimeWindowCadenceConfig {
#define EF_RUNTIME_WINDOW_CADENCE_CONFIG_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/window/runtime_window_cadence_config.inc"
};

struct RuntimeWindowCadenceTraceRecord {
#define EF_RUNTIME_WINDOW_CADENCE_TRACE_RECORD_FIELD(type, name, default_value)                    \
    type name = default_value;
#include "runtime/facade/detail/window/runtime_window_cadence_trace_record.inc"
};

struct RuntimeWindowRequest {
#define EF_RUNTIME_WINDOW_REQUEST_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/window/runtime_window_request.inc"
};

struct RuntimeWindowResult {
#define EF_RUNTIME_WINDOW_RESULT_FIELD(type, name, default_value) type name = default_value;
#include "runtime/facade/detail/window/runtime_window_result.inc"
};
