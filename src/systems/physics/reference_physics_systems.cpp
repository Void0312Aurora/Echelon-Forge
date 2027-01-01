#include "systems/physics/reference_physics_systems.h"

#include "components/basic/common.h"
#include "core/interfaces/environment_model.h"

#include <cmath>
#include <limits>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace runtime::mechanisms::reference_physics {
namespace {

bool finite(const Vec3 &value) {
    return std::isfinite(value.x) && std::isfinite(value.y) && std::isfinite(value.z);
}

bool same(const Vec3 &a, const Vec3 &b) {
    return a.x == b.x && a.y == b.y && a.z == b.z;
}

double window_time(flecs::world &world) {
    const auto *info = ecs_get_world_info(world.c_ptr());
    if (info == nullptr || !std::isfinite(info->world_time_total))
        throw std::runtime_error("reference publication requires a finite native window");
    return info->world_time_total;
}

void record_failure(FailureState &failure, std::uint64_t entity_id, const char *stage,
                    const char *reason) noexcept {
    if (failure.failed) return;
    failure.failed = true;
    failure.failed_entity_id = entity_id;
    try {
        failure.reason = std::string(stage) + ": " + reason;
    } catch (...) {
        // The scalar latch is authoritative even when recording a bad_alloc
        // cannot allocate diagnostic text. Never rethrow through Flecs C code.
        failure.reason.clear();
    }
}

template <typename Function>
void entity_stage(FailureState &failure, flecs::entity entity, const char *stage,
                  Function &&function) noexcept {
    if (failure.failed) {
        return;
    }
    try {
        function();
    } catch (const std::exception &error) {
        record_failure(failure, entity.id(), stage, error.what());
    } catch (...) {
        record_failure(failure, entity.id(), stage, "unknown exception");
    }
}

template <typename Function>
auto stage_callback(flecs::world &world, const char *stage, Function &&function) {
    const auto failure_id = world.id<FailureState>();
    return [stage, failure_id,
            callback = std::forward<Function>(function)](flecs::iter &it) noexcept {
        // The singleton is installed before callbacks are registered. Resolve
        // its existing storage through the C API without allocating a world or
        // looking up/registering a C++ component type on an exception path.
        auto *failure =
            static_cast<FailureState *>(ecs_get_mut_id(it.c_ptr()->world, failure_id, failure_id));
        if (failure == nullptr || failure->failed) {
            return;
        }
        // Fence query construction/iteration as well as expected child errors.
        try {
            callback(it, *failure);
        } catch (const std::exception &error) {
            record_failure(*failure, 0, stage, error.what());
        } catch (...) {
            record_failure(*failure, 0, stage, "unknown exception");
        }
    };
}

void require(bool condition, const char *reason) {
    if (!condition) {
        throw std::runtime_error(reason);
    }
}

flecs::entity phase(flecs::world &world, const char *name, const char *previous_name = nullptr) {
    auto result = world.entity(name).add(flecs::Phase);
    result.depends_on(previous_name == nullptr ? world.entity(flecs::PostUpdate)
                                               : world.entity(previous_name));
    return result;
}

IEnvironmentModel &environment(flecs::world &world) {
    const auto *reference = world.get<EnvironmentModelRef>();
    require(reference != nullptr && reference->model != nullptr,
            "reference physics requires the native environment service");
    return *reference->model;
}

void validate_time_and_index(double dt, std::uint64_t index) {
    require(std::isfinite(dt) && dt > 0.0, "dt_seconds must be finite and positive");
    require(index != std::numeric_limits<std::uint64_t>::max(), "publication index exhausted");
}

void validate_thermal(const ThermalModel &model, const ThermalState &state, double dt) {
    validate_time_and_index(dt, state.publication_index);
    require(state.publication_index == 0
                ? !state.last_publication_interval_seconds.has_value()
                : state.last_publication_interval_seconds.has_value() &&
                      std::isfinite(*state.last_publication_interval_seconds) &&
                      *state.last_publication_interval_seconds > 0.0,
            "thermal published interval is inconsistent with its version");
    require(std::isfinite(model.conductance_w_per_k) && model.conductance_w_per_k >= 0.0,
            "thermal conductance must be finite and nonnegative");
    require(std::isfinite(model.thermal_capacity_j_per_k) && model.thermal_capacity_j_per_k > 0.0,
            "thermal capacity must be finite and positive");
    require(std::isfinite(model.initial_temperature_k) && model.initial_temperature_k >= 0.0,
            "thermal initializer must be finite Kelvin");
    require(std::isfinite(model.heater_power_w) && model.heater_power_w >= 0.0,
            "heater power must be finite and nonnegative");
    require(std::isfinite(state.temperature_k) && state.temperature_k >= 0.0,
            "previous temperature must be finite Kelvin");
    const double coefficient = dt * model.conductance_w_per_k / model.thermal_capacity_j_per_k;
    require(std::isfinite(coefficient) && coefficient <= 1.0,
            "thermal explicit-Euler step exceeds the bounded passive stability contract");
}

// The temperature owner publishes a single candidate for the actual current
// fixed-step window. The source is the committed scalar state, not scratch or
// a competing writer's value under the same publication index. Re-check
// both the window and source at every dependent stage, including publication.
void validate_thermal_source(const ThermalState &state, const ThermalWorkspace &pending,
                             double current_dt_seconds) {
    require(pending.sample_ready && pending.dt_seconds == current_dt_seconds,
            "thermal candidate interval does not match this publication window");
    require(pending.previous_publication_index == state.publication_index &&
                pending.previous_temperature_k == state.temperature_k &&
                pending.previous_publication_interval_seconds ==
                    state.last_publication_interval_seconds,
            "thermal committed state changed after sampling");
}

void validate_thermal_binding(flecs::entity entity, const ThermalModel &model,
                              const ThermalWorkspace &pending, double now) {
    const auto *placement = entity.get<Transform>();
    require(model == pending.source_model,
            "thermal configuration or runtime binding changed after sampling");
    require(placement && same({placement->x, placement->y, placement->z}, pending.source_position),
            "thermal sample position changed after sampling");
    require(pending.window_time_s == now,
            "thermal candidate belongs to a different native publication window");
}

void validate_motion(const MotionModel &model, const MotionState &state, double dt) {
    validate_time_and_index(dt, state.publication_index);
    require(std::isfinite(model.drag_coefficient_kg_per_s) &&
                model.drag_coefficient_kg_per_s >= 0.0,
            "linear drag coefficient must be finite and nonnegative");
    require(std::isfinite(model.mass_kg) && model.mass_kg > 0.0,
            "motion mass must be finite and positive");
    require(finite(state.position) && finite(state.velocity),
            "previous motion state must be finite local ENU");
    const double coefficient = dt * model.drag_coefficient_kg_per_s / model.mass_kg;
    require(std::isfinite(coefficient) && coefficient <= 1.0,
            "linear drag step exceeds the bounded nonoscillating stability contract");
}

void validate_thermal_candidate(flecs::entity entity, double current_dt_seconds, double now) {
    const auto *model = entity.get<ThermalModel>();
    const auto *state = entity.get<ThermalState>();
    const auto *pending = entity.get<ThermalWorkspace>();
    require(model != nullptr && state != nullptr && pending != nullptr,
            "thermal entity is missing its owned state/workspace");
    require(pending->sample_ready && pending->flow_ready && pending->candidate_ready,
            "thermal candidate is not ready for publication");
    validate_thermal(*model, *state, current_dt_seconds);
    validate_thermal_source(*state, *pending, current_dt_seconds);
    validate_thermal_binding(entity, *model, *pending, now);
    require(std::isfinite(pending->candidate_temperature_k) &&
                pending->candidate_temperature_k >= 0.0,
            "thermal candidate must be finite Kelvin");
}

void validate_motion_source(flecs::entity entity, const MotionModel &model,
                            const MotionState &state, const MotionWorkspace &pending, double dt,
                            double now) {
    require(pending.sample_ready && pending.dt_seconds == dt && pending.window_time_s == now,
            "motion candidate interval does not match this publication window");
    require(model == pending.source_model,
            "motion configuration or runtime binding changed after sampling");
    require(pending.previous_publication_index == state.publication_index &&
                same(pending.previous_position, state.position) &&
                same(pending.previous_velocity, state.velocity),
            "motion committed state changed after sampling");
    const auto *placement = entity.get<Transform>();
    const auto *velocity = entity.get<Velocity>();
    require(placement && velocity &&
                same({placement->x, placement->y, placement->z}, pending.source_position) &&
                same({velocity->vx, velocity->vy, velocity->vz}, pending.source_velocity),
            "motion published projection changed after sampling");
}

void validate_motion_candidate(flecs::entity entity, double dt, double now) {
    const auto *model = entity.get<MotionModel>();
    const auto *state = entity.get<MotionState>();
    const auto *pending = entity.get<MotionWorkspace>();
    require(model != nullptr && state != nullptr && pending != nullptr,
            "motion entity is missing its owned state/workspace");
    require(pending->sample_ready && pending->force_ready && pending->candidate_ready,
            "motion candidate is not ready for publication");
    validate_motion(*model, *state, dt);
    validate_motion_source(entity, *model, *state, *pending, dt, now);
    require(finite(pending->candidate_position) && finite(pending->candidate_velocity),
            "motion candidate must be finite local ENU");
    require(entity.has<Transform>() && entity.has<Velocity>(),
            "motion publication requires existing Transform and Velocity projections");
}

} // namespace

void register_sample_environment(flecs::world &ecs) {
    if (ecs.get<FailureState>() == nullptr) {
        ecs.set<FailureState>({});
    }
    const auto sample_phase = phase(ecs, "ReferencePhysicsSampleEnvironmentPhase");
    ecs.system<>("EFReferenceSampleEnvironment")
        .kind(sample_phase)
        .immediate()
        .run(stage_callback(ecs, "sample_environment", [](flecs::iter &it, FailureState &failure) {
            auto world = it.world();
            if (failure.failed) {
                return;
            }
            const double dt = it.delta_time();
            const double now = window_time(world);
            require(!failure.last_publication_time_s || now > *failure.last_publication_time_s,
                    "reference publication window was already committed or moved backwards");
            require(!failure.window_open, "reference publication window is already open");
            failure.window_open = true;
            world.each([&](flecs::entity entity, const ThermalModel &model) {
                entity_stage(failure, entity, "sample_temperature", [&] {
                    auto *pending = entity.get_mut<ThermalWorkspace>();
                    const auto *state = entity.get<ThermalState>();
                    const auto *placement = entity.get<Transform>();
                    require(pending != nullptr && state != nullptr && placement != nullptr,
                            "thermal model requires state/workspace/spawn placement");
                    require(!entity.has<MotionModel>(),
                            "entity has ambiguous thermal/motion ownership");
                    *pending = {};
                    validate_thermal(model, *state, dt);
                    pending->dt_seconds = dt;
                    pending->window_time_s = now;
                    pending->source_model = model;
                    pending->source_position = {placement->x, placement->y, placement->z};
                    pending->previous_publication_index = state->publication_index;
                    pending->previous_temperature_k = state->temperature_k;
                    pending->previous_publication_interval_seconds =
                        state->last_publication_interval_seconds;
                    require(finite({placement->x, placement->y, placement->z}),
                            "thermal environment sampling position must be finite local ENU");
                    const auto atmosphere = environment(world).get_atmosphere_at(
                        placement->x, placement->y, placement->z);
                    require(std::isfinite(atmosphere.temperature) && atmosphere.temperature >= 0.0,
                            "ambient temperature must be fresh finite Kelvin");
                    pending->ambient_temperature_k = atmosphere.temperature;
                    pending->sample_ready = true;
                    validate_thermal_source(*state, *pending, dt);
                    validate_thermal_binding(entity, model, *pending, now);
                });
            });
            world.each([&](flecs::entity entity, const MotionModel &model) {
                entity_stage(failure, entity, "sample_wind", [&] {
                    auto *pending = entity.get_mut<MotionWorkspace>();
                    const auto *state = entity.get<MotionState>();
                    const auto *placement = entity.get<Transform>();
                    require(pending != nullptr && state != nullptr && placement != nullptr &&
                                entity.has<Velocity>(),
                            "motion model requires state/workspace/spawn projections");
                    require(!entity.has<ThermalModel>(),
                            "entity has ambiguous motion/thermal ownership");
                    *pending = {};
                    validate_motion(model, *state, dt);
                    pending->dt_seconds = dt;
                    pending->window_time_s = now;
                    pending->source_model = model;
                    pending->previous_position = state->position;
                    pending->previous_velocity = state->velocity;
                    pending->source_position = {placement->x, placement->y, placement->z};
                    const auto *velocity = entity.get<Velocity>();
                    pending->source_velocity = {velocity->vx, velocity->vy, velocity->vz};
                    pending->previous_publication_index = state->publication_index;
                    require(finite({placement->x, placement->y, placement->z}),
                            "wind sampling position must be finite local ENU");
                    const auto atmosphere = environment(world).get_atmosphere_at(
                        placement->x, placement->y, placement->z);
                    require(finite(atmosphere.wind_velocity),
                            "wind must be fresh finite local ENU m/s");
                    pending->wind_velocity_mps = atmosphere.wind_velocity;
                    pending->sample_ready = true;
                    validate_motion_source(entity, model, *state, *pending, dt, now);
                });
            });
        }));
}

void register_thermal_flow(flecs::world &ecs) {
    const auto flow_phase =
        phase(ecs, "ReferencePhysicsThermalFlowPhase", "ReferencePhysicsSampleEnvironmentPhase");
    ecs.system<>("EFReferenceThermalFlow")
        .kind(flow_phase)
        .immediate()
        .run(stage_callback(ecs, "wall_heat_flow", [](flecs::iter &it, FailureState &failure) {
            auto world = it.world();
            world.each([&](flecs::entity entity, const ThermalModel &model) {
                entity_stage(failure, entity, "wall_heat_flow", [&] {
                    auto *pending = entity.get_mut<ThermalWorkspace>();
                    const auto *state = entity.get<ThermalState>();
                    require(pending != nullptr && state != nullptr && pending->sample_ready,
                            "thermal flow requires this step's sample");
                    validate_thermal_source(*state, *pending, it.delta_time());
                    validate_thermal_binding(entity, model, *pending, window_time(world));
                    require(!pending->flow_ready && !pending->candidate_ready,
                            "thermal flow has a competing candidate in this window");
                    pending->wall_heat_flow_w =
                        model.conductance_w_per_k *
                        (pending->ambient_temperature_k - state->temperature_k);
                    require(std::isfinite(pending->wall_heat_flow_w),
                            "wall heat flow must be finite watts");
                    pending->flow_ready = true;
                });
            });
        }));
}

void register_thermal_integrate(flecs::world &ecs) {
    const auto integrate_phase =
        phase(ecs, "ReferencePhysicsThermalIntegratePhase", "ReferencePhysicsThermalFlowPhase");
    ecs.system<>("EFReferenceThermalIntegrate")
        .kind(integrate_phase)
        .immediate()
        .run(stage_callback(ecs, "thermal_integrate", [](flecs::iter &it, FailureState &failure) {
            auto world = it.world();
            world.each([&](flecs::entity entity, const ThermalModel &model) {
                entity_stage(failure, entity, "thermal_integrate", [&] {
                    auto *pending = entity.get_mut<ThermalWorkspace>();
                    const auto *state = entity.get<ThermalState>();
                    require(pending != nullptr && state != nullptr && pending->flow_ready,
                            "thermal integration requires this step's flow");
                    validate_thermal_source(*state, *pending, it.delta_time());
                    validate_thermal_binding(entity, model, *pending, window_time(world));
                    require(!pending->candidate_ready,
                            "thermal integration has a competing candidate in this window");
                    pending->candidate_temperature_k =
                        state->temperature_k +
                        pending->dt_seconds * (pending->wall_heat_flow_w + model.heater_power_w) /
                            model.thermal_capacity_j_per_k;
                    require(std::isfinite(pending->candidate_temperature_k) &&
                                pending->candidate_temperature_k >= 0.0,
                            "thermal integration produced an invalid candidate");
                    pending->candidate_ready = true;
                });
            });
        }));
}

void register_motion_force(flecs::world &ecs) {
    const auto force_phase =
        phase(ecs, "ReferencePhysicsMotionForcePhase", "ReferencePhysicsThermalIntegratePhase");
    ecs.system<>("EFReferenceMotionForce")
        .kind(force_phase)
        .immediate()
        .run(stage_callback(ecs, "linear_drag_force", [](flecs::iter &it, FailureState &failure) {
            auto world = it.world();
            world.each([&](flecs::entity entity, const MotionModel &model) {
                entity_stage(failure, entity, "linear_drag_force", [&] {
                    auto *pending = entity.get_mut<MotionWorkspace>();
                    const auto *state = entity.get<MotionState>();
                    require(pending != nullptr && state != nullptr && pending->sample_ready,
                            "linear drag requires this step's wind sample");
                    validate_motion_source(entity, model, *state, *pending, it.delta_time(),
                                           window_time(world));
                    require(!pending->force_ready && !pending->candidate_ready,
                            "motion force has a competing candidate in this window");
                    pending->force_n = {
                        -model.drag_coefficient_kg_per_s *
                            (state->velocity.x - pending->wind_velocity_mps.x),
                        -model.drag_coefficient_kg_per_s *
                            (state->velocity.y - pending->wind_velocity_mps.y),
                        -model.drag_coefficient_kg_per_s *
                            (state->velocity.z - pending->wind_velocity_mps.z),
                    };
                    require(finite(pending->force_n), "linear drag force must be finite newtons");
                    pending->force_ready = true;
                });
            });
        }));
}

void register_motion_integrate(flecs::world &ecs) {
    const auto integrate_phase =
        phase(ecs, "ReferencePhysicsMotionIntegratePhase", "ReferencePhysicsMotionForcePhase");
    ecs.system<>("EFReferenceMotionIntegrate")
        .kind(integrate_phase)
        .immediate()
        .run(stage_callback(ecs, "motion_integrate", [](flecs::iter &it, FailureState &failure) {
            auto world = it.world();
            world.each([&](flecs::entity entity, const MotionModel &model) {
                entity_stage(failure, entity, "motion_integrate", [&] {
                    auto *pending = entity.get_mut<MotionWorkspace>();
                    const auto *state = entity.get<MotionState>();
                    require(pending != nullptr && state != nullptr && pending->force_ready,
                            "motion integration requires this step's force");
                    validate_motion_source(entity, model, *state, *pending, it.delta_time(),
                                           window_time(world));
                    require(!pending->candidate_ready,
                            "motion integration has a competing candidate in this window");
                    const double scale = pending->dt_seconds / model.mass_kg;
                    pending->candidate_velocity = {
                        state->velocity.x + scale * pending->force_n.x,
                        state->velocity.y + scale * pending->force_n.y,
                        state->velocity.z + scale * pending->force_n.z,
                    };
                    pending->candidate_position = {
                        state->position.x + pending->dt_seconds * pending->candidate_velocity.x,
                        state->position.y + pending->dt_seconds * pending->candidate_velocity.y,
                        state->position.z + pending->dt_seconds * pending->candidate_velocity.z,
                    };
                    require(finite(pending->candidate_velocity) &&
                                finite(pending->candidate_position),
                            "motion integration produced an invalid candidate");
                    pending->candidate_ready = true;
                });
            });
        }));
}

void register_publish(flecs::world &ecs) {
    const auto publish_phase =
        phase(ecs, "ReferencePhysicsPublishPhase", "ReferencePhysicsMotionIntegratePhase");
    ecs.system<>("EFReferencePublish")
        .kind(publish_phase)
        .immediate()
        .run(stage_callback(ecs, "publish", [](flecs::iter &it, FailureState &failure) {
            auto world = it.world();
            if (failure.failed) {
                return;
            }
            // Complete both validation passes before committing even the first
            // entity. An invalid second room/motion leaves every published version
            // unchanged; scratch is allowed to contain uncommitted candidates.
            // This barrier covers this reference package only, not arbitrary
            // default callbacks, later OnStore work, or the whole world setup.
            struct ThermalCommit {
                ThermalState *state;
                const ThermalWorkspace *pending;
            };
            struct MotionCommit {
                MotionState *state;
                const MotionWorkspace *pending;
                Transform *placement;
                Velocity *velocity;
            };
            std::vector<ThermalCommit> thermal_commits;
            std::vector<MotionCommit> motion_commits;
            const double now = window_time(world);
            require(!failure.last_publication_time_s || now > *failure.last_publication_time_s,
                    "reference publication window was already committed or moved backwards");
            require(failure.window_open, "reference publication requires a prepared window");
            world.each([&](flecs::entity entity, const ThermalModel &) {
                entity_stage(failure, entity, "publish_temperature", [&] {
                    validate_thermal_candidate(entity, it.delta_time(), now);
                    thermal_commits.push_back(
                        {entity.get_mut<ThermalState>(), entity.get<ThermalWorkspace>()});
                });
            });
            world.each([&](flecs::entity entity, const MotionModel &) {
                entity_stage(failure, entity, "publish_motion", [&] {
                    validate_motion_candidate(entity, it.delta_time(), now);
                    motion_commits.push_back(
                        {entity.get_mut<MotionState>(), entity.get<MotionWorkspace>(),
                         entity.get_mut<Transform>(), entity.get_mut<Velocity>()});
                });
            });
            if (failure.failed) {
                return;
            }
            // No queries, allocation, structural ECS mutation or child calls
            // after this point: committing existing scalar/Vec3 fields is the
            // only work left, so a later entity cannot raise a validation fault.
            for (const auto &commit : thermal_commits) {
                commit.state->temperature_k = commit.pending->candidate_temperature_k;
                ++commit.state->publication_index;
                commit.state->last_publication_interval_seconds = commit.pending->dt_seconds;
            }
            for (const auto &commit : motion_commits) {
                commit.state->position = commit.pending->candidate_position;
                commit.state->velocity = commit.pending->candidate_velocity;
                ++commit.state->publication_index;
                commit.placement->x = commit.state->position.x;
                commit.placement->y = commit.state->position.y;
                commit.placement->z = commit.state->position.z;
                commit.velocity->vx = commit.state->velocity.x;
                commit.velocity->vy = commit.state->velocity.y;
                commit.velocity->vz = commit.state->velocity.z;
            }
            failure.last_publication_time_s = now;
            failure.window_open = false;
        }));
}

} // namespace runtime::mechanisms::reference_physics
