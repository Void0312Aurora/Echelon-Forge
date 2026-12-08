#pragma once

#include <cstdint>
#include <memory>
#include <optional>
#include <string>

#include <flecs.h>

#include "components/domains/ground/combat/weapon_ground.h"
#include "core/engine/simulation_kernel_rng_stream.h"
#include "core/interfaces/weapon_release_damage_bridge.h"
#include "core/interfaces/weapon_release_service.h"

class IEngagementEventRecorder;
class IEngagementLaunchRecorder;
class IUnitFactory;
struct MissileTuning;
struct PilotAction;
struct UnitDefinition;

class SimulationKernelWeaponReleaseService final : public IWeaponReleaseService {
  public:
    SimulationKernelWeaponReleaseService(flecs::world &ecs, IUnitFactory &unit_factory,
                                         MissileTuning &missile_tuning,
                                         SimulationKernelRngStream &rng,
                                         IEngagementLaunchRecorder &launch_recorder,
                                         IEngagementEventRecorder &damage_recorder,
                                         IWeaponReleaseDamageBridge &damage_bridge);

    flecs::entity fire_missile(std::uint64_t attacker_id, std::uint64_t target_id) override;
    bool fire_naval_weapon(std::uint64_t attacker_id, std::uint64_t target_id,
                           int weapon_type_code) override;
    bool fire_ground_weapon(std::uint64_t attacker_id, std::uint64_t target_id,
                            int weapon_type_code) override;
    bool fire_ground_weapon_from_mission_command(std::uint64_t attacker_id) override;
    flecs::entity fire_weapon_from_pilot_action(std::uint64_t attacker_id) override;
    bool fire_naval_weapon_from_mission_command(std::uint64_t attacker_id) override;
    bool fire_naval_missile_from_mission_command(std::uint64_t attacker_id) override;

  private:
    struct ResolvedMissileLaunchDefinition {
        std::uint64_t munition_entity_id = 0;
        std::string platform_definition_name;
        std::string weapon_definition_name;
        int station_id = 0;
        const UnitDefinition *platform_definition = nullptr;
        const UnitDefinition *weapon_definition = nullptr;
    };

    std::optional<ResolvedMissileLaunchDefinition>
    resolve_missile_launch_definition(flecs::entity attacker, const PilotAction *pilot) const;

    flecs::world &ecs_;
    IUnitFactory &unit_factory_;
    MissileTuning &missile_tuning_;
    SimulationKernelRngStream &rng_;
    IEngagementLaunchRecorder &launch_recorder_;
    IEngagementEventRecorder &damage_recorder_;
    IWeaponReleaseDamageBridge &damage_bridge_;
};
