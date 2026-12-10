#include <doctest/doctest.h>
#include <array>
#include <string>
#include <vector>
#include "components/physics/dynamics.h"
#include "core/engine/world_batch_runtime.h"
#include "runtime/contracts/cuda_resident_fixed_air_fixture_contract.h"
#include "runtime/contracts/cuda_resident_flight_dynamics_fixture_contract.h"
#include "runtime/facade/internal/cuda_resident/cuda_resident_backend.h"

TEST_CASE("CUDA propulsion matches CPU after multiple windows above the idle deadband") {
    using namespace runtime::cuda_resident;
    if (!CudaWorldStore::compiled_with_cuda()) {
        MESSAGE("CUDA device parity requires a CUDA-enabled test runner");
        return;
    }
    WorldBatchRuntime cpu(2);
    REQUIRE(cpu.load_database("examples/config/database"));
    CudaResidentBackend gpu;
    gpu.configure({.world_count = 2});
    std::vector<WorldSpawnRequest> spawns;
    for (std::size_t world = 0; world < 2; ++world) {
        WorldSpawnRequest spawn{};
        spawn.world_index = world;
        spawn.type_name = std::string(kFixedAirFixtureTypeName);
        spawn.entity_name = "MultiTickPropulsion" + std::to_string(world);
        spawn.is_agent = true;
        // world is 0 or 1, exactly representable in the double-valued kinematics fields.
        spawn.x = 1000.0 + static_cast<double>(world) * 100.0;
        spawn.z = 1500;
        spawn.vx = 200.0 + static_cast<double>(world);
        spawn.heading = 90;
        spawns.push_back(spawn);
    }
    const std::vector<std::uint32_t> seeds{101, 202};
    const std::vector<double> steps{0.05, 0.125};
    const auto ids = cpu.apply_world_setup_batch(seeds, {}, {}, {}, spawns, steps, {});
    const auto setup =
        gpu.setup({.operation = runtime::backend::BatchSetup{
                       .seeds = seeds, .spawn_requests = spawns, .time_steps = steps}});
    std::vector<WorldPilotActionAssignment> cpu_actions, gpu_actions;
    for (std::size_t world = 0; world < 2; ++world) {
        WorldPilotActionAssignment action{};
        action.world_index = world;
        action.entity_id = ids[world];
        action.action.active = true;
        action.action.stick_pitch = 0.1;
        action.action.throttle = kFlightDynamicsEngineAbThreshold;
        cpu_actions.push_back(action);
        action.entity_id = setup.entity_ids[world];
        gpu_actions.push_back(action);
    }
    constexpr std::array stages{
        "ClearForces",         "FlightControl",       "ComputeAeroState",
        "ComputePropulsion",   "ComputeForces",       "AdvanceControlSurfaces",
        "ComputeAerodynamics", "RotationalIntegrate", "LeapfrogIntegrate"};
    auto &store = testing::CudaResidentBackendTestAccess::world_store(gpu);
    for (int tick = 0; tick < 12; ++tick) {
        CAPTURE(tick);
        cpu.set_pilot_actions_batch(cpu_actions);
        gpu.inject({.pilot_actions = gpu_actions});
        for (std::size_t world = 0; world < 2; ++world) {
            for (const char *stage : stages)
                REQUIRE(cpu.world_raw_quarantine(world).run_exact_stage_direct(stage));
        }
        gpu.advance({.kind = runtime::backend::AdvanceKind::WorldBatch});
        const auto state = testing::CudaWorldStoreTestAccess::read_state(store);
        for (std::size_t world = 0; world < 2; ++world) {
            CAPTURE(world);
            auto lease = cpu.world_raw_quarantine(world).acquire_world_lease();
            const auto entity = lease.world().entity(ids[world]);
            const auto *propulsion = entity.get<Propulsion>();
            REQUIRE(propulsion != nullptr);
            const auto &actual = state.worlds[world].dynamics;
            CHECK(actual.throttle_state ==
                  doctest::Approx(propulsion->throttle_state).epsilon(1e-8));
            CHECK(actual.dry_thrust_state_n ==
                  doctest::Approx(propulsion->dry_thrust_state_n).epsilon(1e-8));
            CHECK(actual.current_thrust_n ==
                  doctest::Approx(propulsion->current_thrust_n).epsilon(1e-8));
            if (tick == 11) {
                CHECK(propulsion->throttle_state > kFlightDynamicsEngineIdleBias);
                CHECK(actual.dry_thrust_state_n > 0);
            }
        }
    }
}
