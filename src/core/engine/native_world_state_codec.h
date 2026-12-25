#pragma once

#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>

class SimulationKernel;

namespace runtime::contracts {

struct WorldRestoreOptions {
    // When false (default), restore_world completes all read-only parsing and
    // per-component validation before mutating the live ECS, avoiding 2x
    // happy-path full-world pre-image serialization overhead (#428). Set true
    // to also capture a pre-mutation rollback snapshot after validation passes.
    bool capture_rollback_preimage = false;
};

// Result of the actual in-process owner-controlled four-shard clone.
// Entity handles are mapped by the same canonical logical identities as
// the World codec. No detached step or epoch may be supplied to certify it.
struct NativeWorldClone {
    std::shared_ptr<SimulationKernel> kernel;
    std::unordered_map<std::uint64_t, std::uint64_t> local_entity_remap;
};

// Friend access carrier for SimulationKernel private state serialization.
struct NativeWorldStateCodec {
    // Internal native state-transfer operation boundary. Held across a
    // composite capture or guarded clone; individual codecs recurse on it.
    [[nodiscard]] static std::unique_lock<std::recursive_mutex>
    acquire_snapshot_operation(SimulationKernel &kernel);
    // Non-owning native epoch, never a transferable snapshot or resource.
    [[nodiscard]] static std::weak_ptr<const void> snapshot_incarnation(SimulationKernel &kernel);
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
    // Reuse the maintained clone transaction. Legacy supplied step/barrier
    // values retain their codec meaning but never certify committed lineage.
    [[nodiscard]] static NativeWorldClone clone_world(SimulationKernel &source,
                                                      std::uint64_t legacy_step,
                                                      std::uint64_t legacy_barrier);

  private:
    using LogicalEntityIds = std::unordered_map<std::string, std::uint64_t>;
    [[nodiscard]] static std::string serialize_world_locked(
        SimulationKernel &kernel, LogicalEntityIds *logical_ids = nullptr);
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

} // namespace runtime::contracts
