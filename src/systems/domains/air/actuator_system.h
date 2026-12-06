#pragma once

#include <algorithm>
#include <cmath>

#include <flecs.h>

#include "components/basic/common.h"
#include "components/domains/air/combat/damage_air.h"
#include "components/domains/air/platform/flight_dynamics_tuning.h"
#include "components/physics/control_surface.h"
#include "components/physics/physics_input_policy.h"

namespace flight_dynamics {

// ActuatorSystem
//
// Physical intermediary between the flight-control law and the aerodynamic
// moment model. The control law writes normalized surface commands
// (ControlSurfaceState::*_cmd in [-1, 1]); this system advances the actual
// surface positions (*_pos) toward those commands with first-order actuator
// lag and finite travel. The aerodynamics system then converts the actual
// positions into control moments.
//
// Running surface dynamics here (rather than folding them into the control law
// or the aero step) keeps a single owner for actuator behavior and makes the
// "command vs. realized deflection" distinction observable for diagnostics.
inline double actuator_first_order_step(double pos, double cmd, double dt, double tau_s) {
    if (!std::isfinite(pos)) {
        pos = 0.0;
    }
    if (!std::isfinite(cmd)) {
        return pos;
    }
    const double resolved_dt = physics_runtime::resolve_integrator_dt(dt);
    if (tau_s <= 1.0e-6) {
        return cmd;
    }
    const double gain = std::clamp(resolved_dt / (tau_s + resolved_dt), 0.0, 1.0);
    return pos + gain * (cmd - pos);
}

inline void register_actuator_system(flecs::world &ecs) {
    ecs.system<ControlSurfaceState>("AdvanceControlSurfaces")
        .kind(flecs::OnUpdate)
        .run([](flecs::iter &it) {
            const double dt = physics_runtime::resolve_integrator_dt(it.delta_time());
            while (it.next()) {
                auto surfaces = it.field<ControlSurfaceState>(0);
                for (auto i : it) {
                    const flecs::entity entity = it.entity(i);
                    const AeroTuning *attached = entity.get<AeroTuning>();
                    const AeroTuning &tuning =
                        (attached && attached->enabled) ? *attached : default_aero_tuning();

                    ControlSurfaceState &s = surfaces[i];
                    s.elevator_cmd = std::clamp(s.elevator_cmd, -1.0, 1.0);
                    s.aileron_cmd = std::clamp(s.aileron_cmd, -1.0, 1.0);
                    s.rudder_cmd = std::clamp(s.rudder_cmd, -1.0, 1.0);

                    const auto *damage = entity.get<AircraftDamageState>();
                    const double control_path =
                        damage ? std::min({std::clamp(damage->flight_control_integrity, 0.0, 1.0),
                                           std::clamp(damage->hydraulic_integrity, 0.0, 1.0),
                                           std::clamp(damage->hydraulic_pressure_availability, 0.0,
                                                      1.0)})
                               : 1.0;
                    auto advance = [&](double pos, double cmd, double tau, double axis_integrity) {
                        const double availability =
                            control_path * std::clamp(axis_integrity, 0.0, 1.0);
                        // Hydraulic/actuator loss freezes the realized surface;
                        // partial availability lengthens response time. Do not
                        // multiply the target travel here: aero owns static
                        // damaged-surface effectiveness, not actuator dynamics.
                        if (availability <= 0.0) return pos;
                        return actuator_first_order_step(pos, cmd, dt, tau / availability);
                    };
                    s.elevator_pos =
                        advance(s.elevator_pos, s.elevator_cmd, tuning.actuator_tau_elevator_s,
                                damage ? damage->pitch_control_integrity : 1.0);
                    s.aileron_pos =
                        advance(s.aileron_pos, s.aileron_cmd, tuning.actuator_tau_aileron_s,
                                damage ? damage->roll_control_integrity : 1.0);
                    s.rudder_pos = advance(s.rudder_pos, s.rudder_cmd, tuning.actuator_tau_rudder_s,
                                           damage ? damage->yaw_control_integrity : 1.0);
                    s.clamp_positions();
                }
            }
        });
}

} // namespace flight_dynamics
