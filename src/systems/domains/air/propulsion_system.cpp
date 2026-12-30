#include "systems/domains/air/propulsion_system.h"

#include <array>
#include <bit>
#include <cstdint>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

namespace flight_dynamics {
namespace propulsion {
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
    const auto id = ecs_lookup(world.c_ptr(), "ComputePropulsion");
    if (!id) return nullptr;
    const auto *system = ecs_system_get(world.c_ptr(), id);
    if (!system || !system->ctx) throw std::logic_error("propulsion execution context is missing");
    return static_cast<ExecutionState *>(system->ctx);
}
void require(bool value, const char *reason) {
    if (!value) throw std::runtime_error(reason);
}
template <typename... Values> void finite(Values... values) {
    require((std::isfinite(values) && ...), "propulsion consumed input/candidate must be finite");
}
auto values(const Propulsion &v) {
    return std::array{v.mil_thrust_n,       v.ab_thrust_n,    v.current_thrust_n,
                      v.throttle_command,   v.throttle_state, v.dry_thrust_command_n,
                      v.dry_thrust_state_n, v.ab_command,     v.ab_state,
                      v.current_tsfc};
}
auto values(const EngineTuning &v) {
    return std::array{v.mil_thrust_n,          v.ab_thrust_n,           v.throttle_ab_threshold,
                      v.throttle_idle_bias,    v.tau_spool_up_s,        v.tau_spool_down_s,
                      v.tau_ab_light_s,        v.tau_ab_extinguish_s,   v.ram_rise_gain,
                      v.ram_rise_mach_cap,     v.ram_decay_start_mach,  v.ram_decay_gain,
                      v.thrust_sigma_exponent, v.thrust_theta_exponent, v.tsfc_mil_kg_per_nh,
                      v.tsfc_ab_kg_per_nh,     v.tau_thrust_lag_s};
}
auto values(const Transform &v) {
    return std::array{v.x, v.y, v.z, v.heading, v.pitch, v.roll};
}
auto values(const Velocity &v) {
    return std::array{v.vx, v.vy, v.vz};
}
auto values(const FuelSystem &v) {
    return std::array{v.internal_fuel_kg, v.max_internal_fuel_kg, v.external_fuel_kg,
                      v.max_external_fuel_kg};
}
template <typename T> void finite_values(const T &v) {
    for (double x : values(v))
        finite(x);
}
template <typename T> bool same(const T &a, const T &b) {
    const auto left = values(a), right = values(b);
    for (std::size_t i = 0; i < left.size(); ++i)
        if (std::bit_cast<std::uint64_t>(left[i]) != std::bit_cast<std::uint64_t>(right[i]))
            return false;
    return true;
}
bool same_scalar(double a, double b) {
    return std::bit_cast<std::uint64_t>(a) == std::bit_cast<std::uint64_t>(b);
}

// Only consumed semantic inputs belong to this closure. Unrelated damage,
// instruments, fuel-flow readouts and FlightModel parameters are not this law.
struct Inputs {
    Transform transform;
    Velocity velocity;
    double mach;
    int throttle_source;
    double raw_throttle;
    EngineTuning tuning;
    std::optional<FuelSystem> fuel;
};
Inputs capture(flecs::entity entity, const Propulsion &source) {
    const auto *transform = entity.get<Transform>();
    const auto *velocity = entity.get<Velocity>();
    const auto *aero = entity.get<AeroState>();
    require(transform && velocity && aero && entity.has<FlightModel>(),
            "propulsion matched input retired during sampling");
    Inputs in{*transform, *velocity, aero->mach_number, 0, 0, {}, std::nullopt};
    finite_values(in.transform);
    finite_values(in.velocity);
    // Nonfinite Mach retains the existing explicit ground-speed fallback below.
    if (const auto *pilot = active_pilot_action(entity.get<PilotAction>())) {
        in.throttle_source = 1;
        in.raw_throttle = pilot->throttle;
    } else if (const auto *typed = active_typed_air_control_state(
                   active_mission_command_control_state(entity.get<MissionCommandControlState>()));
               typed && typed->throttle_active) {
        in.throttle_source = 2;
        in.raw_throttle = typed->throttle_command;
    }
    finite(in.raw_throttle); // Before the maintained resolver clips it.
    const auto *tuning = entity.get<EngineTuning>();
    if (tuning) finite_values(*tuning);
    const auto *damage = entity.get<AircraftDamageState>();
    const auto *baseline = entity.get<AircraftDamageBaseline>();
    if (damage) finite(damage->propulsion_integrity);
    if (damage && baseline) finite(baseline->mil_thrust_n, baseline->ab_thrust_n);
    in.tuning = resolve_propulsion_runtime_tuning(source, tuning, damage, baseline);
    finite_values(in.tuning);
    if (const auto *fuel = entity.get<FuelSystem>()) {
        in.fuel = *fuel;
        finite_values(*fuel);
    }
    return in;
}
bool same_inputs(const Inputs &a, const Inputs &b) {
    return same(a.transform, b.transform) && same(a.velocity, b.velocity) &&
           same_scalar(a.mach, b.mach) && a.throttle_source == b.throttle_source &&
           same_scalar(a.raw_throttle, b.raw_throttle) && same(a.tuning, b.tuning) &&
           a.fuel.has_value() == b.fuel.has_value() && (!a.fuel || same(*a.fuel, *b.fuel));
}
struct Candidate {
    flecs::entity entity;
    Propulsion source;
    Inputs inputs;
    Propulsion result;
    Propulsion *target = nullptr;
};
void compute(Candidate &c, const EnvironmentModelRef &environment, double dt) {
    const auto &in = c.inputs;
    const AeroState aero{.mach_number = in.mach};
    const auto atm =
        resolve_propulsion_atmosphere_inputs(in.transform, in.velocity, &aero, &environment);
    finite(atm.sigma, atm.theta, atm.mach);
    advance_propulsion_state(c.result, in.tuning, std::clamp(in.raw_throttle, 0.0, 1.0), dt, atm,
                             in.fuel ? &*in.fuel : nullptr);
    finite_values(c.result);
}
} // namespace

void require_quiescent(const flecs::world &world) {
    const auto *state = execution(world);
    if (!state) return;
    if (state->active) throw std::logic_error("propulsion publication is active");
    if (state->failed)
        throw std::runtime_error("propulsion execution failed: " +
                                 (state->reason.empty() ? "latched owner failure" : state->reason));
}
void reset_execution(flecs::world &world) {
    auto *state = execution(world);
    if (!state) return;
    require_resettable(world);
    *state = {};
}
void require_resettable(const flecs::world &world) {
    const auto *state = execution(world);
    require(!state || !state->active, "propulsion reset during publication");
}
} // namespace propulsion

void register_propulsion_system(flecs::world &ecs) {
    using namespace propulsion;
    auto state = std::make_shared<ExecutionState>();
    ecs.system<Propulsion, const Transform, const Velocity, const FlightModel, const AeroState>(
           "ComputePropulsion")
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
                    const auto sources = it.field<Propulsion>(0);
                    for (auto i : it) {
                        if (state->failed) continue;
                        try {
                            finite_values(sources[i]);
                            candidates.push_back({it.entity(i), sources[i],
                                                  capture(it.entity(i), sources[i]), sources[i]});
                        } catch (const std::exception &error) {
                            state->fail(error.what());
                        } catch (...) {
                            state->fail("unknown propulsion preparation failure");
                        }
                    }
                }
                if (!state->failed) {
                    const auto *ref = it.world().get<EnvironmentModelRef>();
                    const EnvironmentModelRef environment{ref ? ref->model : nullptr};
                    const double dt = physics_runtime::resolve_integrator_dt(it.delta_time());
                    for (auto &c : candidates)
                        compute(c, environment, dt);
                    const auto *current = it.world().get<EnvironmentModelRef>();
                    require((current ? current->model : nullptr) == environment.model,
                            "propulsion provider changed during sampling");
                    for (auto &c : candidates) {
                        require(c.entity.is_alive(), "propulsion source retired during sampling");
                        c.target = c.entity.get_mut<Propulsion>();
                        require(c.target && same(*c.target, c.source) &&
                                    c.target->afterburner_active == c.source.afterburner_active &&
                                    same_inputs(c.inputs, capture(c.entity, *c.target)),
                                "propulsion consumed source changed during sampling");
                    }
                    // Final publication: only scalar copies; no provider/query,
                    // allocation or throwing work after the first owner write.
                    for (auto &c : candidates)
                        *c.target = c.result;
                }
            } catch (const std::exception &error) {
                state->fail(error.what());
            } catch (...) {
                state->fail("unknown propulsion sampling failure");
            }
            state->active = false;
        });
}
} // namespace flight_dynamics
