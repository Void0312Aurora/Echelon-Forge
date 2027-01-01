#pragma once

#include <cstddef>
#include <cstdint>
#include <array>
#include <optional>
#include <stdexcept>
#include <string>
#include <variant>
#include <vector>

#include "runtime/facade/runtime_facade_types.h"
#include "runtime/contracts/stage_node_manifest_registry.h"
#include "runtime/contracts/mechanisms/room_temperature_readout.h"
#include "runtime/contracts/environment/terrain_elevation_region.h"
#include "runtime/contracts/environment/terrain_elevation_readout.h"
#include "runtime/contracts/environment/terrain_raster_layout.h"
#include "runtime/contracts/environment/terrain_resource_admission.h"
#include "runtime/contracts/environment/wind_field.h"
#include "runtime/contracts/content/unit_catalog_admission.h"
#include "runtime/contracts/child_of_partition_readout.h"
#include "runtime/contracts/naval_station_relation.h"
#include "components/systems/comm.h"

class IWorldBatchCompatibilityPort;

namespace runtime::backend {

// Synchronous non-owning view over an existing batch vector. RuntimeFacade
// keeps the source vector alive for the virtual call; a backend that queues
// work beyond the call boundary must make its own explicit copy.
template <typename T> class VectorBatchView {
  public:
    VectorBatchView() = default;
    VectorBatchView(const std::vector<T> &values) noexcept : values_(&values) {}
    VectorBatchView(std::vector<T> &&) = delete;
    VectorBatchView(const std::vector<T> &&) = delete;

    const std::vector<T> &get() const noexcept {
        static const std::vector<T> empty_values;
        return values_ == nullptr ? empty_values : *values_;
    }

    bool empty() const noexcept { return get().empty(); }

  private:
    const std::vector<T> *values_ = nullptr;
};

struct Configuration {
    std::size_t world_count = 0;
    std::size_t worker_threads = 1;
    std::size_t effective_worker_threads = 1;
    std::string domain_profile = "all";
    std::string pipeline_phase_policy = "semantic_causal_phases";
};

// Backend-owned failure truth.  Maintained facade callers may project this
// record, but they must not infer recovery from an exception alone.  A
// generation remains unusable until the backend reports a successful reset;
// host recreation is terminal when the native owner cannot safely reset.
struct BatchFailureStatus {
    bool healthy = true;
    std::uint64_t generation = 0;
    bool requires_host_recreate = false;
    std::string failure_reason;
};

struct ConfigureRequest {
    std::optional<std::size_t> world_count;
    std::optional<std::size_t> worker_threads;
};

enum class ContentKind : std::uint8_t {
    Database,
    UnitDefinitions,
    SelectedUnitCatalog,
};

struct ContentRequest {
    ContentKind kind = ContentKind::Database;
    const std::string *path = nullptr;
    const runtime::content::UnitCatalogRequest *unit_catalog = nullptr;
};

struct ContentResult {
    bool loaded = false;
    std::string error;
    runtime::content::UnitCatalogResult unit_catalog;
};

struct ResetRequest {
    VectorBatchView<std::uint32_t> seeds;
};

struct BatchSetup {
    VectorBatchView<std::uint32_t> seeds;
    VectorBatchView<WorldTerrainAssignment> terrain_assignments;
    VectorBatchView<WorldWindAssignment> wind_assignments;
    VectorBatchView<WorldZoneDefinition> zones;
    VectorBatchView<WorldSpawnRequest> spawn_requests;
    VectorBatchView<double> time_steps;
    VectorBatchView<WorldSunAssignment> sun_assignments;
    VectorBatchView<WorldGeodeticAnchorAssignment> geodetic_anchor_assignments;
    VectorBatchView<WorldMaritimeAssignment> maritime_assignments;
};

struct LayoutSetup {
    std::size_t world_index = 0;
    std::uint32_t seed = 0;
    const std::string *terrain_type = nullptr;
    double wind_speed_mps = 0.0;
    double wind_dir_from_deg = 0.0;
    double wind_shear_mps_per_km = 0.0;
    bool maritime_configured = false;
    double sea_state = 0.0;
    double wave_heading_deg = 0.0;
    double wave_period_s = 8.0;
    double sun_azimuth_deg = 0.0;
    double sun_elevation_deg = 45.0;
    double anchor_latitude_deg = geodesy::kDefaultGeodeticAnchor.latitude_deg;
    double anchor_longitude_deg = geodesy::kDefaultGeodeticAnchor.longitude_deg;
    double anchor_height_m = geodesy::kDefaultGeodeticAnchor.height_m;
    VectorBatchView<WorldZoneDefinition> zones;
    VectorBatchView<WorldSpawnRequest> spawn_requests;
    VectorBatchView<double> time_steps;
};

struct WorldSpawnSetup {
    const WorldSpawnRequest *request = nullptr;
};

struct TypedPlatformSpawnSetup {
    const TypedPlatformSpawnRequest *request = nullptr;
};

using SetupOperation =
    std::variant<BatchSetup, LayoutSetup, WorldSpawnSetup, TypedPlatformSpawnSetup>;

struct SetupRequest {
    SetupOperation operation = BatchSetup{};
};

struct SetupResult {
    std::vector<std::uint64_t> entity_ids;
    // Expected typed owner preflight failure; no entity was reserved. Kept
    // separate from materialization exceptions, which fence the native batch.
    std::string typed_spawn_rejection_reason;
};

struct EntityKinematics {
    double x = 0.0;
    double y = 0.0;
    double z = 0.0;
    double vx = 0.0;
    double vy = 0.0;
    double vz = 0.0;
    double heading = 0.0;
    double pitch = 0.0;
    double roll = 0.0;
};

struct EntityKinematicsWrite {
    WorldEntityRef ref{};
    EntityKinematics state{};
};

struct InputBatch {
    std::optional<EntityKinematicsWrite> kinematics_write;
    VectorBatchView<WorldPilotActionAssignment> pilot_actions;
    VectorBatchView<WorldCommandLinkAssignment> command_links;
    VectorBatchView<LaunchRequest> launch_requests;
    VectorBatchView<WorldMissionCommandMaintainedAssignment> mission_commands;
    VectorBatchView<WorldTaskOrderMaintainedAssignment> task_orders;
    VectorBatchView<WorldLeaderIntentMaintainedAssignment> leader_intents;
    VectorBatchView<WorldPilotReportMaintainedAssignment> pilot_reports;
};

struct InputResult {
    std::optional<bool> kinematics_write_result;
    std::vector<LaunchEvent> launch_events;
};

enum class AdvanceKind : std::uint8_t {
    WorldBatch,
};

struct AdvanceRequest {
    AdvanceKind kind = AdvanceKind::WorldBatch;
};

struct AdvanceResult {};

struct EvaluationRequest {};

struct EvaluationResult {};

struct EntityKinematicsRead {
    WorldEntityRef ref{};
    bool found = false;
    EntityKinematics state{};
};

struct ExportRequest {
    VectorBatchView<WorldEntityRef> refs;
    const WorldEntityRef *kinematics_ref = nullptr;
    std::optional<std::size_t> world_index;
    bool include_kinematics = false;
    bool include_recent_engagement_events = false;
    bool include_world_time_step = false;
    bool include_agent_observations = false;
    bool include_instrument_states = false;
    bool include_mission_commands = false;
    bool include_task_orders = false;
    bool include_leader_intents = false;
    bool include_pilot_reports = false;
    bool include_unit_messages = false;
};

struct ExportResult {
    std::vector<EntityKinematicsRead> kinematics;
    ::RecentEngagementEvents recent_engagement_events;
    double world_time_step = 0.0;
    std::vector<AgentObservation> agent_observations;
    std::vector<InstrumentState> instrument_states;
    std::vector<MissionCommandMaintainedBatchContract> mission_commands;
    std::vector<TaskOrderMaintainedBatchContract> task_orders;
    std::vector<LeaderIntentMaintainedBatchContract> leader_intents;
    std::vector<PilotReportMaintainedBatchContract> pilot_reports;
    std::vector<std::vector<CommPacket>> unit_messages;
};

struct Diagnostics {
    std::string backend_id;
    std::size_t world_count = 0;
    struct WorldComposition {
        std::size_t world_index = 0;
        std::string requested_manifest_sha256;
        std::string resolved_manifest_sha256;
        std::string executable_graph_sha256;
        std::string cpu_scheduler_topology_json;
        std::array<std::uint64_t, 5> scope_generations{};
    };
    std::vector<WorldComposition> world_compositions;
};

} // namespace runtime::backend

// Internal semantic execution seam. Public facade methods translate into a
// small set of backend-neutral configure/reset/setup/inject/evaluate/advance/export
// operations. Backend-private worlds, component handles, helper-selection
// flags, and device pointers do not cross this boundary.
class IWorldBatchBackend {
  public:
    virtual ~IWorldBatchBackend() = default;

    virtual runtime::backend::Configuration configuration() const noexcept = 0;
    virtual runtime::backend::BatchFailureStatus failure_status() const = 0;
    virtual void configure(const runtime::backend::ConfigureRequest &request) = 0;
    virtual runtime::backend::ContentResult
    load_content(const runtime::backend::ContentRequest &request) = 0;
    virtual int resolve_default_loadout_station(std::size_t, const std::string &,
                                                const std::string &) const {
        throw std::logic_error("selected backend does not expose default loadout stations");
    }
    virtual void reset(const runtime::backend::ResetRequest &request) = 0;
    virtual runtime::backend::SetupResult setup(const runtime::backend::SetupRequest &request) = 0;
    virtual runtime::backend::InputResult inject(const runtime::backend::InputBatch &input) = 0;
    virtual runtime::backend::EvaluationResult
    evaluate(const runtime::backend::EvaluationRequest &request) const = 0;
    virtual runtime::backend::AdvanceResult
    advance(const runtime::backend::AdvanceRequest &request) = 0;
    virtual runtime::backend::ExportResult
    export_state(const runtime::backend::ExportRequest &request) const = 0;
    virtual runtime::backend::Diagnostics diagnostics() const = 0;

    // Narrow admitted ordinary-room projection; it is not a generic state
    // export or transfer capability. Unsupported owners fail closed.
    virtual runtime::mechanisms::reference_physics::RoomTemperatureReadout
    read_room_temperature(const WorldEntityRef &, const std::string &) const {
        throw std::logic_error("selected backend does not expose room temperature readouts");
    }
    virtual bool room_temperature_readout_is_current(
        const runtime::mechanisms::reference_physics::RoomTemperatureReadout &) const {
        return false;
    }

    // Detached, owner-selected contracts only. No backend is upgraded by a
    // registry entry and an unsupported provider must not borrow the CPU seed.
    virtual const std::vector<runtime::scheduler::StageNodeManifest> &
    maintained_stage_node_manifests() const {
        static const std::vector<runtime::scheduler::StageNodeManifest> unsupported;
        return unsupported;
    }

    virtual runtime::environment::TerrainElevationReadout
    read_terrain_elevation(std::size_t, double, double) const {
        throw std::logic_error("selected backend does not expose terrain elevation readouts");
    }
    virtual bool terrain_elevation_readout_is_current(
        const runtime::environment::TerrainElevationReadout &) const {
        return false;
    }
    virtual std::optional<runtime::environment::TerrainElevationRegion>
    read_terrain_elevation_region(std::size_t, runtime::environment::TerrainCellBounds) const {
        return std::nullopt;
    }
    virtual bool set_terrain_raster_layout(std::size_t, runtime::environment::TerrainRasterLayout) {
        return false;
    }
    virtual runtime::environment::TerrainResourceAdmission
    admit_terrain_resource(const runtime::environment::TerrainResourceRequest &,
                           const runtime::environment::TerrainElevationReadout &) {
        return runtime::environment::TerrainResourceAdmission::UnsupportedBackend;
    }

    virtual runtime::environment::WindFieldReadout read_wind_field(std::size_t, double) const {
        throw std::logic_error("selected backend does not expose wind Field readouts");
    }
    virtual bool
    wind_field_readout_is_current(const runtime::environment::WindFieldReadout &) const {
        return false;
    }
    virtual runtime::environment::WindFieldWriter
    bind_wind_field_writer(std::string, const runtime::environment::WindFieldReadout &) {
        throw std::logic_error("selected backend does not admit wind Field writers");
    }
    virtual runtime::environment::WindFieldAdmission
    commit_wind_field(const runtime::environment::WindFieldParameters &,
                      const runtime::environment::WindFieldWriter &) {
        throw std::logic_error("selected backend does not admit wind Field writers");
    }

    // Read-only projection of an existing native relation. No generic pair or
    // hierarchy-write authority is added by this seam.
    virtual runtime::state::ChildOfPartitionReadout
    read_child_of_partition(const WorldEntityRef &) const {
        throw std::logic_error("selected backend does not expose ChildOf partitions");
    }
    virtual bool
    child_of_partition_is_current(const runtime::state::ChildOfPartitionReadout &) const {
        return false;
    }

    virtual runtime::naval::StationRelationReadout
    read_station_relations(std::size_t, std::vector<std::uint64_t>) const {
        throw std::logic_error("selected backend does not expose station relations");
    }
    virtual bool
    station_relations_are_current(const runtime::naval::StationRelationReadout &) const {
        return false;
    }
    virtual runtime::naval::StationRelationWriter
    bind_station_relation_writer(std::string, const runtime::naval::StationRelationReadout &) {
        throw std::logic_error("selected backend does not admit station relation writers");
    }
    virtual void
    commit_station_relations(const runtime::naval::StationRelationWriter &,
                             const std::vector<runtime::naval::StationRelationUpdate> &) {
        throw std::logic_error("selected backend does not commit station relations");
    }

    // Native identity/branch seam. Implementations must bind these facts to
    // their own engine state and return a child owner with an independent
    // state-transfer resource; a missing implementation fails closed at the
    // facade boundary.
    virtual std::uint64_t native_runtime_world_generation(std::size_t) const {
        throw std::logic_error("selected backend does not expose native runtime world identity");
    }

    virtual RuntimeNativeSnapshotFacts native_snapshot_facts(std::size_t) const {
        throw std::logic_error("selected backend does not expose native identity facts");
    }
    virtual RuntimeNativeSnapshotExpectation native_snapshot_expectation(std::size_t) const {
        throw std::logic_error("selected backend does not expose native snapshot expectations");
    }
    virtual RuntimeNativeWorldCheckpoint capture_world_batch(const std::vector<WorldEntityRef> &) {
        throw std::logic_error("selected backend does not capture World batch checkpoints");
    }
    virtual std::vector<WorldEntityRef> restore_world_batch(const RuntimeNativeWorldCheckpoint &) {
        throw std::logic_error("selected backend does not restore World batch checkpoints");
    }
    virtual RuntimeNativeSnapshotCheckResult
    validate_native_snapshot_expectation(std::size_t,
                                         const RuntimeNativeSnapshotExpectation &) const {
        return {.status = RuntimeNativeSnapshotCheckStatus::SourceRejected,
                .diagnostic = "selected backend does not expose native snapshot expectations"};
    }
    virtual RuntimeNativeBranchForkResult
    fork_native_branch_if_current(std::size_t, const RuntimeNativeSnapshotExpectation &,
                                  std::string, std::uint64_t) {
        return {.status = RuntimeNativeBranchForkStatus::SourceRejected,
                .diagnostic = "selected backend does not expose native child branches"};
    }
    virtual std::unique_ptr<RuntimeFacadeNativeBranch> fork_native_branch(std::size_t, std::string,
                                                                          std::uint64_t) {
        throw std::logic_error("selected backend does not expose native child branches");
    }

    // Quarantined adapter for legacy CPU/GPU-helper compatibility APIs. It is
    // optional and is not part of the semantic contract a resident backend
    // must implement.
    virtual const IWorldBatchCompatibilityPort *compatibility_port() const noexcept {
        return nullptr;
    }
};
