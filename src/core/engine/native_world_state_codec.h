#pragma once

#include <cstddef>
#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#include "runtime/contracts/environment/terrain_resource_admission.h"
#include "systems/system_contribution_registry.h"

class SimulationKernel;
class WorldBatchRuntime;
namespace content {
class UnitCatalogSnapshot;
}

namespace runtime::contracts {

struct WorldRestoreOptions {
    // When false (default), restore_world completes all read-only parsing and
    // per-component validation before mutating the live ECS, avoiding 2x
    // happy-path full-world pre-image serialization overhead (#428). Set true
    // to also capture a pre-mutation rollback snapshot after validation passes.
    bool capture_rollback_preimage = false;
};

// Coherent native-owner pair, not a durable artifact or independent settings
// payload. Resource-backed settings bind the exact companion transfer digest.
struct NativeScenarioTransfer {
    std::string settings;
    std::string terrain;
    bool operator==(const NativeScenarioTransfer &) const = default;
};

using NativeLocalEntityIndex = std::unordered_map<std::string, std::uint64_t>;

// Only payload is transferable. The index associates each canonical row key
// with its live, generation-bearing SimObject id in this capture's owner.
// Use it only within the snapshot operation, never as a lookup path or grant.
struct NativeWorldCapture {
    std::string payload;
    std::uint64_t episode_seed = 0;
    NativeLocalEntityIndex local_ids_by_key;
};

// Registration order and the actual CPU pipeline are different facts. Local
// provider pointers must also be current but are never copied to a new World.
struct NativeExecutionSelection {
    std::string resolved_composition;
    std::string executable_graph;
    std::string scheduler_topology;
    systems::ContributionDomain domains;
    systems::PipelinePhasePolicy phases;
    bool operator==(const NativeExecutionSelection &) const = default;
};

struct NativeEventHistory;
struct NativeEventCapture {
    std::string identity;
    std::shared_ptr<const NativeEventHistory> history;
};

// Same-build, process-local history. Local entity indices are returned separately
// and never retained here. Content and captured event values are immutable.
struct NativeWorldTransfer {
    std::uint64_t step;
    std::string world;
    std::string rng;
    std::string clock;
    NativeScenarioTransfer scenario;
    std::shared_ptr<const ::content::UnitCatalogSnapshot> catalog;
    NativeExecutionSelection execution;
    std::uint64_t episode_seed;
    NativeEventCapture events;

  private:
    friend struct NativeWorldStateCodec;
    NativeWorldTransfer() = default;
    // The owner binds all members once, under the same operation lock. Keep
    // digests of large byte strings rather than retaining a second World.
    struct CaptureIdentity {
        std::uint64_t step, episode_seed;
        std::string world_digest, rng_digest, clock, settings_digest, terrain_digest;
        std::shared_ptr<const ::content::UnitCatalogSnapshot> catalog;
        NativeExecutionSelection execution;
        // Equal event bytes (especially two empty lists) do not associate
        // another capture's recorder with this operation.
        std::shared_ptr<const NativeEventHistory> history;
        bool operator==(const CaptureIdentity &) const = default;
    };
    [[nodiscard]] CaptureIdentity identity() const;
    CaptureIdentity captured_;
};

// One immutable cohort: no caller can splice unrelated per-World captures.
// A roster is ordered across Worlds, and a logical key is only World-local.
struct NativeWorldBatchCheckpoint {
    [[nodiscard]] std::size_t world_count() const noexcept { return worlds.size(); }
    [[nodiscard]] std::uint64_t step_at(std::size_t index) const { return worlds.at(index).step; }
    [[nodiscard]] const std::string &execution_plan() const noexcept { return plan; }
    [[nodiscard]] bool same_state_as(const NativeWorldBatchCheckpoint &other) const noexcept;

  private:
    friend class ::WorldBatchRuntime;
    NativeWorldBatchCheckpoint() = default;
    std::vector<NativeWorldTransfer> worlds;
    std::string plan;
    std::string catalog_identity;
    std::vector<std::pair<std::size_t, std::string>> selection;
};

// Friend access carrier for SimulationKernel private state serialization.
struct NativeWorldStateCodec {
    // Internal native state-transfer operation boundary. Held across a
    // composite capture or guarded clone; individual codecs recurse on it.
    [[nodiscard]] static std::unique_lock<std::recursive_mutex>
    acquire_snapshot_operation(SimulationKernel &kernel);
    // Non-owning native epoch, never a transferable snapshot or resource.
    [[nodiscard]] static std::weak_ptr<const void> snapshot_incarnation(SimulationKernel &kernel);
    [[nodiscard]] static NativeWorldCapture capture_world(SimulationKernel &kernel);
    [[nodiscard]] static NativeExecutionSelection capture_execution(SimulationKernel &kernel);
    [[nodiscard]] static NativeWorldTransfer
    capture_transfer(SimulationKernel &source, std::uint64_t step, NativeLocalEntityIndex &index);
    // The receiver must be a fresh, unpublished kernel with the selected plan.
    [[nodiscard]] static NativeLocalEntityIndex
    restore_transfer(SimulationKernel &receiver, const NativeWorldTransfer &transfer);
    [[nodiscard]] static std::string serialize_world(SimulationKernel &kernel);
    [[nodiscard]] static bool restore_world(SimulationKernel &kernel,
                                            const std::vector<std::uint8_t> &payload);
    [[nodiscard]] static bool restore_world(SimulationKernel &kernel,
                                            const std::vector<std::uint8_t> &payload,
                                            WorldRestoreOptions options);
    [[nodiscard]] static std::string serialize_rng(SimulationKernel &kernel);
    [[nodiscard]] static bool restore_rng(SimulationKernel &kernel,
                                          const std::vector<std::uint8_t> &payload);
    [[nodiscard]] static std::string serialize_clock(SimulationKernel &kernel,
                                                     std::uint64_t step_sequence,
                                                     std::uint64_t barrier_sequence);
    [[nodiscard]] static bool restore_clock(SimulationKernel &kernel,
                                            const std::vector<std::uint8_t> &payload);
    // Selected content is not encoded by scenario-settings.v1. Composite native
    // callers must explicitly bind the same owner-issued retained snapshot and
    // independently admit it into their receiver before restoring World state.
    // The ordinary wrapper supplies no closure and remains built-in-only.
    [[nodiscard]] static std::string serialize_scenario_settings(
        SimulationKernel &kernel,
        const std::shared_ptr<const ::content::UnitCatalogSnapshot> &bound_catalog = {});
    [[nodiscard]] static std::shared_ptr<const ::content::UnitCatalogSnapshot>
    retained_unit_catalog(SimulationKernel &kernel);
    // Owner-projected identity only; the facade never interprets Content fields.
    [[nodiscard]] static std::string retained_unit_catalog_identity(SimulationKernel &kernel);
    [[nodiscard]] static bool restore_scenario_settings(SimulationKernel &kernel,
                                                        const std::vector<std::uint8_t> &payload);
    // Exact selected Environment resource closure. An empty payload means the
    // provider has no loaded transfer resource. Restoring it is a no-op only
    // for a receiver that can also export settings alone. A non-empty payload is an
    // owner-defined closure and is never interpreted as a generic asset.
    [[nodiscard]] static std::string serialize_terrain_resource_closure(SimulationKernel &kernel);
    [[nodiscard]] static bool
    restore_terrain_resource_closure(SimulationKernel &kernel,
                                     const std::vector<std::uint8_t> &payload);
    [[nodiscard]] static NativeScenarioTransfer capture_scenario_transfer(
        SimulationKernel &kernel,
        const std::shared_ptr<const ::content::UnitCatalogSnapshot> &bound_catalog = {});
    [[nodiscard]] static bool restore_scenario_transfer(SimulationKernel &kernel,
                                                        const NativeScenarioTransfer &transfer);

  private:
    [[nodiscard]] static NativeScenarioTransfer
    capture_scenario(SimulationKernel &kernel,
                     const std::shared_ptr<const ::content::UnitCatalogSnapshot> &bound_catalog,
                     runtime::environment::TerrainTransferScope scope);
    [[nodiscard]] static bool restore_scenario(SimulationKernel &kernel,
                                               const NativeScenarioTransfer &transfer,
                                               runtime::environment::TerrainTransferScope scope);
    [[nodiscard]] static NativeWorldCapture capture_world_locked(SimulationKernel &kernel);
    [[nodiscard]] static bool restore_world_with_index(SimulationKernel &kernel,
                                                       const std::vector<std::uint8_t> &payload,
                                                       WorldRestoreOptions options,
                                                       NativeLocalEntityIndex *restored);
    [[nodiscard]] static NativeEventCapture capture_events(SimulationKernel &kernel,
                                                           const NativeLocalEntityIndex &local_ids);
    static void require_event_receiver(SimulationKernel &kernel,
                                       const NativeWorldTransfer &transfer);
    static void install_events(SimulationKernel &kernel, const NativeEventHistory &history,
                               const NativeLocalEntityIndex &restored);
};

// Shared pure state-serialization entrypoints consumed by the maintained facade
// and native branch cloning. Implementations live in src/core/engine/.
[[nodiscard]] std::string serialize_native_world_state(SimulationKernel &kernel);
[[nodiscard]] bool restore_native_world_state(SimulationKernel &kernel,
                                              const std::vector<std::uint8_t> &payload);
[[nodiscard]] bool restore_native_world_state(SimulationKernel &kernel,
                                              const std::vector<std::uint8_t> &payload,
                                              WorldRestoreOptions options);
[[nodiscard]] std::string serialize_native_rng_state(SimulationKernel &kernel);
[[nodiscard]] bool restore_native_rng_state(SimulationKernel &kernel,
                                            const std::vector<std::uint8_t> &payload);
[[nodiscard]] std::string serialize_native_clock_state(SimulationKernel &kernel,
                                                       std::uint64_t step_sequence,
                                                       std::uint64_t barrier_sequence);
[[nodiscard]] bool restore_native_clock_state(SimulationKernel &kernel,
                                              const std::vector<std::uint8_t> &payload);
[[nodiscard]] std::string serialize_native_scenario_settings(SimulationKernel &kernel);
[[nodiscard]] bool restore_native_scenario_settings(SimulationKernel &kernel,
                                                    const std::vector<std::uint8_t> &payload);
[[nodiscard]] std::string serialize_native_terrain_resource_closure(SimulationKernel &kernel);
[[nodiscard]] bool
restore_native_terrain_resource_closure(SimulationKernel &kernel,
                                        const std::vector<std::uint8_t> &payload);

} // namespace runtime::contracts
