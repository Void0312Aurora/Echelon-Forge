#pragma once

#include <algorithm>
#include <cmath>

#include <flecs.h>

#include "components/basic/common.h"
#include "components/domains/air/command/control_input_resolution.h"
#include "components/domains/air/combat/damage_air.h"
#include "components/physics/forces.h"
#include "components/physics/dynamics.h"
#include "components/physics/performance.h"
#include "components/domains/air/platform/flight_dynamics_tuning.h"
#include "core/interfaces/environment_model.h"
#include "models/physics/aerodynamics_common.h"
#include "components/physics/physics_input_policy.h"
#include "components/systems/logistics.h"

namespace flight_dynamics {
constexpr double kPropulsionSeaLevelDensity = aero_physics::kSeaLevelDensityKgM3;
constexpr double kPropulsionSeaLevelTemperatureK = aero_physics::kSeaLevelTemperatureK;
constexpr double kPropulsionForceCanonicalQuantum = 0x1p-32;

struct PropulsionAtmosphereInputs {
    double sigma = 1.0;
    double theta = 1.0;
    double mach = 0.0;
};

inline double canonicalize_propulsion_force_scalar(double value) {
    if (!std::isfinite(value) || kPropulsionForceCanonicalQuantum <= 0.0) {
        return value;
    }
    if (std::abs(value) <= (kPropulsionForceCanonicalQuantum * 0.5)) {
        return 0.0;
    }
    const double rounded =
        std::nearbyint(value / kPropulsionForceCanonicalQuantum) * kPropulsionForceCanonicalQuantum;
    return std::abs(rounded) <= (kPropulsionForceCanonicalQuantum * 0.5) ? 0.0 : rounded;
}

inline double first_order_step(double state, double command, double dt, double tau_s) {
    if (!std::isfinite(state)) {
        state = 0.0;
    }
    if (!std::isfinite(command)) {
        return state;
    }
    const double resolved_dt = physics_runtime::resolve_integrator_dt(dt);
    if (tau_s <= 1.0e-6) {
        return command;
    }
    const double gain = std::clamp(resolved_dt / (tau_s + resolved_dt), 0.0, 1.0);
    return state + gain * (command - state);
}

inline double propulsion_ram_factor(const EngineTuning &tuning, double mach) {
    mach = std::max(0.0, mach);
    const double rise_mach = std::min(mach, std::max(0.0, tuning.ram_rise_mach_cap));
    double factor = 1.0 + tuning.ram_rise_gain * rise_mach;
    if (mach > tuning.ram_decay_start_mach) {
        factor -= tuning.ram_decay_gain * (mach - tuning.ram_decay_start_mach);
    }
    return std::max(0.6, factor);
}

inline EngineTuning
resolve_propulsion_runtime_tuning(const Propulsion &propulsion, const EngineTuning *attached_tuning,
                                  const AircraftDamageState *aircraft_damage = nullptr,
                                  const AircraftDamageBaseline *damage_baseline = nullptr) {
    EngineTuning runtime_tuning = attached_tuning ? *attached_tuning : default_engine_tuning();
    runtime_tuning.enabled = true;
    // AircraftDamageStateUpdate projects baseline-scaled ratings onto Propulsion.
    // Resolve original fallback ratings when that baseline exists, then apply
    // integrity once here, just as for explicit EngineTuning ratings.
    const bool baseline_ratings =
        aircraft_damage && damage_baseline && damage_baseline->mil_thrust_n > 1.0;
    const double fallback_mil =
        baseline_ratings ? damage_baseline->mil_thrust_n : propulsion.mil_thrust_n;
    const double fallback_ab =
        baseline_ratings ? damage_baseline->ab_thrust_n : propulsion.ab_thrust_n;
    if (runtime_tuning.mil_thrust_n <= 1.0) {
        runtime_tuning.mil_thrust_n = fallback_mil;
    }
    if (runtime_tuning.ab_thrust_n <= runtime_tuning.mil_thrust_n) {
        runtime_tuning.ab_thrust_n = std::max(fallback_ab, runtime_tuning.mil_thrust_n);
    }
    if (aircraft_damage && runtime_tuning.mil_thrust_n > 1.0) {
        const double propulsion_scale =
            aircraft_damage_capability_floor(aircraft_damage->propulsion_integrity, 0.15);
        runtime_tuning.mil_thrust_n *= propulsion_scale;
        runtime_tuning.ab_thrust_n =
            std::max(runtime_tuning.mil_thrust_n, runtime_tuning.ab_thrust_n * propulsion_scale);
    }
    return runtime_tuning;
}

inline PropulsionAtmosphereInputs
resolve_propulsion_atmosphere_inputs(const Transform &transform, const Velocity &velocity,
                                     const AeroState *aero_state,
                                     const EnvironmentModelRef *env_ref) {
    PropulsionAtmosphereInputs inputs{};
    const AtmosphericData atm = aero_physics::sample_atmosphere(transform, env_ref);
    const double oat_temperature_k = atm.temperature;
    const double speed_of_sound = atm.speed_of_sound;
    inputs.sigma = atm.air_density / kPropulsionSeaLevelDensity;

    inputs.theta = oat_temperature_k / kPropulsionSeaLevelTemperatureK;
    if (aero_state && std::isfinite(aero_state->mach_number)) {
        inputs.mach = std::max(0.0, aero_state->mach_number);
        return inputs;
    }

    const double speed = std::sqrt((velocity.vx * velocity.vx) + (velocity.vy * velocity.vy) +
                                   (velocity.vz * velocity.vz));
    inputs.mach = aero_physics::mach_from_speed(speed, speed_of_sound);
    return inputs;
}

inline void advance_propulsion_state(Propulsion &propulsion, const EngineTuning &tuning,
                                     double throttle_command, double dt,
                                     const PropulsionAtmosphereInputs &atmosphere,
                                     const FuelSystem *fuel = nullptr) {
    throttle_command = std::clamp(throttle_command, 0.0, 1.0);
    propulsion.throttle_command = throttle_command;

    // A positive tank capacity declares a modelled fuel reserve. Factory-built
    // compatibility aircraft attach a zero-capacity FuelSystem (unmodelled fuel),
    // so component presence alone must not turn them into exhausted aircraft.
    // This owner cuts combustion when a modelled reserve is empty. Keep spool
    // rundown, but remove stored combustion thrust/AB so fuel exhaustion cannot
    // produce powered force for several more time constants. Refueling permits
    // automatic relight through the normal spool-up path (no new engine-start model).
    const bool fuel_modelled =
        fuel && (fuel->max_internal_fuel_kg > 0.0 || fuel->max_external_fuel_kg > 0.0);
    if (fuel_modelled && !(fuel->internal_fuel_kg > 0.0 || fuel->external_fuel_kg > 0.0)) {
        propulsion.throttle_state =
            first_order_step(propulsion.throttle_state, 0.0, dt, tuning.tau_spool_down_s);
        propulsion.dry_thrust_command_n = 0.0;
        propulsion.dry_thrust_state_n = 0.0;
        propulsion.ab_command = 0.0;
        propulsion.ab_state = 0.0;
        propulsion.current_thrust_n = 0.0;
        propulsion.afterburner_active = false;
        propulsion.current_tsfc = 0.0;
        return;
    }

    const double throttle_target = (throttle_command <= tuning.throttle_ab_threshold)
                                       ? throttle_command
                                       : tuning.throttle_ab_threshold;
    const double spool_tau = (throttle_target >= propulsion.throttle_state)
                                 ? tuning.tau_spool_up_s
                                 : tuning.tau_spool_down_s;
    propulsion.throttle_state =
        first_order_step(propulsion.throttle_state, throttle_target, dt, spool_tau);
    propulsion.throttle_state = std::clamp(propulsion.throttle_state, 0.0, 1.0);

    const double dry_span = std::max(0.0, tuning.throttle_ab_threshold - tuning.throttle_idle_bias);
    double dry_throttle = 0.0;
    if (dry_span > 1.0e-6) {
        dry_throttle = (propulsion.throttle_state - tuning.throttle_idle_bias) / dry_span;
    }
    dry_throttle = std::clamp(dry_throttle, 0.0, 1.0);

    propulsion.dry_thrust_command_n = tuning.mil_thrust_n * dry_throttle;
    // Retain the existing cascaded spool/thrust response; normalization fixes
    // the settled rating, not the deliberately separate transient states.
    propulsion.dry_thrust_state_n = first_order_step(
        propulsion.dry_thrust_state_n, propulsion.dry_thrust_command_n, dt, spool_tau);
    propulsion.dry_thrust_state_n =
        std::clamp(propulsion.dry_thrust_state_n, 0.0,
                   std::max(tuning.mil_thrust_n, propulsion.dry_thrust_command_n));

    propulsion.ab_command = 0.0;
    if (throttle_command > tuning.throttle_ab_threshold) {
        const double ab_span = std::max(1.0e-6, 1.0 - tuning.throttle_ab_threshold);
        propulsion.ab_command = (throttle_command - tuning.throttle_ab_threshold) / ab_span;
    }
    propulsion.ab_command = std::clamp(propulsion.ab_command, 0.0, 1.0);

    const double ab_tau = (propulsion.ab_command >= propulsion.ab_state)
                              ? tuning.tau_ab_light_s
                              : tuning.tau_ab_extinguish_s;
    propulsion.ab_state = first_order_step(propulsion.ab_state, propulsion.ab_command, dt, ab_tau);
    propulsion.ab_state = std::clamp(propulsion.ab_state, 0.0, 1.0);

    const double ab_extra_thrust_n =
        std::max(0.0, tuning.ab_thrust_n - tuning.mil_thrust_n) * propulsion.ab_state;

    const double sigma = std::max(0.01, atmosphere.sigma);
    const double theta = std::max(0.30, atmosphere.theta);
    const double sigma_factor = std::pow(sigma, tuning.thrust_sigma_exponent);
    const double theta_factor = std::pow(theta, tuning.thrust_theta_exponent);
    const double ram_factor = propulsion_ram_factor(tuning, atmosphere.mach);
    const double installed_factor = sigma_factor * theta_factor * ram_factor;

    propulsion.current_thrust_n =
        (propulsion.dry_thrust_state_n + ab_extra_thrust_n) * installed_factor;
    propulsion.current_thrust_n =
        canonicalize_propulsion_force_scalar(std::max(0.0, propulsion.current_thrust_n));
    propulsion.afterburner_active = propulsion.ab_state >= 0.15;
    propulsion.current_tsfc =
        propulsion.afterburner_active ? tuning.tsfc_ab_kg_per_nh : tuning.tsfc_mil_kg_per_nh;
}

inline void register_propulsion_system(flecs::world &ecs) {
    ecs.system<Propulsion, const Transform, const Velocity, const FlightModel, const AeroState>(
           "ComputePropulsion")
        .kind(flecs::OnUpdate)
        .run([](flecs::iter &it) {
            const EnvironmentModelRef *env_ref = it.world().get<EnvironmentModelRef>();
            const double dt = physics_runtime::resolve_integrator_dt(it.delta_time());

            while (it.next()) {
                auto propulsion = it.field<Propulsion>(0);
                auto transform = it.field<const Transform>(1);
                auto velocity = it.field<const Velocity>(2);
                auto aero = it.field<const AeroState>(4);

                for (auto i : it) {
                    const flecs::entity entity = it.entity(i);
                    const ResolvedAirControlInput control_input = resolve_air_control_input(
                        entity.get<PilotAction>(), entity.get<MissionCommandControlState>(),
                        nullptr, nullptr, 0.0);
                    const double throttle_command = control_input.throttle_command;
                    const EngineTuning runtime_tuning = resolve_propulsion_runtime_tuning(
                        propulsion[i], entity.get<EngineTuning>(),
                        entity.get<AircraftDamageState>(), entity.get<AircraftDamageBaseline>());
                    const PropulsionAtmosphereInputs atmosphere =
                        resolve_propulsion_atmosphere_inputs(transform[i], velocity[i], &aero[i],
                                                             env_ref);
                    advance_propulsion_state(propulsion[i], runtime_tuning, throttle_command, dt,
                                             atmosphere, entity.get<FuelSystem>());
                }
            }
        });
}
} // namespace flight_dynamics
