#include "systems/domains/air/aerodynamics_system.h"

#include "components/basic/common.h"
#include "components/command/pilot_action.h"
#include "components/domains/air/combat/damage_air.h"
#include "components/domains/air/platform/flight_dynamics_tuning.h"
#include "components/physics/control_surface.h"
#include "components/physics/forces.h"
#include "components/physics/performance.h"
#include "components/physics/physics_input_policy.h"
#include "components/systems/logistics.h"
#include "core/interfaces/environment_model.h"
#include "models/physics/aerodynamics_common.h"

#include <array>
#include <bit>
#include <cstdint>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

namespace aerodynamics {
namespace {
constexpr double kStallStateActiveThreshold = 0.05;
constexpr double kStallEntryRatePerSec = 6.0;
constexpr double kStallRecoveryRateFreshPerSec = 3.0;
constexpr double kStallRecoveryRateDeepPerSec = 0.75;
constexpr double kStallMemoryFullSeconds = 1.5;
Math::Vector3 vec_cross(const Math::Vector3 &a, const Math::Vector3 &b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
Math::Vector3 get_body_right(double heading, double pitch, double roll) {
    return Math::body_to_world({0, 1, 0}, heading, pitch, roll);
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
    const auto id = ecs_lookup(world.c_ptr(), "ComputeAerodynamics");
    if (!id) return nullptr;
    const auto *system = ecs_system_get(world.c_ptr(), id);
    if (!system || !system->ctx)
        throw std::logic_error("aerodynamics execution context is missing");
    return static_cast<ExecutionState *>(system->ctx);
}
void require(bool value, const char *reason) {
    if (!value) throw std::runtime_error(reason);
}
template <typename... Values> void finite(Values... values) {
    require((std::isfinite(values) && ...), "aerodynamics consumed input/candidate must be finite");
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
auto values(const ForceAccumulator &v) {
    return std::array{v.fx, v.fy, v.fz, v.torque_roll, v.torque_pitch, v.torque_yaw};
}
auto values(const MassProperties &v) {
    return std::array{v.reference_area_m2, v.current_drag_index, v.wing_span_m, v.chord_m};
}
auto values(const PilotAction &v) {
    return std::array{double(v.flaps), double(v.speedbrake)};
}
auto values(const LandingGear &v) {
    return std::array{v.extension_state};
}
auto values(const AngularVelocity &v) {
    return std::array{v.p, v.q, v.r};
}
auto values(const ControlSurfaceState &v) {
    return std::array{v.elevator_pos, v.aileron_pos, v.rudder_pos};
}
auto values(const StallState &v) {
    return std::array{v.stall_progress, v.time_in_stall_s};
}
auto values(const AircraftDamageState &v) {
    return std::array{v.structural_integrity,   v.flight_control_integrity,
                      v.hydraulic_integrity,    v.hydraulic_pressure_availability,
                      v.roll_control_integrity, v.pitch_control_integrity,
                      v.yaw_control_integrity,  v.structural_overstress,
                      v.flutter_exposure,       v.control_asymmetry};
}
auto values(const AeroTuning &v) {
    return std::array{v.cl_alpha_per_deg,
                      v.cl0,
                      v.cd0_clean,
                      v.induced_drag_k,
                      v.flap_lift_coefficient_per_full_deflection,
                      v.stores_drag_coefficient_per_drag_index,
                      v.landing_gear_drag_coefficient_per_extension,
                      v.speedbrake_drag_coefficient_per_full_extension,
                      v.flaps_drag_coefficient_per_full_deflection,
                      v.cm_alpha_per_rad,
                      v.cm_q,
                      v.alpha_stall_clean_deg,
                      v.alpha_stall_flaps_full_deg,
                      v.alpha_peak_offset_deg,
                      v.alpha_deep_offset_deg,
                      v.cl_peak_clean,
                      v.cl_peak_flaps_full,
                      v.cl_deep_clean,
                      v.cl_deep_flaps_full,
                      v.pitch_break_onset_deg,
                      v.pitch_break_full_deg,
                      v.pitch_break_cm_nose_down,
                      v.post_stall_damp_floor,
                      v.aoa_rate_pitch_break_gain,
                      v.elevator_max_deflection_deg,
                      v.aileron_max_deflection_deg,
                      v.rudder_max_deflection_deg,
                      v.cm_delta_e_per_rad,
                      v.cl_delta_a_per_rad,
                      v.cn_delta_r_per_rad};
}
auto tables(const AeroTuning &v) {
    return std::array{&v.mach_breakpoints,
                      &v.cl_alpha_scale_vs_mach,
                      &v.cd0_add_vs_mach,
                      &v.induced_drag_scale_vs_mach,
                      &v.cm_alpha_scale_vs_mach,
                      &v.stall_alpha_delta_deg_vs_mach,
                      &v.control_effectiveness_scale_vs_mach};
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
bool same_tuning(const AeroTuning &a, const AeroTuning &b) {
    if (!same(a, b)) return false;
    const auto left = tables(a), right = tables(b);
    for (std::size_t i = 0; i < left.size(); ++i) {
        if (left[i]->size() != right[i]->size()) return false;
        for (std::size_t j = 0; j < left[i]->size(); ++j)
            if (std::bit_cast<std::uint64_t>((*left[i])[j]) !=
                std::bit_cast<std::uint64_t>((*right[i])[j]))
                return false;
    }
    return true;
}
template <typename T> std::optional<T> copied(flecs::entity entity) {
    const auto *v = entity.get<T>();
    return v ? std::optional<T>(*v) : std::nullopt;
}
template <typename T> const T *pointer(const std::optional<T> &v) {
    return v ? &*v : nullptr;
}
template <typename T> bool same_optional(const std::optional<T> &a, const std::optional<T> &b) {
    return a.has_value() == b.has_value() && (!a || same(*a, *b));
}
struct Inputs {
    Transform transform;
    Velocity velocity;
    MassProperties props;
    AeroTuning tuning;
    std::optional<PilotAction> pilot;
    std::optional<LandingGear> gear;
    std::optional<AircraftDamageState> damage;
    std::optional<AngularVelocity> angular;
    std::optional<ControlSurfaceState> surfaces;
};
Inputs capture(flecs::entity entity) {
    const auto *t = entity.get<Transform>();
    const auto *v = entity.get<Velocity>();
    const auto *p = entity.get<MassProperties>();
    require(t && v && p, "aerodynamics matched input retired during sampling");
    const auto *tuning = entity.get<AeroTuning>();
    Inputs in{*t,
              *v,
              *p,
              tuning && tuning->enabled ? *tuning : flight_dynamics::default_aero_tuning(),
              copied<PilotAction>(entity),
              copied<LandingGear>(entity),
              copied<AircraftDamageState>(entity),
              copied<AngularVelocity>(entity),
              copied<ControlSurfaceState>(entity)};
    if (in.pilot && !in.pilot->active) in.pilot.reset();
    return in;
}
bool same_inputs(const Inputs &a, const Inputs &b) {
    return same(a.transform, b.transform) && same(a.velocity, b.velocity) &&
           same(a.props, b.props) && same_tuning(a.tuning, b.tuning) &&
           same_optional(a.pilot, b.pilot) && same_optional(a.gear, b.gear) &&
           same_optional(a.damage, b.damage) && same_optional(a.angular, b.angular) &&
           same_optional(a.surfaces, b.surfaces);
}
struct Candidate {
    flecs::entity entity;
    Inputs input;
    ForceAccumulator prior_forces;
    AeroState prior_aero;
    std::optional<StallState> prior_stall;
    ForceAccumulator forces;
    AeroState aero;
    std::optional<StallState> stall;
    ForceAccumulator *target_forces = nullptr;
    AeroState *target_aero = nullptr;
    StallState *target_stall = nullptr;
};
void validate_consumed(const Candidate &c) {
    finite_values(c.forces);
    finite_values(c.aero);
    finite_values(c.input.transform);
    finite_values(c.input.velocity);
    finite_values(c.input.props);
    finite_values(c.input.tuning);
    require(c.input.tuning.post_stall_damp_floor <= 1, "aerodynamics damping bounds are inverted");
    for (const auto *table : tables(c.input.tuning))
        for (double x : *table)
            finite(x);
    if (c.input.pilot) finite_values(*c.input.pilot);
    if (c.input.gear) finite_values(*c.input.gear);
    if (c.input.damage) finite_values(*c.input.damage);
    if (c.input.angular) finite_values(*c.input.angular);
    if (c.input.surfaces) finite_values(*c.input.surfaces);
    if (c.stall) finite_values(*c.stall);
}
void validate_result(const Candidate &c) {
    finite_values(c.forces);
    finite_values(c.aero);
    if (c.stall) finite_values(*c.stall);
}

void compute(Candidate &c, const EnvironmentModelRef *env_ref, double dt) {
    double q = c.aero.dynamic_pressure;
    finite(q);
    if (q < 0.1) return;

    double alpha = c.aero.angle_of_attack;
    const double mach = std::max(0.0, c.aero.mach_number);
    double S = c.input.props.reference_area_m2;
    if (!physics_runtime::valid_reference_area(S)) return;
    validate_consumed(c);

    const AeroTuning &tuning = c.input.tuning;

    // --- Coefficient Models ---
    // Lift model: linear regime + flap-aware post-stall blend + deep-stall plateau.
    // This avoids abrupt clipping and better reflects loss of lift at very high
    // AoA.
    const double cl_alpha_scale = aero_physics::lookup_1d_or(
        tuning.mach_breakpoints, tuning.cl_alpha_scale_vs_mach, mach, 1.0);
    const double cl_alpha_per_deg = tuning.cl_alpha_per_deg * cl_alpha_scale;
    double Cl = tuning.cl0 + cl_alpha_per_deg * alpha;

    // [F1 FIX] Flaps Lift Augmentation
    // Flaps increase camber, boosting Cl by ~0.3-0.5 at full deflection
    const PilotAction *pilot = pointer(c.input.pilot);
    double flaps_deflection = 0.0;
    double speedbrake_pos = 0.0;
    if (pilot && pilot->active) {
        flaps_deflection = std::clamp(static_cast<double>(pilot->flaps), 0.0, 1.0);
        speedbrake_pos = std::clamp(static_cast<double>(pilot->speedbrake), 0.0, 1.0);
    }
    Cl += flaps_deflection * tuning.flap_lift_coefficient_per_full_deflection;

    const double alpha_abs = std::abs(alpha);
    const double alpha_sign = (alpha >= 0.0) ? 1.0 : -1.0;

    // Flaps increase max-lift and delay stall onset modestly.
    const double stall_alpha_delta_deg = aero_physics::lookup_1d_or(
        tuning.mach_breakpoints, tuning.stall_alpha_delta_deg_vs_mach, mach, 0.0);
    const double alpha_stall_deg =
        aero_physics::lerp(tuning.alpha_stall_clean_deg, tuning.alpha_stall_flaps_full_deg,
                           flaps_deflection) +
        stall_alpha_delta_deg;
    const double alpha_peak_deg = alpha_stall_deg + tuning.alpha_peak_offset_deg;
    const double alpha_deep_deg = alpha_peak_deg + tuning.alpha_deep_offset_deg;

    const double cl_peak_mag =
        aero_physics::lerp(tuning.cl_peak_clean, tuning.cl_peak_flaps_full, flaps_deflection);
    const double cl_deep_mag =
        aero_physics::lerp(tuning.cl_deep_clean, tuning.cl_deep_flaps_full, flaps_deflection);

    if (alpha_abs > alpha_stall_deg) {
        if (alpha_abs <= alpha_peak_deg) {
            const double t = aero_physics::smoothstep01(
                (alpha_abs - alpha_stall_deg) / std::max(1e-6, (alpha_peak_deg - alpha_stall_deg)));
            const double cl_target = alpha_sign * cl_peak_mag;
            Cl = (1.0 - t) * Cl + t * cl_target;
        } else if (alpha_abs <= alpha_deep_deg) {
            const double t = aero_physics::smoothstep01(
                (alpha_abs - alpha_peak_deg) / std::max(1e-6, (alpha_deep_deg - alpha_peak_deg)));
            const double cl_target = alpha_sign * cl_deep_mag;
            const double cl_peak = alpha_sign * cl_peak_mag;
            Cl = (1.0 - t) * cl_peak + t * cl_target;
        } else {
            Cl = alpha_sign * cl_deep_mag;
        }
    }

    double raw_stall_progress = 0.0;
    if (alpha_abs > alpha_stall_deg) {
        raw_stall_progress = aero_physics::smoothstep01(
            (alpha_abs - alpha_stall_deg) / std::max(1.0e-6, alpha_deep_deg - alpha_stall_deg));
    }

    StallState *stall_state = c.stall ? &*c.stall : nullptr;
    const double previous_effective_stall_progress =
        stall_state ? aero_physics::clamp01(stall_state->stall_progress) : raw_stall_progress;
    const double previous_time_in_stall_s =
        stall_state ? std::max(0.0, stall_state->time_in_stall_s) : 0.0;

    double effective_stall_progress = raw_stall_progress;
    if (stall_state) {
        const double stall_memory =
            aero_physics::clamp01(previous_time_in_stall_s / kStallMemoryFullSeconds);
        const double stall_recovery_rate = aero_physics::lerp(
            kStallRecoveryRateFreshPerSec, kStallRecoveryRateDeepPerSec, stall_memory);
        if (raw_stall_progress > previous_effective_stall_progress) {
            effective_stall_progress =
                std::min(raw_stall_progress,
                         previous_effective_stall_progress + (kStallEntryRatePerSec * dt));
        } else {
            effective_stall_progress = std::max(
                raw_stall_progress, previous_effective_stall_progress - (stall_recovery_rate * dt));
        }
        effective_stall_progress = aero_physics::clamp01(effective_stall_progress);
    }

    // Drag Polar
    // Cd0 = 0.02 + gear? (gear handled in drag previously)
    // k = 0.1
    double Cd0 = tuning.cd0_clean;
    Cd0 += aero_physics::lookup_1d_or(tuning.mach_breakpoints, tuning.cd0_add_vs_mach, mach, 0.0);
    // Stores use the current MassProperties drag-index unit.
    Cd0 += c.input.props.current_drag_index * tuning.stores_drag_coefficient_per_drag_index;

    // Gear drag penalty
    const LandingGear *gear = pointer(c.input.gear);
    if (gear) {
        Cd0 += gear->extension_state * tuning.landing_gear_drag_coefficient_per_extension;
    }

    // [F2 FIX] Speedbrake Drag Penalty
    Cd0 += speedbrake_pos * tuning.speedbrake_drag_coefficient_per_full_extension;

    // Flaps also add some drag (induced + profile)
    Cd0 += flaps_deflection * tuning.flaps_drag_coefficient_per_full_deflection;

    double k = tuning.induced_drag_k * aero_physics::lookup_1d_or(tuning.mach_breakpoints,
                                                                  tuning.induced_drag_scale_vs_mach,
                                                                  mach, 1.0);

    // Ground effect (real physics):
    // - increases effective lift slightly
    // - reduces induced drag near the ground
    double ge = 0.0;
    if (env_ref && env_ref->model) {
        const double terrain_z =
            env_ref->model->get_terrain_elevation(c.input.transform.x, c.input.transform.y);
        finite(terrain_z);
        const double alt_agl = std::max(0.0, c.input.transform.z - terrain_z);
        const double b_ref = std::max(1.0, c.input.props.wing_span_m);
        const double ge_fade_h = 0.5 * b_ref; // fade out by ~0.5 span
        if (ge_fade_h > 1.0e-6 && alt_agl < ge_fade_h) {
            ge = 1.0 - (alt_agl / ge_fade_h);
            ge = std::clamp(ge, 0.0, 1.0);
        }
    }
    // Conservative scaling (keeps training stable while improving takeoff realism).
    Cl *= (1.0 + 0.08 * ge);
    const double k_eff = k * (1.0 - 0.70 * ge);

    const AircraftDamageState *aircraft_damage = pointer(c.input.damage);
    double roll_authority = 1.0;
    double pitch_authority = 1.0;
    double yaw_authority = 1.0;
    double control_asymmetry = 0.0;
    if (aircraft_damage) {
        const double structure = std::clamp(aircraft_damage->structural_integrity, 0.0, 1.0);
        const double flight_control =
            std::clamp(aircraft_damage->flight_control_integrity, 0.0, 1.0);
        const double hydraulic =
            std::min(std::clamp(aircraft_damage->hydraulic_integrity, 0.0, 1.0),
                     std::clamp(aircraft_damage->hydraulic_pressure_availability, 0.0, 1.0));
        const double control_path = std::min(flight_control, hydraulic);
        const double structural_damage = 1.0 - structure;
        const double aero_damage = std::clamp(
            std::max(structural_damage,
                     0.35 * std::clamp(aircraft_damage->structural_overstress, 0.0, 1.0) +
                         0.25 * std::clamp(aircraft_damage->flutter_exposure, 0.0, 1.0)),
            0.0, 1.0);
        control_asymmetry = std::clamp(aircraft_damage->control_asymmetry, 0.0, 1.0);

        const double lift_scale = std::clamp(1.0 - 0.30 * aero_damage, 0.60, 1.0);
        Cl *= lift_scale;
        Cd0 += 0.08 * aero_damage + 0.04 * control_asymmetry + 0.03 * (1.0 - control_path);

        roll_authority = std::clamp(
            std::sqrt(std::clamp(aircraft_damage->roll_control_integrity, 0.0, 1.0) * control_path),
            0.05, 1.0);
        pitch_authority =
            std::clamp(std::sqrt(std::clamp(aircraft_damage->pitch_control_integrity, 0.0, 1.0) *
                                 control_path),
                       0.05, 1.0);
        yaw_authority = std::clamp(
            std::sqrt(std::clamp(aircraft_damage->yaw_control_integrity, 0.0, 1.0) * control_path),
            0.05, 1.0);
    }

    // Post-stall drag rise: strong drag increase after stall and into deep stall.
    const double peak_progress = aero_physics::smoothstep01(
        (alpha_peak_deg - alpha_stall_deg) / std::max(1.0e-6, alpha_deep_deg - alpha_stall_deg));
    const double stall_drag_primary =
        aero_physics::smoothstep01(effective_stall_progress / std::max(1.0e-6, peak_progress));
    const double stall_drag_secondary =
        (effective_stall_progress > peak_progress)
            ? aero_physics::smoothstep01((effective_stall_progress - peak_progress) /
                                         std::max(1.0e-6, 1.0 - peak_progress))
            : 0.0;
    const double stall_drag = 0.25 * stall_drag_primary + 0.55 * stall_drag_secondary;

    double Cd = Cd0 + k_eff * Cl * Cl + stall_drag;

    c.aero.stall_progress = effective_stall_progress;

    // Cache coefficients for readout
    c.aero.lift_coefficient = Cl;
    c.aero.drag_coefficient = Cd;

    // --- Force Calculation ---
    double lift_mag = q * S * Cl;
    double drag_mag = q * S * Cd;

    // --- Directions ---
    // Use air-relative velocity for drag/lift direction (wind realism).
    const aero_physics::AirRelativeFlow air_relative_flow =
        aero_physics::compute_air_relative_flow(c.input.transform, c.input.velocity, env_ref);
    finite(air_relative_flow.atmosphere.wind_velocity.x,
           air_relative_flow.atmosphere.wind_velocity.y,
           air_relative_flow.atmosphere.wind_velocity.z, air_relative_flow.speed_mps);
    const Math::Vector3 v_vec = air_relative_flow.velocity_mps;
    Math::Vector3 v_hat = Math::vec_norm(v_vec);

    // Drag Direction: -Velocity
    Math::Vector3 drag_dir = {-v_hat.x, -v_hat.y, -v_hat.z};

    // Lift Direction: V x BodyRight (Projected Up)
    Math::Vector3 body_right =
        get_body_right(c.input.transform.heading, c.input.transform.pitch, c.input.transform.roll);
    Math::Vector3 lift_cross = vec_cross(v_vec, body_right); // V x Right = Up-ish
    Math::Vector3 lift_dir = Math::vec_norm(lift_cross);

    // Apply Forces
    c.forces.add_force(drag_mag * drag_dir.x + lift_mag * lift_dir.x,
                       drag_mag * drag_dir.y + lift_mag * lift_dir.y,
                       drag_mag * drag_dir.z + lift_mag * lift_dir.z);

    // --- MOMENTS (Torque) Calculation ---
    // Implements simplistic linearized stability derivatives:
    // M = qSc * Cm
    // L = qSb * Cl
    // N = qSb * Cn

    double b = c.input.props.wing_span_m;
    if (b < 1.0) b = 10.0;
    double c_bar = c.input.props.chord_m;
    if (c_bar < 0.1) c_bar = 3.0;

    // Rate coefficients use the same air-relative speed as lift/drag.  Ground
    // speed would make damping change under a uniform wind translation.
    const double V = std::max(10.0, air_relative_flow.speed_mps);

    // Rates in body frame (rad/s) needed.
    // We only have world ang_vel? No, AngularVelocity component is usually Body
    // Frame (p,q,r). Let's assume it is.
    const AngularVelocity *av = pointer(c.input.angular);
    double p = 0, q_rate = 0, r = 0;
    if (av) {
        p = av->p;
        q_rate = av->q;
        r = av->r;
    }

    // Normalized Rates
    double p_hat = p * b / (2 * V);
    double q_hat = q_rate * c_bar / (2 * V);
    double r_hat = r * b / (2 * V);

    // --- 1. Pitching Moment (Cm) ---
    // Cm = Cm0 + Cm_alpha * alpha + Cm_q * q_hat
    // Cm0 is usually trim. Assume 0 for symmetric airfoil.
    // Cm_alpha < 0 for stability (Stable: -0.5 to -1.5)
    // Cm_q < 0 for damping (Damping: -10 to -20)
    // Damping fades in deep stall where attached-flow derivatives lose authority.
    const double damp_scale =
        std::clamp(1.0 - 0.7 * effective_stall_progress, tuning.post_stall_damp_floor, 1.0);

    double Cm_alpha = tuning.cm_alpha_per_rad *
                      aero_physics::lookup_1d_or(tuning.mach_breakpoints,
                                                 tuning.cm_alpha_scale_vs_mach, mach, 1.0);
    double Cm_q = tuning.cm_q * damp_scale;
    // Passive stability/damping belongs to the airframe and
    // flow, not the hydraulic/actuator control path below.
    double Cm = Cm_alpha * Math::to_radians(alpha) + Cm_q * q_hat;

    const double pitch_break_progress = aero_physics::smoothstep01(
        (alpha_abs - tuning.pitch_break_onset_deg) /
        std::max(1.0e-6, tuning.pitch_break_full_deg - tuning.pitch_break_onset_deg));
    const double pitch_break_sign = (alpha >= 0.0) ? 1.0 : -1.0;
    const double aoa_rate_term =
        std::clamp(c.aero.angle_of_attack_rate_dps * tuning.aoa_rate_pitch_break_gain, -0.10, 0.10);
    const double effective_pitch_break_progress =
        std::max(pitch_break_progress, effective_stall_progress);
    Cm += pitch_break_sign * tuning.pitch_break_cm_nose_down * pitch_break_progress;
    Cm += pitch_break_sign * aoa_rate_term * pitch_break_progress;

    // --- 2. Rolling Moment (Cl) ---
    // Cl = Cl_beta * beta + Cl_p * p_hat + Cl_r * r_hat
    // Cl_beta < 0 for dihedral stability ("Roll away from sideslip"). (-0.1)
    // Cl_p < 0 for roll damping. (-0.4)
    double beta = c.aero.sideslip_angle; // Degrees
    double Cl_beta = -0.1;
    double Cl_p = -0.45 * damp_scale;
    double Cl_r = 0.1; // Yaw-induced roll
    double Cl_mom = Cl_beta * Math::to_radians(beta) + Cl_p * p_hat + Cl_r * r_hat;

    // --- 3. Yawing Moment (Cn) ---
    // Cn = Cn_beta * beta + Cn_r * r_hat + Cn_p * p_hat
    // Cn_beta > 0 for directional stability ("Weathercock"). (+0.15)
    // Cn_r < 0 for yaw damping. (-0.2)
    double Cn_beta = 0.15;
    double Cn_r = -0.25 * damp_scale;
    double Cn_mom = Cn_beta * Math::to_radians(beta) + Cn_r * r_hat; // Neglect Cn_p
    if (control_asymmetry > 1.0e-6) {
        const double asymmetry_gate = std::clamp(1.0 - 0.5 * effective_stall_progress, 0.35, 1.0);
        Cl_mom += 0.035 * control_asymmetry * asymmetry_gate;
        Cn_mom += 0.014 * control_asymmetry * asymmetry_gate;
    }

    // --- 4. Control-Surface Moments ---
    // Physical control path: actual surface deflection (advanced by the actuator
    // system) produces control moments through effectiveness derivatives. Authority
    // scales naturally with dynamic pressure (q*S*...) and fades at high Mach.
    // Damage acts on surface effectiveness here (not as a downstream torque scale),
    // so a degraded surface physically produces less moment.
    if (const ControlSurfaceState *surf = pointer(c.input.surfaces)) {
        const double ctrl_eff_scale = aero_physics::lookup_1d_or(
            tuning.mach_breakpoints, tuning.control_effectiveness_scale_vs_mach, mach, 1.0);
        const double elev_rad =
            Math::to_radians(surf->elevator_pos * tuning.elevator_max_deflection_deg);
        const double ail_rad =
            Math::to_radians(surf->aileron_pos * tuning.aileron_max_deflection_deg);
        const double rud_rad =
            Math::to_radians(surf->rudder_pos * tuning.rudder_max_deflection_deg);

        Cm += pitch_authority * ctrl_eff_scale * tuning.cm_delta_e_per_rad * elev_rad;
        Cl_mom += roll_authority * ctrl_eff_scale * tuning.cl_delta_a_per_rad * ail_rad;
        Cn_mom += yaw_authority * ctrl_eff_scale * tuning.cn_delta_r_per_rad * rud_rad;
    }

    // Convert Coefficients to Torque
    // M = q * S * c * Cm
    // L = q * S * b * Cl
    // N = q * S * b * Cn
    double pitch_torque = q * S * c_bar * Cm;
    double roll_torque = q * S * b * Cl_mom;
    double yaw_torque = q * S * b * Cn_mom;

    c.forces.add_torque(roll_torque, pitch_torque, yaw_torque);

    if (stall_state) {
        stall_state->stall_progress = effective_stall_progress;
        stall_state->is_stalled = effective_stall_progress >= kStallStateActiveThreshold;
        stall_state->pitch_break_active =
            effective_pitch_break_progress >= kStallStateActiveThreshold;
        if (raw_stall_progress >= kStallStateActiveThreshold) {
            stall_state->time_in_stall_s = previous_time_in_stall_s + dt;
        } else if (effective_stall_progress < kStallStateActiveThreshold) {
            stall_state->time_in_stall_s = 0.0;
        } else {
            stall_state->time_in_stall_s = previous_time_in_stall_s;
        }
    }
    validate_result(c);
}
} // namespace

void require_quiescent(const flecs::world &world) {
    const auto *state = execution(world);
    if (!state) return;
    if (state->active) throw std::logic_error("aerodynamics publication is active");
    if (state->failed)
        throw std::runtime_error("aerodynamics execution failed: " +
                                 (state->reason.empty() ? "latched owner failure" : state->reason));
}
void require_resettable(const flecs::world &world) {
    const auto *state = execution(world);
    require(!state || !state->active, "aerodynamics reset during publication");
}
void reset_execution(flecs::world &world) {
    auto *state = execution(world);
    if (!state) return;
    require_resettable(world);
    *state = {};
}
} // namespace aerodynamics

void register_aerodynamics_system(flecs::world &ecs) {
    using namespace aerodynamics;
    auto state = std::make_shared<ExecutionState>();
    ecs.system<ForceAccumulator, AeroState, const MassProperties, const Velocity, const Transform>(
           "ComputeAerodynamics")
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
                    const auto forces = it.field<ForceAccumulator>(0);
                    const auto aero = it.field<AeroState>(1);
                    for (auto i : it) {
                        if (state->failed) continue;
                        try {
                            auto stall = copied<StallState>(it.entity(i));
                            candidates.push_back({it.entity(i), capture(it.entity(i)), forces[i],
                                                  aero[i], stall, forces[i], aero[i], stall});
                        } catch (const std::exception &error) {
                            state->fail(error.what());
                        } catch (...) {
                            state->fail("unknown aerodynamics preparation failure");
                        }
                    }
                }
                if (!state->failed) {
                    const auto *ref = it.world().get<EnvironmentModelRef>();
                    const EnvironmentModelRef environment{ref ? ref->model : nullptr};
                    const auto wind = environment.model
                                          ? environment.model->wind_field_source_reference()
                                          : std::nullopt;
                    const auto terrain =
                        environment.model ? environment.model->terrain_elevation_source_reference()
                                          : std::nullopt;
                    const double dt = physics_runtime::resolve_integrator_dt(it.delta_time());
                    for (auto &c : candidates)
                        compute(c, &environment, dt);
                    const auto *current = it.world().get<EnvironmentModelRef>();
                    require((current ? current->model : nullptr) == environment.model,
                            "aerodynamics provider changed during sampling");
                    const auto current_wind = environment.model
                                                  ? environment.model->wind_field_source_reference()
                                                  : std::nullopt;
                    const auto current_terrain =
                        environment.model ? environment.model->terrain_elevation_source_reference()
                                          : std::nullopt;
                    require(wind.has_value() == current_wind.has_value() &&
                                (!wind || wind->same_current_source(*current_wind)) &&
                                terrain.has_value() == current_terrain.has_value() &&
                                (!terrain || terrain->same_current_source(*current_terrain)),
                            "aerodynamics sampled Field source changed");
                    for (auto &c : candidates) {
                        require(c.entity.is_alive(), "aerodynamics source retired during sampling");
                        c.target_forces = c.entity.get_mut<ForceAccumulator>();
                        c.target_aero = c.entity.get_mut<AeroState>();
                        c.target_stall =
                            c.entity.has<StallState>() ? c.entity.get_mut<StallState>() : nullptr;
                        require(c.target_forces && c.target_aero &&
                                    same(*c.target_forces, c.prior_forces) &&
                                    same(*c.target_aero, c.prior_aero) &&
                                    same_inputs(c.input, capture(c.entity)) &&
                                    bool(c.target_stall) == c.prior_stall.has_value() &&
                                    (!c.prior_stall ||
                                     (same(*c.target_stall, *c.prior_stall) &&
                                      c.target_stall->is_stalled == c.prior_stall->is_stalled &&
                                      c.target_stall->pitch_break_active ==
                                          c.prior_stall->pitch_break_active)),
                                "aerodynamics consumed source changed during sampling");
                    }
                    // Sole scalar-copy publication. No provider/query/allocation
                    // or structural change remains after the first owner write.
                    for (auto &c : candidates) {
                        *c.target_forces = c.forces;
                        *c.target_aero = c.aero;
                        if (c.target_stall) *c.target_stall = *c.stall;
                    }
                }
            } catch (const std::exception &error) {
                state->fail(error.what());
            } catch (...) {
                state->fail("unknown aerodynamics sampling failure");
            }
            state->active = false;
        });
}
