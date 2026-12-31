#include "core/engine/simulation_kernel.h"

#include "components/basic/stable_identity.h"

#include <algorithm>
#include <exception>
#include <map>
#include <set>

std::optional<runtime::state::ChildOfPartitionReadout>
SimulationKernel::capture_child_of_partition(const WorldEntityRef &root) const {
    auto operation_lock = acquire_composition_operation();
    ensure_active("capture_child_of_partition");
    if (!native_snapshot_incarnation_ || root.entity_id == 0 || exact_stage_trace_frame_active_ ||
        ecs.is_readonly() || ecs.is_deferred()) {
        return std::nullopt;
    }

    // Inspect actual owner storage on EVERY capture/check. The raw-world
    // compatibility surface has no mutation notification contract; a cached
    // topology or a counter updated only by facade writes would be unsound.
    using Node = runtime::state::ChildOfPartitionNode;
    std::map<std::uint64_t, Node> population;
    std::multimap<std::uint64_t, std::uint64_t> children;
    // A container allocation can fail. Finish the Flecs cursor before rethrowing.
    std::exception_ptr failure;
    ecs.each([&](flecs::entity entity, const SimObject &) {
        if (failure) return;
        try {
            const auto *serial = entity.get<StableEntitySerial>();
            const auto parent = ecs_get_target(ecs.c_ptr(), entity.id(), EcsChildOf, 0);
            population.emplace(entity.id(), Node{entity.id(), serial ? serial->value : 0, parent});
            if (parent != 0) children.emplace(parent, entity.id());
        } catch (...) {
            failure = std::current_exception();
        }
    });
    if (failure) std::rethrow_exception(failure);
    const auto selected = population.find(root.entity_id);
    if (selected == population.end() || selected->second.parent_id != 0) {
        child_of_partition_cache_.erase(root.entity_id);
        return std::nullopt;
    }

    std::vector<Node> candidate;
    std::vector<std::uint64_t> pending{root.entity_id};
    std::set<std::uint64_t> visited;
    std::set<std::uint64_t> serials;
    for (std::size_t index = 0; index < pending.size(); ++index) {
        const auto id = pending[index];
        const auto &node = population.at(id);
        if (!visited.insert(id).second || node.entity_serial == 0 ||
            !serials.insert(node.entity_serial).second) {
            child_of_partition_cache_.erase(root.entity_id);
            return std::nullopt;
        }
        candidate.push_back(node);
        const auto [first, last] = children.equal_range(id);
        for (auto it = first; it != last; ++it)
            pending.push_back(it->second);
    }
    std::sort(candidate.begin(), candidate.end(),
              [](const Node &a, const Node &b) { return a.entity_id < b.entity_id; });

    const auto prior = child_of_partition_cache_.find(root.entity_id);
    if (prior != child_of_partition_cache_.end()) {
        const auto &cached = prior->second;
        // Reuse only after exact node/edge/serial comparison AND live owner
        // scope verification. Unrelated partitions and component values do
        // not invalidate this index. No content digest is an access grant.
        const runtime::state::StateSourceReference scope(
            runtime::state::StateKind::Relation, cached.source().state_id(), 0,
            "native.child_of.sorted_entity_index.v1", 0, native_snapshot_incarnation_);
        if (scope.same_state_instance(cached.source()) &&
            cached.root().world_index == root.world_index && cached.nodes() == candidate) {
            return cached;
        }
    }

    // All inspection/allocation precedes the cache publication. This revision
    // identifies an observed index publication, not unobserved ABA mutations.
    const auto revision = next_native_runtime_lifecycle_generation();
    runtime::state::ChildOfPartitionReadout next{
        root,
        {runtime::state::StateKind::Relation,
         "native.child_of.subtree." + std::to_string(selected->second.entity_serial), revision,
         "native.child_of.sorted_entity_index.v1", revision, native_snapshot_incarnation_},
        std::make_shared<const std::vector<Node>>(std::move(candidate))};
    std::optional<runtime::state::ChildOfPartitionReadout> result(next);
    child_of_partition_cache_.insert_or_assign(root.entity_id, std::move(next));
    return result;
}
