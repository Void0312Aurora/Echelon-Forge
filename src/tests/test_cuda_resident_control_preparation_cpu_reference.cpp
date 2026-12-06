#include "components/physics/control_law.h"
#include "components/physics/forces.h"
#include "components/physics/dynamics.h"
#include "components/physics/performance.h"
#include "runtime/facade/internal/cuda_resident/cuda_flight_control_limits.h"
#include "core/engine/world_batch_runtime.h"

#include <doctest/doctest.h>

#include <array>
#include <cstdint>
#include <string>
#include <utility>
#include <vector>

#include "runtime/contracts/cuda_resident_fixed_air_fixture_contract.h"
#include "runtime/contracts/cuda_resident_control_preparation_fixture_contract.h"

namespace {

std::vector<WorldSpawnRequest> make_spawns() {
    std::vector<WorldSpawnRequest> spawns;
    for (std::size_t world = 0; world < 2; ++world) {
        WorldSpawnRequest spawn{};
        spawn.world_index = world;
        spawn.type_name = std::string(runtime::cuda_resident::kFixedAirFixtureTypeName);
        spawn.entity_name = "CpuControlPreparation" + std::to_string(world);
        spawn.is_agent = true;
        spawn.x = 1000.0 + static_cast<double>(world) * 100.0;
        spawn.z = 1500.0;
        spawn.vx = 200.0 + static_cast<double>(world);
        spawn.heading = 90.0;
        spawns.push_back(std::move(spawn));
    }
    return spawns;
}

std::vector<WorldPilotActionAssignment>
make_actions(const std::vector<std::uint64_t> &entity_ids,
             const std::array<runtime::cuda_resident::CudaResidentControlPreparationFixtureInput, 2>
                 &inputs) {
    std::vector<WorldPilotActionAssignment> actions;
    actions.reserve(entity_ids.size());
    for (std::size_t world = 0; world < entity_ids.size(); ++world) {
        WorldPilotActionAssignment assignment{};
        assignment.world_index = world;
        assignment.entity_id = entity_ids[world];
        assignment.action.stick_roll = inputs[world].stick_roll;
        assignment.action.stick_pitch = inputs[world].stick_pitch;
        assignment.action.rudder = inputs[world].rudder;
        assignment.action.active = inputs[world].active;
        actions.push_back(assignment);
    }
    return actions;
}

void check_control_law_state(
    const WorldBatchRuntime &runtime, const std::vector<std::uint64_t> &entity_ids,
    const std::array<runtime::cuda_resident::CudaResidentControlPreparationFixtureExpected, 2>
        &expected) {
    for (std::size_t world = 0; world < entity_ids.size(); ++world) {
        const auto &kernel = runtime.world_raw_quarantine(world);
        auto world_lease = kernel.acquire_world_lease();
        const auto entity = world_lease.world().entity(entity_ids[world]);
        const auto *control = entity.get<ControlLawState>();
        REQUIRE(control != nullptr);
        CHECK(control->stick_roll_filt ==
              doctest::Approx(expected[world].stick_roll_filt).epsilon(1e-12));
        CHECK(control->stick_pitch_filt ==
              doctest::Approx(expected[world].stick_pitch_filt).epsilon(1e-12));
        CHECK(control->stick_yaw_filt ==
              doctest::Approx(expected[world].stick_yaw_filt).epsilon(1e-12));
        CHECK(control->stick_yaw_cmd ==
              doctest::Approx(expected[world].stick_yaw_cmd).epsilon(1e-12));
        CHECK(control->manual_control_active == expected[world].manual_takeover);
    }
}

} // namespace

TEST_CASE(
    "resident signed AoA arithmetic agrees with real CPU FlightControl inside admission envelope") {
    WorldBatchRuntime runtime(2);
    REQUIRE(runtime.load_database("examples/config/database"));
    const std::vector<std::uint32_t> seeds{101, 202};
    const auto ids =
        runtime.apply_world_setup_batch(seeds, {}, {}, {}, make_spawns(), {0.01, 0.01}, {});
    REQUIRE(ids.size() == 2);
    for (double alpha : {-12.0, 12.0}) {
        for (double stick : {0.0, -0.8}) {
            for (std::size_t world = 0; world < ids.size(); ++world) {
                auto lease = runtime.world_raw_quarantine(world).acquire_world_lease();
                auto entity = lease.world().entity(ids[world]);
                entity.set<ControlLawState>({});
                entity.get_mut<ControlLawState>()->stick_pitch_filt = stick;
                entity.get_mut<AeroState>()->angle_of_attack = alpha;
                PilotAction pilot{};
                pilot.active = true;
                pilot.stick_pitch = stick;
                entity.set<PilotAction>(pilot);
            }
            for (std::size_t world = 0; world < ids.size(); ++world) {
                REQUIRE(
                    runtime.world_raw_quarantine(world).run_exact_stage_direct("FlightControl"));
                auto lease = runtime.world_raw_quarantine(world).acquire_world_lease();
                const auto *ctl = lease.world().entity(ids[world]).get<ControlLawState>();
                REQUIRE(ctl != nullptr);
                const double g = stick >= 0 ? 1 + stick * 7 : 1 + stick * 3;
                const double demand = std::clamp(0.30 * g, -0.8, 0.8);
                const double resident =
                    runtime::cuda_resident::detail::resident_signed_aoa_pitch_limit(alpha, demand);
                CHECK(ctl->dbg_q_cmd_final == doctest::Approx(resident));
                if (alpha * demand < 0)
                    CHECK(resident == doctest::Approx(demand));
                else
                    CHECK(std::abs(resident) == doctest::Approx(std::abs(demand) * 0.75));
            }
        }
    }
}

TEST_CASE("CPU reference pins the direct-pilot control-preparation stage trace") {
    using namespace runtime::cuda_resident;
    WorldBatchRuntime runtime(2);
    REQUIRE(runtime.load_database("examples/config/database"));
    const std::vector<std::uint32_t> seeds = {101, 202};
    const std::vector<double> time_steps(kCudaResidentControlPreparationFixtureTimeSteps.begin(),
                                         kCudaResidentControlPreparationFixtureTimeSteps.end());
    const auto entity_ids =
        runtime.apply_world_setup_batch(seeds, {}, {}, {}, make_spawns(), time_steps, {});
    REQUIRE(entity_ids.size() == 2);
    // Runtime-issued CPU/Flecs ids: pin only the census-independent invariant that
    // both worlds allocate the lead identically.
    CHECK(entity_ids[0] != 0);
    CHECK(entity_ids[0] == entity_ids[1]);

    bool initially_neutral = false;
    SUBCASE("axis takeover followed by neutral") {}
    SUBCASE("first action neutral on unowned aircraft") {
        initially_neutral = true;
    }
    if (initially_neutral) {
        // The resident profile admits no mission/lagged command owner. Factory
        // CPU aircraft seed idle compatibility owners; deactivate them for
        // this unowned fixture while preserving FlightControl query admission.
        for (std::size_t world = 0; world < entity_ids.size(); ++world) {
            auto lease = runtime.world_raw_quarantine(world).acquire_world_lease();
            auto entity = lease.world().entity(entity_ids[world]);
            entity.remove<MissionCommand>();
            entity.set<MissionCommandControlState>({});
        }
    }
    runtime.set_pilot_actions_batch(make_actions(
        entity_ids, initially_neutral ? kCudaResidentControlPreparationInitiallyNeutralInputs
                                      : kCudaResidentControlPreparationFirstInputs));
    for (std::size_t world = 0; world < entity_ids.size(); ++world) {
        REQUIRE(runtime.world_raw_quarantine(world).run_exact_stage_direct("FlightControl"));
    }
    check_control_law_state(runtime, entity_ids,
                            initially_neutral
                                ? kCudaResidentControlPreparationInitiallyNeutralExpected
                                : kCudaResidentControlPreparationFirstExpected);
    if (initially_neutral) return;

    runtime.set_pilot_actions_batch(
        make_actions(entity_ids, kCudaResidentControlPreparationEdgeInputs));
    for (std::size_t world = 0; world < entity_ids.size(); ++world) {
        REQUIRE(runtime.world_raw_quarantine(world).run_exact_stage_direct("FlightControl"));
    }
    // Both independent owners retain established manual ownership at the
    // exact deadband boundary; do not substitute a CPU-only expected trace.
    check_control_law_state(runtime, entity_ids, kCudaResidentControlPreparationEdgeExpected);
    runtime.set_pilot_actions_batch(
        make_actions(entity_ids, kCudaResidentControlPreparationNeutralInputs));
    for (std::size_t world = 0; world < entity_ids.size(); ++world) {
        REQUIRE(runtime.world_raw_quarantine(world).run_exact_stage_direct("FlightControl"));
    }
    check_control_law_state(runtime, entity_ids, kCudaResidentControlPreparationNeutralExpected);
}
