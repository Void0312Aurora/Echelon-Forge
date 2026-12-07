#pragma once

#include <algorithm>
#include <cmath>
#include <vector>
#include <flecs.h>
#include <spdlog/spdlog.h>
#include "components/basic/common.h"
#include "components/domains/air/command/control_input_resolution.h"
#include "components/command/legacy_command_bridge.h"
#include "components/command/pilot_action.h"
#include "components/physics/dynamics.h"
#include "components/physics/propulsion_readouts.h"
#include "components/systems/logistics.h"

namespace logistics_runtime {
// A base hose connection is local in height as well as inside the node's 3D
// service radius. Missing/Unknown affiliation never grants base service;
// explicitly matching Neutral affiliations may service one another.
constexpr double kBaseRefuelMaxVerticalSeparationM = 10.0;

inline bool base_refuel_connection_valid(flecs::entity unit, flecs::entity provider,
                                         const Transform &position, double speed) {
    if (!provider.is_alive() || provider == unit || !(speed <= 10.0)) {
        return false;
    }
    const auto *node = provider.get<LogisticsNode>();
    const auto *base_position = provider.get<Transform>();
    const auto *unit_side = unit.get<Alliance>();
    const auto *base_side = provider.get<Alliance>();
    if (!node || !base_position || !unit_side || !base_side || unit_side->side == Side::Unknown ||
        unit_side->side != base_side->side || !(node->supply_radius_m > 0.0)) {
        return false;
    }
    const double dx = position.x - base_position->x;
    const double dy = position.y - base_position->y;
    const double dz = position.z - base_position->z;
    return std::abs(dz) <= kBaseRefuelMaxVerticalSeparationM &&
           dx * dx + dy * dy + dz * dz < node->supply_radius_m * node->supply_radius_m;
}
} // namespace logistics_runtime

inline void register_logistics_system(flecs::world &ecs) {
    // 1. Fuel Consumption System
    ecs.system<FuelSystem, const Propulsion>("FuelConsumption").run([](flecs::iter &it) {
        while (it.next()) {
            auto fuel = it.field<FuelSystem>(0);
            auto propulsion = it.field<const Propulsion>(1);
            double dt = it.delta_time();

            for (auto i : it) {
                // ComputePropulsion owns flameout. Logistics neither overwrites
                // flight controls nor creates a second thrust authority.
                if (!(fuel[i].internal_fuel_kg > 0.0 || fuel[i].external_fuel_kg > 0.0)) {
                    fuel[i].current_flow_rate = 0.0;
                    fuel[i].afterburner_active = false;
                    continue;
                }
                fuel[i].current_flow_rate = propulsion_readouts::fuel_flow_kg_per_s(
                    propulsion[i], fuel[i].mil_power_flow_rate, fuel[i].ab_flow_rate_multiplier);
                fuel[i].afterburner_active = propulsion[i].afterburner_active;

                double fuel_consumed = fuel[i].current_flow_rate * dt;

                // Consume Config
                // Prioritize External
                if (fuel[i].external_fuel_kg > 0) {
                    if (fuel[i].external_fuel_kg >= fuel_consumed) {
                        fuel[i].external_fuel_kg -= fuel_consumed;
                        fuel_consumed = 0;
                    } else {
                        fuel_consumed -= fuel[i].external_fuel_kg;
                        fuel[i].external_fuel_kg = 0;
                    }
                }

                if (fuel_consumed > 0) {
                    fuel[i].internal_fuel_kg -= fuel_consumed;
                    if (fuel[i].internal_fuel_kg < 0) {
                        fuel[i].internal_fuel_kg = 0;
                        // The next ComputePropulsion tick observes empty fuel
                        // before producing thrust; preserve pilot intent.
                    }
                }
            }
        }
    });

    // 2. Mass Update System
    ecs.system<MassProperties, Mass, const FuelSystem>("MassUpdate").run([](flecs::iter &it) {
        while (it.next()) {
            auto mass = it.field<MassProperties>(0);
            auto rigid_mass = it.field<Mass>(1);
            auto fuel = it.field<const FuelSystem>(2);
            // Optional: const Loadout* loadout = it.field<const Loadout>(2);

            for (auto i : it) {
                double load_mass = 0.0;
                // TODO: Iterate loadout if present

                const double fuel_kg = std::max(0.0, fuel[i].internal_fuel_kg) +
                                       std::max(0.0, fuel[i].external_fuel_kg);

                // Keep the physics mass component consistent with the fuel system.
                rigid_mass[i].fuel_mass_kg = fuel_kg;
                // Phase-1 boundary: Mass remains the runtime authority for decomposed mass terms
                // that physics systems consume, while MassProperties mirrors the empty/total
                // readout surface.
                mass[i].empty_mass_kg = rigid_mass[i].empty_mass_kg;
                mass[i].current_total_mass_kg = rigid_mass[i].get_total_kg() + load_mass;
            }
        }
    });

    // 3. Jettison System (Action)
    ecs.system<FuelSystem, MassProperties>("LogisticsAction").run([](flecs::iter &it) {
        while (it.next()) {
            auto fuel = it.field<FuelSystem>(0);

            for (auto i : it) {
                if (resolved_compatibility_jettison_tanks(it.entity(i))) {
                    fuel[i].external_fuel_kg = 0;
                    // Reduce drag if tracked (TODO)
                    spdlog::info("Unit {} jettisoned tanks.", it.entity(i).id());
                }
            }
        }
    });

    // 4. Base resupply. NavalUnderway states belong exclusively to the naval owner.
    // Compile base discovery once per world; preserve its iteration order.
    auto base_q = ecs.query<const LogisticsNode, const Transform>();
    ecs.system<Transform, Velocity>("ResupplyLogic").run([base_q](flecs::iter &it) {
        while (it.next()) {
            std::vector<flecs::entity> bases;
            base_q.each([&](flecs::entity e, const LogisticsNode &, const Transform &) {
                bases.push_back(e);
            });

            auto pos = it.field<Transform>(0);
            auto vel = it.field<Velocity>(1);
            for (auto i : it) {
                flecs::entity unit = it.entity(i);
                const double speed = std::sqrt(vel[i].vx * vel[i].vx + vel[i].vy * vel[i].vy +
                                               vel[i].vz * vel[i].vz);
                FuelSystem *fuel = unit.get_mut<FuelSystem>();
                ResupplyState *state = unit.get_mut<ResupplyState>();
                if (state) {
                    if (state->kind != ResupplyKind::BaseRefuel) {
                        continue;
                    }
                    // Completed/inactive states are terminal, not permanent top-ups.
                    // Retain this marker while parked to avoid automatic restart/log
                    // loops; clear it on departure so a later visit can reconnect.
                    if (!state->is_refueling || state->time_remaining_s <= 0.0) {
                        // NavalStores' idle partner-zero marker admits the
                        // naval owner, both after spawn and after UNREP. It is
                        // not a completed visit to an actual base provider.
                        if (unit.has<NavalStores>() && state->partner_entity_id == 0) {
                            continue;
                        }
                        state->time_remaining_s = 0.0;
                        state->is_refueling = false;
                        state->is_rearming = false;
                        if (!logistics_runtime::base_refuel_connection_valid(
                                unit, it.world().entity(state->partner_entity_id), pos[i], speed)) {
                            unit.remove<ResupplyState>();
                        }
                        continue;
                    }
                    // Revalidate the exact provider before any transfer, including
                    // liveness before component lookup (stale Flecs generations).
                    if (!fuel ||
                        !logistics_runtime::base_refuel_connection_valid(
                            unit, it.world().entity(state->partner_entity_id), pos[i], speed)) {
                        unit.remove<ResupplyState>();
                        spdlog::info("Unit {} broke base resupply connection.", unit.id());
                        continue;
                    }
                    fuel->internal_fuel_kg = fuel->max_internal_fuel_kg;
                    fuel->external_fuel_kg = fuel->max_external_fuel_kg;
                    state->time_remaining_s =
                        std::max(0.0, state->time_remaining_s - it.delta_time());
                    if (state->time_remaining_s <= 0.0) {
                        state->is_refueling = false;
                        state->is_rearming = false;
                        spdlog::info("Unit {} resupply complete.", unit.id());
                    }
                    continue;
                }
                if (fuel && speed < 5.0) {
                    for (const auto &base : bases) {
                        if (logistics_runtime::base_refuel_connection_valid(unit, base, pos[i],
                                                                            speed)) {
                            unit.set<ResupplyState>({30.0, true, true, ResupplyKind::BaseRefuel,
                                                     base.id(), NavalResupplyStage::None});
                            spdlog::info("Unit {} started resupply at Base {}.", unit.id(),
                                         base.id());
                            break;
                        }
                    }
                }
            }
        }
    });
}
