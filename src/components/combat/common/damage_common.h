#pragma once

#include <array>
#include <cstdint>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

inline constexpr std::string_view kDefaultStructuralTopologyProfile = "default_shared_spar_v1";
inline constexpr std::string_view kTgP7SplitSurfaceTopologyProfile = "tg_p7_split_surface_v1";

struct DamageComponentDependency {
    std::string system;
    std::string target_system;
    std::string edge_type = "generic";
    double scale = 1.0;
    double threshold = 1.0;
    double delay_s = 0.0;
    std::string direction = "one_way";
    std::string provenance = "synthetic_engineering";
};

struct DamageComponent {
    std::string name;
    std::string system;
    std::string redundancy_group_id;
    std::vector<DamageComponentDependency> dependencies;
    double offset_x = 0.0;
    double offset_y = 0.0;
    double offset_z = 0.0;
    double dim_l = 0.0;
    double dim_w = 0.0;
    double dim_h = 0.0;
    double armor_mm = 0.0;
    double threshold_scale = 1.0;
    std::string geometry_primitive = "aabb";
    std::string geometry_source_ref;
    std::string geometry_source_region_id;
    std::string geometry_surface_component_id;
    std::array<std::array<double, 3>, 3> geometry_axes = {{
        {{1.0, 0.0, 0.0}},
        {{0.0, 1.0, 0.0}},
        {{0.0, 0.0, 1.0}},
    }};
    std::array<double, 3> geometry_half_extents_m = {{0.0, 0.0, 0.0}};
    std::string geometry_thin_axis;
    double geometry_nominal_thickness_m = 0.0;
    std::vector<std::array<double, 3>> geometry_vertices_m;
    std::unordered_map<std::string, double> mechanism_threshold_scales;
    std::unordered_map<std::string, double> failure_mode_weights;
    double redundancy_group = 0.0;
    double redundancy_weight = 1.0;
    bool critical = true;
};

inline std::string canonical_part_failure_mode(const std::string &mode) {
    if (mode == "blast-deformation") {
        return "blast_deformation";
    }
    if (mode == "fuel-leak") {
        return "fuel_leak";
    }
    if (mode == "hydraulic-pressure-loss") {
        return "hydraulic_pressure_loss";
    }
    if (mode == "electrical-loss") {
        return "electrical_loss";
    }
    if (mode == "data-loss") {
        return "data_loss";
    }
    if (mode == "fire-source") {
        return "fire_source";
    }
    if (mode == "structural-weakening") {
        return "structural_weakening";
    }
    return mode;
}

inline constexpr std::string_view canonical_part_failure_mode_view(std::string_view mode) {
    if (mode == "blast-deformation") return "blast_deformation";
    if (mode == "fuel-leak") return "fuel_leak";
    if (mode == "hydraulic-pressure-loss") return "hydraulic_pressure_loss";
    if (mode == "electrical-loss") return "electrical_loss";
    if (mode == "data-loss") return "data_loss";
    if (mode == "fire-source") return "fire_source";
    if (mode == "structural-weakening") return "structural_weakening";
    return mode;
}

inline bool is_known_part_failure_mode(std::string_view mode) {
    const std::string_view canonical = canonical_part_failure_mode_view(mode);
    return canonical == "puncture" || canonical == "cut" || canonical == "blast_deformation" ||
           canonical == "fuel_leak" || canonical == "hydraulic_pressure_loss" ||
           canonical == "electrical_loss" || canonical == "data_loss" ||
           canonical == "fire_source" || canonical == "structural_weakening";
}

inline std::string damage_component_key(const DamageComponent &component) {
    if (!component.name.empty()) {
        return component.name;
    }
    if (!component.system.empty()) {
        return component.system;
    }
    return "unnamed_component";
}

inline std::string damage_component_redundancy_group_key(const DamageComponent &component) {
    if (!component.redundancy_group_id.empty()) {
        return component.redundancy_group_id;
    }
    if (component.redundancy_group > 0.0) {
        return component.system + ":rg:" + std::to_string(component.redundancy_group);
    }
    return damage_component_key(component);
}

struct Hitbox {
    int id;
    double offset_x, offset_y, offset_z;
    double dim_l, dim_w, dim_h;
    double armor_mm;
    std::vector<std::string> protected_systems;
    std::vector<DamageComponent> components;
};

struct HitboxConfig {
    std::vector<Hitbox> hitboxes;
    // Explicit admission profile for structural-breakup topology.  The
    // default profile uses the shared-spar mapping; specialized profiles must
    // be selected by authored content rather than inferred from component
    // names.
    std::string structural_topology_profile{kDefaultStructuralTopologyProfile};
};

struct SystemHealth {
    std::unordered_map<std::string, double> systems;
};

struct ComponentDamageState {
    std::string structural_topology_profile{kDefaultStructuralTopologyProfile};
    std::unordered_map<std::string, double> component_integrity;
    std::unordered_map<std::string, std::string> component_redundancy_group;
    std::unordered_map<std::string, std::string> component_system;
    std::unordered_map<std::string, double> component_redundancy_weight;
    std::unordered_map<std::string, std::unordered_map<std::string, double>>
        component_failure_mode_severity;
    std::unordered_map<std::string, std::string> component_primary_failure_mode;
    std::unordered_map<std::string, double> redundancy_group_availability;
    std::unordered_map<std::string, std::uint32_t> redundancy_group_member_count;
    std::unordered_map<std::string, std::uint32_t> redundancy_group_failed_count;
    struct PendingDependencyEffect {
        std::string target_system;
        std::string edge_type = "generic";
        double remaining_delay_s = 0.0;
        double availability = 1.0;
        double impulse = 0.0;
        double effective_scale = 0.0;
        double source_availability = 1.0;
        std::string direction = "one_way";
        std::string provenance = "synthetic_engineering";
    };
    std::vector<PendingDependencyEffect> pending_dependency_effects;
    bool has_fire_suppression_components = false;
};

enum class PlatformLossState : int {
    CombatCapable = 0,
    MissionKill = 1,
    MobilityKill = 2,
    SensorKill = 3,
    Lost = 4,
};

// Shared platform damage capability state used by common routing and
// domain-owned damage systems. Domain-specific helpers may project the fields
// they own without reintroducing a public aggregate header.
struct PlatformDamageState {
    double mission_capability = 1.0;
    double mobility_capability = 1.0;
    double sensor_capability = 1.0;
    double survivability_margin = 1.0;
    double flooding_severity = 0.0;
    double fire_severity = 0.0;
    double ongoing_hull_breach = 0.0;
    bool mission_kill = false;
    bool mobility_kill = false;
    bool sensor_kill = false;
    PlatformLossState loss_state = PlatformLossState::CombatCapable;
};
