#pragma once

#include <flecs.h>
#include "components/command/command_link.h"
#include "components/command/command_link_qos.h"
#include "components/command/common/mission_command_control_state.h"
#include "components/command/legacy_command_bridge.h"
#include "components/command/mission_command.h"
#include "components/basic/common.h"
#include "core/interfaces/environment_model.h"
#include "systems/systems/comm_link_quality.h"

namespace {
inline bool command_link_delivery_admitted(flecs::world world, flecs::entity receiver,
                                           const CommandLink &link, double current_time) {
    if (!link.enable_terrain_los && !link.enable_jamming_sinr) {
        return true;
    }
    const Transform *receiver_t = receiver.get<Transform>();
    if (!receiver_t) {
        return true;
    }
    Transform sender_t = *receiver_t;
    if (link.sender_entity_id != 0) {
        const flecs::entity sender = world.entity(link.sender_entity_id);
        if (sender.is_alive()) {
            if (const Transform *st = sender.get<Transform>()) {
                sender_t = *st;
            }
        }
    }
    const EnvironmentModelRef *env_ref = world.get<EnvironmentModelRef>();
    IEnvironmentModel *env = env_ref ? env_ref->model : nullptr;
    const auto jammers = link.enable_jamming_sinr
                             ? comm_link_quality::collect_active_comm_jammers(world, current_time)
                             : std::vector<comm_link_quality::ActiveCommJammer>{};
    return comm_link_quality::link_passes_los_and_sinr(
        sender_t, *receiver_t, receiver.get<Alliance>(), link.enable_terrain_los,
        link.enable_jamming_sinr, link.tx_power_watts, link.sinr_threshold_db,
        link.receiver_noise_floor_watts, jammers, env);
}

// Compatibility bridge seam for deferred delivery of quarantined action DTOs.
inline void deliver_pending_action_command(flecs::entity entity, ActionCommand &cmd,
                                           PendingActionCommand &pending, const CommandLink &link,
                                           double current_time) {
    if (!pending.active) return;
    if (current_time < pending.deliver_time) return;
    if (!command_link_delivery_admitted(entity.world(), entity, link, current_time)) {
        pending.active = false;
        return;
    }
    cmd = pending.command;
    cmd.active = true;
    refresh_optional_pending_action_typed_air_control_bridge(entity, pending);
    pending.active = false;
}

inline void deliver_pending_movement_command(flecs::entity entity,
                                             MissionCommandControlState &state,
                                             MovementCommand *cmd, LaggedCommand *lagged,
                                             PendingMovementCommand &pending,
                                             const CommandLink &link, double current_time) {
    if (!pending.active) return;
    if (current_time < pending.deliver_time) return;
    if (!command_link_delivery_admitted(entity.world(), entity, link, current_time)) {
        pending.active = false;
        return;
    }

    const MissionCommandControlState &delivered = pending.typed_command.control_state;

    set_mission_command_control_target(state, delivered.target_heading_deg,
                                       delivered.target_speed_mps, delivered.target_altitude_m,
                                       delivered.active);

    if (!state.lagged_active) {
        set_mission_command_control_lagged(state, delivered.target_heading_deg,
                                           delivered.target_speed_mps, delivered.target_altitude_m,
                                           delivered.active);
    }

    refresh_optional_compatibility_autopilot_movement_command_from_control_state(cmd, state);
    refresh_optional_compatibility_lagged_command_mirror_from_control_state(lagged, state);
    refresh_pending_movement_command_diagnostics_shell(pending);
    pending.active = false;
}
} // namespace

inline void register_command_link_system(flecs::world &ecs) {
    ecs.system<MissionCommandControlState, MovementCommand, LaggedCommand, PendingMovementCommand,
               const CommandLink>("CommandLinkMovement")
        .term_at(1)
        .optional()
        .term_at(2)
        .optional()
        .kind(flecs::OnUpdate)
        .run([](flecs::iter &it) {
            while (it.next()) {
                auto state = it.field<MissionCommandControlState>(0);
                auto pending = it.field<PendingMovementCommand>(3);
                auto link = it.field<const CommandLink>(4);
                const ecs_world_info_t *info = ecs_get_world_info(it.world().c_ptr());
                double current_time = info ? (double)info->world_time_total : 0.0;
                MovementCommand *movement_mirror =
                    it.is_set(1) ? &it.field_at<MovementCommand>(1, 0) : nullptr;
                LaggedCommand *lagged_mirror =
                    it.is_set(2) ? &it.field_at<LaggedCommand>(2, 0) : nullptr;

                for (auto i : it) {
                    deliver_pending_movement_command(
                        it.entity(i), state[i], movement_mirror ? &movement_mirror[i] : nullptr,
                        lagged_mirror ? &lagged_mirror[i] : nullptr, pending[i], link[i],
                        current_time);
                }
            }
        });

    ecs.system<ActionCommand, PendingActionCommand, const CommandLink>("CommandLinkAction")
        .kind(flecs::OnUpdate)
        .run([](flecs::iter &it) {
            while (it.next()) {
                auto cmd = it.field<ActionCommand>(0);
                auto pending = it.field<PendingActionCommand>(1);
                auto link = it.field<const CommandLink>(2);
                const ecs_world_info_t *info = ecs_get_world_info(it.world().c_ptr());
                double current_time = info ? (double)info->world_time_total : 0.0;

                for (auto i : it) {
                    deliver_pending_action_command(it.entity(i), cmd[i], pending[i], link[i],
                                                   current_time);
                }
            }
        });

    ecs.system<MissionCommand, PendingMissionCommand, MissionCommandPendingQueue,
               const CommandLink>("CommandLinkMission")
        .kind(flecs::OnUpdate)
        .run([](flecs::iter &it) {
            while (it.next()) {
                auto cmd = it.field<MissionCommand>(0);
                auto pending = it.field<PendingMissionCommand>(1);
                auto queue = it.field<MissionCommandPendingQueue>(2);
                auto link = it.field<const CommandLink>(3);
                const ecs_world_info_t *info = ecs_get_world_info(it.world().c_ptr());
                double current_time = info ? (double)info->world_time_total : 0.0;

                for (auto i : it) {
                    if (!pending[i].active || current_time < pending[i].deliver_time) {
                        continue;
                    }
                    if (!command_link_delivery_admitted(it.world(), it.entity(i), link[i],
                                                        current_time)) {
                        if (!promote_next_pending_mission_command(pending[i], queue[i])) {
                            pending[i].active = false;
                        }
                        continue;
                    }

                    cmd[i] = pending[i].command;
                    cmd[i].active = true;
                    cmd[i].weapon_release_consumed = false;
                    const KeyEntity *key = it.entity(i).get<KeyEntity>();
                    if (key && (key->type == UnitType::Ship || key->type == UnitType::Submarine)) {
                        set_mission_command_naval_projection(it.entity(i), cmd[i], cmd[i]);
                    }

                    if (!promote_next_pending_mission_command(pending[i], queue[i])) {
                        pending[i].active = false;
                    }
                }
            }
        });
}
