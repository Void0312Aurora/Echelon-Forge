#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <exception>
#include <functional>
#include <memory>
#include <string>
#include <vector>

#include "components/physics/instruments.h"
#include "core/engine/simulation_kernel.h"
#include "core/engine/world_batch_visual_binding_compatibility_types.h"
#include "core/interfaces/observation.h"
#include "runtime/contracts/mechanisms/room_temperature_readout.h"
#include "runtime/contracts/stage_node_manifest_registry.h"
#include "runtime/contracts/world_batch_contracts.h"
#include "runtime/contracts/platform_capability_contracts.h"
#include "runtime/contracts/content/unit_catalog_admission.h"

namespace content {
class UnitCatalogSnapshot;
}
namespace runtime::contracts {
struct NativeWorldBatchCheckpoint;
}

struct WorldEntityKinematics {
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

struct WorldCompositionDiagnostics {
    std::size_t world_index = 0;
    std::string requested_manifest_sha256;
    std::string resolved_manifest_sha256;
    std::string executable_graph_sha256;
    std::string cpu_scheduler_topology_json;
    std::array<std::uint64_t, 5> scope_generations{};
};

class WorldBatchRuntime {
  public:
    explicit WorldBatchRuntime(size_t world_count = 0);
    WorldBatchRuntime(size_t world_count, SimulationKernelCompositionOptions composition_options);
    WorldBatchRuntime(size_t world_count, std::string resolved_execution_plan_json);
    WorldBatchRuntime(size_t world_count, std::string resolved_execution_plan_json,
                      SimulationKernelCompositionOptions composition_options);
    WorldBatchRuntime(const WorldBatchRuntime &) = delete;
    WorldBatchRuntime &operator=(const WorldBatchRuntime &) = delete;
    WorldBatchRuntime(WorldBatchRuntime &&) noexcept = default;
    WorldBatchRuntime &operator=(WorldBatchRuntime &&) noexcept = default;
    ~WorldBatchRuntime() = default;

    size_t world_count() const noexcept { return worlds_.size(); }
    [[nodiscard]] runtime::systems::ContributionDomain domain_mask() const noexcept {
        return composition_options_.domain_mask;
    }
    [[nodiscard]] runtime::systems::PipelinePhasePolicy pipeline_phase_policy() const noexcept {
        return composition_options_.phase_policy;
    }
    void resize(size_t world_count);
    void set_worker_threads(size_t worker_threads) noexcept { worker_threads_ = worker_threads; }
    size_t worker_threads() const noexcept { return worker_threads_; }
    size_t effective_worker_threads() const noexcept;

    // A state-mutating batch or world failure fail-closes maintained batch entry
    // points for this runtime generation; partial batch continuation is never
    // implicit. Raw quarantine access remains available for diagnostics.
    // Callers may either recover the entire generation via reset_batch, or
    // recover failed worlds individually via reset_world (restoring batch health
    // once all failed worlds recover and no global dispatch fault is active).
    // While a sibling world is failed-closed, healthy worlds remain explicitly
    // runnable only through step_world_isolated(). An unfinished native pipeline
    // remains terminal for both reset_world and reset_batch and requires host
    // process recreation instead.
    [[nodiscard]] bool batch_healthy() const noexcept { return batch_healthy_; }
    [[nodiscard]] std::string batch_failure_reason() const;
    // Per-world fault isolation (#429): inspect failed worlds, explicitly step
    // healthy siblings without implicit batch continuation, and recover
    // individual worlds without resetting healthy siblings. Concurrent worker
    // failures are captured per world and aggregated serially after worker join
    // in ascending world-index order; batch_failure_reason() deterministically
    // selects the lowest-index failing world unless a global dispatch error occurred.
    [[nodiscard]] bool world_healthy(size_t index) const;
    [[nodiscard]] std::string world_failure_reason(size_t index) const;
    void reset_world(size_t index, uint32_t seed = 42);
    void step_world_isolated(size_t index);
    // An unfinished Flecs callback scope is terminal for its host process.
    // This diagnostic remains readable through the failed-generation fence.
    [[nodiscard]] bool batch_requires_host_recreate() const;
    // Native-owned batch generation. A failed batch retains its generation;
    // successful reset_batch creates the next generation.
    [[nodiscard]] std::uint64_t batch_generation() const noexcept { return batch_generation_; }
    [[nodiscard]] runtime::platform_capabilities::ResolvedPlatformSpawnPlan
    resolve_factory_platform_spawn_plan(std::size_t world_index,
                                        const std::string &type_name) const;
    [[nodiscard]] std::vector<runtime::scheduler::StageNodeManifest>
    maintained_stage_node_manifests() const;

    std::uint64_t spawn_unit_from_world_spawn_request(const WorldSpawnRequest &request);
    std::uint64_t spawn_typed_platform_unit(const TypedPlatformSpawnRequest &request);
    [[nodiscard]] runtime::mechanisms::reference_physics::RoomTemperatureReadout
    read_room_temperature(const WorldEntityRef &ref, const std::string &unit) const;
    [[nodiscard]] bool room_temperature_readout_is_current(
        const runtime::mechanisms::reference_physics::RoomTemperatureReadout &readout) const;
    [[nodiscard]] runtime::environment::TerrainElevationReadout
    read_terrain_elevation(std::size_t world_index, double x_m, double y_m) const;
    [[nodiscard]] std::optional<runtime::environment::TerrainElevationRegion>
    read_terrain_elevation_region(std::size_t world_index,
                                  runtime::environment::TerrainCellBounds bounds) const;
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
    [[nodiscard]] bool terrain_elevation_readout_is_current(
        const runtime::environment::TerrainElevationReadout &readout) const;
    bool set_terrain_raster_layout(std::size_t world_index,
                                   IEnvironmentModel::TerrainRasterLayout layout);
    runtime::environment::TerrainResourceAdmission
    admit_terrain_resource(const runtime::environment::TerrainResourceRequest &request,
                           const runtime::environment::TerrainElevationReadout &expected);
    // Trusted native setup owner selects one exact replacement contributor.
    // Binding explicitly grants only this setup write; source/read identities
    // and Policy decisions never imply it. Operations remain caller-serialized.
    [[nodiscard]] runtime::environment::TerrainResourceWriter
    bind_terrain_resource_writer(std::string writer_id,
                                 const runtime::environment::TerrainElevationReadout &expected);
    runtime::environment::TerrainResourceAdmission
    commit_terrain_resource(const runtime::environment::TerrainResourceRequest &request,
                            const runtime::environment::TerrainResourceWriter &writer);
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
    bool try_get_entity_kinematics(const WorldEntityRef &ref, WorldEntityKinematics *state) const;
    bool try_set_entity_kinematics(const WorldEntityRef &ref, const WorldEntityKinematics &state);
    RecentEngagementEvents export_recent_engagement_events(size_t world_index) const;
    [[nodiscard]] std::vector<WorldCompositionDiagnostics> composition_diagnostics() const;

    [[nodiscard]] runtime::contracts::NativeWorldBatchCheckpoint
    capture_world_batch(const std::vector<std::uint64_t> &steps,
                        const std::vector<WorldEntityRef> &refs);
    [[nodiscard]] std::vector<WorldEntityRef>
    restore_world_batch(const runtime::contracts::NativeWorldBatchCheckpoint &checkpoint);

    // Raw escape hatch only. Maintained facade code should
    // use batch-owned helper methods instead of keeping raw SimulationKernel handles.
    SimulationKernel &world_raw_quarantine(size_t index);
    const SimulationKernel &world_raw_quarantine(size_t index) const;

    void reset_batch(const std::vector<uint32_t> &seeds = {});
    void step_batch();
    void step_worlds(const std::vector<uint64_t> &world_indices);

    bool load_database(const std::string &path);
    bool load_unit_definitions(const std::string &path, std::string *error = nullptr);
    runtime::content::UnitCatalogResult
    admit_unit_catalog(const runtime::content::UnitCatalogRequest &request);
    [[nodiscard]] int resolve_default_loadout_station(std::size_t world_index,
                                                      const std::string &platform,
                                                      const std::string &store) const;
    void set_time_step(double dt);
    void clear_zones_batch(const std::vector<uint64_t> &world_indices = {});
    std::vector<uint64_t> spawn_units_batch(const std::vector<WorldSpawnRequest> &requests);
    std::vector<uint64_t> apply_world_setup_batch(
        const std::vector<uint32_t> &seeds,
        const std::vector<WorldTerrainAssignment> &terrain_assignments,
        const std::vector<WorldWindAssignment> &wind_assignments,
        const std::vector<WorldZoneDefinition> &zones,
        const std::vector<WorldSpawnRequest> &requests, const std::vector<double> &time_steps = {},
        const std::vector<WorldSunAssignment> &sun_assignments = {},
        const std::vector<WorldGeodeticAnchorAssignment> &geodetic_anchor_assignments = {},
        const std::vector<WorldMaritimeAssignment> &maritime_assignments = {});
    std::vector<uint64_t> apply_world_layout(
        std::size_t world_index, std::uint32_t seed, const std::string &terrain_type,
        double wind_speed_mps, double wind_dir_from_deg, double wind_shear_mps_per_km,
        bool maritime_configured, double sea_state, double wave_heading_deg, double wave_period_s,
        const std::vector<WorldZoneDefinition> &zones,
        const std::vector<WorldSpawnRequest> &requests, const std::vector<double> &time_steps = {},
        double sun_azimuth_deg = 0.0, double sun_elevation_deg = 45.0,
        const WorldGeodeticAnchorAssignment &geodetic_anchor = {});
    double world_time_step(std::size_t world_index) const;

    void set_pilot_actions_batch(const std::vector<WorldPilotActionAssignment> &assignments);
    void set_command_links_batch(const std::vector<WorldCommandLinkAssignment> &assignments);
    std::vector<LaunchEvent>
    apply_launch_requests_batch(const std::vector<LaunchRequest> &requests);
    void apply_control_inputs_batch(
        const std::vector<WorldPilotActionAssignment> &pilots,
        const std::vector<WorldMissionCommandMaintainedAssignment> &missions);
    void set_mission_commands_maintained_batch(
        const std::vector<WorldMissionCommandMaintainedAssignment> &assignments);
    std::vector<MissionCommandMaintainedBatchContract>
    get_mission_commands_maintained_batch(const std::vector<WorldEntityRef> &refs) const;
    void set_task_orders_maintained_batch(
        const std::vector<WorldTaskOrderMaintainedAssignment> &assignments);
    std::vector<TaskOrderMaintainedBatchContract>
    get_task_orders_maintained_batch(const std::vector<WorldEntityRef> &refs) const;
    void set_leader_intents_maintained_batch(
        const std::vector<WorldLeaderIntentMaintainedAssignment> &assignments);
    std::vector<LeaderIntentMaintainedBatchContract>
    get_leader_intents_maintained_batch(const std::vector<WorldEntityRef> &refs) const;
    void set_pilot_reports_maintained_batch(
        const std::vector<WorldPilotReportMaintainedAssignment> &assignments);
    std::vector<PilotReportMaintainedBatchContract>
    get_pilot_reports_maintained_batch(const std::vector<WorldEntityRef> &refs) const;

    std::vector<AgentObservation>
    get_agent_observations_batch(const std::vector<WorldEntityRef> &refs) const;
    std::vector<InstrumentState>
    get_instrument_states_batch(const std::vector<WorldEntityRef> &refs) const;
    std::vector<MissionCommand>
    get_mission_commands_batch(const std::vector<WorldEntityRef> &refs) const;
    std::vector<LeaderIntent>
    get_leader_intents_batch(const std::vector<WorldEntityRef> &refs) const;
    std::vector<PilotReport> get_pilot_reports_batch(const std::vector<WorldEntityRef> &refs) const;
    std::vector<std::vector<CommPacket>>
    get_unit_messages_batch(const std::vector<WorldEntityRef> &refs) const;

    std::vector<std::vector<uint64_t>>
    get_sensor_candidate_ids_batch(const std::vector<WorldEntityRef> &refs,
                                   bool use_gpu = false) const;
    std::vector<std::vector<uint64_t>>
    get_visual_candidate_ids_batch(const std::vector<WorldEntityRef> &refs,
                                   double range_m = 25000.0, bool use_gpu = false) const;
    std::vector<std::vector<uint64_t>>
    get_comm_candidate_ids_batch(const std::vector<WorldEntityRef> &refs,
                                 bool use_gpu = false) const;
    std::vector<WorldBatchVisualBindingCompatibilityScene>
    collect_visual_binding_compatibility_scenes_from_candidate_ids_batch(
        const std::vector<WorldEntityRef> &refs, int downsample,
        const std::vector<std::vector<uint64_t>> &candidate_ids_batch) const;
    // Raw escape hatch only. Maintained facade code should
    // own candidate-id assembly and route scene collection through the named
    // helper above instead of adding new raw-world call sites.
    std::vector<WorldBatchVisualBindingCompatibilityScene>
    collect_visual_binding_compatibility_scenes_batch(const std::vector<WorldEntityRef> &refs,
                                                      int downsample, bool use_gpu = false) const;

  private:
    void execute_for_index(size_t task_count, size_t requested_threads,
                           std::function<void(size_t)> fn) const;
    void parallel_for_index(size_t task_count, size_t requested_threads,
                            std::function<void(size_t)> fn) const;
    void ensure_batch_healthy() const;
    void ensure_world_healthy(size_t index) const;
    void record_batch_failure(std::exception_ptr failure) const noexcept;
    void record_world_failure(size_t index, std::exception_ptr failure) const noexcept;
    void finalize_world_step_batch(std::vector<std::exception_ptr> &worker_failures,
                                   std::exception_ptr dispatch_failure) const;
    void refresh_batch_health_from_worlds() const noexcept;
    size_t resolve_worker_threads(size_t task_count) const noexcept;
    static InstrumentState safe_get_instrument_state(const SimulationKernel &world,
                                                     uint64_t entity_id);
    SimulationKernel &checked_world(size_t index);
    const SimulationKernel &checked_world(size_t index) const;

    // Retained owner-admitted selection; grow/shrink never silently restores
    // the default composition for newly materialized worlds.
    std::string resolved_execution_plan_json_;
    SimulationKernelCompositionOptions composition_options_{};
    runtime::composition_contracts::BuiltinExecutionProfile execution_profile_ =
        runtime::composition_contracts::BuiltinExecutionProfile::DefaultCompatibility;
    std::vector<std::unique_ptr<SimulationKernel>> worlds_;
    std::shared_ptr<const content::UnitCatalogSnapshot> unit_catalog_snapshot_;
    size_t worker_threads_ = 1;
    mutable bool batch_healthy_ = true;
    mutable bool global_batch_failure_ = false;
    mutable std::exception_ptr batch_failure_;
    // Byte-addressed health flags (never std::vector<bool>) to guarantee
    // independently addressable per-world slots; mutated only on the caller
    // thread after workers join.
    mutable std::vector<std::uint8_t> world_healthy_;
    mutable std::vector<std::exception_ptr> world_failures_;
    std::uint64_t batch_generation_ = 1;
};
