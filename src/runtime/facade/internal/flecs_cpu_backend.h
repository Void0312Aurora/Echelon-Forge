#pragma once

#include <cstddef>

#include "runtime/facade/internal/world_batch_backend.h"
#include "runtime/facade/internal/world_batch_compatibility_port.h"
#include "runtime/facade/runtime_facade_internal.h"

// Defined with the native branch owner; the engine type comes from the seam.
std::unique_ptr<RuntimeFacadeNativeBranch>
make_runtime_facade_native_branch(SimulationKernel &source, std::uint64_t step,
                                  std::string intervention_digest, std::uint64_t horizon);

// Same codec-backed owner paths used by the maintained branch facade.
RuntimeNativeSnapshotFacts read_runtime_native_snapshot_facts(SimulationKernel &source,
                                                              std::uint64_t step);
RuntimeNativeSnapshotExpectation read_runtime_native_snapshot_expectation(SimulationKernel &source,
                                                                          std::uint64_t step);
RuntimeNativeSnapshotCheckResult
validate_runtime_native_snapshot_expectation(SimulationKernel &source, std::uint64_t step,
                                             const RuntimeNativeSnapshotExpectation &expected);
std::optional<RuntimeNativeBranchForkResult> check_runtime_native_snapshot_expectation(
    SimulationKernel &source, std::uint64_t step, const RuntimeNativeSnapshotExpectation &expected,
    const std::string &intervention_digest, std::uint64_t horizon);

// CPU reference adapter. Composition preserves WorldBatchRuntime's existing
// layout/compatibility ABI and makes all translation into the semantic backend
// contract explicit at one internal boundary.
class FlecsCpuBackend final : public IWorldBatchBackend, public IWorldBatchCompatibilityPort {
  public:
    explicit FlecsCpuBackend(std::size_t world_count = 0);
    FlecsCpuBackend(std::size_t world_count, std::string resolved_execution_plan_json);
    FlecsCpuBackend(std::size_t world_count, std::string resolved_execution_plan_json,
                    SimulationKernelCompositionOptions composition_options);

    runtime::backend::Configuration configuration() const noexcept override;
    runtime::backend::BatchFailureStatus failure_status() const override;
    void configure(const runtime::backend::ConfigureRequest &request) override;
    runtime::backend::ContentResult
    load_content(const runtime::backend::ContentRequest &request) override;
    int resolve_default_loadout_station(std::size_t world_index, const std::string &platform,
                                        const std::string &store) const override;
    void reset(const runtime::backend::ResetRequest &request) override;
    runtime::backend::SetupResult setup(const runtime::backend::SetupRequest &request) override;
    runtime::backend::InputResult inject(const runtime::backend::InputBatch &input) override;
    runtime::backend::EvaluationResult
    evaluate(const runtime::backend::EvaluationRequest &request) const override;
    runtime::backend::AdvanceResult
    advance(const runtime::backend::AdvanceRequest &request) override;
    runtime::backend::ExportResult
    export_state(const runtime::backend::ExportRequest &request) const override;
    runtime::backend::Diagnostics diagnostics() const override;
    runtime::mechanisms::reference_physics::RoomTemperatureReadout
    read_room_temperature(const WorldEntityRef &ref, const std::string &unit) const override;
    bool room_temperature_readout_is_current(
        const runtime::mechanisms::reference_physics::RoomTemperatureReadout &readout)
        const override;
    const std::vector<runtime::scheduler::StageNodeManifest> &
    maintained_stage_node_manifests() const override;
    runtime::environment::TerrainElevationReadout
    read_terrain_elevation(std::size_t world_index, double x_m, double y_m) const override;
    bool terrain_elevation_readout_is_current(
        const runtime::environment::TerrainElevationReadout &readout) const override;
    [[nodiscard]] std::optional<runtime::environment::TerrainElevationRegion>
    read_terrain_elevation_region(std::size_t world_index,
                                  runtime::environment::TerrainCellBounds bounds) const override;
    bool set_terrain_raster_layout(std::size_t world_index,
                                   IEnvironmentModel::TerrainRasterLayout layout) override;
    runtime::environment::TerrainResourceAdmission
    admit_terrain_resource(const runtime::environment::TerrainResourceRequest &request,
                           const runtime::environment::TerrainElevationReadout &expected) override;
    std::uint64_t native_runtime_world_generation(std::size_t world_index) const override;
    runtime::environment::WindFieldReadout read_wind_field(std::size_t world_index,
                                                           double altitude_m) const override;
    bool wind_field_readout_is_current(
        const runtime::environment::WindFieldReadout &readout) const override;
    runtime::environment::WindFieldWriter
    bind_wind_field_writer(std::string writer_id,
                           const runtime::environment::WindFieldReadout &expected) override;
    runtime::environment::WindFieldAdmission
    commit_wind_field(const runtime::environment::WindFieldParameters &parameters,
                      const runtime::environment::WindFieldWriter &writer) override;
    runtime::state::ChildOfPartitionReadout
    read_child_of_partition(const WorldEntityRef &root) const override;
    bool child_of_partition_is_current(
        const runtime::state::ChildOfPartitionReadout &readout) const override;
    runtime::naval::StationRelationReadout
    read_station_relations(std::size_t world_index,
                           std::vector<std::uint64_t> source_ids) const override;
    bool station_relations_are_current(
        const runtime::naval::StationRelationReadout &readout) const override;
    runtime::naval::StationRelationWriter
    bind_station_relation_writer(std::string writer_id,
                                 const runtime::naval::StationRelationReadout &expected) override;
    void commit_station_relations(
        const runtime::naval::StationRelationWriter &writer,
        const std::vector<runtime::naval::StationRelationUpdate> &updates) override;
    RuntimeNativeSnapshotFacts native_snapshot_facts(std::size_t world_index) const override;
    RuntimeNativeSnapshotExpectation
    native_snapshot_expectation(std::size_t world_index) const override;
    RuntimeNativeWorldCheckpoint
    capture_world_batch(const std::vector<WorldEntityRef> &refs) override;
    std::vector<WorldEntityRef>
    restore_world_batch(const RuntimeNativeWorldCheckpoint &checkpoint) override;
    RuntimeNativeSnapshotCheckResult validate_native_snapshot_expectation(
        std::size_t world_index, const RuntimeNativeSnapshotExpectation &expected) const override;
    RuntimeNativeBranchForkResult
    fork_native_branch_if_current(std::size_t world_index,
                                  const RuntimeNativeSnapshotExpectation &expected,
                                  std::string intervention_digest, std::uint64_t horizon) override;
    std::unique_ptr<RuntimeFacadeNativeBranch> fork_native_branch(std::size_t world_index,
                                                                  std::string intervention_digest,
                                                                  std::uint64_t horizon) override;

    const IWorldBatchCompatibilityPort *compatibility_port() const noexcept override {
        return this;
    }

    std::vector<std::vector<std::uint64_t>>
    get_sensor_candidate_ids_batch(const std::vector<WorldEntityRef> &refs,
                                   bool use_gpu) const override;
    std::vector<std::vector<std::uint64_t>>
    get_visual_candidate_ids_batch(const std::vector<WorldEntityRef> &refs, double range_m,
                                   bool use_gpu) const override;
    std::vector<std::vector<std::uint64_t>>
    get_comm_candidate_ids_batch(const std::vector<WorldEntityRef> &refs,
                                 bool use_gpu) const override;
    std::vector<WorldBatchVisualBindingCompatibilityScene>
    collect_visual_binding_compatibility_scenes_from_candidate_ids_batch(
        const std::vector<WorldEntityRef> &refs, int downsample,
        const std::vector<std::vector<std::uint64_t>> &candidate_ids_batch) const override;

  private:
    friend class runtime::facade::testing::RuntimeFacadeTestAccess;
    // Native identity and branch forks read raw world state, which bypasses
    // WorldBatchRuntime's own failure fence; apply the same fence here.
    void ensure_native_branch_source_healthy() const;
    WorldBatchRuntime runtime_;
    // The closed profile is fixed at construction, even across reset and resize.
    // Keep the selected contracts immutable; the window loop must not copy all
    // packet/shard/trace strings per step or re-select a profile by name.
    const std::vector<runtime::scheduler::StageNodeManifest> maintained_stages_ =
        runtime_.maintained_stage_node_manifests();
    std::vector<std::uint64_t> native_step_sequences_;
};
