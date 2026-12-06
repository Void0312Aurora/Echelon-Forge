#include "components/physics/control_law.h"
#include "components/physics/forces.h"
#include "components/physics/performance.h"
#include "core/engine/simulation_kernel.h"
#include "runtime/contracts/cuda_resident_fixed_air_fixture_contract.h"
#include "runtime/facade/internal/cuda_resident/cuda_flight_control_limits.h"

#include <doctest/doctest.h>

#include <algorithm>
#include <cmath>
#include <string>

// Separate coupled test: neither independent CPU nor CUDA oracle includes it.
TEST_CASE(
    "resident signed AoA arithmetic agrees with real CPU FlightControl inside admission envelope") {
    SimulationKernel kernel;
    kernel.set_time_step(0.01);
    REQUIRE(kernel.load_database("examples/config/database"));
    auto lease = kernel.acquire_world_lease();
    auto entity =
        kernel.spawn_unit(Side::Blue, std::string(runtime::cuda_resident::kFixedAirFixtureTypeName),
                          1000, 0, 1500, 90, 0, 0, 200, 0, 0);
    for (double alpha : {-12.0, 12.0}) {
        for (double stick : {0.0, -0.8}) {
            entity.set<ControlLawState>({});
            entity.get_mut<ControlLawState>()->stick_pitch_filt = stick;
            entity.get_mut<AeroState>()->angle_of_attack = alpha;
            PilotAction pilot{};
            pilot.active = true;
            pilot.stick_pitch = stick;
            entity.set<PilotAction>(pilot);
            REQUIRE(kernel.run_exact_stage_direct("FlightControl"));
            const auto *ctl = entity.get<ControlLawState>();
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
