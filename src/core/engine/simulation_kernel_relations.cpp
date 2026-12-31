#include "core/engine/simulation_kernel.h"

#include "components/basic/stable_identity.h"
#include "components/command/command_link_qos.h"
#include "components/domains/naval/platform/ship_platform.h"
#include "systems/domains/naval/ship_motion_system.h"

#include <algorithm>
#include <cmath>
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

namespace {
using Station = MissionCommandNaval::StationingDirective;

// A shared target and a cycle may revisit the same endpoint. Two different
// local handles claiming one stable serial make this selection ambiguous.
struct StationEndpoints {
    explicit StationEndpoints(const flecs::world &world)
        : identity(world.get<StableIdentityState>()) {}
    const StableIdentityState *identity;
    std::map<std::uint64_t, std::uint64_t> by_serial;

    bool bind(std::uint64_t serial, std::uint64_t id) {
        if (!identity || !identity->in_serial_range(serial)) return false;
        const auto [found, inserted] = by_serial.emplace(serial, id);
        return inserted || found->second == id;
    }
};

// An empty station is valid (serial zero); nullopt is an invalid edge.
std::optional<std::uint64_t> station_target_serial(const flecs::world &world, std::uint64_t source,
                                                   const Station &station,
                                                   StationEndpoints &endpoints) {
    if (!std::isfinite(station.station_radius_m) || !std::isfinite(station.station_bearing_deg))
        return std::nullopt;
    if (station.reference_entity_id == 0) {
        if (station.station_radius_m != 0.0 || station.station_bearing_deg != 0.0)
            return std::nullopt;
        return 0;
    }
    if (station.reference_entity_id == source || station.station_radius_m <= 0.0)
        return std::nullopt;
    const auto target = world.entity(station.reference_entity_id);
    if (!target.is_alive() || !target.has<SimObject>() || !target.has<StableEntitySerial>() ||
        !target.has<Transform>() || !target.has<Velocity>())
        return std::nullopt;
    const auto &t = *target.get<Transform>();
    const auto &v = *target.get<Velocity>();
    const auto serial = target.get<StableEntitySerial>()->value;
    if (!std::isfinite(t.x) || !std::isfinite(t.y) || !std::isfinite(v.vx) ||
        !std::isfinite(v.vy) || !endpoints.bind(serial, target.id()))
        return std::nullopt;
    return serial;
}

bool station_has_pending_command(flecs::entity entity) {
    const auto *pending = entity.get<PendingMissionCommand>();
    const auto *queue = entity.get<MissionCommandPendingQueue>();
    return (pending && pending->active) || (queue && queue->size != 0);
}
} // namespace

std::optional<runtime::naval::StationRelationReadout>
SimulationKernel::capture_station_relations(std::uint64_t world_index,
                                            std::vector<std::uint64_t> source_ids) const {
    auto lock = acquire_composition_operation();
    ensure_active("capture_station_relations");
    ship_motion::require_quiescent(ecs);
    if (!native_snapshot_incarnation_ || exact_stage_trace_frame_active_ || ecs.is_readonly() ||
        ecs.is_deferred() || source_ids.empty())
        return std::nullopt;
    std::sort(source_ids.begin(), source_ids.end());
    if (std::adjacent_find(source_ids.begin(), source_ids.end()) != source_ids.end())
        return std::nullopt;
    std::vector<runtime::naval::StationRelationEdge> candidate;
    StationEndpoints endpoints(ecs);
    for (const auto id : source_ids) {
        const auto entity = ecs.entity(id);
        if (!entity.is_alive() || !entity.has<SimObject>() || !entity.has<ShipPlatform>() ||
            !entity.has<StableEntitySerial>() || !entity.has<MissionCommand>() ||
            !entity.has<NavalCommandIntent>()) {
            station_relation_cache_.erase(source_ids);
            return std::nullopt;
        }
        const auto serial = entity.get<StableEntitySerial>()->value;
        const auto &intent = *entity.get<NavalCommandIntent>();
        const auto &mission = *entity.get<MissionCommand>();
        const auto station = mission_command_naval_stationing_directive(intent);
        if (!endpoints.bind(serial, id) || !intent.active || !mission.active ||
            mission_command_naval_stationing_directive(
                mission_command_naval_owner_slice(mission)) != station) {
            station_relation_cache_.erase(source_ids);
            return std::nullopt;
        }
        const auto reference_serial = station_target_serial(ecs, id, station, endpoints);
        if (!reference_serial) {
            station_relation_cache_.erase(source_ids);
            return std::nullopt;
        }
        candidate.push_back({id, serial, station, *reference_serial});
    }
    // Source membership defines the logical selection, not the receiver's
    // allocation order or the stations' current targets. Keep edges and cache
    // keys sorted by local id for lookup, reservations and intersections.
    std::string logical_id = "naval.station_relation";
    for (const auto &[serial, id] : endpoints.by_serial) {
        if (std::binary_search(source_ids.begin(), source_ids.end(), id))
            logical_id += "." + std::to_string(serial);
    }
    const auto prior = station_relation_cache_.find(source_ids);
    if (prior != station_relation_cache_.end()) {
        const runtime::state::StateSourceReference scope{
            runtime::state::StateKind::Relation, logical_id, 0,
            "naval.station_reference.v1",        0,          native_snapshot_incarnation_};
        if (prior->second.world_index() == world_index &&
            scope.same_state_instance(prior->second.source()) && prior->second.edges() == candidate)
            return prior->second;
    }
    const auto revision = next_native_runtime_lifecycle_generation();
    runtime::naval::StationRelationReadout result{
        world_index,
        {runtime::state::StateKind::Relation, std::move(logical_id), revision,
         "naval.station_reference.v1", revision, native_snapshot_incarnation_},
        std::make_shared<const std::vector<runtime::naval::StationRelationEdge>>(
            std::move(candidate))};
    station_relation_cache_.insert_or_assign(std::move(source_ids), result);
    return result;
}

void SimulationKernel::require_station_relation_unreserved(std::uint64_t entity_id) const {
    const auto found = station_relation_writers_.find(entity_id);
    if (found != station_relation_writers_.end() && !found->second.expired())
        throw std::logic_error("naval station source has an exclusive relation writer");
}

runtime::naval::StationRelationWriter SimulationKernel::bind_station_relation_writer(
    std::string writer_id, const runtime::naval::StationRelationReadout &expected) {
    auto lock = acquire_composition_operation();
    ensure_active("bind_station_relation_writer");
    if (writer_id.empty()) throw std::invalid_argument("station writer requires a label");
    std::vector<std::uint64_t> ids;
    for (const auto &edge : expected.edges())
        ids.push_back(edge.entity_id);
    const auto current = capture_station_relations(expected.world_index(), ids);
    if (!current || !current->same_current_source(expected))
        throw std::invalid_argument("station relation source is not current");
    for (const auto id : ids) {
        require_station_relation_unreserved(id);
        if (station_has_pending_command(ecs.entity(id)))
            throw std::logic_error("station relation source has queued mission commands");
    }
    auto authority = std::make_shared<const int>(0);
    runtime::naval::StationRelationWriter writer(std::move(writer_id), *current, authority);
    auto reservations = station_relation_writers_;
    std::erase_if(reservations, [](const auto &row) { return row.second.expired(); });
    for (const auto id : ids)
        reservations.insert_or_assign(id, authority);
    station_relation_writers_.swap(reservations);
    return writer;
}

void SimulationKernel::commit_station_relations(
    const runtime::naval::StationRelationWriter &writer,
    const std::vector<runtime::naval::StationRelationUpdate> &updates) {
    auto lock = acquire_composition_operation();
    ensure_active("commit_station_relations");
    std::vector<std::uint64_t> ids;
    for (const auto &edge : writer.expected_.edges()) {
        ids.push_back(edge.entity_id);
        const auto found = station_relation_writers_.find(edge.entity_id);
        if (found == station_relation_writers_.end() || found->second.lock() != writer.authority_)
            throw std::invalid_argument("station relation writer is retired or foreign");
    }
    const auto current = capture_station_relations(writer.world_index(), ids);
    if (!current || !current->same_current_source(writer.expected_))
        throw std::invalid_argument("station relation source changed before commit");
    // Get existing scalar destinations before publication; no component insertion,
    // user callbacks, allocation or command queue is part of the final loop.
    struct Destination {
        MissionCommand *mission;
        NavalCommandIntent *intent;
        Station station;
    };
    // Validate the proposed edge set, not a union with superseded targets.
    StationEndpoints endpoints(ecs);
    for (const auto &edge : current->edges())
        endpoints.by_serial.emplace(edge.entity_serial, edge.entity_id);
    std::vector<Destination> destinations;
    std::set<std::uint64_t> seen;
    for (const auto &update : updates) {
        if (!std::binary_search(ids.begin(), ids.end(), update.entity_id) ||
            !seen.insert(update.entity_id).second ||
            !station_target_serial(ecs, update.entity_id, update.station, endpoints))
            throw std::invalid_argument("station relation update has invalid scope or target");
        const auto entity = ecs.entity(update.entity_id);
        if (station_has_pending_command(entity))
            throw std::logic_error("station relation source acquired queued commands");
        destinations.push_back({entity.get_mut<MissionCommand>(),
                                entity.get_mut<NavalCommandIntent>(), update.station});
    }
    if (destinations.size() != ids.size())
        throw std::invalid_argument("station relation commit requires the exact source population");
    for (const auto &destination : destinations) {
        publish_naval_station_relation(*destination.intent,
                                       mission_command_naval_owner_slice(*destination.mission),
                                       destination.station);
    }
    world_state_mutated_ = true;
    for (const auto id : ids)
        station_relation_writers_.erase(id);
    // Invalidate only derived selections intersecting the written sources.
    std::erase_if(station_relation_cache_, [&](const auto &row) {
        return std::any_of(ids.begin(), ids.end(), [&](auto id) {
            return std::binary_search(row.first.begin(), row.first.end(), id);
        });
    });
}
