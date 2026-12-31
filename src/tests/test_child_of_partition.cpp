#include <doctest/doctest.h>

#include "components/basic/stable_identity.h"
#include "components/combat/common/weapon_common.h"
#include "core/engine/native_world_state_codec.h"
#include "core/engine/testing/world_batch_runtime_test_access.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "runtime/facade/runtime_facade.h"

#include <algorithm>
#include <memory>
#include <optional>
#include <type_traits>

namespace {
using Access = runtime::facade::testing::RuntimeFacadeTestAccess;
using Readout = runtime::state::ChildOfPartitionReadout;

struct Fixture {
    RuntimeFacade facade{2};
    WorldEntityRef a{}, b{}, sibling{};

    Fixture() {
        if (!facade.load_database("examples/config/database")) {
            throw std::runtime_error("partition fixture requires the selected native database");
        }
        std::vector<WorldSpawnRequest> spawns;
        for (std::size_t i = 0; i < 3; ++i) {
            WorldSpawnRequest spawn{};
            spawn.world_index = i == 2 ? 1 : 0;
            spawn.type_name = "F-16C_Block50";
            spawn.entity_name = "PartitionAircraft" + std::to_string(i);
            spawn.z = 1500.0;
            spawn.vx = 180.0;
            spawns.push_back(spawn);
        }
        const auto ids = facade.apply_world_setup_batch({17, 23}, {}, {}, {}, spawns);
        if (ids.size() != 3) throw std::runtime_error("partition fixture spawn rejected");
        a = {0, ids[0]};
        b = {0, ids[1]};
        sibling = {1, ids[2]};
    }

    SimulationKernel &kernel(std::size_t world = 0) {
        return Access::world_batch_runtime(facade).world_raw_quarantine(world);
    }
};

std::uint64_t child_of(const Readout &view, std::uint64_t parent) {
    const auto found = std::find_if(view.nodes().begin(), view.nodes().end(),
                                    [&](const auto &node) { return node.parent_id == parent; });
    if (found == view.nodes().end()) throw std::runtime_error("expected native station child");
    return found->entity_id;
}
} // namespace

static_assert(!std::is_default_constructible_v<Readout>);

TEST_SUITE("child_of_partition") {
    TEST_CASE("ordinary facade indexes actual native hierarchy without changing transfer bytes") {
        Fixture f;
        const auto before = runtime::contracts::serialize_native_world_state(f.kernel());
        const auto a = f.facade.read_child_of_partition(f.a);
        const auto b = f.facade.read_child_of_partition(f.b);
        REQUIRE(a.nodes().size() >= 3);
        CHECK(a.source().kind() == runtime::state::StateKind::Relation);
        CHECK(a.parent_of(f.a.entity_id) == 0);
        CHECK_FALSE(a.parent_of(f.b.entity_id).has_value());
        CHECK_FALSE(a.source().same_state_instance(b.source()));
        for (const auto &node : a.nodes()) {
            CHECK(node.entity_serial != 0);
            auto lease = f.kernel().acquire_world_lease();
            CHECK(lease.world().entity(node.entity_id).get<StableEntitySerial>()->value ==
                  node.entity_serial);
            CHECK(ecs_get_target(lease.world().c_ptr(), node.entity_id, EcsChildOf, 0) ==
                  node.parent_id);
        }
        const auto again = f.facade.read_child_of_partition(f.a);
        CHECK(again.source().same_current_source(a.source()));
        CHECK(f.facade.child_of_partition_is_current(a));
        CHECK(runtime::contracts::serialize_native_world_state(f.kernel()) == before);
        CHECK(f.facade.child_of_partition_is_current(a));
        CHECK_THROWS_AS((void)f.facade.read_child_of_partition({0, child_of(a, f.a.entity_id)}),
                        std::invalid_argument);
        CHECK_THROWS_AS((void)f.facade.read_child_of_partition({0, 0}), std::invalid_argument);
    }

    TEST_CASE("native reparent invalidates both indexes but not an independent world") {
        Fixture f;
        const auto a = f.facade.read_child_of_partition(f.a);
        const auto b = f.facade.read_child_of_partition(f.b);
        const auto sibling = f.facade.read_child_of_partition(f.sibling);
        const auto child = child_of(a, f.a.entity_id);
        {
            auto lease = f.kernel().acquire_world_lease();
            // Existing compatibility writer, not new facade write authority.
            lease.world().entity(child).set_name("moved_station").child_of(f.b.entity_id);
        }
        CHECK_FALSE(f.facade.child_of_partition_is_current(a));
        CHECK_FALSE(f.facade.child_of_partition_is_current(b));
        CHECK(f.facade.child_of_partition_is_current(sibling));
        const auto next_a = f.facade.read_child_of_partition(f.a);
        const auto next_b = f.facade.read_child_of_partition(f.b);
        CHECK(next_a.source().same_state_instance(a.source()));
        CHECK_FALSE(next_a.source().same_logical_revision(a.source()));
        CHECK_FALSE(next_a.parent_of(child).has_value());
        CHECK(next_b.parent_of(child) == f.b.entity_id);
        CHECK(a.parent_of(child) == f.a.entity_id); // Held immutable history.
        {
            auto lease = f.kernel().acquire_world_lease();
            lease.world().entity(child).child_of(f.a.entity_id);
        }
        CHECK_FALSE(f.facade.child_of_partition_is_current(a));
        CHECK_FALSE(f.facade.child_of_partition_is_current(next_a));
        CHECK(f.facade.child_of_partition_is_current(sibling));
    }

    TEST_CASE("component changes do not masquerade as relation publications") {
        Fixture f;
        const auto a = f.facade.read_child_of_partition(f.a);
        {
            auto lease = f.kernel().acquire_world_lease();
            auto *transform = lease.world().entity(f.a.entity_id).get_mut<Transform>();
            REQUIRE(transform != nullptr);
            transform->x += 100.0;
        }
        CHECK(f.facade.child_of_partition_is_current(a));
        f.facade.step_batch();
        CHECK(f.facade.child_of_partition_is_current(a));
    }

    TEST_CASE("value currentness does not claim an unobserved ABA mutation journal") {
        Fixture f;
        const auto a = f.facade.read_child_of_partition(f.a);
        const auto child = child_of(a, f.a.entity_id);
        {
            auto lease = f.kernel().acquire_world_lease();
            auto entity = lease.world().entity(child);
            entity.set_name("aba_station").child_of(f.b.entity_id);
            entity.child_of(f.a.entity_id);
        }
        // No read/check observed the intervening topology. Exact current
        // values therefore remain current; no causal-history guarantee is
        // manufactured by this value-current index.
        CHECK(f.facade.child_of_partition_is_current(a));
        CHECK(f.facade.read_child_of_partition(f.a).source().same_current_source(a.source()));
    }

    TEST_CASE("nested edge and deletion rebuild the selected index only") {
        Fixture f;
        const auto a = f.facade.read_child_of_partition(f.a);
        const auto b = f.facade.read_child_of_partition(f.b);
        const auto first = child_of(a, f.a.entity_id);
        const auto second_it = std::find_if(a.nodes().begin(), a.nodes().end(), [&](const auto &n) {
            return n.parent_id == f.a.entity_id && n.entity_id != first;
        });
        REQUIRE(second_it != a.nodes().end());
        const auto second = second_it->entity_id;
        {
            auto lease = f.kernel().acquire_world_lease();
            lease.world().entity(second).child_of(first);
        }
        CHECK_FALSE(f.facade.child_of_partition_is_current(a));
        CHECK(f.facade.child_of_partition_is_current(b));
        const auto nested = f.facade.read_child_of_partition(f.a);
        CHECK(nested.nodes().size() == a.nodes().size());
        CHECK(nested.parent_of(second) == first);
        {
            auto lease = f.kernel().acquire_world_lease();
            lease.world().entity(first).destruct(); // Native ChildOf cascade.
        }
        CHECK_FALSE(f.facade.child_of_partition_is_current(nested));
        CHECK(f.facade.child_of_partition_is_current(b));
        const auto pruned = f.facade.read_child_of_partition(f.a);
        CHECK_FALSE(pruned.parent_of(first).has_value());
        CHECK_FALSE(pruned.parent_of(second).has_value());
        CHECK(a.parent_of(second) == f.a.entity_id);
    }

    TEST_CASE("malformed selected serial rejects without publishing another partition") {
        Fixture f;
        const auto a = f.facade.read_child_of_partition(f.a);
        const auto b = f.facade.read_child_of_partition(f.b);
        const auto child = child_of(a, f.a.entity_id);
        std::uint64_t serial = 0;
        {
            auto lease = f.kernel().acquire_world_lease();
            auto entity = lease.world().entity(child);
            serial = entity.get<StableEntitySerial>()->value;
            SUBCASE("missing nonzero serial") {
                entity.get_mut<StableEntitySerial>()->value = 0;
            }
            SUBCASE("duplicate serial in selected partition") {
                entity.get_mut<StableEntitySerial>()->value =
                    lease.world().entity(f.a.entity_id).get<StableEntitySerial>()->value;
            }
        }
        CHECK_FALSE(f.facade.child_of_partition_is_current(a));
        CHECK_THROWS_AS((void)f.facade.read_child_of_partition(f.a), std::invalid_argument);
        CHECK(f.facade.child_of_partition_is_current(b));
        {
            auto lease = f.kernel().acquire_world_lease();
            lease.world().entity(child).get_mut<StableEntitySerial>()->value = serial;
        }
        CHECK_FALSE(f.facade.child_of_partition_is_current(a));
        const auto repaired = f.facade.read_child_of_partition(f.a);
        CHECK(f.facade.child_of_partition_is_current(repaired));
        CHECK(repaired.nodes() == a.nodes());
    }

    TEST_CASE("reset restore and foreign owners retire source but retain detached history") {
        Fixture f;
        const auto a = f.facade.read_child_of_partition(f.a);
        const auto sibling = f.facade.read_child_of_partition(f.sibling);
        const auto encoded = runtime::contracts::serialize_native_world_state(f.kernel());
        REQUIRE(runtime::contracts::restore_native_world_state(f.kernel(),
                                                               {encoded.begin(), encoded.end()}));
        CHECK_FALSE(f.facade.child_of_partition_is_current(a));
        CHECK(f.facade.child_of_partition_is_current(sibling));
        Fixture foreign;
        CHECK_FALSE(foreign.facade.child_of_partition_is_current(a));
        CHECK(a.parent_of(f.a.entity_id) == 0);
        Access::world_batch_runtime(f.facade).reset_world(1, 23);
        CHECK_FALSE(f.facade.child_of_partition_is_current(sibling));
    }

    TEST_CASE("failure and unfinished pipeline fence the relation projection") {
        Fixture f;
        const auto a = f.facade.read_child_of_partition(f.a);
        f.kernel().begin_exact_stage_trace_frame();
        CHECK_FALSE(f.facade.child_of_partition_is_current(a));
        CHECK_THROWS_AS((void)f.facade.read_child_of_partition(f.a), std::invalid_argument);
        f.kernel().end_exact_stage_trace_frame();
        CHECK(f.facade.child_of_partition_is_current(a));
        WorldBatchRuntimeTestAccess::set_mutation_hook(Access::world_batch_runtime(f.facade), [] {
            throw std::runtime_error("partition test failure");
        });
        CHECK_THROWS_AS(Access::world_batch_runtime(f.facade).try_set_entity_kinematics(f.a, {}),
                        std::runtime_error);
        WorldBatchRuntimeTestAccess::set_mutation_hook(Access::world_batch_runtime(f.facade), {});
        CHECK_THROWS_AS((void)f.facade.read_child_of_partition(f.a), std::logic_error);
        CHECK_THROWS_AS((void)f.facade.child_of_partition_is_current(a), std::logic_error);
    }

    TEST_CASE("detached index does not retain native owner lifetime") {
        std::optional<Readout> held;
        {
            Fixture f;
            held = f.facade.read_child_of_partition(f.a);
            RuntimeFacade moved = std::move(f.facade);
            CHECK(moved.child_of_partition_is_current(*held));
        }
        REQUIRE(held.has_value());
        CHECK(held->nodes().size() >= 3);
        CHECK_FALSE(held->source().same_state_instance(held->source()));
    }
}
