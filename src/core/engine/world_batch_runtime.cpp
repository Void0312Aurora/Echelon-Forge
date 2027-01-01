#include "core/engine/world_batch_runtime.h"
#include "core/engine/native_world_state_codec.h"
#include "core/engine/parallel_for_index.h"

#include "components/basic/tags.h"
#include "components/physics/geodesy.h"
#include "runtime/contracts/environment/wind_field_parameters.h"
#include "components/systems/data_link.h"
#include "components/systems/sensor.h"
#include "components/visual/visual_sensor.h"
#include "components/physics/reference_physics.h"
#include "core/engine/simulation_kernel_command_surface.h"
#include "core/engine/world_batch_setup_helper.h"
#include "core/engine/world_batch_visual_binding_compatibility_helper.h"
#include "core/interfaces/world_batch_gpu_compatibility.h"
#include "runtime/contracts/composition/resolved_execution_plan.v1.generated.h"
#include "runtime/contracts/authority/runtime_authority_contract.h"
#include "core/engine/default_executable_composition_graph.h"
#include "core/interfaces/unit_factory.h"

#include <algorithm>
#include <bit>
#include <cmath>
#include <exception>
#include <limits>
#include <mutex>
#include <optional>
#include <stdexcept>
#include <thread>
#include <unordered_map>

namespace {

using runtime::detail::hardware_thread_count;
using runtime::detail::parallel_for_index;

template <typename Item>
std::vector<std::vector<size_t>> group_item_indices_by_world(size_t world_count,
                                                             const std::vector<Item> &items) {
    std::vector<std::vector<size_t>> grouped(world_count);
    for (size_t item_index = 0; item_index < items.size(); ++item_index) {
        const size_t world_index = static_cast<size_t>(items[item_index].world_index);
        if (world_index >= world_count) {
            throw std::out_of_range("world index out of range");
        }
        grouped[world_index].push_back(item_index);
    }
    return grouped;
}

void validate_setup_wind(const runtime::environment::WindFieldParameters &wind) {
    if (!wind.finite()) throw std::invalid_argument("wind Field requires finite parameters");
}

void validate_setup_frame(const WorldGeodeticAnchorAssignment &anchor) {
    if (!geodesy::is_valid_anchor({anchor.latitude_deg, anchor.longitude_deg, anchor.height_m})) {
        throw std::invalid_argument(
            "set_geodetic_anchor requires finite values and a latitude inside (-90, 90)");
    }
}

void validate_unique_world_indices(size_t world_count, const std::vector<uint64_t> &world_indices,
                                   const char *operation) {
    std::vector<bool> seen(world_count, false);
    for (const uint64_t raw_index : world_indices) {
        const auto world_index = static_cast<size_t>(raw_index);
        if (world_index >= world_count) {
            throw std::out_of_range("world index out of range");
        }
        if (seen[world_index]) {
            throw std::invalid_argument(std::string(operation) +
                                        " received a duplicate world index");
        }
        seen[world_index] = true;
    }
}

double default_bounding_radius_m(UnitType type) {
    switch (type) {
    case UnitType::Aircraft:
        return 10.0;
    case UnitType::Ship:
        return 50.0;
    case UnitType::Submarine:
        return 40.0;
    case UnitType::Missile:
        return 2.0;
    case UnitType::Facility:
    case UnitType::C2Node:
        return 20.0;
    default:
        return 5.0;
    }
}

double entity_bounding_radius_m(flecs::entity entity, UnitType fallback_type) {
    if (const auto *sig = entity.get<VisualSignature>()) {
        if (std::isfinite(sig->bounding_radius) && sig->bounding_radius > 0.0) {
            return sig->bounding_radius;
        }
    }
    return default_bounding_radius_m(fallback_type);
}

double entity_sensor_max_range_m(flecs::entity entity) {
    double max_range_m = 0.0;
    const auto include_range = [&max_range_m](double range_m) {
        max_range_m = std::max(max_range_m, std::max(0.0, range_m));
    };
    if (const auto *sensor = entity.get<Sensor>()) {
        include_range(sensor->max_range);
    }
    if (const auto *mounted = entity.get<MountedSensors>()) {
        for (const auto &mount : mounted->mounts) {
            include_range(mount.sensor.max_range);
        }
    }
    return max_range_m;
}

const char *unsupported_launch_selector_reason(const LaunchRequest &request) {
    // The legacy fire_missile API accepts only a shooter and target. Reject
    // selectors that would otherwise be echoed into the event while silently
    // ignored by the native API.
    if (!request.mount_id.empty()) {
        return "unsupported_mount_id";
    }
    if (!request.station_id.empty()) {
        return "unsupported_station_id";
    }
    if (!request.requested_munition_family.empty() &&
        request.requested_munition_family != "missile") {
        return "unsupported_munition_family";
    }
    return nullptr;
}

WorldBatchInteractionConfig make_interaction_broadphase_config(std::size_t max_entities_per_world,
                                                               double range_hint_m,
                                                               double max_entity_radius_m) {
    WorldBatchInteractionConfig config{};
    config.entities_per_world = static_cast<int>(std::max<std::size_t>(1, max_entities_per_world));
    config.cell_size_m = std::clamp(range_hint_m, 1000.0, 10000.0);
    config.max_entity_radius_m = std::max(0.0, max_entity_radius_m);

    std::size_t bucket_count = 256;
    const std::size_t target = std::max<std::size_t>(512, max_entities_per_world * 8);
    while (bucket_count < target) {
        bucket_count <<= 1u;
    }
    config.hash_bucket_count = static_cast<int>(bucket_count);
    config.bucket_capacity = 64;
    return config;
}

std::vector<std::vector<uint64_t>> decode_broadphase_candidate_ids(
    const std::vector<std::uint32_t> &words, const std::vector<WorldBatchInteractionQuery> &queries,
    const std::vector<std::vector<uint64_t>> &ids_by_world, int entities_per_world) {
    const std::size_t words_per_query =
        world_batch_interaction_broadphase_word_count(entities_per_world);
    std::vector<std::vector<uint64_t>> out(queries.size());
    if (queries.empty() || words.empty()) {
        return out;
    }

    for (std::size_t query_index = 0; query_index < queries.size(); ++query_index) {
        const int world_index = queries[query_index].world_index;
        if (world_index < 0 || static_cast<std::size_t>(world_index) >= ids_by_world.size()) {
            continue;
        }
        const auto &ids = ids_by_world[static_cast<std::size_t>(world_index)];
        auto &dst = out[query_index];
        const auto *src = words.data() + query_index * words_per_query;
        for (std::size_t word_index = 0; word_index < words_per_query; ++word_index) {
            std::uint32_t mask = src[word_index];
            while (mask != 0u) {
                const std::uint32_t bit = mask & (~mask + 1u);
                const int bit_index = static_cast<int>(std::countr_zero(mask));
                const int local_index = static_cast<int>(word_index * 32u) + bit_index;
                if (local_index >= 0 && static_cast<std::size_t>(local_index) < ids.size()) {
                    dst.push_back(ids[static_cast<std::size_t>(local_index)]);
                }
                mask ^= bit;
            }
        }
    }
    return out;
}

std::vector<std::vector<uint64_t>>
run_interaction_broadphase_candidate_ids(const std::vector<WorldBatchInteractionEntity> &entities,
                                         const std::vector<WorldBatchInteractionQuery> &queries,
                                         const std::vector<std::vector<uint64_t>> &ids_by_world,
                                         const WorldBatchInteractionConfig &config, bool use_gpu) {
    auto words =
        use_gpu ? world_batch_interaction_broadphase_experiment_batch(entities, queries, config)
                : world_batch_interaction_broadphase_reference_cpu_batch(entities, queries, config);
    return decode_broadphase_candidate_ids(words, queries, ids_by_world, config.entities_per_world);
}

uint64_t spawn_from_request(SimulationKernel &world, const WorldSpawnRequest &request) {
    const auto entity = world.spawn_unit(request.side, request.type_name, request.x, request.y,
                                         request.z, request.heading, request.pitch, request.roll,
                                         request.vx, request.vy, request.vz);
    if (!entity.is_valid()) {
        return entity.id();
    }

    // A maintained batch spawn marked as an agent must be able to receive the
    // maintained command chain immediately.  Aircraft definitions commonly
    // carry a database command link, while naval and ground definitions may
    // intentionally omit one.  The setup contract's is_agent bit is the
    // explicit authority for this zero-latency local control link; it does not
    // alter database capability metadata or introduce a compatibility shell.
    if (request.is_agent && !world.has_command_link(entity.id())) {
        world.set_command_link(entity.id(), 0.0, 0.0);
    }

    if (request.ammo_override_enabled) {
        world.set_unit_ammo(entity.id(), request.missiles_remaining, request.max_missiles);
    }
    if (request.weapon_cooldown_override_enabled) {
        world.set_weapon_cooldown(entity.id(), request.weapon_cooldown_s,
                                  request.weapon_last_fire_time);
    }
    return entity.id();
}

std::function<std::jthread(std::function<void()>)> g_worker_thread_factory_hook{};
std::function<void()> g_mutation_hook{};

void collect_broadphase_key_entities(const std::vector<std::unique_ptr<SimulationKernel>> &worlds,
                                     std::vector<WorldBatchInteractionEntity> &entities,
                                     std::vector<std::vector<uint64_t>> &ids_by_world,
                                     double &max_entity_radius_m,
                                     std::size_t &max_entities_per_world) {
    for (std::size_t world_index = 0; world_index < worlds.size(); ++world_index) {
        const auto &world = *worlds[world_index];
        auto world_lease = world.acquire_world_lease();
        auto query = world_lease.world().query<const KeyEntity, const Transform>();
        int local_index = 0;
        query.each([&](flecs::entity entity, const KeyEntity &key, const Transform &transform) {
            WorldBatchInteractionEntity packed{};
            packed.world_index = static_cast<int>(world_index);
            packed.local_index = local_index++;
            packed.x = transform.x;
            packed.y = transform.y;
            packed.z = transform.z;
            packed.bounding_radius_m = entity_bounding_radius_m(entity, key.type);
            max_entity_radius_m = std::max(max_entity_radius_m, packed.bounding_radius_m);
            entities.push_back(packed);
            ids_by_world[world_index].push_back(entity.id());
        });
        max_entities_per_world = std::max(max_entities_per_world, ids_by_world[world_index].size());
    }
}

} // namespace

namespace runtime::engine::detail::world_batch_test_seam {

void set_worker_thread_factory(std::function<std::jthread(std::function<void()>)> factory) {
    g_worker_thread_factory_hook = std::move(factory);
}

void set_mutation_hook(std::function<void()> hook) {
    g_mutation_hook = std::move(hook);
}

} // namespace runtime::engine::detail::world_batch_test_seam

WorldBatchRuntime::WorldBatchRuntime(size_t world_count)
    : WorldBatchRuntime(world_count, SimulationKernelCompositionOptions{}) {}

WorldBatchRuntime::WorldBatchRuntime(size_t world_count,
                                     SimulationKernelCompositionOptions composition_options)
    : WorldBatchRuntime(
          world_count,
          std::string(runtime::contracts::generated::kDefaultResolvedExecutionPlanJson),
          composition_options) {}

WorldBatchRuntime::WorldBatchRuntime(size_t world_count, std::string resolved_execution_plan_json)
    : WorldBatchRuntime(world_count, std::move(resolved_execution_plan_json),
                        SimulationKernelCompositionOptions{}) {}

WorldBatchRuntime::WorldBatchRuntime(size_t world_count, std::string resolved_execution_plan_json,
                                     SimulationKernelCompositionOptions composition_options)
    : resolved_execution_plan_json_(std::move(resolved_execution_plan_json)),
      composition_options_{
          .domain_mask =
              composition_options.domain_mask | runtime::systems::ContributionDomain::Core,
          .phase_policy = composition_options.phase_policy,
      } {
    const auto manifest = runtime::authority_contracts::resolved_manifest_from_execution_plan_json(
        resolved_execution_plan_json_);
    if (!manifest) {
        throw std::invalid_argument(manifest.error().code + ":" + manifest.error().detail);
    }
    if (!runtime::engine::admit_builtin_execution_profile(manifest.value(), &execution_profile_)) {
        throw std::invalid_argument(
            "closed plan does not select an exact native owner composition");
    }
    if (execution_profile_ !=
            runtime::composition_contracts::BuiltinExecutionProfile::DefaultCompatibility &&
        composition_options_.domain_mask != runtime::systems::ContributionDomain::All) {
        throw std::invalid_argument(
            "domain-scoped composition is supported only for the DefaultCompatibility profile");
    }
    resize(world_count);
}

void WorldBatchRuntime::resize(size_t world_count) {
    ensure_batch_healthy();
    const size_t existing_count = worlds_.size();
    if (world_count < existing_count) {
        worlds_.resize(world_count);
        world_healthy_.resize(world_count);
        world_failures_.resize(world_count);
    } else if (world_count > existing_count) {
        worlds_.reserve(world_count);
        world_healthy_.reserve(world_count);
        world_failures_.reserve(world_count);
        std::vector<std::unique_ptr<SimulationKernel>> staged;
        staged.reserve(world_count - existing_count);
        for (size_t i = existing_count; i < world_count; ++i) {
            auto world = std::make_unique<SimulationKernel>(resolved_execution_plan_json_,
                                                            composition_options_);
            if (unit_catalog_snapshot_) {
                auto *factory = world->unit_factory();
                if (!factory) throw std::logic_error("unit_catalog.factory_unavailable");
                auto prepared = factory->prepare_unit_catalog(unit_catalog_snapshot_);
                if (!prepared) throw std::logic_error("unit catalog factory prepared no result");
                prepared->commit();
                world->world_state_mutated_ = true;
            }
            staged.push_back(std::move(world));
        }
        // Construction/content preparation may throw. Publish only the complete
        // growth after all new owners are ready; the append cannot allocate.
        for (auto &world : staged) {
            worlds_.push_back(std::move(world));
            world_healthy_.push_back(1);
            world_failures_.push_back(nullptr);
        }
    }
}

bool runtime::contracts::NativeWorldBatchCheckpoint::same_state_as(
    const NativeWorldBatchCheckpoint &other) const noexcept {
    const auto &a = *this;
    const auto &b = other;
    if (a.plan != b.plan || a.selection != b.selection ||
        a.catalog_identity != b.catalog_identity || a.worlds.size() != b.worlds.size())
        return false;
    for (std::size_t i = 0; i < a.worlds.size(); ++i) {
        const auto &x = a.worlds[i];
        const auto &y = b.worlds[i];
        if (x.step != y.step || x.world != y.world || x.rng != y.rng || x.clock != y.clock ||
            x.scenario != y.scenario || x.execution != y.execution ||
            x.episode_seed != y.episode_seed || x.events.identity != y.events.identity)
            return false;
    }
    return true;
}

runtime::contracts::NativeWorldBatchCheckpoint
WorldBatchRuntime::capture_world_batch(const std::vector<std::uint64_t> &steps,
                                       const std::vector<WorldEntityRef> &refs) {
    using Codec = runtime::contracts::NativeWorldStateCodec;
    ensure_batch_healthy();
    const auto count = world_count();
    if (count == 0 || steps.size() != count || refs.empty() ||
        execution_profile_ !=
            runtime::composition_contracts::BuiltinExecutionProfile::DefaultCompatibility ||
        domain_mask() != runtime::systems::ContributionDomain::All ||
        pipeline_phase_policy() != runtime::systems::PipelinePhasePolicy::SemanticCausalPhases) {
        throw std::invalid_argument(
            "native checkpoint requires a default CPU batch and a selection");
    }
    std::vector<std::unordered_map<std::uint64_t, std::size_t>> slots(count);
    for (std::size_t slot = 0; slot < refs.size(); ++slot) {
        const auto &ref = refs[slot];
        if (ref.world_index >= count || !ref.entity_id ||
            !slots[ref.world_index].emplace(ref.entity_id, slot).second) {
            throw std::invalid_argument(
                "native checkpoint requires distinct nonzero World entity refs");
        }
    }

    // Hosts serialize batch operations. Hold all source reservations in World
    // order during the composite read, including Worlds without selected slots.
    std::vector<std::unique_lock<std::recursive_mutex>> operations;
    operations.reserve(count);
    for (std::size_t i = 0; i < count; ++i) {
        auto &source = checked_world(i);
        operations.push_back(Codec::acquire_snapshot_operation(source));
        if (source.execution_profile() != execution_profile_ ||
            source.domain_mask() != domain_mask() ||
            source.pipeline_phase_policy() != pipeline_phase_policy() ||
            Codec::retained_unit_catalog(source) != unit_catalog_snapshot_) {
            throw std::logic_error("native checkpoint source differs from batch selection");
        }
    }
    runtime::contracts::NativeWorldBatchCheckpoint checkpoint;
    checkpoint.plan = resolved_execution_plan_json_;
    checkpoint.catalog_identity = Codec::retained_unit_catalog_identity(checked_world(0));
    checkpoint.worlds.reserve(count);
    checkpoint.selection.resize(refs.size());
    for (std::size_t i = 0; i < count; ++i) {
        runtime::contracts::NativeLocalEntityIndex index;
        checkpoint.worlds.push_back(Codec::capture_transfer(checked_world(i), steps[i], index));
        for (const auto &[key, id] : index) {
            const auto slot = slots[i].find(id);
            if (slot == slots[i].end()) continue;
            checkpoint.selection[slot->second] = {i, key};
            slots[i].erase(slot);
        }
        if (!slots[i].empty())
            throw std::invalid_argument("native checkpoint entity is not transferable");
    }
    return checkpoint;
}

std::vector<WorldEntityRef> WorldBatchRuntime::restore_world_batch(
    const runtime::contracts::NativeWorldBatchCheckpoint &checkpoint) {
    using Codec = runtime::contracts::NativeWorldStateCodec;
    ensure_batch_healthy();
    const auto count = world_count();
    if (count == 0 || checkpoint.worlds.size() != count || unit_catalog_snapshot_ ||
        checkpoint.plan != resolved_execution_plan_json_ || checkpoint.selection.empty()) {
        throw std::invalid_argument("native checkpoint requires a fresh matching batch");
    }
    const auto &catalog = checkpoint.worlds.front().catalog;
    std::vector<std::unordered_map<std::string, std::size_t>> slots(count);
    for (std::size_t i = 0; i < count; ++i) {
        auto &receiver = checked_world(i);
        if (receiver.world_state_mutated_ || receiver.ecs.count<SimObject>() != 0 ||
            checkpoint.worlds[i].catalog != catalog) {
            throw std::invalid_argument(
                "native checkpoint requires fresh Worlds and a shared catalog");
        }
    }
    for (std::size_t slot = 0; slot < checkpoint.selection.size(); ++slot) {
        const auto &[world, key] = checkpoint.selection[slot];
        if (world >= count || key.empty() || !slots[world].emplace(key, slot).second) {
            throw std::invalid_argument("native checkpoint invalid logical selection");
        }
    }
    // This receiver is private until every native owner has restored and
    // re-exported its state. A failed prefix is never installed into a live batch.
    std::vector<WorldEntityRef> refs(checkpoint.selection.size());
    for (std::size_t i = 0; i < count; ++i) {
        try {
            auto &receiver = checked_world(i);
            const auto index = Codec::restore_transfer(receiver, checkpoint.worlds[i]);
            if (Codec::retained_unit_catalog_identity(receiver) != checkpoint.catalog_identity) {
                throw std::runtime_error("native checkpoint restored catalog mismatch");
            }
            for (const auto &[key, slot] : slots[i]) {
                refs[slot] = WorldEntityRef{.world_index = i, .entity_id = index.at(key)};
            }
        } catch (...) {
            record_world_failure(i, std::current_exception());
            throw;
        }
    }
    // Subsequent growth must use the same immutable selection as every receiver.
    unit_catalog_snapshot_ = catalog;
    return refs;
}

SimulationKernel &WorldBatchRuntime::checked_world(size_t index) {
    if (index >= worlds_.size()) {
        throw std::out_of_range("world index out of range");
    }
    return *worlds_[index];
}

const SimulationKernel &WorldBatchRuntime::checked_world(size_t index) const {
    if (index >= worlds_.size()) {
        throw std::out_of_range("world index out of range");
    }
    return *worlds_[index];
}

SimulationKernel &WorldBatchRuntime::world_raw_quarantine(size_t index) {
    return checked_world(index);
}

const SimulationKernel &WorldBatchRuntime::world_raw_quarantine(size_t index) const {
    return checked_world(index);
}

std::vector<WorldCompositionDiagnostics> WorldBatchRuntime::composition_diagnostics() const {
    ensure_batch_healthy();
    std::vector<WorldCompositionDiagnostics> diagnostics;
    diagnostics.reserve(worlds_.size());
    for (std::size_t index = 0; index < worlds_.size(); ++index) {
        const SimulationKernel &world = checked_world(index);
        diagnostics.push_back({
            .world_index = index,
            .requested_manifest_sha256 = world.requested_composition_sha256(),
            .resolved_manifest_sha256 = world.resolved_composition_sha256(),
            .executable_graph_sha256 = world.executable_composition_graph_sha256(),
            .cpu_scheduler_topology_json = world.realized_cpu_scheduler_topology_json(),
            .scope_generations = world.composition_scope_generations(),
        });
    }
    return diagnostics;
}

size_t WorldBatchRuntime::resolve_worker_threads(size_t task_count) const noexcept {
    if (task_count == 0) {
        return 1;
    }
    const size_t configured =
        worker_threads_ == 0 ? hardware_thread_count() : std::max<size_t>(1, worker_threads_);
    return std::min(task_count, configured);
}

size_t WorldBatchRuntime::effective_worker_threads() const noexcept {
    return resolve_worker_threads(worlds_.size());
}

void WorldBatchRuntime::record_batch_failure(std::exception_ptr failure) const noexcept {
    batch_healthy_ = false;
    global_batch_failure_ = true;
    batch_failure_ = std::move(failure);
}

void WorldBatchRuntime::record_world_failure(size_t index,
                                             std::exception_ptr failure) const noexcept {
    if (index < world_healthy_.size()) {
        world_healthy_[index] = 0;
        world_failures_[index] = std::move(failure);
        refresh_batch_health_from_worlds();
        return;
    }
    record_batch_failure(std::move(failure));
}

void WorldBatchRuntime::finalize_world_step_batch(std::vector<std::exception_ptr> &worker_failures,
                                                  std::exception_ptr dispatch_failure) const {
    // Runs strictly on the caller thread after all worker threads have joined.
    // Aggregate per-world failures in deterministic ascending world-index order
    // so every affected world retains its own record and batch_failure_ selects
    // the lowest-index failing world deterministically.
    std::exception_ptr first_world_failure = nullptr;
    const size_t limit = std::min(worker_failures.size(), world_healthy_.size());
    for (size_t i = 0; i < limit; ++i) {
        if (worker_failures[i] != nullptr) {
            world_healthy_[i] = 0;
            world_failures_[i] = std::move(worker_failures[i]);
            if (first_world_failure == nullptr) {
                first_world_failure = world_failures_[i];
            }
        }
    }
    if (dispatch_failure != nullptr) {
        record_batch_failure(dispatch_failure);
        std::rethrow_exception(dispatch_failure);
    }
    if (first_world_failure != nullptr) {
        refresh_batch_health_from_worlds();
        std::rethrow_exception(first_world_failure);
    }
}

void WorldBatchRuntime::refresh_batch_health_from_worlds() const noexcept {
    if (global_batch_failure_) {
        batch_healthy_ = false;
        return;
    }
    for (size_t i = 0; i < world_healthy_.size(); ++i) {
        if (world_healthy_[i] == 0) {
            batch_healthy_ = false;
            batch_failure_ = world_failures_[i];
            return;
        }
    }
    batch_healthy_ = true;
    batch_failure_ = nullptr;
}

void WorldBatchRuntime::ensure_world_healthy(size_t index) const {
    (void)checked_world(index);
    if (batch_requires_host_recreate()) {
        throw std::logic_error(
            "WorldBatchRuntime host is failed-closed due to an unfinished native pipeline; "
            "recreate the host process");
    }
    if (global_batch_failure_) {
        throw std::logic_error(
            "WorldBatchRuntime batch is failed-closed with an unlocalized global failure; call "
            "reset_batch before retrying");
    }
    if (world_healthy_[index] == 0) {
        if (worlds_[index]->has_unfinished_native_pipeline()) {
            throw std::logic_error(
                "WorldBatchRuntime world is failed-closed; recreate the host process");
        }
        throw std::logic_error(
            "WorldBatchRuntime world is failed-closed; call reset_world or reset_batch before "
            "retrying");
    }
}

bool WorldBatchRuntime::world_healthy(size_t index) const {
    (void)checked_world(index);
    return !global_batch_failure_ && world_healthy_[index] != 0;
}

std::string WorldBatchRuntime::world_failure_reason(size_t index) const {
    (void)checked_world(index);
    if (world_healthy_[index] != 0 || world_failures_[index] == nullptr) {
        return {};
    }
    try {
        std::rethrow_exception(world_failures_[index]);
    } catch (const std::exception &error) {
        return error.what();
    } catch (...) {
        return "non-standard world operation failure";
    }
}

void WorldBatchRuntime::reset_world(size_t index, uint32_t seed) {
    auto &world = checked_world(index);
    if (batch_requires_host_recreate() || world.has_unfinished_native_pipeline()) {
        throw std::logic_error(
            "WorldBatchRuntime reset_world cannot recover an unfinished native pipeline; "
            "recreate the host process");
    }
    if (global_batch_failure_) {
        throw std::logic_error(
            "WorldBatchRuntime reset_world cannot recover an unlocalized global batch failure; "
            "call reset_batch before retrying");
    }
    try {
        world.reset(seed);
        world_healthy_[index] = 1;
        world_failures_[index] = nullptr;
        refresh_batch_health_from_worlds();
    } catch (...) {
        record_world_failure(index, std::current_exception());
        throw;
    }
}

void WorldBatchRuntime::step_world_isolated(size_t index) {
    ensure_world_healthy(index);
    auto &world = checked_world(index);
    try {
        world.step();
    } catch (...) {
        record_world_failure(index, std::current_exception());
        throw;
    }
}

void WorldBatchRuntime::ensure_batch_healthy() const {
    if (!batch_healthy_) {
        if (batch_requires_host_recreate()) {
            throw std::logic_error(
                "WorldBatchRuntime batch is failed-closed; recreate the host process");
        }
        throw std::logic_error(
            "WorldBatchRuntime batch is failed-closed; call reset_batch before retrying");
    }
}

bool WorldBatchRuntime::batch_requires_host_recreate() const {
    return !batch_healthy_ && std::any_of(worlds_.begin(), worlds_.end(), [](const auto &world) {
        return world->has_unfinished_native_pipeline();
    });
}

std::string WorldBatchRuntime::batch_failure_reason() const {
    if (batch_healthy_ || batch_failure_ == nullptr) {
        return {};
    }
    try {
        std::rethrow_exception(batch_failure_);
    } catch (const std::exception &error) {
        return error.what();
    } catch (...) {
        return "non-standard batch operation failure";
    }
}

runtime::platform_capabilities::ResolvedPlatformSpawnPlan
WorldBatchRuntime::resolve_factory_platform_spawn_plan(std::size_t world_index,
                                                       const std::string &type_name) const {
    ensure_batch_healthy();
    return checked_world(world_index).resolve_platform_spawn_plan_for_type_name(type_name);
}

std::vector<runtime::scheduler::StageNodeManifest>
WorldBatchRuntime::maintained_stage_node_manifests() const {
    ensure_batch_healthy();
    std::vector<runtime::scheduler::StageNodeManifest> manifests;
    for (const auto *manifest :
         runtime::scheduler::enumerate_maintained_stage_node_manifests(execution_profile_)) {
        manifests.push_back(*manifest);
    }
    return manifests;
}

void WorldBatchRuntime::parallel_for_index(size_t task_count, size_t requested_threads,
                                           std::function<void(size_t)> fn) const {
    ensure_batch_healthy();
    try {
        execute_for_index(task_count, requested_threads, std::move(fn));
    } catch (...) {
        record_batch_failure(std::current_exception());
        throw;
    }
}

void WorldBatchRuntime::execute_for_index(size_t task_count, size_t requested_threads,
                                          std::function<void(size_t)> fn) const {
    if (g_worker_thread_factory_hook) {
        runtime::detail::parallel_for_index(task_count, requested_threads, std::move(fn),
                                            g_worker_thread_factory_hook);
    } else {
        runtime::detail::parallel_for_index(task_count, requested_threads, std::move(fn));
    }
}

std::uint64_t
WorldBatchRuntime::spawn_unit_from_world_spawn_request(const WorldSpawnRequest &request) {
    ensure_batch_healthy();
    const auto world_index = static_cast<size_t>(request.world_index);
    auto &world = checked_world(world_index);
    try {
        const auto entity_id = spawn_from_request(world, request);
        if (g_mutation_hook) {
            g_mutation_hook();
        }
        return entity_id;
    } catch (...) {
        record_world_failure(world_index, std::current_exception());
        throw;
    }
}

std::uint64_t
WorldBatchRuntime::spawn_typed_platform_unit(const TypedPlatformSpawnRequest &request) {
    using runtime::platform_capabilities::PlatformSpawnAdmissionError;
    ensure_batch_healthy();
    const auto world_index = static_cast<size_t>(request.world_index);
    auto &world = checked_world(world_index);
    flecs::entity entity;
    try {
        entity = world.spawn_typed_platform_unit(request);
    } catch (const PlatformSpawnAdmissionError &) {
        // Kernel preflight only; post-reservation errors are materialization faults.
        throw;
    } catch (...) {
        record_world_failure(world_index, std::current_exception());
        throw;
    }
    try {
        if (entity.is_valid() && request.is_agent && !world.has_command_link(entity.id())) {
            world.set_command_link(entity.id(), 0.0, 0.0);
        }
        if (g_mutation_hook) {
            g_mutation_hook();
        }
        return entity.id();
    } catch (const PlatformSpawnAdmissionError &error) {
        record_world_failure(world_index, std::current_exception());
        std::throw_with_nested(std::runtime_error(error.what()));
    } catch (...) {
        record_world_failure(world_index, std::current_exception());
        throw;
    }
}

runtime::mechanisms::reference_physics::RoomTemperatureReadout
WorldBatchRuntime::read_room_temperature(const WorldEntityRef &ref, const std::string &unit) const {
    ensure_batch_healthy();
    if (ref.world_index >= world_count()) {
        throw std::invalid_argument("room temperature readout world index is out of range");
    }
    const auto source =
        checked_world(static_cast<size_t>(ref.world_index)).capture_room_temperature_readout(ref);
    if (!source) {
        throw std::invalid_argument(
            "room temperature readout requires a live admitted ordinary room");
    }
    return source->reproject(unit);
}

bool WorldBatchRuntime::room_temperature_readout_is_current(
    const runtime::mechanisms::reference_physics::RoomTemperatureReadout &readout) const {
    ensure_batch_healthy();
    const auto ref = readout.ref();
    if (ref.world_index >= world_count()) {
        return false;
    }
    const auto current =
        checked_world(static_cast<size_t>(ref.world_index)).capture_room_temperature_readout(ref);
    return current && current->same_current_source(readout);
}

runtime::environment::TerrainElevationReadout
WorldBatchRuntime::read_terrain_elevation(std::size_t world_index, double x_m, double y_m) const {
    ensure_batch_healthy();
    const auto source =
        checked_world(world_index).capture_terrain_elevation_readout(world_index, x_m, y_m);
    if (!source) {
        throw std::invalid_argument("terrain elevation source is unavailable");
    }
    return *source;
}

std::optional<runtime::environment::TerrainElevationRegion>
WorldBatchRuntime::read_terrain_elevation_region(
    std::size_t world_index, runtime::environment::TerrainCellBounds bounds) const {
    ensure_batch_healthy();
    if (world_index >= world_count()) return std::nullopt;
    return checked_world(world_index).capture_terrain_elevation_region(world_index, bounds);
}

runtime::environment::WindFieldReadout WorldBatchRuntime::read_wind_field(std::size_t world_index,
                                                                          double altitude_m) const {
    ensure_batch_healthy();
    const auto source = checked_world(world_index).capture_wind_field(world_index, altitude_m);
    if (!source) throw std::invalid_argument("wind Field source is unavailable");
    return *source;
}

bool WorldBatchRuntime::wind_field_readout_is_current(
    const runtime::environment::WindFieldReadout &readout) const {
    ensure_batch_healthy();
    if (readout.world_index() >= world_count()) return false;
    const auto current = checked_world(static_cast<std::size_t>(readout.world_index()))
                             .capture_wind_field(readout.world_index(), readout.altitude_m());
    return current && current->same_current_source(readout);
}

runtime::environment::WindFieldWriter
WorldBatchRuntime::bind_wind_field_writer(std::string writer_id,
                                          const runtime::environment::WindFieldReadout &expected) {
    ensure_batch_healthy();
    if (expected.world_index() >= world_count())
        throw std::invalid_argument("wind writer World is not current");
    return checked_world(static_cast<std::size_t>(expected.world_index()))
        .bind_wind_field_writer(std::move(writer_id), expected);
}

runtime::environment::WindFieldAdmission
WorldBatchRuntime::commit_wind_field(const runtime::environment::WindFieldParameters &parameters,
                                     const runtime::environment::WindFieldWriter &writer) {
    ensure_batch_healthy();
    if (writer.world_index() >= world_count())
        return runtime::environment::WindFieldAdmission::SourceNotCurrent;
    return checked_world(static_cast<std::size_t>(writer.world_index()))
        .commit_wind_field(parameters, writer);
}

bool WorldBatchRuntime::terrain_elevation_readout_is_current(
    const runtime::environment::TerrainElevationReadout &readout) const {
    ensure_batch_healthy();
    if (readout.world_index() >= world_count()) return false;
    const auto current =
        checked_world(static_cast<std::size_t>(readout.world_index()))
            .capture_terrain_elevation_readout(readout.world_index(), readout.x_m(), readout.y_m());
    return current && current->same_current_source(readout);
}

bool WorldBatchRuntime::set_terrain_raster_layout(std::size_t world_index,
                                                  IEnvironmentModel::TerrainRasterLayout layout) {
    ensure_batch_healthy();
    return checked_world(world_index).set_terrain_raster_layout(layout);
}

runtime::environment::TerrainResourceAdmission WorldBatchRuntime::admit_terrain_resource(
    const runtime::environment::TerrainResourceRequest &request,
    const runtime::environment::TerrainElevationReadout &expected) {
    ensure_batch_healthy();
    if (expected.world_index() >= world_count()) {
        return runtime::environment::TerrainResourceAdmission::SourceNotCurrent;
    }
    return checked_world(static_cast<std::size_t>(expected.world_index()))
        .admit_terrain_resource(request, expected);
}

runtime::state::ChildOfPartitionReadout
WorldBatchRuntime::read_child_of_partition(const WorldEntityRef &root) const {
    ensure_batch_healthy();
    const auto source =
        checked_world(static_cast<std::size_t>(root.world_index)).capture_child_of_partition(root);
    if (!source) throw std::invalid_argument("ChildOf partition requires a live stamped root");
    return *source;
}

runtime::environment::TerrainResourceWriter WorldBatchRuntime::bind_terrain_resource_writer(
    std::string writer_id, const runtime::environment::TerrainElevationReadout &expected) {
    ensure_batch_healthy();
    if (expected.world_index() >= world_count()) {
        throw std::invalid_argument("terrain writer source World is not current");
    }
    return checked_world(static_cast<std::size_t>(expected.world_index()))
        .bind_terrain_resource_writer(std::move(writer_id), expected);
}

runtime::environment::TerrainResourceAdmission WorldBatchRuntime::commit_terrain_resource(
    const runtime::environment::TerrainResourceRequest &request,
    const runtime::environment::TerrainResourceWriter &writer) {
    ensure_batch_healthy();
    if (writer.world_index() >= world_count()) {
        return runtime::environment::TerrainResourceAdmission::SourceNotCurrent;
    }
    return checked_world(static_cast<std::size_t>(writer.world_index()))
        .commit_terrain_resource(request, writer);
}

bool WorldBatchRuntime::child_of_partition_is_current(
    const runtime::state::ChildOfPartitionReadout &readout) const {
    ensure_batch_healthy();
    if (readout.root().world_index >= world_count()) return false;
    const auto current = checked_world(static_cast<std::size_t>(readout.root().world_index))
                             .capture_child_of_partition(readout.root());
    return current && current->same_current_source(readout);
}

runtime::naval::StationRelationReadout
WorldBatchRuntime::read_station_relations(std::size_t world_index,
                                          std::vector<std::uint64_t> source_ids) const {
    ensure_batch_healthy();
    const auto result =
        checked_world(world_index).capture_station_relations(world_index, std::move(source_ids));
    if (!result) throw std::invalid_argument("station relation requires live compatible sources");
    return *result;
}

bool WorldBatchRuntime::station_relations_are_current(
    const runtime::naval::StationRelationReadout &readout) const {
    ensure_batch_healthy();
    if (readout.world_index() >= world_count()) return false;
    std::vector<std::uint64_t> ids;
    for (const auto &edge : readout.edges())
        ids.push_back(edge.entity_id);
    const auto current = checked_world(readout.world_index())
                             .capture_station_relations(readout.world_index(), std::move(ids));
    return current && current->same_current_source(readout);
}

runtime::naval::StationRelationWriter WorldBatchRuntime::bind_station_relation_writer(
    std::string writer_id, const runtime::naval::StationRelationReadout &expected) {
    ensure_batch_healthy();
    return checked_world(expected.world_index())
        .bind_station_relation_writer(std::move(writer_id), expected);
}

void WorldBatchRuntime::commit_station_relations(
    const runtime::naval::StationRelationWriter &writer,
    const std::vector<runtime::naval::StationRelationUpdate> &updates) {
    ensure_batch_healthy();
    checked_world(writer.world_index()).commit_station_relations(writer, updates);
}

bool WorldBatchRuntime::try_get_entity_kinematics(const WorldEntityRef &ref,
                                                  WorldEntityKinematics *state) const {
    ensure_batch_healthy();
    if (state == nullptr) {
        return false;
    }

    const auto world_index = static_cast<size_t>(ref.world_index);
    const auto &world = checked_world(world_index);
    auto world_lease = world.acquire_world_lease();
    const auto entity = world_lease.world().entity(ref.entity_id);
    if (!entity.is_valid()) {
        return false;
    }

    const Transform *transform = entity.get<Transform>();
    const Velocity *velocity = entity.get<Velocity>();
    if (transform == nullptr || velocity == nullptr) {
        return false;
    }

    state->x = transform->x;
    state->y = transform->y;
    state->z = transform->z;
    state->vx = velocity->vx;
    state->vy = velocity->vy;
    state->vz = velocity->vz;
    state->heading = transform->heading;
    state->pitch = transform->pitch;
    state->roll = transform->roll;
    return true;
}

bool WorldBatchRuntime::try_set_entity_kinematics(const WorldEntityRef &ref,
                                                  const WorldEntityKinematics &state) {
    ensure_batch_healthy();
    const auto world_index = static_cast<size_t>(ref.world_index);
    auto &world = checked_world(world_index);
    auto world_lease = world.acquire_world_lease();
    const auto entity = world_lease.world().entity(ref.entity_id);
    if (!entity.is_valid()) {
        return false;
    }

    // These projections are owned by the reference package's publication
    // barrier. Accepting a legacy write here would change the sampling position
    // while retaining the old model state, then silently overwrite the write.
    // No state replacement protocol is admitted for this bounded package.
    namespace reference = runtime::mechanisms::reference_physics;
    // A default world must never implicitly register reference-only C++ types:
    // their process-global cached ids may name unrelated entities in that world.
    if (execution_profile_ ==
            runtime::composition_contracts::BuiltinExecutionProfile::MechanismReferenceV1 &&
        (entity.has<reference::ThermalModel>() || entity.has<reference::MotionModel>())) {
        return false;
    }

    const Transform *transform = entity.get<Transform>();
    const Velocity *velocity = entity.get<Velocity>();
    if (transform == nullptr || velocity == nullptr) {
        return false;
    }

    try {
        entity.set<Transform>(Transform{
            .x = state.x,
            .y = state.y,
            .z = state.z,
            .heading = state.heading,
            .pitch = state.pitch,
            .roll = state.roll,
        });
        if (g_mutation_hook) {
            g_mutation_hook();
        }
        entity.set<Velocity>(Velocity{
            .vx = state.vx,
            .vy = state.vy,
            .vz = state.vz,
        });
    } catch (...) {
        record_world_failure(world_index, std::current_exception());
        throw;
    }
    return true;
}

RecentEngagementEvents
WorldBatchRuntime::export_recent_engagement_events(size_t world_index) const {
    ensure_batch_healthy();
    return checked_world(world_index).export_recent_engagement_events();
}

void WorldBatchRuntime::reset_batch(const std::vector<uint32_t> &seeds) {
    world_batch_setup::validate_reset_seeds(worlds_.size(), seeds);
    // A terminal world makes the entire host unrecoverable. Reject before
    // resetting any healthy sibling and preserve the original failure evidence.
    if (batch_requires_host_recreate()) {
        throw std::logic_error(
            "WorldBatchRuntime reset cannot recover an unfinished native pipeline; "
            "recreate the host process");
    }
    try {
        if (batch_generation_ == std::numeric_limits<std::uint64_t>::max()) {
            throw std::overflow_error("WorldBatchRuntime batch generation exhausted");
        }
        execute_for_index(worlds_.size(), worker_threads_, [&](size_t i) {
            worlds_[i]->reset(world_batch_setup::resolve_reset_seed(i, worlds_.size(), seeds));
        });
        ++batch_generation_;
        batch_healthy_ = true;
        global_batch_failure_ = false;
        batch_failure_ = nullptr;
        std::fill(world_healthy_.begin(), world_healthy_.end(), std::uint8_t{1});
        std::fill(world_failures_.begin(), world_failures_.end(), nullptr);
    } catch (...) {
        record_batch_failure(std::current_exception());
        throw;
    }
}

namespace {
struct WorldStepFailedSignal {};
} // namespace

void WorldBatchRuntime::step_batch() {
    ensure_batch_healthy();
    std::vector<std::exception_ptr> worker_failures(worlds_.size(), nullptr);
    std::exception_ptr dispatch_failure = nullptr;
    try {
        execute_for_index(worlds_.size(), worker_threads_, [&](size_t i) {
            try {
                worlds_[i]->step();
            } catch (...) {
                worker_failures[i] = std::current_exception();
                throw WorldStepFailedSignal{};
            }
        });
    } catch (const WorldStepFailedSignal &) {
        // World-scoped step failure(s) were recorded into worker_failures[].
    } catch (...) {
        dispatch_failure = std::current_exception();
    }
    finalize_world_step_batch(worker_failures, std::move(dispatch_failure));
}

void WorldBatchRuntime::step_worlds(const std::vector<uint64_t> &world_indices) {
    if (world_indices.empty()) {
        return;
    }
    ensure_batch_healthy();
    validate_unique_world_indices(worlds_.size(), world_indices, "step_worlds");
    std::vector<std::exception_ptr> worker_failures(worlds_.size(), nullptr);
    std::exception_ptr dispatch_failure = nullptr;
    try {
        execute_for_index(world_indices.size(), worker_threads_, [&](size_t i) {
            const size_t world_index = static_cast<size_t>(world_indices[i]);
            try {
                checked_world(world_index).step();
            } catch (...) {
                worker_failures[world_index] = std::current_exception();
                throw WorldStepFailedSignal{};
            }
        });
    } catch (const WorldStepFailedSignal &) {
        // World-scoped step failure(s) were recorded into worker_failures[].
    } catch (...) {
        dispatch_failure = std::current_exception();
    }
    finalize_world_step_batch(worker_failures, std::move(dispatch_failure));
}

runtime::content::UnitCatalogResult
WorldBatchRuntime::admit_unit_catalog(const runtime::content::UnitCatalogRequest &request) {
    using namespace runtime::content;
    UnitCatalogResult result;
    // Serialized owner operation, not a concurrent lease. Hold every actual
    // world owner while preparing all factory publications, then commit only
    // after the complete selected closure and all target owners have admitted.
    ensure_batch_healthy();
    std::vector<std::unique_lock<std::recursive_mutex>> locks;
    locks.reserve(worlds_.size());
    try {
        if (worlds_.empty() || unit_catalog_snapshot_) {
            throw std::invalid_argument("unit_catalog.pristine_batch_required");
        }
        for (const auto &world : worlds_) {
            locks.push_back(world->acquire_composition_operation());
            world->ensure_active("admit_unit_catalog");
            if (world->world_state_mutated_ || world->ecs.is_readonly() ||
                world->ecs.is_deferred() || world->ecs.count<SimObject>() != 0) {
                throw std::invalid_argument("unit_catalog.pristine_world_required");
            }
        }
        auto snapshot = content::read_unit_catalog(request.manifest_path, request.catalog_id,
                                                   request.exact_version, request.manifest_pin);
        std::vector<std::unique_ptr<IUnitFactory::PreparedUnitCatalog>> prepared;
        prepared.reserve(worlds_.size());
        for (const auto &world : worlds_) {
            auto *factory = world->unit_factory();
            if (!factory) throw std::invalid_argument("unit_catalog.factory_unavailable");
            prepared.push_back(factory->prepare_unit_catalog(snapshot));
            if (!prepared.back()) throw std::logic_error("unit catalog factory prepared no result");
        }
        // Allocate all detached result fields before publishing any owner.
        result.catalog_id = snapshot->catalog_id();
        result.exact_version = snapshot->exact_version();
        result.manifest_sha256 = snapshot->manifest_sha256();
        result.definition_count = snapshot->definitions().size();
        for (std::size_t i = 0; i < worlds_.size(); ++i) {
            prepared[i]->commit();
            worlds_[i]->world_state_mutated_ = true;
        }
        unit_catalog_snapshot_ = std::move(snapshot);
        result.status = UnitCatalogAdmission::Admitted;
    } catch (const std::invalid_argument &error) {
        result.diagnostic = error.what();
    }
    return result;
}

int WorldBatchRuntime::resolve_default_loadout_station(std::size_t world_index,
                                                       const std::string &platform,
                                                       const std::string &store) const {
    ensure_batch_healthy();
    const auto &world = checked_world(world_index);
    auto operation_lock = world.acquire_composition_operation();
    world.ensure_active("resolve_default_loadout_station");
    if (platform.empty() || store.empty()) {
        throw std::invalid_argument("unit_loadout.nonempty_platform_and_store_required");
    }
    const auto *factory = world.unit_factory();
    if (!factory) throw std::logic_error("unit_loadout.factory_unavailable");
    const auto *definition = factory->get_definition(platform);
    if (!definition) throw std::invalid_argument("unit_loadout.unknown_platform:" + platform);
    // The same factory supplies spawn. Never reopen a locator or interpret a
    // second JSON shape here, and never retain a pointer across owner operations.
    std::optional<int> selected;
    for (const auto &[station, stores] : definition->default_loadout) {
        if (std::find(stores.begin(), stores.end(), store) != stores.end() &&
            (!selected || station < *selected)) {
            selected = station;
        }
    }
    if (!selected) throw std::invalid_argument("unit_loadout.store_not_loaded:" + store);
    return *selected;
}

bool WorldBatchRuntime::load_database(const std::string &path) {
    std::atomic<bool> ok{true};
    parallel_for_index(worlds_.size(), worker_threads_, [&](size_t i) {
        if (!worlds_[i]->load_database(path)) {
            ok.store(false, std::memory_order_relaxed);
        }
    });
    return ok.load(std::memory_order_relaxed);
}

bool WorldBatchRuntime::load_unit_definitions(const std::string &path, std::string *error) {
    std::atomic<bool> ok{true};
    std::string first_error;
    std::mutex error_mutex;
    parallel_for_index(worlds_.size(), worker_threads_, [&](size_t i) {
        std::string local_error;
        const bool local_ok = worlds_[i]->load_unit_definitions(path, &local_error);
        if (!local_ok) {
            ok.store(false, std::memory_order_relaxed);
            if (!local_error.empty()) {
                std::lock_guard<std::mutex> lock(error_mutex);
                if (first_error.empty()) {
                    first_error = local_error;
                }
            }
        }
    });
    if (error != nullptr) {
        *error = first_error;
    }
    return ok.load(std::memory_order_relaxed);
}

void WorldBatchRuntime::set_time_step(double dt) {
    parallel_for_index(worlds_.size(), worker_threads_,
                       [&](size_t i) { worlds_[i]->set_time_step(dt); });
}

void WorldBatchRuntime::clear_zones_batch(const std::vector<uint64_t> &world_indices) {
    if (world_indices.empty()) {
        parallel_for_index(worlds_.size(), worker_threads_,
                           [&](size_t i) { worlds_[i]->clear_zones(); });
        return;
    }
    validate_unique_world_indices(worlds_.size(), world_indices, "clear_zones_batch");
    parallel_for_index(world_indices.size(), worker_threads_, [&](size_t i) {
        checked_world(static_cast<size_t>(world_indices[i])).clear_zones();
    });
}

std::vector<uint64_t>
WorldBatchRuntime::spawn_units_batch(const std::vector<WorldSpawnRequest> &requests) {
    std::vector<uint64_t> out(requests.size(), 0);
    const auto grouped = group_item_indices_by_world(worlds_.size(), requests);
    parallel_for_index(worlds_.size(), worker_threads_, [&](size_t world_index) {
        auto &world = checked_world(world_index);
        for (const size_t item_index : grouped[world_index]) {
            out[item_index] = spawn_from_request(world, requests[item_index]);
        }
    });
    return out;
}

std::vector<uint64_t> WorldBatchRuntime::apply_world_setup_batch(
    const std::vector<uint32_t> &seeds,
    const std::vector<WorldTerrainAssignment> &terrain_assignments,
    const std::vector<WorldWindAssignment> &wind_assignments,
    const std::vector<WorldZoneDefinition> &zones, const std::vector<WorldSpawnRequest> &requests,
    const std::vector<double> &time_steps, const std::vector<WorldSunAssignment> &sun_assignments,
    const std::vector<WorldGeodeticAnchorAssignment> &geodetic_anchor_assignments,
    const std::vector<WorldMaritimeAssignment> &maritime_assignments) {
    world_batch_setup::validate_reset_seeds(worlds_.size(), seeds);
    world_batch_setup::validate_time_steps(worlds_.size(), time_steps);

    std::vector<uint64_t> out(requests.size(), 0);
    const auto terrain_grouped = group_item_indices_by_world(worlds_.size(), terrain_assignments);
    const auto wind_grouped = group_item_indices_by_world(worlds_.size(), wind_assignments);
    const auto sun_grouped = group_item_indices_by_world(worlds_.size(), sun_assignments);
    const auto anchor_grouped =
        group_item_indices_by_world(worlds_.size(), geodetic_anchor_assignments);
    const auto maritime_grouped = group_item_indices_by_world(worlds_.size(), maritime_assignments);
    for (const auto &indices : maritime_grouped) {
        if (indices.size() > 1) {
            throw std::invalid_argument(
                "maritime_assignments must contain at most one item per world");
        }
    }
    for (const auto &item : maritime_assignments) {
        if (item.configured &&
            (!std::isfinite(item.sea_state) || !std::isfinite(item.wave_heading_deg) ||
             !std::isfinite(item.wave_period_s))) {
            throw std::invalid_argument("maritime_assignments configured values must be finite");
        }
    }
    // Reject invalid wind/frame input across the entire request before retiring
    // any owner. Setup applies every wind row but only the last anchor per World.
    for (const auto &wind : wind_assignments) {
        validate_setup_wind({wind.speed_mps, wind.dir_from_deg, wind.shear_mps_per_km});
    }
    for (const auto &indices : anchor_grouped) {
        if (!indices.empty()) validate_setup_frame(geodetic_anchor_assignments[indices.back()]);
    }
    const auto zone_grouped = group_item_indices_by_world(worlds_.size(), zones);
    const auto spawn_grouped = group_item_indices_by_world(worlds_.size(), requests);

    parallel_for_index(worlds_.size(), worker_threads_, [&](size_t world_index) {
        auto &world = checked_world(world_index);
        auto rebuild = world.begin_destructive_setup();
        world_batch_setup::apply_setup_time_step(world, world_index, time_steps);
        world_batch_setup::apply_setup_terrain_assignments(world, terrain_assignments,
                                                           terrain_grouped[world_index]);
        world_batch_setup::apply_setup_wind_assignments(world, wind_assignments,
                                                        wind_grouped[world_index]);
        world_batch_setup::apply_setup_sun_assignments(world, sun_assignments,
                                                       sun_grouped[world_index]);
        world_batch_setup::apply_setup_geodetic_anchor_assignments(
            world, geodetic_anchor_assignments, anchor_grouped[world_index]);
        world_batch_setup::apply_setup_maritime_assignments(world, maritime_assignments,
                                                            maritime_grouped[world_index]);
        world_batch_setup::replace_zones(world, zones, zone_grouped[world_index]);
        world.reset_for_analytic_setup(
            world_batch_setup::resolve_reset_seed(world_index, worlds_.size(), seeds));
        for (const auto item_index : spawn_grouped[world_index]) {
            out[item_index] = spawn_from_request(world, requests[item_index]);
        }
    });
    return out;
}

std::vector<uint64_t> WorldBatchRuntime::apply_world_layout(
    std::size_t world_index, std::uint32_t seed, const std::string &terrain_type,
    double wind_speed_mps, double wind_dir_from_deg, double wind_shear_mps_per_km,
    bool maritime_configured, double sea_state, double wave_heading_deg, double wave_period_s,
    const std::vector<WorldZoneDefinition> &zones, const std::vector<WorldSpawnRequest> &requests,
    const std::vector<double> &time_steps, double sun_azimuth_deg, double sun_elevation_deg,
    const WorldGeodeticAnchorAssignment &geodetic_anchor) {
    ensure_batch_healthy();
    world_batch_setup::validate_time_steps(worlds_.size(), time_steps);
    // An invalid world index is a preflight input error. Resolve it before the
    // poisoning catch so a request that cannot have mutated a world does not
    // invalidate the entire batch generation.
    auto &world = checked_world(world_index);
    validate_setup_wind({wind_speed_mps, wind_dir_from_deg, wind_shear_mps_per_km});
    validate_setup_frame(geodetic_anchor);
    try {
        auto rebuild = world.begin_destructive_setup();
        world_batch_setup::apply_setup_time_step(world, world_index, time_steps);
        world.set_terrain_type(terrain_type.empty() ? WorldTerrainAssignment{}.terrain_type
                                                    : terrain_type);
        world.set_wind(wind_speed_mps, wind_dir_from_deg, wind_shear_mps_per_km);
        world.set_sun_direction(sun_azimuth_deg, sun_elevation_deg);
        world.set_geodetic_anchor(geodetic_anchor.latitude_deg, geodetic_anchor.longitude_deg,
                                  geodetic_anchor.height_m);
        if (maritime_configured) {
            world.set_maritime_state(sea_state, wave_heading_deg, wave_period_s);
        } else {
            world.clear_maritime_state();
        }
        world_batch_setup::replace_zones(world, zones, [&]() {
            std::vector<std::size_t> grouped;
            grouped.reserve(zones.size());
            for (std::size_t item_index = 0; item_index < zones.size(); ++item_index) {
                if (static_cast<std::size_t>(zones[item_index].world_index) == world_index) {
                    grouped.push_back(item_index);
                }
            }
            return grouped;
        }());
        world.reset_for_analytic_setup(seed);

        std::vector<uint64_t> out;
        out.reserve(requests.size());
        for (const auto &request : requests) {
            if (static_cast<std::size_t>(request.world_index) != world_index) {
                continue;
            }
            out.push_back(spawn_from_request(world, request));
            if (g_mutation_hook) {
                g_mutation_hook();
            }
        }
        return out;
    } catch (...) {
        record_world_failure(world_index, std::current_exception());
        throw;
    }
}

double WorldBatchRuntime::world_time_step(std::size_t world_index) const {
    ensure_batch_healthy();
    return checked_world(world_index).get_time_step();
}

void WorldBatchRuntime::set_pilot_actions_batch(
    const std::vector<WorldPilotActionAssignment> &assignments) {
    const auto grouped = group_item_indices_by_world(worlds_.size(), assignments);
    parallel_for_index(worlds_.size(), worker_threads_, [&](size_t world_index) {
        auto &world = checked_world(world_index);
        SimulationKernelCommandSurface commands(world);
        for (const size_t item_index : grouped[world_index]) {
            const auto &item = assignments[item_index];
            commands.set_pilot_action(item.entity_id, item.action);
        }
    });
}

void WorldBatchRuntime::set_command_links_batch(
    const std::vector<WorldCommandLinkAssignment> &assignments) {
    const auto grouped = group_item_indices_by_world(worlds_.size(), assignments);
    parallel_for_index(worlds_.size(), worker_threads_, [&](size_t world_index) {
        auto &world = checked_world(world_index);
        for (const size_t item_index : grouped[world_index]) {
            const auto &item = assignments[item_index];
            world.set_command_link(item.entity_id, item.latency_s, item.drop_probability);
        }
    });
}

std::vector<LaunchEvent>
WorldBatchRuntime::apply_launch_requests_batch(const std::vector<LaunchRequest> &requests) {
    std::vector<LaunchEvent> events(requests.size());
    std::vector<std::vector<size_t>> grouped(worlds_.size());
    for (size_t item_index = 0; item_index < requests.size(); ++item_index) {
        const size_t world_index = static_cast<size_t>(requests[item_index].shooter.world_index);
        if (world_index >= worlds_.size()) {
            throw std::out_of_range("world index out of range");
        }
        grouped[world_index].push_back(item_index);
    }
    parallel_for_index(worlds_.size(), worker_threads_, [&](size_t world_index) {
        auto &world = checked_world(world_index);
        for (const size_t item_index : grouped[world_index]) {
            const auto &request = requests[item_index];
            LaunchEvent event{};
            event.request_id = request.request_id;
            event.event_id = request.request_id;
            event.event_time_s = request.requested_time_s;
            event.producer_node_id = "fire_control_launch.v1";
            event.selected_launcher = request.station_id;
            event.selected_munition = request.requested_munition_family.empty()
                                          ? "missile"
                                          : request.requested_munition_family;

            if (const char *reason = unsupported_launch_selector_reason(request)) {
                event.rejection_reason = reason;
                events[item_index] = event;
                continue;
            }
            if (!request.has_target_entity || request.target_entity.entity_id == 0) {
                event.rejection_reason = "target_entity_required";
                events[item_index] = event;
                continue;
            }
            if (request.target_entity.world_index != request.shooter.world_index) {
                event.rejection_reason = "cross_world_launch_not_supported";
                events[item_index] = event;
                continue;
            }
            const flecs::entity munition =
                world.fire_missile(request.shooter.entity_id, request.target_entity.entity_id);
            if (!munition.is_valid()) {
                event.rejection_reason = "launch_rejected";
                events[item_index] = event;
                continue;
            }

            event.accepted = true;
            event.rejection_reason.clear();
            if (const auto recent = world.export_recent_engagement_events();
                !recent.launch_events.empty()) {
                const LaunchEvent &recorded = recent.launch_events.back();
                event.event_id = recorded.event_id;
                event.event_time_s = recorded.event_time_s;
                event.selected_launcher = recorded.selected_launcher;
                event.selected_munition = recorded.selected_munition;
                event.ammo_delta = recorded.ammo_delta;
                event.cooldown_delta_s = recorded.cooldown_delta_s;
            }
            event.spawned_munition = EngagementEntityRef{
                .world_index = request.shooter.world_index,
                .entity_id = static_cast<std::uint64_t>(munition.id()),
            };
            event.has_spawned_munition = true;
            if (event.event_id == 0) {
                event.event_id = static_cast<std::uint64_t>(munition.id());
            }
            events[item_index] = event;
        }
    });
    return events;
}

void WorldBatchRuntime::set_mission_commands_maintained_batch(
    const std::vector<WorldMissionCommandMaintainedAssignment> &assignments) {
    apply_control_inputs_batch({}, assignments);
}

void WorldBatchRuntime::apply_control_inputs_batch(
    const std::vector<WorldPilotActionAssignment> &pilots,
    const std::vector<WorldMissionCommandMaintainedAssignment> &assignments) {
    const auto grouped = group_item_indices_by_world(worlds_.size(), assignments);
    ensure_batch_healthy();
    // Only this caller-serialized batch owner admits station writers. Check every
    // destination before starting any worker; the setters still guard direct writes.
    for (size_t index = 0; index < grouped.size(); ++index) {
        if (grouped[index].empty()) continue;
        const auto &world = checked_world(index);
        auto lock = world.acquire_composition_operation();
        for (const size_t row : grouped[index]) {
            world.require_station_relation_unreserved(assignments[row].entity_id);
        }
    }
    std::function<void(size_t)> publish_missions = [&](size_t world_index) {
        auto &world = checked_world(world_index);
        SimulationKernelCommandSurface commands(world);
        for (const size_t item_index : grouped[world_index]) {
            const auto &item = assignments[item_index];
            commands.set_mission_command(
                item.entity_id, mission_command_compatibility_shell_from_maintained_batch_contract(
                                    item.mission_command));
        }
    };
    // Prepare both phases before any write. Keep pilot-before-mission execution
    // and the native worker failure fence for each phase.
    if (!pilots.empty()) set_pilot_actions_batch(pilots);
    parallel_for_index(worlds_.size(), worker_threads_, std::move(publish_missions));
}

void WorldBatchRuntime::set_task_orders_maintained_batch(
    const std::vector<WorldTaskOrderMaintainedAssignment> &assignments) {
    const auto grouped = group_item_indices_by_world(worlds_.size(), assignments);
    parallel_for_index(worlds_.size(), worker_threads_, [&](size_t world_index) {
        auto &world = checked_world(world_index);
        SimulationKernelCommandSurface commands(world);
        for (const size_t item_index : grouped[world_index]) {
            const auto &item = assignments[item_index];
            commands.set_task_order(
                item.entity_id,
                task_order_compatibility_shell_from_maintained_batch_contract(item.task_order));
        }
    });
}

void WorldBatchRuntime::set_leader_intents_maintained_batch(
    const std::vector<WorldLeaderIntentMaintainedAssignment> &assignments) {
    const auto grouped = group_item_indices_by_world(worlds_.size(), assignments);
    parallel_for_index(worlds_.size(), worker_threads_, [&](size_t world_index) {
        auto &world = checked_world(world_index);
        SimulationKernelCommandSurface commands(world);
        for (const size_t item_index : grouped[world_index]) {
            const auto &item = assignments[item_index];
            commands.set_leader_intent(
                item.entity_id, leader_intent_compatibility_shell_from_maintained_batch_contract(
                                    item.leader_intent));
        }
    });
}

void WorldBatchRuntime::set_pilot_reports_maintained_batch(
    const std::vector<WorldPilotReportMaintainedAssignment> &assignments) {
    const auto grouped = group_item_indices_by_world(worlds_.size(), assignments);
    parallel_for_index(worlds_.size(), worker_threads_, [&](size_t world_index) {
        auto &world = checked_world(world_index);
        SimulationKernelCommandSurface commands(world);
        for (const size_t item_index : grouped[world_index]) {
            const auto &item = assignments[item_index];
            commands.set_pilot_report(
                item.entity_id,
                pilot_report_compatibility_shell_from_maintained_batch_contract(item.pilot_report));
        }
    });
}

std::vector<AgentObservation>
WorldBatchRuntime::get_agent_observations_batch(const std::vector<WorldEntityRef> &refs) const {
    std::vector<AgentObservation> out(refs.size());
    parallel_for_index(refs.size(), worker_threads_, [&](size_t i) {
        const auto &ref = refs[i];
        out[i] = checked_world(static_cast<size_t>(ref.world_index))
                     .get_agent_observation(ref.entity_id);
    });
    return out;
}

InstrumentState WorldBatchRuntime::safe_get_instrument_state(const SimulationKernel &world,
                                                             uint64_t entity_id) {
    auto world_lease = world.acquire_world_lease();
    auto e = world_lease.world().entity(entity_id);
    if (e.is_valid()) {
        const InstrumentState *inst = e.get<InstrumentState>();
        if (inst != nullptr) {
            return *inst;
        }
    }
    return InstrumentState{};
}

std::vector<InstrumentState>
WorldBatchRuntime::get_instrument_states_batch(const std::vector<WorldEntityRef> &refs) const {
    std::vector<InstrumentState> out(refs.size());
    parallel_for_index(refs.size(), worker_threads_, [&](size_t i) {
        const auto &ref = refs[i];
        out[i] = safe_get_instrument_state(checked_world(static_cast<size_t>(ref.world_index)),
                                           ref.entity_id);
    });
    return out;
}

std::vector<std::vector<CommPacket>>
WorldBatchRuntime::get_unit_messages_batch(const std::vector<WorldEntityRef> &refs) const {
    std::vector<std::vector<CommPacket>> out(refs.size());
    parallel_for_index(refs.size(), worker_threads_, [&](size_t i) {
        const auto &ref = refs[i];
        out[i] =
            checked_world(static_cast<size_t>(ref.world_index)).get_unit_messages(ref.entity_id);
    });
    return out;
}

std::vector<MissionCommand>
WorldBatchRuntime::get_mission_commands_batch(const std::vector<WorldEntityRef> &refs) const {
    std::vector<MissionCommand> out(refs.size());
    parallel_for_index(refs.size(), worker_threads_, [&](size_t i) {
        const auto &ref = refs[i];
        const SimulationKernelCommandReadSurface commands(
            checked_world(static_cast<size_t>(ref.world_index)));
        out[i] = commands.get_mission_command(ref.entity_id);
    });
    return out;
}

std::vector<MissionCommandMaintainedBatchContract>
WorldBatchRuntime::get_mission_commands_maintained_batch(
    const std::vector<WorldEntityRef> &refs) const {
    std::vector<MissionCommandMaintainedBatchContract> out(refs.size());
    parallel_for_index(refs.size(), worker_threads_, [&](size_t i) {
        const auto &ref = refs[i];
        const SimulationKernelCommandReadSurface commands(
            checked_world(static_cast<size_t>(ref.world_index)));
        out[i] =
            mission_command_maintained_batch_contract(commands.get_mission_command(ref.entity_id));
    });
    return out;
}

std::vector<TaskOrderMaintainedBatchContract>
WorldBatchRuntime::get_task_orders_maintained_batch(const std::vector<WorldEntityRef> &refs) const {
    std::vector<TaskOrderMaintainedBatchContract> out(refs.size());
    parallel_for_index(refs.size(), worker_threads_, [&](size_t i) {
        const auto &ref = refs[i];
        const SimulationKernelCommandReadSurface commands(
            checked_world(static_cast<size_t>(ref.world_index)));
        out[i] = task_order_maintained_batch_contract(commands.get_task_order(ref.entity_id));
    });
    return out;
}

std::vector<LeaderIntent>
WorldBatchRuntime::get_leader_intents_batch(const std::vector<WorldEntityRef> &refs) const {
    std::vector<LeaderIntent> out(refs.size());
    parallel_for_index(refs.size(), worker_threads_, [&](size_t i) {
        const auto &ref = refs[i];
        const SimulationKernelCommandReadSurface commands(
            checked_world(static_cast<size_t>(ref.world_index)));
        out[i] = commands.get_leader_intent(ref.entity_id);
    });
    return out;
}

std::vector<LeaderIntentMaintainedBatchContract>
WorldBatchRuntime::get_leader_intents_maintained_batch(
    const std::vector<WorldEntityRef> &refs) const {
    std::vector<LeaderIntentMaintainedBatchContract> out(refs.size());
    parallel_for_index(refs.size(), worker_threads_, [&](size_t i) {
        const auto &ref = refs[i];
        const SimulationKernelCommandReadSurface commands(
            checked_world(static_cast<size_t>(ref.world_index)));
        out[i] = leader_intent_maintained_batch_contract(commands.get_leader_intent(ref.entity_id));
    });
    return out;
}

std::vector<PilotReport>
WorldBatchRuntime::get_pilot_reports_batch(const std::vector<WorldEntityRef> &refs) const {
    std::vector<PilotReport> out(refs.size());
    parallel_for_index(refs.size(), worker_threads_, [&](size_t i) {
        const auto &ref = refs[i];
        const SimulationKernelCommandReadSurface commands(
            checked_world(static_cast<size_t>(ref.world_index)));
        out[i] = commands.get_pilot_report(ref.entity_id);
    });
    return out;
}

std::vector<PilotReportMaintainedBatchContract>
WorldBatchRuntime::get_pilot_reports_maintained_batch(
    const std::vector<WorldEntityRef> &refs) const {
    std::vector<PilotReportMaintainedBatchContract> out(refs.size());
    parallel_for_index(refs.size(), worker_threads_, [&](size_t i) {
        const auto &ref = refs[i];
        const SimulationKernelCommandReadSurface commands(
            checked_world(static_cast<size_t>(ref.world_index)));
        out[i] = pilot_report_maintained_batch_contract(commands.get_pilot_report(ref.entity_id));
    });
    return out;
}

std::vector<std::vector<uint64_t>>
WorldBatchRuntime::get_sensor_candidate_ids_batch(const std::vector<WorldEntityRef> &refs,
                                                  bool use_gpu) const {
    ensure_batch_healthy();
    std::vector<WorldBatchInteractionEntity> entities;
    std::vector<std::vector<uint64_t>> ids_by_world(worlds_.size());
    std::vector<WorldBatchInteractionQuery> queries;
    queries.reserve(refs.size());

    double range_hint_m = 5000.0;
    double max_entity_radius_m = 0.0;
    std::size_t max_entities_per_world = 0;
    collect_broadphase_key_entities(worlds_, entities, ids_by_world, max_entity_radius_m,
                                    max_entities_per_world);

    for (const auto &ref : refs) {
        WorldBatchInteractionQuery query{};
        query.world_index = static_cast<int>(ref.world_index);
        const auto &world = checked_world(static_cast<size_t>(ref.world_index));
        auto world_lease = world.acquire_world_lease();
        auto entity = world_lease.world().entity(ref.entity_id);
        if (entity.is_valid()) {
            if (const auto *transform = entity.get<Transform>()) {
                query.x = transform->x;
                query.y = transform->y;
                query.z = transform->z;
            }
            query.range_m = entity_sensor_max_range_m(entity);
            range_hint_m = std::max(range_hint_m, query.range_m);
        }
        queries.push_back(query);
    }

    const auto config = make_interaction_broadphase_config(max_entities_per_world, range_hint_m,
                                                           max_entity_radius_m);
    auto out =
        run_interaction_broadphase_candidate_ids(entities, queries, ids_by_world, config, use_gpu);
    for (std::size_t idx = 0; idx < refs.size(); ++idx) {
        auto &ids = out[idx];
        ids.erase(std::remove(ids.begin(), ids.end(), refs[idx].entity_id), ids.end());
        std::sort(ids.begin(), ids.end());
    }
    return out;
}

std::vector<std::vector<uint64_t>>
WorldBatchRuntime::get_visual_candidate_ids_batch(const std::vector<WorldEntityRef> &refs,
                                                  double range_m, bool use_gpu) const {
    ensure_batch_healthy();
    std::vector<WorldBatchInteractionEntity> entities;
    std::vector<std::vector<uint64_t>> ids_by_world(worlds_.size());
    std::vector<WorldBatchInteractionQuery> queries;
    queries.reserve(refs.size());

    const double range_hint_m = std::max(1000.0, range_m);
    double max_entity_radius_m = 0.0;
    std::size_t max_entities_per_world = 0;
    collect_broadphase_key_entities(worlds_, entities, ids_by_world, max_entity_radius_m,
                                    max_entities_per_world);

    for (const auto &ref : refs) {
        WorldBatchInteractionQuery query{};
        query.world_index = static_cast<int>(ref.world_index);
        const auto &world = checked_world(static_cast<size_t>(ref.world_index));
        auto world_lease = world.acquire_world_lease();
        auto entity = world_lease.world().entity(ref.entity_id);
        if (entity.is_valid()) {
            if (const auto *transform = entity.get<Transform>()) {
                query.x = transform->x;
                query.y = transform->y;
                query.z = transform->z;
            }
        }
        query.range_m = std::max(0.0, range_m);
        queries.push_back(query);
    }

    const auto config = make_interaction_broadphase_config(max_entities_per_world, range_hint_m,
                                                           max_entity_radius_m);
    auto out =
        run_interaction_broadphase_candidate_ids(entities, queries, ids_by_world, config, use_gpu);
    for (std::size_t idx = 0; idx < refs.size(); ++idx) {
        auto &ids = out[idx];
        ids.erase(std::remove(ids.begin(), ids.end(), refs[idx].entity_id), ids.end());
        std::sort(ids.begin(), ids.end());
    }
    return out;
}

std::vector<std::vector<uint64_t>>
WorldBatchRuntime::get_comm_candidate_ids_batch(const std::vector<WorldEntityRef> &refs,
                                                bool use_gpu) const {
    ensure_batch_healthy();
    std::vector<WorldBatchInteractionEntity> entities;
    std::vector<std::vector<uint64_t>> ids_by_world(worlds_.size());
    std::vector<WorldBatchInteractionQuery> queries;
    queries.reserve(refs.size());

    double range_hint_m = 10000.0;
    std::size_t max_entities_per_world = 0;
    for (std::size_t world_index = 0; world_index < worlds_.size(); ++world_index) {
        const auto &world = checked_world(world_index);
        auto world_lease = world.acquire_world_lease();
        auto query = world_lease.world().query<const Transform, const DataLink>();
        int local_index = 0;
        query.each([&](flecs::entity entity, const Transform &transform, const DataLink &link) {
            if (!link.active) {
                return;
            }
            WorldBatchInteractionEntity packed{};
            packed.world_index = static_cast<int>(world_index);
            packed.local_index = local_index++;
            packed.x = transform.x;
            packed.y = transform.y;
            packed.z = transform.z;
            packed.bounding_radius_m = 0.0;
            entities.push_back(packed);
            ids_by_world[world_index].push_back(entity.id());
            range_hint_m = std::max(range_hint_m, link.max_range_km * 1000.0);
        });
        max_entities_per_world = std::max(max_entities_per_world, ids_by_world[world_index].size());
    }

    for (const auto &ref : refs) {
        WorldBatchInteractionQuery query{};
        query.world_index = static_cast<int>(ref.world_index);
        const auto &world = checked_world(static_cast<size_t>(ref.world_index));
        auto world_lease = world.acquire_world_lease();
        auto entity = world_lease.world().entity(ref.entity_id);
        if (entity.is_valid()) {
            if (const auto *transform = entity.get<Transform>()) {
                query.x = transform->x;
                query.y = transform->y;
                query.z = transform->z;
            }
            if (const auto *link = entity.get<DataLink>()) {
                query.range_m = std::max(0.0, link->max_range_km * 1000.0);
            }
        }
        queries.push_back(query);
    }

    const auto config =
        make_interaction_broadphase_config(max_entities_per_world, range_hint_m, 0.0);
    auto out =
        run_interaction_broadphase_candidate_ids(entities, queries, ids_by_world, config, use_gpu);
    for (std::size_t idx = 0; idx < refs.size(); ++idx) {
        const auto &world = checked_world(static_cast<size_t>(refs[idx].world_index));
        auto world_lease = world.acquire_world_lease();
        const auto &flecs_world = world_lease.world();
        const auto owner = flecs_world.entity(refs[idx].entity_id);
        const auto *owner_link = owner.is_valid() ? owner.get<DataLink>() : nullptr;
        const auto *owner_alliance = owner.is_valid() ? owner.get<Alliance>() : nullptr;
        auto &ids = out[idx];
        ids.erase(std::remove(ids.begin(), ids.end(), refs[idx].entity_id), ids.end());
        if (owner_link == nullptr || !owner_link->active || owner_alliance == nullptr) {
            ids.clear();
            continue;
        }
        ids.erase(std::remove_if(ids.begin(), ids.end(),
                                 [&](uint64_t candidate_id) {
                                     if (owner_link == nullptr || owner_alliance == nullptr) {
                                         return true;
                                     }
                                     const auto candidate = flecs_world.entity(candidate_id);
                                     const auto *candidate_link =
                                         candidate.is_valid() ? candidate.get<DataLink>() : nullptr;
                                     const auto *candidate_alliance =
                                         candidate.is_valid() ? candidate.get<Alliance>() : nullptr;
                                     if (candidate_link == nullptr ||
                                         candidate_alliance == nullptr) {
                                         return true;
                                     }
                                     return (!candidate_link->active) ||
                                            candidate_link->network_id != owner_link->network_id ||
                                            candidate_alliance->side != owner_alliance->side;
                                 }),
                  ids.end());
        std::sort(ids.begin(), ids.end());
    }
    return out;
}

std::vector<WorldBatchVisualBindingCompatibilityScene>
WorldBatchRuntime::collect_visual_binding_compatibility_scenes_from_candidate_ids_batch(
    const std::vector<WorldEntityRef> &refs, int downsample,
    const std::vector<std::vector<uint64_t>> &candidate_ids_batch) const {
    ensure_batch_healthy();
    std::vector<WorldBatchVisualBindingCompatibilityScene> out(refs.size());
    for (std::size_t idx = 0; idx < refs.size(); ++idx) {
        const auto &ref = refs[idx];
        const std::vector<uint64_t> *candidates =
            idx < candidate_ids_batch.size() ? &candidate_ids_batch[idx] : nullptr;
        if (!world_batch_visual_binding_compatibility::collect_scene_from_candidate_ids(
                checked_world(static_cast<size_t>(ref.world_index)), ref.entity_id, downsample,
                &out[idx], candidates)) {
            throw std::runtime_error(
                "failed to collect visual scene for world batch visual compatibility helper");
        }
    }
    return out;
}

std::vector<WorldBatchVisualBindingCompatibilityScene>
WorldBatchRuntime::collect_visual_binding_compatibility_scenes_batch(
    const std::vector<WorldEntityRef> &refs, int downsample, bool use_gpu) const {
    ensure_batch_healthy();
    const auto visual_candidate_ids = get_visual_candidate_ids_batch(refs, 25000.0, use_gpu);
    return collect_visual_binding_compatibility_scenes_from_candidate_ids_batch(
        refs, downsample, visual_candidate_ids);
}
