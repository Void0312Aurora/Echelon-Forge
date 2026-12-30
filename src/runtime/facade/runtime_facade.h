#pragma once

#include <echelon_forge/runtime_contracts/runtime_identity.h>

#include <cstddef>
#include <cstdint>
#include <memory>
#include <optional>
#include <string>
#include <vector>

#include "runtime/facade/runtime_facade_export.h"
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

class IWorldBatchBackend;
struct RuntimeFacadeIdentity;
struct RuntimeRestoredWorld;
struct RuntimeRestoredBatch;
struct WorldBatchVisualBindingCompatibilityScene;
struct RecentEngagementEvents;
namespace runtime::facade::testing {
class RuntimeFacadeTestAccess;
}

class EF_RUNTIME_FACADE_API RuntimeFacade {
  public:
    explicit RuntimeFacade(std::size_t world_count = 0);
    RuntimeFacade(std::size_t world_count, std::string resolved_execution_plan_json);
    // Explicitly demarcated development composition path (#392, #391).
    // Non-baseline domain masks or alternate pipeline phase policies construct
    // an uncertified development facade (admitted_composition unset,
    // composition_certification_status() == "uncertified_development",
    // export_composition_evidence() fail-closed). Exact baseline options
    // ("all", "semantic_causal_phases") delegate to the certified default path.
    [[nodiscard]] static RuntimeFacade
    create_development_composition(std::size_t world_count, std::string domain_profile,
                                   std::string pipeline_phase_policy = "semantic_causal_phases");
    explicit RuntimeFacade(const RuntimeBatchConfig &config);
    RuntimeFacade(RuntimeFacade &&) noexcept;
    RuntimeFacade &operator=(RuntimeFacade &&) noexcept;
    RuntimeFacade(const RuntimeFacade &) = delete;
    RuntimeFacade &operator=(const RuntimeFacade &) = delete;
    ~RuntimeFacade();

    void configure_batch(const RuntimeBatchConfig &config);
    RuntimeBatchConfig batch_config() const noexcept;
    [[nodiscard]] std::string domain_profile() const;
    [[nodiscard]] std::string pipeline_phase_policy() const;
    [[nodiscard]] std::string composition_certification_status() const;
    [[nodiscard]] RuntimeBatchFailureStatus batch_failure_status() const;
    RuntimeCapabilities capabilities() const noexcept;
    // Only a healthy, certified realized owner exposes this detached view.
    // The returned contract copies are not execution tickets or run receipts.
    [[nodiscard]] std::vector<runtime::scheduler::StageNodeManifest>
    maintained_stage_node_manifests() const;
    [[nodiscard]] RuntimeCompositionEvidenceResult export_composition_evidence() const;
    [[nodiscard]] RuntimeCompositionEvidenceComparison
    compare_composition_evidence(const RuntimeCompositionEvidence &expected) const;
    RuntimeBackendAdmission admit_backend_request(const RuntimeBackendRequest &request) const;
    RuntimeFidelityAdmission admit_fidelity_request(const RuntimeFidelityRequest &request) const;

    // One admitted ordinary-room source; derived readout, never transfer.
    // A bare ref is a legacy owner-local selection, not an epoch-bearing identity.
    [[nodiscard]] runtime::mechanisms::reference_physics::RoomTemperatureReadout
    read_room_temperature(const WorldEntityRef &ref, const std::string &unit = "kelvin") const;
    [[nodiscard]] bool room_temperature_readout_is_current(
        const runtime::mechanisms::reference_physics::RoomTemperatureReadout &readout) const;

    // Existing effective scalar terrain source, not a datum-aware surface query.
    [[nodiscard]] runtime::environment::TerrainElevationReadout
    read_terrain_elevation(std::size_t world_index, double x_m, double y_m) const;
    [[nodiscard]] bool terrain_elevation_readout_is_current(
        const runtime::environment::TerrainElevationReadout &readout) const;
    // Measured cell extrema, not a surface/datum conversion or a write grant.
    [[nodiscard]] std::optional<runtime::environment::TerrainElevationRegion>
    read_terrain_elevation_region(std::size_t world_index,
                                  runtime::environment::TerrainCellBounds bounds) const;
    [[nodiscard]] bool terrain_elevation_region_is_current(
        const runtime::environment::TerrainElevationRegion &region) const;
    [[nodiscard]] std::optional<runtime::environment::TerrainElevationRegion>
    correspond_terrain_elevation_region(
        const runtime::environment::TerrainElevationRegion &prior) const;
    [[nodiscard]] std::optional<runtime::environment::TerrainElevationRegion>
    refine_terrain_elevation_region(const runtime::environment::TerrainElevationRegion &parent,
                                    runtime::environment::TerrainCellBounds child) const;
    bool set_terrain_raster_layout(std::size_t world_index,
                                   runtime::environment::TerrainRasterLayout layout);
    // Exact existing metric population; current owner-issued readout is the
    // operation precondition, not a resource grant or state-transfer payload.
    runtime::environment::TerrainResourceAdmission
    admit_terrain_resource(const runtime::environment::TerrainResourceRequest &request,
                           const runtime::environment::TerrainElevationReadout &expected);

    [[nodiscard]] runtime::environment::WindFieldReadout read_wind_field(std::size_t world_index,
                                                                         double altitude_m) const;
    [[nodiscard]] bool
    wind_field_readout_is_current(const runtime::environment::WindFieldReadout &readout) const;
    [[nodiscard]] runtime::environment::WindFieldWriter
    bind_wind_field_writer(std::string writer_id,
                           const runtime::environment::WindFieldReadout &expected);
    runtime::environment::WindFieldAdmission
    commit_wind_field(const runtime::environment::WindFieldParameters &parameters,
                      const runtime::environment::WindFieldWriter &writer);

    // Selected top-level SimObject subtree only; copied index, no mutation grant.
    [[nodiscard]] runtime::state::ChildOfPartitionReadout
    read_child_of_partition(const WorldEntityRef &root) const;
    [[nodiscard]] bool
    child_of_partition_is_current(const runtime::state::ChildOfPartitionReadout &readout) const;

    [[nodiscard]] runtime::naval::StationRelationReadout
    read_station_relations(std::size_t world_index, std::vector<std::uint64_t> source_ids) const;
    [[nodiscard]] bool
    station_relations_are_current(const runtime::naval::StationRelationReadout &readout) const;
    [[nodiscard]] runtime::naval::StationRelationWriter
    bind_station_relation_writer(std::string writer_id,
                                 const runtime::naval::StationRelationReadout &expected);
    void
    commit_station_relations(const runtime::naval::StationRelationWriter &writer,
                             const std::vector<runtime::naval::StationRelationUpdate> &updates);

    // One published native owner; values are neither permissions nor snapshots.
    // Currentness checks are caller-serialized owner operations, not active
    // leases or access to retained runtime storage.
    [[nodiscard]] echelon_forge::runtime_contracts::v1::RuntimeIncarnationRef
    runtime_incarnation_ref() const;
    [[nodiscard]] echelon_forge::runtime_contracts::v1::RuntimeWorldRef
    runtime_world_ref(std::size_t world_index = 0) const;
    [[nodiscard]] bool runtime_world_ref_is_current(
        const echelon_forge::runtime_contracts::v1::RuntimeWorldRef &expected) const;
    // Entity scope is the admitted ordinary room only, not generic entity access.
    [[nodiscard]] echelon_forge::runtime_contracts::v1::RuntimeEntityRef runtime_entity_ref(
        const runtime::mechanisms::reference_physics::RoomTemperatureReadout &readout) const;
    [[nodiscard]] bool runtime_entity_ref_is_current(
        const echelon_forge::runtime_contracts::v1::RuntimeEntityRef &expected) const;

    // Selected ordinary-room episode, on one actual single-world facade.
    // Selection does not advance or grant access to the world. Existing step_batch
    // tracks internal attempts; it admits the public request/result together only
    // after successful exact publication. Only the latest completion is current.
    [[nodiscard]] echelon_forge::runtime_contracts::v1::RuntimeEpisodeRef runtime_episode_ref(
        const runtime::mechanisms::reference_physics::RoomTemperatureReadout &readout);
    [[nodiscard]] bool runtime_episode_ref_is_current(
        const echelon_forge::runtime_contracts::v1::RuntimeEpisodeRef &expected) const;
    [[nodiscard]] echelon_forge::runtime_contracts::v1::RuntimeRequestRef runtime_request_ref(
        const runtime::mechanisms::reference_physics::RoomTemperatureReadout &readout) const;
    [[nodiscard]] bool runtime_request_ref_is_current(
        const echelon_forge::runtime_contracts::v1::RuntimeRequestRef &expected) const;
    [[nodiscard]] echelon_forge::runtime_contracts::v1::RuntimeResultRef runtime_result_ref(
        const runtime::mechanisms::reference_physics::RoomTemperatureReadout &readout) const;
    [[nodiscard]] bool runtime_result_ref_is_current(
        const echelon_forge::runtime_contracts::v1::RuntimeResultRef &expected) const;

    [[nodiscard]] RuntimeNativeSnapshotFacts
    native_snapshot_facts(std::size_t world_index = 0) const;
    // As with the existing native branch API, serialize owner operations.
    // The expectation is local to the source epoch, not a historical snapshot.
    [[nodiscard]] RuntimeNativeSnapshotExpectation
    native_snapshot_expectation(std::size_t world_index = 0) const;
    // Complete default CPU batch, with one expectation per World in index
    // order. The selection may interleave Worlds and does not limit capture.
    [[nodiscard]] RuntimeNativeWorldCheckpoint
    capture_world_batch(const std::vector<RuntimeNativeSnapshotExpectation> &expected,
                        const std::vector<WorldEntityRef> &refs);
    [[nodiscard]] static RuntimeRestoredBatch
    restore_world_batch(const RuntimeNativeWorldCheckpoint &checkpoint);
    // Exact single-World CPU history. The ordered selection is resolved in the
    // new owner; restore never mutates an existing facade or renews a branch.
    [[nodiscard]] RuntimeNativeWorldCheckpoint
    capture_single_world(const RuntimeNativeSnapshotExpectation &expected,
                         const std::vector<std::uint64_t> &entity_ids);
    [[nodiscard]] static RuntimeRestoredWorld
    restore_single_world(const RuntimeNativeWorldCheckpoint &checkpoint);
    [[nodiscard]] RuntimeNativeSnapshotCheckResult
    validate_native_snapshot_expectation(std::size_t world_index,
                                         const RuntimeNativeSnapshotExpectation &expected) const;
    [[nodiscard]] RuntimeNativeBranchForkResult
    fork_native_branch_if_current(std::size_t world_index,
                                  const RuntimeNativeSnapshotExpectation &expected,
                                  std::string intervention_digest, std::uint64_t horizon = 1);
    [[nodiscard]] std::unique_ptr<RuntimeFacadeNativeBranch>
    fork_native_branch(std::size_t world_index, std::string intervention_digest,
                       std::uint64_t horizon = 1);

    std::size_t world_count() const noexcept;
    void resize(std::size_t world_count);
    void set_worker_threads(std::size_t worker_threads) noexcept;
    std::size_t worker_threads() const noexcept;
    std::size_t effective_worker_threads() const noexcept;

    bool load_database(const std::string &path);
    bool load_unit_definitions(const std::string &path, std::string *error = nullptr);
    [[nodiscard]] runtime::content::UnitCatalogResult
    admit_unit_catalog(const runtime::content::UnitCatalogRequest &request);
    // Detached factory configuration, not live inventory or action authority.
    // Select the lowest authored station carrying this exact store name.
    [[nodiscard]] int resolve_default_loadout_station(std::size_t world_index,
                                                      const std::string &platform,
                                                      const std::string &store) const;

    void reset_batch(const BatchResetRequest &request = {});
    std::vector<uint64_t> apply_world_setup_batch(
        const std::vector<uint32_t> &seeds,
        const std::vector<WorldTerrainAssignment> &terrain_assignments,
        const std::vector<WorldWindAssignment> &wind_assignments,
        const std::vector<WorldZoneDefinition> &zones,
        const std::vector<WorldSpawnRequest> &requests, const std::vector<double> &time_steps = {},
        const std::vector<WorldSunAssignment> &sun_assignments = {},
        const std::vector<WorldGeodeticAnchorAssignment> &geodetic_anchor_assignments = {},
        const std::vector<WorldMaritimeAssignment> &maritime_assignments = {});
    BatchWorldSetupResult apply_world_setup(const BatchWorldSetupRequest &request);
    RuntimeWorldLayoutResult apply_world_layout(const RuntimeWorldLayoutRequest &request);
    double world_time_step(std::size_t world_index) const;
    std::vector<std::vector<std::uint64_t>>
    get_sensor_candidate_ids_batch(const std::vector<WorldEntityRef> &refs,
                                   bool use_gpu = false) const;
    std::vector<std::vector<std::uint64_t>>
    get_visual_candidate_ids_batch(const std::vector<WorldEntityRef> &refs,
                                   double range_m = 25000.0, bool use_gpu = false) const;
    std::vector<std::vector<std::uint64_t>>
    get_comm_candidate_ids_batch(const std::vector<WorldEntityRef> &refs,
                                 bool use_gpu = false) const;
    // Maintained facade-owned wrapper. Candidate-id assembly stays at the
    // facade boundary while raw scene assembly remains in a named compatibility
    // helper beneath the runtime quarantine surface.
    std::vector<WorldBatchVisualBindingCompatibilityScene>
    collect_visual_binding_compatibility_scenes_batch(const std::vector<WorldEntityRef> &refs,
                                                      int downsample, bool use_gpu = false) const;
    void set_pilot_actions_batch(const std::vector<WorldPilotActionAssignment> &assignments);
    void set_command_links_batch(const std::vector<WorldCommandLinkAssignment> &assignments);
    std::vector<LaunchEvent>
    apply_launch_requests_batch(const std::vector<LaunchRequest> &requests);
    void set_mission_commands_maintained_batch(
        const std::vector<WorldMissionCommandMaintainedAssignment> &assignments);
    void set_task_orders_maintained_batch(
        const std::vector<WorldTaskOrderMaintainedAssignment> &assignments);
    std::vector<TaskOrderMaintainedBatchContract>
    get_task_orders_maintained_batch(const std::vector<WorldEntityRef> &refs) const;
    void set_leader_intents_maintained_batch(
        const std::vector<WorldLeaderIntentMaintainedAssignment> &assignments);
    void set_pilot_reports_maintained_batch(
        const std::vector<WorldPilotReportMaintainedAssignment> &assignments);
    void step_batch();
    std::vector<AgentObservation>
    get_agent_observations_batch(const std::vector<WorldEntityRef> &refs) const;
    std::vector<InstrumentState>
    get_instrument_states_batch(const std::vector<WorldEntityRef> &refs) const;
    std::vector<MissionCommandMaintainedBatchContract>
    get_mission_commands_maintained_batch(const std::vector<WorldEntityRef> &refs) const;
    std::vector<LeaderIntentMaintainedBatchContract>
    get_leader_intents_maintained_batch(const std::vector<WorldEntityRef> &refs) const;
    std::vector<PilotReportMaintainedBatchContract>
    get_pilot_reports_maintained_batch(const std::vector<WorldEntityRef> &refs) const;
    std::vector<std::vector<CommPacket>>
    get_unit_messages_batch(const std::vector<WorldEntityRef> &refs) const;
    ObservationBatchPacket export_observation_packet(const std::vector<WorldEntityRef> &refs) const;
    ObservationBatchPacket export_observation_packet(const ObservationBatchRequest &request) const;
    // Explicit owner publication, distinct from legacy detached packet export.
    // One default-native World per request. Caller serializes source/lifecycle
    // operations. Failed preparation leaves the prior publication untouched;
    // source mutation still independently makes that prior value stale.
    [[nodiscard]] RuntimeObservationPublication
    publish_observation_packet(const ObservationBatchRequest &request);
    [[nodiscard]] bool
    observation_publication_is_current(const RuntimeObservationPublication &publication) const;
    TaskingBatchPacket export_tasking_packet(const TaskingBatchRequest &request) const;
    EngagementEventPacket
    export_engagement_event_packet(const EngagementBatchRequest &request) const;
    std::vector<DiagnosticsTrace>
    export_diagnostics_traces(const EngagementBatchRequest &request) const;
    RuntimeWindowResult run_window(const RuntimeWindowRequest &request);

  private:
    struct DevelopmentCompositionTag {};
    RuntimeFacade(DevelopmentCompositionTag, std::size_t world_count, std::string domain_profile,
                  std::string pipeline_phase_policy);
    friend class runtime::facade::testing::RuntimeFacadeTestAccess;
    RecentEngagementEvents export_recent_engagement_events_for_world(std::size_t world_index) const;
    std::vector<WorldBatchVisualBindingCompatibilityScene>
    collect_visual_binding_compatibility_scenes_from_candidate_ids_batch(
        const std::vector<WorldEntityRef> &refs,
        const std::vector<std::vector<std::uint64_t>> &candidate_ids_batch, int downsample) const;
    ObservationBatchPacket build_observation_packet(const ObservationBatchRequest &request) const;
    TaskingBatchPacket build_tasking_packet(const TaskingBatchRequest &request) const;

    // Single execution owner, materialized by the admitted backend provider
    // behind the internal backend SPI.
    std::unique_ptr<IWorldBatchBackend> runtime_;
    // Internal construction identity used to seal composition evidence. It is
    // deliberately absent from the public DTO surface.
    std::shared_ptr<RuntimeFacadeIdentity> identity_;
};

struct RuntimeRestoredWorld {
    RuntimeFacade facade;
    std::vector<std::uint64_t> entity_ids;
};

struct RuntimeRestoredBatch {
    RuntimeFacade facade;
    std::vector<WorldEntityRef> refs;
};
