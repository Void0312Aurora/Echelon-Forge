#pragma once

#include <flecs.h>

#include <array>
#include <cstdint>

#include "components/basic/common.h"
#include "components/combat/common/damage_common.h"
#include "components/combat/common/weapon_common.h"
#include "components/combat/health.h"
#include "core/interfaces/engagement_event_recorder.h"

double damage_rand_uniform01(std::uint64_t &state);

void sync_platform_damage_loss_state(Health &health, PlatformDamageState &damage,
                                     bool force_lost = false);

bool engagement_damage_snapshot_changed(const EngagementDamageStateSnapshot &before,
                                        const EngagementDamageStateSnapshot &after);

std::array<double, 3> damage_local_body_point_to_world(const Transform &target_transform,
                                                       double local_forward_m, double local_right_m,
                                                       double local_up_m);

double damage_segment_hitbox_fraction(const std::array<double, 3> &start,
                                      const std::array<double, 3> &finish, const Hitbox &box,
                                      double tolerance);

void damage_record_proximity_min_point(Missile &missile, const Transform &target_transform,
                                       const Transform &missile_transform, double current_time,
                                       double distance_m);

void damage_store_proximity_sample(Missile &missile, const Transform &target_transform,
                                   const Transform &missile_transform, double current_time,
                                   double distance_m);

bool damage_record_proximity_segment_min_point(Missile &missile, const Transform &target_transform,
                                               const Transform &missile_transform,
                                               double current_time, double current_distance_m);

void register_damage_system_common(flecs::world &ecs);
