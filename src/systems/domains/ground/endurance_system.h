#pragma once

#include <algorithm>
#include <cmath>
#include <flecs.h>

#include "components/domains/ground/command/mission_command_ground.h"
#include "components/domains/ground/ground_capabilities.h"
#include "components/domains/ground/physiology/endurance_ground.h"
#include "systems/domains/ground/endurance_effects.h"

inline void register_ground_infantry_endurance_prepare_system(flecs::world &ecs) {
    ecs.system<const GroundInfantryEnduranceProfile, GroundInfantryEnduranceState,
               const GroundInfantryCapability>("GroundInfantryEndurancePrepare")
        .kind(flecs::OnUpdate)
        .run([](flecs::iter &it) {
            while (it.next()) {
                const auto profile = it.field<const GroundInfantryEnduranceProfile>(0);
                auto state = it.field<GroundInfantryEnduranceState>(1);
                for (auto i : it) {
                    state[i].effective_speed_scale =
                        ground_infantry_endurance_detail::effective_speed_scale(profile[i],
                                                                                state[i]);
                    state[i].exhausted = ground_infantry_endurance_detail::stamina_fraction(
                                             profile[i], state[i]) <= 0.0;
                }
            }
        });
}

inline void register_ground_infantry_endurance_commit_system(flecs::world &ecs) {
    ecs.system<const GroundInfantryEnduranceProfile, GroundInfantryEnduranceState,
               const GroundInfantryWorkSample, const MissionCommand,
               const GroundInfantryCapability>("GroundInfantryEnduranceCommit")
        .kind(flecs::OnUpdate)
        .run([](flecs::iter &it) {
            const double dt =
                ground_infantry_endurance_detail::bounded_dt(static_cast<double>(it.delta_time()));
            while (it.next()) {
                const auto profile = it.field<const GroundInfantryEnduranceProfile>(0);
                auto state = it.field<GroundInfantryEnduranceState>(1);
                const auto sample = it.field<const GroundInfantryWorkSample>(2);
                const auto command = it.field<const MissionCommand>(3);
                for (auto i : it) {
                    const double movement_cost =
                        sample[i].moved_distance_m *
                        ground_infantry_endurance_detail::finite_nonnegative(
                            profile[i].movement_cost_units_per_m) *
                        ground_infantry_endurance_detail::finite_nonnegative(
                            sample[i].terrain_effort_multiplier);
                    const GroundStance stance = static_cast<GroundStance>(sample[i].stance_code);
                    const auto ground_task =
                        mission_command_ground_static_task_directive(command[i]);
                    const bool active_task = command[i].active && ground_task.ground_task_mode !=
                                                                      GroundTaskMode::Unspecified;
                    const double posture_cost =
                        active_task && dt > 0.0
                            ? ground_infantry_endurance_detail::stance_cost_units_per_s(profile[i],
                                                                                        stance) *
                                  dt
                            : 0.0;
                    const double total_work = ground_infantry_endurance_detail::finite_nonnegative(
                        movement_cost + posture_cost);

                    if (total_work > 0.0) {
                        state[i].stamina_units = std::max(0.0, state[i].stamina_units - total_work);
                        state[i].recovery_timer_s = 0.0;
                    } else if (dt > 0.0) {
                        state[i].recovery_timer_s += dt;
                        const double recovery_delay =
                            ground_infantry_endurance_detail::finite_nonnegative(
                                profile[i].recovery_delay_s);
                        if (state[i].recovery_timer_s > recovery_delay) {
                            const double recovery_dt = state[i].recovery_timer_s - recovery_delay;
                            state[i].stamina_units =
                                std::min(ground_infantry_endurance_detail::finite_nonnegative(
                                             profile[i].max_stamina_units),
                                         state[i].stamina_units +
                                             ground_infantry_endurance_detail::finite_nonnegative(
                                                 profile[i].recovery_rate_units_per_s) *
                                                 recovery_dt);
                            state[i].recovery_timer_s = recovery_delay;
                        }
                    }

                    state[i].work_rate_units_per_s = dt > 0.0 ? total_work / dt : 0.0;
                    state[i].stamina_units =
                        std::clamp(state[i].stamina_units, 0.0,
                                   ground_infantry_endurance_detail::finite_nonnegative(
                                       profile[i].max_stamina_units));
                    state[i].exhausted = ground_infantry_endurance_detail::stamina_fraction(
                                             profile[i], state[i]) <= 0.0;
                }
            }
        });
}
