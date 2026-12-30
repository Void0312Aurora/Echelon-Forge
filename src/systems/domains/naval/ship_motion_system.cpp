#include "systems/domains/naval/ship_motion_system.h"

#include "components/physics/physics_input_policy.h"

#include <array>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

namespace ship_motion {
namespace {

// Owned by the registered Flecs callback. No pending candidate, physical state,
// clock, resource, or solver history survives a healthy invocation. A failed
// invocation retains only a latch and best-effort diagnostics until reset.
struct ExecutionState {
    bool active = false;
    bool failed = false;
    std::uint64_t failed_entity_id = 0;
    std::string reason;

    void fail(std::uint64_t entity_id, const char *detail) noexcept {
        if (failed) return;
        failed = true;
        failed_entity_id = entity_id;
        try {
            reason = detail;
        } catch (...) {
            reason.clear();
        }
    }
};

ExecutionState *execution(const flecs::world &world) {
    const auto id = ecs_lookup(world.c_ptr(), "ShipMotion");
    if (id == 0) return nullptr;
    const auto *system = ecs_system_get(world.c_ptr(), id);
    if (system == nullptr || system->ctx == nullptr)
        throw std::logic_error("ship_motion execution context is missing");
    return static_cast<ExecutionState *>(system->ctx);
}

void require(bool condition, const char *reason) {
    if (!condition) throw std::runtime_error(reason);
}

template <typename... Values> void require_finite(Values... values) {
    require((std::isfinite(values) && ...), "ship motion input/candidate must be finite");
}

auto values(const Transform &t) {
    return std::array{t.x, t.y, t.z, t.heading, t.pitch, t.roll};
}
auto values(const Velocity &v) {
    return std::array{v.vx, v.vy, v.vz};
}
auto values(const AngularVelocity &v) {
    return std::array{v.p, v.q, v.r};
}

struct Candidate {
    flecs::entity entity;
    Transform source_transform;
    Velocity source_velocity;
    AngularVelocity source_angular;
    Transform transform;
    Velocity velocity;
    AngularVelocity angular;
    ShipPlatform ship;
    std::optional<PilotAction> pilot;
    std::optional<NavalCommandIntent> intent;
    std::optional<PlatformDamageState> damage;
    std::optional<StableEntitySerial> serial;
    Transform *target_transform = nullptr;
    Velocity *target_velocity = nullptr;
    AngularVelocity *target_angular = nullptr;
};

template <typename T> std::optional<T> copied(flecs::entity entity) {
    const auto *value = entity.get<T>();
    return value ? std::optional<T>(*value) : std::nullopt;
}

void compute(Candidate &candidate, flecs::world &world, double dt, double current_time) {
    auto &transform = candidate.transform;
    auto &velocity = candidate.velocity;
    auto &angular = candidate.angular;
    const auto &ship = candidate.ship;
    const auto &pilot = candidate.pilot;
    const auto &naval_intent = candidate.intent;
    const auto &damage = candidate.damage;
    require_finite(transform.x, transform.y, transform.z, transform.heading, transform.pitch,
                   transform.roll, velocity.vx, velocity.vy, velocity.vz, angular.p, angular.q,
                   angular.r, ship.max_speed_mps, ship.max_accel_mps2, ship.max_decel_mps2,
                   ship.steady_turning_diameter_m, ship.nomoto_time_constant, ship.length_m,
                   ship.steerageway_speed_mps, ship.steady_turn_speed_ratio,
                   ship.added_resistance_fraction_sea_state_6, ship.max_roll_deg_sea_state_6,
                   ship.max_pitch_deg_sea_state_6);
    if (pilot && pilot->active) require_finite(pilot->rudder, pilot->stick_roll, pilot->throttle);
    if (naval_intent && naval_intent->active)
        require_finite(naval_intent->cmd_heading_deg, naval_intent->cmd_speed_mps,
                       naval_intent->station_radius_m, naval_intent->station_bearing_deg);
    if (damage) require_finite(damage->mobility_capability);

    // The existing surge/Nomoto/turn-loss law and control priority are unchanged.
    // Damage is the previous step's published capability; naval damage runs later.
    const auto hull = ship_maneuvering::make_envelope(ship);
    const double speed_mps = std::hypot(velocity.vx, velocity.vy);
    const double heading_deg = Math::normalize_heading_deg(transform.heading);
    const double yaw_rate = angular.r;
    double ordered_speed_mps = speed_mps;
    double commanded_yaw_rate = 0.0;
    if (pilot && ship_pilot_action_requests_manual_takeover(*pilot)) {
        const double rudder = std::clamp(pilot->rudder + pilot->stick_roll, -1.0, 1.0);
        commanded_yaw_rate = rudder * ship_maneuvering::max_yaw_rate_rad_s(hull, speed_mps);
        ordered_speed_mps = std::clamp(pilot->throttle, 0.0, 1.0) * hull.max_speed_mps;
    } else if (naval_intent && naval_intent->active) {
        double commanded_heading_deg = Math::normalize_heading_deg(naval_intent->cmd_heading_deg);
        ordered_speed_mps = std::max(0.0, naval_intent->cmd_speed_mps);
        // All ships still expose their previous published pose/velocity here,
        // including a moving reference ship. Table order is not feedback timing.
        resolve_ship_station_command(
            world, transform, *naval_intent, commanded_heading_deg, &commanded_heading_deg,
            &ordered_speed_mps,
            (hull.steerageway_mps + naval_station_keeping::kHeadingSpeedFloorMps) /
                hull.turn_speed_ratio);
        const double heading_error_rad =
            Math::to_radians(std::remainder(commanded_heading_deg - heading_deg, 360.0));
        commanded_yaw_rate = ship_maneuvering::commanded_yaw_rate_rad_s(
            hull, speed_mps, heading_error_rad, yaw_rate);
    }

    double sea_state = ship.sea_state;
    double wave_heading_deg = ship.wave_heading_deg;
    double wave_period_s = ship.wave_period_s;
    const auto *env_ref = world.get<EnvironmentModelRef>();
    if (env_ref && env_ref->model) {
        const auto maritime = env_ref->model->get_maritime_state();
        if (maritime.configured) {
            sea_state = maritime.sea_state;
            wave_heading_deg = maritime.wave_heading_deg;
            wave_period_s = maritime.wave_period_s;
        }
    }
    require_finite(sea_state, wave_heading_deg, wave_period_s);
    const double sea_state_scale = ship_sea_state_scale(sea_state);
    const double head_seas_factor = ship_head_seas_factor(wave_heading_deg, transform.heading);
    const double beam_seas_factor = ship_beam_seas_factor(wave_heading_deg, transform.heading);
    const double added_resistance_fraction =
        std::clamp(std::max(0.0, ship.added_resistance_fraction_sea_state_6) * sea_state_scale *
                       (0.65 * head_seas_factor + 0.35 * beam_seas_factor),
                   0.0, 0.6);
    const double mobility_capability = damage ? damage->mobility_capability : 1.0;
    const bool mobility_kill = damage ? damage->mobility_kill : false;
    ordered_speed_mps =
        std::clamp(ordered_speed_mps, 0.0,
                   ship_maneuvering::attainable_speed_mps(hull, mobility_capability, mobility_kill,
                                                          1.0 - added_resistance_fraction));
    const double turn_multiplier =
        ship_maneuvering::turn_resistance_multiplier(hull, speed_mps, yaw_rate);
    const double propulsive_accel = ship_maneuvering::propulsive_accel_mps2(
        hull, ordered_speed_mps, speed_mps, turn_multiplier,
        ship_maneuvering::propulsive_thrust_fraction(mobility_capability, mobility_kill));
    const double next_speed_mps =
        ship_maneuvering::step_speed_mps(hull, speed_mps, propulsive_accel, turn_multiplier, dt);
    const double next_yaw_rate =
        ship_maneuvering::step_yaw_rate_rad_s(hull, speed_mps, yaw_rate, commanded_yaw_rate, dt);
    const double heading_step_deg =
        0.5 * (yaw_rate + next_yaw_rate) * dt * 180.0 / std::numbers::pi_v<double>;
    const double mid_heading_rad = Math::to_radians(heading_deg + 0.5 * heading_step_deg);
    const double mid_speed_mps = 0.5 * (speed_mps + next_speed_mps);
    transform.x += std::sin(mid_heading_rad) * mid_speed_mps * dt;
    transform.y += std::cos(mid_heading_rad) * mid_speed_mps * dt;
    transform.z = 0.0;
    // Validate before normalization, which intentionally maps nonfinite legacy
    // input to zero and therefore must not hide overflow in this candidate.
    require_finite(next_speed_mps, next_yaw_rate, heading_step_deg, heading_deg + heading_step_deg);
    const double next_heading_deg = Math::normalize_heading_deg(heading_deg + heading_step_deg);
    const double heading_rad = Math::to_radians(next_heading_deg);
    transform.heading = next_heading_deg;
    velocity.vx = std::sin(heading_rad) * next_speed_mps;
    velocity.vy = std::cos(heading_rad) * next_speed_mps;
    velocity.vz = 0.0;
    angular.r = next_yaw_rate;

    if (sea_state_scale > 0.0) {
        wave_period_s = std::max(2.0, wave_period_s > 0.0 ? wave_period_s : 8.0);
        const double omega = 2.0 * std::numbers::pi_v<double> / wave_period_s;
        const double roll_amplitude_deg = std::max(0.0, ship.max_roll_deg_sea_state_6) *
                                          sea_state_scale * (0.35 + 0.65 * beam_seas_factor);
        const double pitch_amplitude_deg = std::max(0.0, ship.max_pitch_deg_sea_state_6) *
                                           sea_state_scale * (0.35 + 0.65 * head_seas_factor);
        require(candidate.serial.has_value() && candidate.serial->value != 0,
                "ship sea-state phase requires StableEntitySerial");
        // Same stable-serial phase, not raw Flecs identity or a stochastic draw.
        const double phase_seed =
            std::fmod(static_cast<double>(candidate.serial->value % 1024ULL) * 0.137,
                      2.0 * std::numbers::pi_v<double>);
        transform.roll = roll_amplitude_deg * std::sin(omega * current_time + phase_seed);
        transform.pitch =
            pitch_amplitude_deg * std::sin(omega * current_time * 0.93 + phase_seed * 0.7 +
                                           std::numbers::pi_v<double> / 6.0);
    } else {
        transform.pitch = 0.0;
        transform.roll = 0.0;
    }
    require_finite(transform.x, transform.y, transform.z, transform.heading, transform.pitch,
                   transform.roll, velocity.vx, velocity.vy, velocity.vz, angular.r);
}

} // namespace

void require_quiescent(const flecs::world &world) {
    const auto *state = execution(world);
    if (state == nullptr) return;
    if (state->active) throw std::logic_error("ship_motion publication is active");
    if (state->failed)
        throw std::runtime_error("ship_motion execution failed: " +
                                 (state->reason.empty() ? "latched owner failure" : state->reason));
}

void reset_execution(flecs::world &world) {
    auto *state = execution(world);
    if (state == nullptr) return;
    require(!state->active, "ship_motion reset during publication");
    *state = {};
}

} // namespace ship_motion

void register_ship_motion_system(flecs::world &ecs) {
    using namespace ship_motion;
    auto state = std::make_shared<ExecutionState>();
    ecs.system<const ShipPlatform>("ShipMotion")
        .kind(flecs::OnUpdate)
        .write<Transform>()
        .write<Velocity>()
        .write<AngularVelocity>()
        .ctx(state.get())
        .run([state](flecs::iter &it) noexcept {
            if (state->failed || state->active) {
                // Flecs allocates this iterator before invoking the callback,
                // even when the owner is latched or already executing. No next()
                // call will release it on this path, so retire it explicitly.
                it.fini();
                return;
            }
            state->active = true;
            std::uint64_t current_entity_id = 0;
            try {
                std::vector<Candidate> candidates;
                // Drain the iterator even if copying/allocation fails. No child
                // callback or exception escapes while a Flecs table is locked.
                while (it.next()) {
                    auto platforms = it.field<const ShipPlatform>(0);
                    for (auto i : it) {
                        if (state->failed) continue;
                        current_entity_id = it.entity(i).id();
                        try {
                            const auto entity = it.entity(i);
                            const auto *transform = entity.get<Transform>();
                            const auto *velocity = entity.get<Velocity>();
                            const auto *angular = entity.get<AngularVelocity>();
                            // Query the binding, not just complete states: an
                            // incomplete platform is a fault, not an omitted ship.
                            require(transform && velocity && angular,
                                    "ship motion requires complete physical state");
                            candidates.push_back({entity, *transform, *velocity, *angular,
                                                  *transform, *velocity, *angular, platforms[i],
                                                  copied<PilotAction>(entity),
                                                  copied<NavalCommandIntent>(entity),
                                                  copied<PlatformDamageState>(entity),
                                                  copied<StableEntitySerial>(entity)});
                        } catch (const std::exception &error) {
                            state->fail(current_entity_id, error.what());
                        } catch (...) {
                            state->fail(current_entity_id, "unknown candidate allocation failure");
                        }
                    }
                }
                if (!state->failed) {
                    auto world = it.world();
                    const double dt = physics_runtime::resolve_entity_dt(it.delta_time());
                    const auto *info = ecs_get_world_info(world.c_ptr());
                    const double current_time = info ? info->world_time_total : 0.0;
                    require_finite(dt, current_time);
                    require(dt > 0.0, "ship motion interval must be positive");
                    for (auto &candidate : candidates) {
                        current_entity_id = candidate.entity.id();
                        compute(candidate, world, dt, current_time);
                    }
                    // Resolve every existing target and validate the source
                    // before ANY publication. Trusted native services are not
                    // granted concurrent/reentrant world mutation by this seam.
                    for (auto &candidate : candidates) {
                        current_entity_id = candidate.entity.id();
                        require(candidate.entity.is_alive(), "ship source retired during sampling");
                        candidate.target_transform = candidate.entity.get_mut<Transform>();
                        candidate.target_velocity = candidate.entity.get_mut<Velocity>();
                        candidate.target_angular = candidate.entity.get_mut<AngularVelocity>();
                        require(candidate.target_transform && candidate.target_velocity &&
                                    candidate.target_angular &&
                                    candidate.entity.has<ShipPlatform>(),
                                "ship publication target is missing");
                        require(values(*candidate.target_transform) ==
                                        values(candidate.source_transform) &&
                                    values(*candidate.target_velocity) ==
                                        values(candidate.source_velocity) &&
                                    values(*candidate.target_angular) ==
                                        values(candidate.source_angular),
                                "ship published source changed during sampling");
                    }
                    // Only scalar copies remain: no allocation, child calls,
                    // queries, notifications or structural ECS changes. This
                    // barrier covers ShipMotion, not the whole native step.
                    for (const auto &candidate : candidates) {
                        *candidate.target_transform = candidate.transform;
                        *candidate.target_velocity = candidate.velocity;
                        *candidate.target_angular = candidate.angular;
                    }
                }
            } catch (const std::exception &error) {
                state->fail(current_entity_id, error.what());
            } catch (...) {
                state->fail(current_entity_id, "unknown ship motion failure");
            }
            state->active = false;
        });
}
