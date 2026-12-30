#include "systems/domains/air/aero_state_system.h"

#include "components/basic/common.h"
#include "components/physics/forces.h"
#include "components/physics/dynamics.h"
#include "components/physics/physics_input_policy.h"
#include "core/interfaces/environment_model.h"
#include "models/physics/aerodynamics_common.h"

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstdint>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace aero_state {
namespace {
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
    const auto id = ecs_lookup(world.c_ptr(), "ComputeAeroState");
    if (!id) return nullptr;
    const auto *system = ecs_system_get(world.c_ptr(), id);
    if (!system || !system->ctx) throw std::logic_error("aero_state execution context is missing");
    return static_cast<ExecutionState *>(system->ctx);
}

void require(bool condition, const char *reason) {
    if (!condition) throw std::runtime_error(reason);
}
template <typename... Values> void require_finite(Values... values) {
    require((std::isfinite(values) && ...), "aero state input/candidate must be finite");
}
auto values(const Transform &v) {
    return std::array{v.x, v.y, v.z, v.heading, v.pitch, v.roll};
}
auto values(const Velocity &v) {
    return std::array{v.vx, v.vy, v.vz};
}
auto values(const AeroState &v) {
    return std::array{v.dynamic_pressure,         v.angle_of_attack,  v.angle_of_attack_rate_dps,
                      v.previous_angle_of_attack, v.sideslip_angle,   v.mach_number,
                      v.lift_coefficient,         v.drag_coefficient, v.stall_progress};
}
template <typename T> bool same_values(const T &a, const T &b) {
    const auto left = values(a), right = values(b);
    for (std::size_t i = 0; i < left.size(); ++i)
        if (std::bit_cast<std::uint64_t>(left[i]) != std::bit_cast<std::uint64_t>(right[i]))
            return false;
    return true;
}

constexpr double kAeroScalarCanonicalQuantum = 1.0e-10;
constexpr double kAeroAngleCanonicalQuantumDeg = 0x1p-40;
double canonicalize_aero_scalar(double value, double quantum) {
    if (!std::isfinite(value) || quantum <= 0.0) return value;
    if (std::abs(value) <= quantum * 0.5) return 0.0;
    const double rounded = std::nearbyint(value / quantum) * quantum;
    return std::abs(rounded) <= quantum * 0.5 ? 0.0 : rounded;
}
double canonicalize_aero_angle_deg(double value) {
    return canonicalize_aero_scalar(value, kAeroAngleCanonicalQuantumDeg);
}

struct Candidate {
    flecs::entity entity;
    Transform transform;
    Velocity velocity;
    AeroState source;
    AeroState result;
    AeroState *target = nullptr;
};

void compute(Candidate &c, const EnvironmentModelRef *environment, double dt) {
    for (double v : values(c.transform))
        require_finite(v);
    for (double v : values(c.velocity))
        require_finite(v);
    // AoA and sideslip are actual low-speed history, not disposable cache.
    require_finite(c.source.angle_of_attack, c.source.sideslip_angle);
    const auto flow = aero_physics::compute_air_relative_flow(c.transform, c.velocity, environment);
    require_finite(flow.atmosphere.air_density, flow.atmosphere.speed_of_sound,
                   flow.atmosphere.wind_velocity.x, flow.atmosphere.wind_velocity.y,
                   flow.atmosphere.wind_velocity.z, flow.speed_sq_m2ps2, flow.speed_mps,
                   flow.dynamic_pressure_pa, flow.mach);
    require(flow.atmosphere.air_density >= 0 && flow.atmosphere.speed_of_sound > 0,
            "aero state requires nonnegative density and positive sound speed");
    auto &aero = c.result;
    aero.dynamic_pressure =
        canonicalize_aero_scalar(flow.dynamic_pressure_pa, kAeroScalarCanonicalQuantum);
    aero.mach_number = canonicalize_aero_angle_deg(flow.mach);
    const auto v_body = Math::world_to_body(flow.velocity_mps, c.transform);
    require_finite(v_body.x, v_body.y, v_body.z);
    const double alpha_raw = Math::to_degrees(std::atan2(-v_body.z, v_body.x));
    double beta_arg = v_body.y / std::max(flow.speed_mps, 1.0e-6);
    beta_arg = std::clamp(beta_arg, -1.0, 1.0);
    const double beta_raw = Math::to_degrees(std::asin(beta_arg));
    double w = 1.0;
    if (flow.speed_mps <= 2.0)
        w = 0.0;
    else if (flow.speed_mps < 8.0)
        w = (flow.speed_mps - 2.0) / (8.0 - 2.0);
    w = std::clamp(w, 0.0, 1.0);
    const double previous_alpha = aero.angle_of_attack;
    aero.angle_of_attack = (1.0 - w) * aero.angle_of_attack + w * alpha_raw;
    aero.sideslip_angle = (1.0 - w) * aero.sideslip_angle + w * beta_raw;
    require_finite(aero.angle_of_attack, aero.sideslip_angle);
    aero.angle_of_attack = std::max(-90.0, std::min(90.0, aero.angle_of_attack));
    aero.sideslip_angle = std::max(-90.0, std::min(90.0, aero.sideslip_angle));
    aero.angle_of_attack = canonicalize_aero_angle_deg(aero.angle_of_attack);
    aero.sideslip_angle = canonicalize_aero_angle_deg(aero.sideslip_angle);
    aero.previous_angle_of_attack = previous_alpha;
    aero.angle_of_attack_rate_dps =
        w > 0.0 && dt > 1.0e-6
            ? canonicalize_aero_scalar((aero.angle_of_attack - previous_alpha) / dt,
                                       kAeroAngleCanonicalQuantumDeg)
            : 0.0;
    for (double v : values(aero))
        require_finite(v);
}
} // namespace

void require_quiescent(const flecs::world &world) {
    const auto *state = execution(world);
    if (!state) return;
    if (state->active) throw std::logic_error("aero_state publication is active");
    if (state->failed)
        throw std::runtime_error("aero_state execution failed: " +
                                 (state->reason.empty() ? "latched owner failure" : state->reason));
}
void reset_execution(flecs::world &world) {
    auto *state = execution(world);
    if (!state) return;
    require(!state->active, "aero_state reset during publication");
    *state = {};
}
} // namespace aero_state

void register_aero_state_system(flecs::world &ecs) {
    using namespace aero_state;
    auto state = std::make_shared<ExecutionState>();
    ecs.system<AeroState, const Transform, const Velocity>("ComputeAeroState")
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
                while (it.next()) {
                    const auto aero = it.field<AeroState>(0);
                    const auto transform = it.field<const Transform>(1);
                    const auto velocity = it.field<const Velocity>(2);
                    for (auto i : it) {
                        if (state->failed) continue;
                        try {
                            candidates.push_back(
                                {it.entity(i), transform[i], velocity[i], aero[i], aero[i]});
                        } catch (const std::exception &error) {
                            state->fail(error.what());
                        } catch (...) {
                            state->fail("unknown aero state allocation failure");
                        }
                    }
                }
                if (!state->failed) {
                    const auto *ref = it.world().get<EnvironmentModelRef>();
                    const EnvironmentModelRef environment{ref ? ref->model : nullptr};
                    // An optional actual State source, never an access grant.
                    // Legacy providers supply no wind-revision currentness proof.
                    const auto wind_source = environment.model
                                                 ? environment.model->wind_field_source_reference()
                                                 : std::nullopt;
                    const double dt = physics_runtime::resolve_integrator_dt(it.delta_time());
                    for (auto &c : candidates)
                        compute(c, &environment, dt);
                    const auto *current = it.world().get<EnvironmentModelRef>();
                    require((current ? current->model : nullptr) == environment.model,
                            "aero state provider changed during sampling");
                    const auto current_wind = environment.model
                                                  ? environment.model->wind_field_source_reference()
                                                  : std::nullopt;
                    require(wind_source.has_value() == current_wind.has_value() &&
                                (!wind_source || wind_source->same_current_source(*current_wind)),
                            "aero state wind source changed during sampling");
                    for (auto &c : candidates) {
                        require(c.entity.is_alive(), "aero state source retired during sampling");
                        const auto *t = c.entity.get<Transform>();
                        const auto *v = c.entity.get<Velocity>();
                        c.target = c.entity.get_mut<AeroState>();
                        require(t && v && c.target && same_values(*t, c.transform) &&
                                    same_values(*v, c.velocity) && same_values(*c.target, c.source),
                                "aero state published source changed during sampling");
                    }
                    // Sole publication boundary: scalar POD copies, no allocation,
                    // callbacks, queries or structural mutation after the first copy.
                    for (auto &c : candidates)
                        *c.target = c.result;
                }
            } catch (const std::exception &error) {
                state->fail(error.what());
            } catch (...) {
                state->fail("unknown aero state sampling failure");
            }
            state->active = false;
        });
}
