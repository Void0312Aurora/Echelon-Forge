#pragma once

#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>

#include "systems/system_contribution_registry.h"

class SimulationKernel;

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
    [[nodiscard]] static std::string serialize_scenario_settings(SimulationKernel &kernel);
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
    [[nodiscard]] static NativeScenarioTransfer capture_scenario_transfer(SimulationKernel &kernel);
    [[nodiscard]] static bool restore_scenario_transfer(SimulationKernel &kernel,
                                                        const NativeScenarioTransfer &transfer);

  private:
    [[nodiscard]] static NativeWorldCapture capture_world_locked(SimulationKernel &kernel);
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
