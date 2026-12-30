#include "systems/physics/force_system.h"

#include "components/basic/common.h"
#include "components/domains/air/command/control_input_resolution.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/physics/performance.h"
#include "components/physics/physics_input_policy.h"

#include <array>
#include <cmath>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace force_projection {
namespace {
constexpr double kGravity = 9.80665;
constexpr double kDirectionScalarCanonicalQuantum = 1.0e-14;
constexpr double kProjectedForceScalarCanonicalQuantum = 0x1p-32;
double canonicalize_direction_scalar(double value) {
    if (!std::isfinite(value) || kDirectionScalarCanonicalQuantum <= 0.0) return value;
    if (std::abs(value) <= kDirectionScalarCanonicalQuantum * 0.5) return 0.0;
    const double rounded =
        std::nearbyint(value / kDirectionScalarCanonicalQuantum) * kDirectionScalarCanonicalQuantum;
    return std::abs(rounded) <= kDirectionScalarCanonicalQuantum * 0.5 ? 0.0 : rounded;
}
double canonicalize_projected_force_scalar(double value) {
    if (!std::isfinite(value) || kProjectedForceScalarCanonicalQuantum <= 0.0) return value;
    if (std::abs(value) <= kProjectedForceScalarCanonicalQuantum * 0.5) return 0.0;
    const double rounded = std::nearbyint(value / kProjectedForceScalarCanonicalQuantum) *
                           kProjectedForceScalarCanonicalQuantum;
    return std::abs(rounded) <= kProjectedForceScalarCanonicalQuantum * 0.5 ? 0.0 : rounded;
}
struct ExecutionState {
    bool active = false;
    bool failed = false;
    std::string reason;
    void fail(const char *detail) noexcept {
        if (failed) return;
        failed = true;
        try {
            reason = detail;
        } catch (...) {
            reason.clear();
        }
    }
};
ExecutionState *execution(const flecs::world &world) {
    const auto id = ecs_lookup(world.c_ptr(), "ComputeForces");
    if (!id) return nullptr;
    const auto *system = ecs_system_get(world.c_ptr(), id);
    if (!system || !system->ctx) throw std::logic_error("force projection context is missing");
    return static_cast<ExecutionState *>(system->ctx);
}
void require(bool value, const char *reason) {
    if (!value) throw std::runtime_error(reason);
}
template <typename... Values> void finite(Values... values) {
    require((std::isfinite(values) && ...),
            "force projection consumed input/candidate must be finite");
}
void finite_force(const ForceAccumulator &v) {
    finite(v.fx, v.fy, v.fz, v.torque_roll, v.torque_pitch, v.torque_yaw);
}
struct Candidate {
    ForceAccumulator *target;
    ForceAccumulator result;
};
Candidate prepare(ForceAccumulator &prior, const Transform &transform, const Mass &mass,
                  const Propulsion &propulsion, bool has_control) {
    Candidate candidate{&prior, prior};
    finite_force(prior);
    auto &result = candidate.result;
    // Same validated mass participation as the existing owner: invalid/zero
    // total mass skips this contributor, rather than inventing a physical mass.
    const double m = mass.get_total_kg();
    if (!physics_runtime::valid_mass(m)) return candidate;
    result.add_force(0, 0, -m * kGravity);
    if (has_control) {
        finite(transform.heading, transform.pitch, propulsion.current_thrust_n);
        const double yaw = Math::to_radians(90.0 - transform.heading);
        const double pitch = Math::to_radians(transform.pitch);
        finite(yaw, pitch);
        const double x = canonicalize_direction_scalar(std::cos(yaw) * std::cos(pitch));
        const double y = canonicalize_direction_scalar(std::sin(yaw) * std::cos(pitch));
        const double z = canonicalize_direction_scalar(std::sin(pitch));
        result.add_force(canonicalize_projected_force_scalar(propulsion.current_thrust_n * x),
                         canonicalize_projected_force_scalar(propulsion.current_thrust_n * y),
                         canonicalize_projected_force_scalar(propulsion.current_thrust_n * z));
    }
    finite_force(result);
    return candidate;
}
} // namespace

void require_quiescent(const flecs::world &world) {
    const auto *state = execution(world);
    if (!state) return;
    if (state->active) throw std::logic_error("force projection publication is active");
    if (state->failed)
        throw std::runtime_error("force_projection execution failed: " +
                                 (state->reason.empty() ? "latched owner failure" : state->reason));
}
void require_resettable(const flecs::world &world) {
    const auto *state = execution(world);
    require(!state || !state->active, "force projection reset during publication");
}
void reset_execution(flecs::world &world) {
    auto *state = execution(world);
    if (!state) return;
    require_resettable(world);
    *state = {};
}
} // namespace force_projection

void register_force_system(flecs::world &ecs) {
    using namespace force_projection;
    auto state = std::make_shared<ExecutionState>();
    ecs.system<ForceAccumulator, const Transform, const Velocity, const Mass, const Propulsion,
               const FlightModel>("ComputeForces")
        .kind(flecs::OnUpdate)
        .ctx(state.get())
        .run([state](flecs::iter &it) noexcept {
            if (state->failed || state->active) {
                it.fini();
                return;
            }
            state->active = true;
            try {
                std::vector<Candidate> candidates;
                // This contributor invokes no external model/callback and makes
                // no structural changes: matched table storage remains stable
                // until the final scalar publication in this serial invocation.
                while (it.next()) {
                    auto forces = it.field<ForceAccumulator>(0);
                    const auto transform = it.field<const Transform>(1);
                    const auto mass = it.field<const Mass>(3);
                    const auto propulsion = it.field<const Propulsion>(4);
                    for (auto i : it) {
                        if (state->failed) continue;
                        try {
                            const auto input = resolve_air_control_input(
                                it.entity(i).get<PilotAction>(),
                                it.entity(i).get<MissionCommandControlState>(), nullptr);
                            candidates.push_back(prepare(forces[i], transform[i], mass[i],
                                                         propulsion[i],
                                                         input.has_primary_flight_control_input));
                        } catch (const std::exception &error) {
                            state->fail(error.what());
                        } catch (...) {
                            state->fail("unknown force projection preparation failure");
                        }
                    }
                }
                if (!state->failed)
                    for (auto &c : candidates)
                        *c.target = c.result;
            } catch (const std::exception &error) {
                state->fail(error.what());
            } catch (...) {
                state->fail("unknown force projection failure");
            }
            state->active = false;
        });
}
