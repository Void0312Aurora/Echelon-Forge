#include "systems/domains/naval/submarine_motion_system.h"

#include "components/basic/common.h"
#include "components/combat/common/damage_common.h"
#include "components/domains/naval/command/mission_command_naval.h"
#include "components/domains/naval/platform/submarine_platform.h"
#include "components/physics/physics_input_policy.h"
#include "core/interfaces/environment_model.h"

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstdint>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

namespace submarine_motion {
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
    const auto id = ecs_lookup(world.c_ptr(), "SubmarineMotion");
    if (id == 0) return nullptr;
    const auto *system = ecs_system_get(world.c_ptr(), id);
    if (system == nullptr || system->ctx == nullptr)
        throw std::logic_error("submarine_motion execution context is missing");
    return static_cast<ExecutionState *>(system->ctx);
}

void require(bool condition, const char *reason) {
    if (!condition) throw std::runtime_error(reason);
}

template <typename... Values> void require_finite(Values... values) {
    require((std::isfinite(values) && ...), "submarine motion input/candidate must be finite");
}

auto values(const Transform &t) {
    return std::array{t.x, t.y, t.z, t.heading, t.pitch, t.roll};
}
auto values(const Velocity &v) {
    return std::array{v.vx, v.vy, v.vz};
}

bool same_policy(const SubmarineBathymetryPolicy &a, const SubmarineBathymetryPolicy &b) {
    // Invalid optional policy numbers still produce InvalidPolicy, not a
    // callback fault. Exact bits also allow an unchanged NaN to be compared.
    const auto bits = [](double v) { return std::bit_cast<std::uint64_t>(v); };
    return a.enabled == b.enabled && bits(a.min_keel_clearance_m) == bits(b.min_keel_clearance_m) &&
           bits(a.hull_reference_to_keel_m) == bits(b.hull_reference_to_keel_m) &&
           a.horizontal_frame == b.horizontal_frame && a.vertical_datum == b.vertical_datum &&
           a.last_status == b.last_status &&
           bits(a.last_requested_depth_m) == bits(b.last_requested_depth_m) &&
           bits(a.last_allowed_depth_m) == bits(b.last_allowed_depth_m) &&
           a.last_availability == b.last_availability && a.last_source == b.last_source;
}

struct Candidate {
    flecs::entity entity;
    Transform source_transform;
    Velocity source_velocity;
    std::optional<SubmarineBathymetryPolicy> source_policy;
    Transform transform;
    Velocity velocity;
    std::optional<SubmarineBathymetryPolicy> policy;
    SubmarinePlatform platform;
    std::optional<NavalCommandIntent> intent;
    double mobility_capability = 1.0;
    bool mobility_kill = false;
    Transform *target_transform = nullptr;
    Velocity *target_velocity = nullptr;
    SubmarineBathymetryPolicy *target_policy = nullptr;
};

void compute(Candidate &c, IEnvironmentModel *environment, double dt) {
    auto &transform = c.transform;
    auto &velocity = c.velocity;
    const auto &sub = c.platform;
    const auto &intent = c.intent;
    auto &policy = c.policy;
    // Validate consumed values before normalization/clipping can hide them.
    require_finite(transform.x, transform.y, transform.z, transform.heading, transform.pitch,
                   transform.roll, velocity.vx, velocity.vy, velocity.vz,
                   sub.max_speed_submerged_mps, sub.max_accel_mps2, sub.max_decel_mps2,
                   sub.max_turn_rate_deg_s, sub.max_depth_rate_mps, sub.max_operating_depth_m,
                   c.mobility_capability);
    if (intent && intent->active)
        require_finite(intent->cmd_heading_deg, intent->cmd_speed_mps, intent->cmd_depth_m);
    const double mobility_factor = std::clamp(c.mobility_capability, 0.0, 1.0);
    const bool mobility_kill = c.mobility_kill || mobility_factor <= 0.25;
    const double maneuver_factor = mobility_kill ? 0.0 : mobility_factor;
    double target_heading_deg = transform.heading;
    double target_speed_mps = std::hypot(velocity.vx, velocity.vy);
    double target_depth_m = std::max(0.0, -transform.z);
    const bool active = intent && intent->active;
    if (active) {
        target_heading_deg = Math::normalize_heading_deg(intent->cmd_heading_deg);
        target_speed_mps = std::max(0.0, intent->cmd_speed_mps);
        target_depth_m = std::clamp(std::max(0.0, intent->cmd_depth_m), 0.0,
                                    std::max(0.0, sub.max_operating_depth_m));
    }
    if (mobility_kill) target_speed_mps = 0.0;
    const double mobility_speed_cap = std::max(0.0, sub.max_speed_submerged_mps) * mobility_factor;
    target_speed_mps = std::clamp(target_speed_mps, 0.0, mobility_speed_cap);
    const double current_speed_mps = std::hypot(velocity.vx, velocity.vy);
    const double speed_error = target_speed_mps - current_speed_mps;
    const double accel_step = std::max(0.0, sub.max_accel_mps2) * mobility_factor * dt;
    const double decel_step = std::max(0.0, sub.max_decel_mps2) * dt;
    double next_speed_mps = current_speed_mps;
    if (speed_error >= 0.0)
        next_speed_mps += std::min(speed_error, accel_step);
    else
        next_speed_mps += std::max(speed_error, -decel_step);
    double next_heading_deg = transform.heading;
    if (active) {
        const double error_deg = std::remainder(target_heading_deg - next_heading_deg, 360.0);
        const double turn_step = std::max(0.0, sub.max_turn_rate_deg_s) * maneuver_factor * dt;
        const double unwrapped = next_heading_deg + std::clamp(error_deg, -turn_step, turn_step);
        require_finite(error_deg, turn_step, unwrapped);
        next_heading_deg = Math::normalize_heading_deg(unwrapped);
    }
    const double heading_rad = Math::to_radians(next_heading_deg);
    double next_vx = std::sin(heading_rad) * next_speed_mps;
    double next_vy = std::cos(heading_rad) * next_speed_mps;
    const double proposed_x = transform.x + next_vx * dt;
    const double proposed_y = transform.y + next_vy * dt;
    require_finite(current_speed_mps, next_speed_mps, proposed_x, proposed_y);
    const double current_depth_m = std::max(0.0, -transform.z);
    double constrained_target_depth_m = target_depth_m;
    bool allow_horizontal_step = true;
    if (policy) {
        policy->last_requested_depth_m = target_depth_m;
        policy->last_allowed_depth_m = std::max(0.0, sub.max_operating_depth_m);
        policy->last_availability =
            static_cast<std::uint8_t>(IEnvironmentModel::BathymetryAvailability::Unavailable);
        policy->last_source.clear();
        policy->last_status = SubmarineDepthConstraintStatus::Disabled;
        if (policy->enabled) {
            const auto observation =
                environment ? environment->get_bathymetry_along_segment(transform.x, transform.y,
                                                                        proposed_x, proposed_y)
                            : IEnvironmentModel::BathymetrySegmentObservation{};
            const bool valid_policy = std::isfinite(policy->min_keel_clearance_m) &&
                                      policy->min_keel_clearance_m >= 0.0 &&
                                      std::isfinite(policy->hull_reference_to_keel_m) &&
                                      policy->hull_reference_to_keel_m >= 0.0 &&
                                      !policy->horizontal_frame.empty() &&
                                      !policy->vertical_datum.empty();
            const bool valid_observation =
                valid_policy &&
                observation.availability == IEnvironmentModel::BathymetryAvailability::Valid &&
                std::isfinite(observation.minimum_water_depth_m) &&
                observation.minimum_water_depth_m >= 0.0 && !observation.horizontal_frame.empty() &&
                observation.horizontal_frame == policy->horizontal_frame &&
                !observation.vertical_datum.empty() &&
                observation.vertical_datum == policy->vertical_datum &&
                !observation.source.empty() &&
                std::isfinite(observation.water_surface_elevation_m) &&
                observation.water_surface_elevation_m == 0.0 && observation.time_invariant_for_step;
            policy->last_availability = static_cast<std::uint8_t>(observation.availability);
            policy->last_source = observation.source;
            if (!valid_observation) {
                constrained_target_depth_m = current_depth_m;
                policy->last_allowed_depth_m = current_depth_m;
                policy->last_status = valid_policy
                                          ? SubmarineDepthConstraintStatus::UnknownBathymetry
                                          : SubmarineDepthConstraintStatus::InvalidPolicy;
                allow_horizontal_step = false;
            } else {
                const double available_center_depth_m = observation.minimum_water_depth_m -
                                                        policy->hull_reference_to_keel_m -
                                                        std::max(0.0, policy->min_keel_clearance_m);
                const double allowed_depth_m = std::clamp(available_center_depth_m, 0.0,
                                                          std::max(0.0, sub.max_operating_depth_m));
                constrained_target_depth_m = std::min(target_depth_m, allowed_depth_m);
                policy->last_allowed_depth_m = allowed_depth_m;
                const bool hull_fits = available_center_depth_m >= 0.0;
                policy->last_status = !hull_fits || current_depth_m > allowed_depth_m
                                          ? SubmarineDepthConstraintStatus::RejectedTrajectory
                                      : target_depth_m > allowed_depth_m
                                          ? SubmarineDepthConstraintStatus::LimitedBySeabed
                                          : SubmarineDepthConstraintStatus::Allowed;
                allow_horizontal_step = hull_fits && current_depth_m <= allowed_depth_m;
            }
        }
    }
    if (!allow_horizontal_step) next_vx = next_vy = 0.0;
    const double depth_error_m = constrained_target_depth_m - current_depth_m;
    const double depth_step =
        std::clamp(depth_error_m, -std::max(0.0, sub.max_depth_rate_mps) * maneuver_factor * dt,
                   std::max(0.0, sub.max_depth_rate_mps) * maneuver_factor * dt);
    const double next_depth_m =
        std::clamp(current_depth_m + depth_step, 0.0, std::max(0.0, sub.max_operating_depth_m));
    velocity.vx = next_vx;
    velocity.vy = next_vy;
    velocity.vz = -(next_depth_m - current_depth_m) / dt;
    transform.heading = next_heading_deg;
    transform.pitch = std::clamp(velocity.vz * 4.0, -15.0, 15.0);
    transform.roll = 0.0;
    transform.x += velocity.vx * dt;
    transform.y += velocity.vy * dt;
    transform.z = -next_depth_m;
    require_finite(transform.x, transform.y, transform.z, transform.heading, transform.pitch,
                   transform.roll, velocity.vx, velocity.vy, velocity.vz);
}

} // namespace

void require_quiescent(const flecs::world &world) {
    const auto *state = execution(world);
    if (state == nullptr) return;
    if (state->active) throw std::logic_error("submarine_motion publication is active");
    if (state->failed)
        throw std::runtime_error("submarine_motion execution failed: " +
                                 (state->reason.empty() ? "latched owner failure" : state->reason));
}

void reset_execution(flecs::world &world) {
    auto *state = execution(world);
    if (state == nullptr) return;
    require(!state->active, "submarine_motion reset during publication");
    *state = {};
}

} // namespace submarine_motion

void register_submarine_motion_system(flecs::world &ecs) {
    using namespace submarine_motion;
    auto state = std::make_shared<ExecutionState>();
    ecs.system<const SubmarinePlatform>("SubmarineMotion")
        .kind(flecs::OnUpdate)
        .write<Transform>()
        .write<Velocity>()
        .write<SubmarineBathymetryPolicy>()
        .ctx(state.get())
        .run([state](flecs::iter &it) noexcept {
            if (state->failed || state->active) {
                it.fini();
                return;
            }
            state->active = true;
            try {
                std::vector<Candidate> candidates;
                // Drain all locked tables even after allocation/copy failure.
                while (it.next()) {
                    const auto platforms = it.field<const SubmarinePlatform>(0);
                    for (auto i : it) {
                        if (state->failed) continue;
                        try {
                            const auto entity = it.entity(i);
                            const auto *t = entity.get<Transform>();
                            const auto *v = entity.get<Velocity>();
                            require(t && v, "submarine motion requires complete physical state");
                            const auto *p = entity.get<SubmarineBathymetryPolicy>();
                            const auto policy = p ? std::optional(*p) : std::nullopt;
                            const auto *intent = entity.get<NavalCommandIntent>();
                            const auto *damage = entity.get<PlatformDamageState>();
                            candidates.push_back({entity, *t, *v, policy, *t, *v, policy,
                                                  platforms[i],
                                                  intent ? std::optional(*intent) : std::nullopt,
                                                  damage ? damage->mobility_capability : 1.0,
                                                  damage ? damage->mobility_kill : false});
                        } catch (const std::exception &error) {
                            state->fail(error.what());
                        } catch (...) {
                            state->fail("unknown submarine candidate allocation failure");
                        }
                    }
                }
                if (!state->failed) {
                    const double dt = physics_runtime::resolve_entity_dt(it.delta_time());
                    const auto *ref = it.world().get<EnvironmentModelRef>();
                    auto *environment = ref ? ref->model : nullptr;
                    for (auto &candidate : candidates)
                        compute(candidate, environment, dt);
                    for (auto &c : candidates) {
                        require(c.entity.is_alive(), "submarine source retired during sampling");
                        c.target_transform = c.entity.get_mut<Transform>();
                        c.target_velocity = c.entity.get_mut<Velocity>();
                        c.target_policy = c.entity.get_mut<SubmarineBathymetryPolicy>();
                        require(c.target_transform && c.target_velocity &&
                                    c.entity.has<SubmarinePlatform>(),
                                "submarine publication target is missing");
                        require(values(*c.target_transform) == values(c.source_transform) &&
                                    values(*c.target_velocity) == values(c.source_velocity) &&
                                    bool(c.target_policy) == c.source_policy.has_value() &&
                                    (!c.target_policy ||
                                     same_policy(*c.target_policy, *c.source_policy)),
                                "submarine published source changed during sampling");
                    }
                    // Sole publication barrier: scalar copies and noexcept string
                    // swap only. No allocation, query, callback or structural write.
                    for (auto &c : candidates) {
                        *c.target_transform = c.transform;
                        *c.target_velocity = c.velocity;
                        if (c.target_policy) {
                            c.target_policy->last_status = c.policy->last_status;
                            c.target_policy->last_requested_depth_m =
                                c.policy->last_requested_depth_m;
                            c.target_policy->last_allowed_depth_m = c.policy->last_allowed_depth_m;
                            c.target_policy->last_availability = c.policy->last_availability;
                            c.target_policy->last_source.swap(c.policy->last_source);
                        }
                    }
                }
            } catch (const std::exception &error) {
                state->fail(error.what());
            } catch (...) {
                state->fail("unknown submarine motion failure");
            }
            state->active = false;
        });
}
