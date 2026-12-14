#include "systems/system_contribution_registry.h"

#include "simulation_kernel.h"
#include "state_transfer_component_reflection.h"

#include "components/basic/stable_identity.h"
#include "components/basic/tags.h"
#include "components/combat/health.h"
#include "components/combat/scoring.h"
#include "components/combat/structural_failure.h"
#include "components/combat/common/damage_common.h"
#include "components/combat/common/weapon_common.h"
#include "components/domains/air/combat/damage_air.h"
#include "components/domains/air/combat/weapon_air.h"
#include "components/domains/air/platform/flight_dynamics_tuning.h"
#include "components/domains/ground/ground_capabilities.h"
#include "components/domains/ground/physiology/endurance_ground.h"
#include "components/domains/ground/combat/weapon_ground.h"
#include "components/domains/naval/combat/weapon_naval.h"
#include "components/domains/naval/platform/embarked_air_ops.h"
#include "components/domains/naval/platform/submarine_platform.h"
#include "components/command/command_link_qos.h"
#include "components/command/common/mission_command_control_state.h"
#include "components/physics/control_law.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/physics/instruments.h"
#include "components/physics/performance.h"
#include "components/physics/reference_physics.h"
#include "components/systems/comm.h"
#include "components/systems/data_link.h"
#include "components/systems/ew.h"
#include "components/systems/logistics.h"
#include "components/systems/navigation.h"
#include "components/systems/sonar.h"
#include "components/systems/track_management.h"

#include "systems/combat/damage_system_air.h"
#include "core/interfaces/effects_model.h"
#include "systems/combat/damage_system_common.h"
#include "systems/combat/damage_system_naval.h"
#include "systems/combat/guidance_system.h"
#include "systems/combat/pilot_weapon_release_system.h"
#include "systems/combat/structural_consequence_system.h"
#include "systems/combat/structural_failure_system.h"
#include "systems/core/operation_system.h"
#include "systems/domains/air/aero_state_system.h"
#include "systems/domains/air/actuator_system.h"
#include "systems/domains/air/aerodynamics_system.h"
#include "systems/domains/air/control_system.h"
#include "systems/domains/air/propulsion_system.h"
#include "systems/domains/ground/damage_system_ground.h"
#include "systems/domains/ground/endurance_system.h"
#include "systems/domains/ground/movement_system.h"
#include "systems/domains/naval/embarked_air_ops_system.h"
#include "systems/domains/naval/naval_logistics_system.h"
#include "systems/domains/naval/naval_mission_weapon_release_system.h"
#include "systems/domains/naval/ship_motion_system.h"
#include "systems/domains/naval/submarine_motion_system.h"
#include "systems/physics/force_clear_system.h"
#include "systems/physics/force_system.h"
#include "systems/physics/ground_contact_system.h"
#include "systems/physics/instrument_system.h"
#include "systems/physics/leapfrog_system.h"
#include "systems/physics/rotational_system.h"
#include "systems/physics/reference_physics_systems.h"
#include "systems/systems/command_link_system.h"
#include "systems/systems/data_link_system.h"
#include "systems/systems/ew_system.h"
#include "systems/systems/logistics_system.h"
#include "systems/systems/navigation_system.h"
#include "systems/systems/sensor_system.h"
#include "systems/systems/sonar_system.h"
#include "systems/systems/track_manager_system.h"

#include <algorithm>
#include <cmath>
#include <numbers>
#include <stdexcept>
#include <string>
#include <unordered_set>
#include <vector>

namespace runtime::systems {
namespace {

template <typename T> void register_component(flecs::world &ecs) {
    ecs.component<T>();
}

void register_rwr_reset_system(flecs::world &ecs) {
    // RWR_Reset only clears the per-frame emitter facts.  The launch fact has a
    // single owner (MAWS_Update, kernel.pre_update.02) so the two pre-update
    // stages cannot disagree about which missiles are warned.
    ecs.system<RWR>("RWR_Reset").kind(flecs::PreUpdate).each([](flecs::entity, RWR &rwr) {
        rwr.detected_radar_ids.clear();
        rwr.locking_radar_ids.clear();
        rwr.missile_launch_source_ids.clear();
        rwr.missile_approach_warnings.clear();
        rwr.is_missile_launch = false;
    });
}

void register_maws_update_system(flecs::world &ecs) {
    ecs.system<RWR, const Transform>("MAWS_Update").kind(flecs::PreUpdate).run([](flecs::iter &it) {
        auto missile_query = it.world().query<const Missile, const Transform>();
        struct MissileSnapshot {
            std::uint64_t entity_id;
            Missile missile;
            Transform transform;
        };
        std::vector<MissileSnapshot> missiles;
        missile_query.each(
            [&](flecs::entity missile_entity, const Missile &missile, const Transform &transform) {
                missiles.push_back({missile_entity.id(), missile, transform});
            });

        while (it.next()) {
            auto rwr = it.field<RWR>(0);
            auto owner_transform = it.field<const Transform>(1);
            for (auto i : it) {
                rwr[i].missile_launch_source_ids.clear();
                rwr[i].missile_approach_warnings.clear();
                rwr[i].is_missile_launch = false;
                const uint64_t owner_id = it.entity(i).id();
                for (const auto &snapshot : missiles) {
                    const auto &missile = snapshot.missile;
                    const auto &missile_transform = snapshot.transform;
                    if (!missile.active || missile.target_id != owner_id) {
                        continue;
                    }
                    const double dx = missile_transform.x - owner_transform[i].x;
                    const double dy = missile_transform.y - owner_transform[i].y;
                    const double dz = missile_transform.z - owner_transform[i].z;
                    const double distance_m = std::sqrt(dx * dx + dy * dy + dz * dz);
                    // A missile outside the warning envelope only skips that
                    // missile; it must not end the pass for other owners.
                    if (!std::isfinite(distance_m) || distance_m > 120000.0) {
                        continue;
                    }
                    rwr[i].is_missile_launch = true;
                    const uint64_t source_id =
                        missile.attacker_id != 0 ? missile.attacker_id : snapshot.entity_id;
                    if (std::find(rwr[i].missile_launch_source_ids.begin(),
                                  rwr[i].missile_launch_source_ids.end(),
                                  source_id) == rwr[i].missile_launch_source_ids.end()) {
                        rwr[i].missile_launch_source_ids.push_back(source_id);
                    }
                    // Approach bearing is owner->missile, relative to the
                    // owner's nose in the NAV convention used by RWR rows.
                    const double nav_deg =
                        90.0 - std::atan2(dy, dx) * 180.0 / std::numbers::pi_v<double>;
                    double relative_deg = nav_deg - owner_transform[i].heading;
                    relative_deg = std::remainder(relative_deg, 360.0);
                    rwr[i].missile_approach_warnings.push_back(
                        {source_id, snapshot.entity_id, relative_deg});
                }
            }
        }
    });
}

void register_esm_reset_system(flecs::world &ecs) {
    ecs.system<ESMReceiver>("ESM_Reset")
        .kind(flecs::PreUpdate)
        .each([](flecs::entity entity, ESMReceiver &esm) {
            const auto *info = ecs_get_world_info(entity.world().c_ptr());
            expire_esm_detections(esm, info ? static_cast<double>(info->world_time_total) : 0.0);
        });
}

#include "system_contribution_registry_rows.inc"

#define EF_COMPONENT_ROW(type, id, registration)                                                   \
    ComponentContribution{id, registration, &register_component<type>},
const ComponentContribution kDefaultComponents[] = {
    EF_DEFAULT_COMPONENT_CONTRIBUTIONS(EF_COMPONENT_ROW)};
#undef EF_COMPONENT_ROW

#define EF_SYSTEM_ROW(id, factory, domain, stage, order, after, function)                          \
    SystemContribution{id, factory, domain, stage, order, after, &function},
const SystemContribution kDefaultSystems[] = {EF_DEFAULT_SYSTEM_CONTRIBUTIONS(EF_SYSTEM_ROW)};
#undef EF_SYSTEM_ROW

#define EF_KERNEL_SYSTEM_ROW(id, stage, order, function)                                           \
    KernelSystemContribution{id, stage, order, &function},
const KernelSystemContribution kKernelSystems[] = {
    EF_KERNEL_SYSTEM_CONTRIBUTIONS(EF_KERNEL_SYSTEM_ROW)};
#undef EF_KERNEL_SYSTEM_ROW

namespace reference = runtime::mechanisms::reference_physics;

#define EF_REFERENCE_COMPONENT_ROW(type, id, registration)                                         \
    {id, registration, &register_component<type>},
const ComponentContribution kReferenceComponents[] = {
    EF_REFERENCE_COMPONENT_CONTRIBUTIONS(EF_REFERENCE_COMPONENT_ROW)};
#undef EF_REFERENCE_COMPONENT_ROW

#define EF_REFERENCE_SYSTEM_ROW(id, factory, domain, stage, order, after, function)                \
    {id, factory, domain, stage, order, after, &function},
const SystemContribution kReferenceSystems[] = {
    EF_REFERENCE_SYSTEM_CONTRIBUTIONS(EF_REFERENCE_SYSTEM_ROW)};
#undef EF_REFERENCE_SYSTEM_ROW

#undef EF_DEFAULT_COMPONENT_CONTRIBUTIONS
#undef EF_DEFAULT_SYSTEM_CONTRIBUTIONS
#undef EF_KERNEL_SYSTEM_CONTRIBUTIONS
#undef EF_REFERENCE_COMPONENT_CONTRIBUTIONS
#undef EF_REFERENCE_SYSTEM_CONTRIBUTIONS

template <typename Row, std::size_t N, std::size_t M>
std::vector<Row> append_rows(const Row (&prefix)[N], const Row (&extension)[M]) {
    std::vector<Row> rows(std::begin(prefix), std::end(prefix));
    rows.insert(rows.end(), std::begin(extension), std::end(extension));
    return rows;
}

const std::vector<ComponentContribution> &reference_components() {
    static const auto rows = append_rows(kDefaultComponents, kReferenceComponents);
    return rows;
}

const std::vector<SystemContribution> &reference_systems() {
    static const auto rows = append_rows(kDefaultSystems, kReferenceSystems);
    return rows;
}

struct ValidationResult {
    bool ok;
    std::string error;
};

ValidationResult validate_registry() {
    static_assert(std::size(kDefaultComponents) == 94,
                  "component contribution count is not the admitted default count");
    std::unordered_set<std::string_view> component_ids;
    for (const auto &row : kDefaultComponents) {
        if (row.component_id.empty() || row.registration_id.empty() ||
            row.register_component == nullptr || !component_ids.insert(row.component_id).second) {
            return {false, "component contribution registry is empty or duplicated"};
        }
    }
    static_assert(std::size(kDefaultSystems) == 37,
                  "system contribution count is not the admitted default count");
    if (std::size(kKernelSystems) != 3 || kKernelSystems[0].stage_order != 0 ||
        kKernelSystems[1].stage_order != 1 || kKernelSystems[2].stage_order != 2) {
        return {false, "kernel-owned pre-update system admission mismatch"};
    }
    std::unordered_set<std::string_view> system_ids;
    for (std::size_t index = 0; index < std::size(kDefaultSystems); ++index) {
        const auto &candidate = kDefaultSystems[index];
        if (candidate.stage_order != index || candidate.contribution_id.empty() ||
            candidate.registration_factory_id.empty() || candidate.domain.empty() ||
            candidate.stage_id.empty() || candidate.register_system == nullptr ||
            !system_ids.insert(candidate.contribution_id).second) {
            return {false, "system contribution registry has an invalid or duplicated row"};
        }
        if (!candidate.after_contribution_id.empty()) {
            const auto prior =
                std::find_if(std::begin(kDefaultSystems), std::begin(kDefaultSystems) + index,
                             [&](const auto &row) {
                                 return row.contribution_id == candidate.after_contribution_id;
                             });
            if (prior == std::begin(kDefaultSystems) + index) {
                return {false,
                        "system contribution dependency is not admitted before its consumer"};
            }
        }
    }
    return {true, {}};
}

const ValidationResult &cached_validation() {
    static const ValidationResult result = validate_registry();
    return result;
}

void require_valid_registry() {
    const auto &result = cached_validation();
    if (!result.ok) {
        throw std::logic_error(result.error);
    }
}

} // namespace

SelectedContributionView selected_contribution_view(BuiltinExecutionProfile profile) {
    switch (profile) {
    case BuiltinExecutionProfile::DefaultCompatibility:
        return {profile, kDefaultCompatibilityProfileId, kDefaultComponents, kDefaultSystems,
                kKernelSystems};
    case BuiltinExecutionProfile::MechanismReferenceV1:
        return {profile, kMechanismReferenceProfileId, reference_components(), reference_systems(),
                kKernelSystems};
    }
    throw std::invalid_argument("unknown native contribution profile");
}

bool validate_selected_contribution_graph(BuiltinExecutionProfile profile,
                                          std::string *error) noexcept {
    try {
        require_valid_registry();
        const auto view = selected_contribution_view(profile);
        if (profile == BuiltinExecutionProfile::DefaultCompatibility) return true;
        if (view.components.size() != 101 || view.systems.size() != 43 ||
            view.kernel_systems.size() != 3) {
            throw std::logic_error("reference contribution count mismatch");
        }
        std::unordered_set<std::string_view> components;
        for (const auto &row : view.components) {
            if (row.component_id.empty() || row.registration_id.empty() ||
                row.register_component == nullptr || !components.insert(row.component_id).second) {
                throw std::logic_error("invalid or duplicated selected component contribution");
            }
        }
        std::unordered_set<std::string_view> systems;
        for (std::size_t index = 0; index < view.systems.size(); ++index) {
            const auto &row = view.systems[index];
            if (row.stage_order != index || row.contribution_id.empty() ||
                row.registration_factory_id.empty() || row.stage_id.empty() || row.domain.empty() ||
                row.register_system == nullptr ||
                (!row.after_contribution_id.empty() &&
                 !systems.contains(row.after_contribution_id)) ||
                !systems.insert(row.contribution_id).second) {
                throw std::logic_error("invalid selected system contribution or dependency");
            }
        }
        return true;
    } catch (const std::exception &exception) {
        if (error != nullptr) *error = exception.what();
        return false;
    } catch (...) {
        if (error != nullptr) *error = "unknown selected contribution validation failure";
        return false;
    }
}

namespace {

// Partial registration is internal: reference callers must use the complete
// bootstrap so common reflection and lifecycle tags precede extension types.
void register_selected_component_contributions(flecs::world &ecs, BuiltinExecutionProfile profile) {
    std::string error;
    if (!validate_selected_contribution_graph(profile, &error)) throw std::logic_error(error);
    for (const auto &row : selected_contribution_view(profile).components) {
        row.register_component(ecs);
    }
}

void register_system_rows(flecs::world &ecs,
                          std::span<const KernelSystemContribution> kernel_systems,
                          std::span<const SystemContribution> systems,
                          std::vector<std::pair<std::string, std::string>> *installed_nodes) {
    std::unordered_set<ecs_entity_t> known;
    if (installed_nodes != nullptr) {
        installed_nodes->clear();
    }
    auto capture = [&](std::string_view owner) {
        if (installed_nodes == nullptr) {
            return;
        }
        std::vector<ecs_entity_t> ids;
        auto it = ecs_each_id(ecs.c_ptr(), EcsSystem);
        while (ecs_each_next(&it)) {
            ids.insert(ids.end(), it.entities, it.entities + it.count);
        }
        std::sort(ids.begin(), ids.end());
        for (auto id : ids) {
            if (known.insert(id).second && !owner.empty()) {
                installed_nodes->emplace_back(ecs.entity(id).path().c_str(), owner);
            }
        }
    };
    capture({});
    for (const auto &contribution : kernel_systems) {
        contribution.register_system(ecs);
        capture(contribution.contribution_id);
    }
    for (const auto &contribution : systems) {
        contribution.register_system(ecs);
        capture(contribution.contribution_id);
    }
}

void register_selected_system_contributions(
    flecs::world &ecs, BuiltinExecutionProfile profile,
    std::vector<std::pair<std::string, std::string>> *installed_nodes) {
    std::string error;
    if (!validate_selected_contribution_graph(profile, &error)) throw std::logic_error(error);
    const auto view = selected_contribution_view(profile);
    register_system_rows(ecs, view.kernel_systems, view.systems, installed_nodes);
}

} // namespace

void register_default_component_contributions(flecs::world &ecs) {
    register_selected_component_contributions(ecs, BuiltinExecutionProfile::DefaultCompatibility);
}

void register_selected_contributions(
    flecs::world &ecs, BuiltinExecutionProfile profile,
    std::vector<std::pair<std::string, std::string>> *installed_nodes) {
    std::string error;
    if (!validate_selected_contribution_graph(profile, &error)) throw std::logic_error(error);
    constexpr auto common = BuiltinExecutionProfile::DefaultCompatibility;
    register_selected_component_contributions(ecs, common);
    register_selected_system_contributions(ecs, common, installed_nodes);
    if (profile == common) {
        return;
    }

    // C++ component ids are cached process-wide by Flecs. A reference-only
    // type must not consume a low id before the common value schema (string,
    // vector and nested reflected types) has reclaimed its cached ids in this
    // world. Preserve the entire default registration prefix, then append the
    // reference branch; no fixed ids or second type registry are introduced.
    register_state_transfer_component_reflection(ecs);
    // Default reset implicitly registers this kernel lifecycle cleanup tag
    // after reflection. Reclaim its shared C++ id before reference types: an
    // implicit add/delete otherwise accepts an occupied id without validating
    // its symbol, silently tagging spawned motion entities as ThermalModel.
    // This is not a manifest component contribution or a new default row.
    ecs.component<SimObject>();
    const auto view = selected_contribution_view(profile);
    for (const auto &row : view.components.subspan(std::size(kDefaultComponents))) {
        row.register_component(ecs);
    }
    std::vector<std::pair<std::string, std::string>> extension_nodes;
    register_system_rows(ecs, {}, view.systems.subspan(std::size(kDefaultSystems)),
                         installed_nodes != nullptr ? &extension_nodes : nullptr);
    if (installed_nodes != nullptr) {
        installed_nodes->insert(installed_nodes->end(), extension_nodes.begin(),
                                extension_nodes.end());
    }
}

} // namespace runtime::systems
