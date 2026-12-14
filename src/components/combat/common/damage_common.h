#pragma once

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

inline constexpr std::string_view kDefaultStructuralTopologyProfile = "default_shared_spar_v1";
inline constexpr std::string_view kSplitSurfaceTopologyProfile = "tg_p7_split_surface_v1";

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

inline constexpr std::string_view canonical_part_failure_mode_view(std::string_view mode) {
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

inline std::string canonical_part_failure_mode(std::string_view mode) {
    return std::string(canonical_part_failure_mode_view(mode));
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

// Lightweight read-only handle to a catalog-owned immutable HitboxConfig (#427).
// `catalog_unit_name` names the owning unit definition in IUnitFactory so
// snapshots serialize only the catalog identity (`catalog-ref.v1`) and restore
// rebinds every entity to the factory's shared immutable instance without
// per-entity deep copies. Per-entity inline HitboxConfig remains supported as
// an explicit copy-on-write override, and handles without a matching catalog
// entry serialize explicitly via `inline-override.v1`.
struct HitboxConfigRef {
    std::string catalog_unit_name{};
    std::shared_ptr<const HitboxConfig> config;
};

template <typename EntityT>
inline const HitboxConfig *resolve_hitbox_config(const EntityT &entity) {
    if (const auto *inline_config = entity.template get<HitboxConfig>()) {
        return inline_config;
    }
    if (const auto *ref = entity.template get<HitboxConfigRef>()) {
        return ref->config.get();
    }
    return nullptr;
}

// Fixed enum-indexed subsystem health slots for O(1) zero-allocation hot-path
// lookups while keeping string names at serialization and diagnostic boundaries.
enum class SubsystemSlot : std::uint8_t {
    Engine = 0,
    FlightControl = 1,
    Hydraulic = 2,
    Fuel = 3,
    Avionics = 4,
    Sensor = 5,
    Weapon = 6,
    Structure = 7,
    Crew = 8,
    FireSuppression = 9,
    Propulsion = 10,
    Navigation = 11,
    Count = 12,
};

inline constexpr std::size_t kSubsystemSlotCount = static_cast<std::size_t>(SubsystemSlot::Count);

inline constexpr SubsystemSlot subsystem_slot_from_name(std::string_view name) {
    if (name == "engine") return SubsystemSlot::Engine;
    if (name == "flight_control" || name == "control") return SubsystemSlot::FlightControl;
    if (name == "hydraulic" || name == "hydraulics") return SubsystemSlot::Hydraulic;
    if (name == "fuel" || name == "fuel_system") return SubsystemSlot::Fuel;
    if (name == "avionics") return SubsystemSlot::Avionics;
    if (name == "sensor" || name == "radar") return SubsystemSlot::Sensor;
    if (name == "weapon" || name == "weapons") return SubsystemSlot::Weapon;
    if (name == "structure" || name == "airframe" || name == "fuselage" || name == "hull") {
        return SubsystemSlot::Structure;
    }
    if (name == "crew" || name == "pilot") return SubsystemSlot::Crew;
    if (name == "fire_suppression") return SubsystemSlot::FireSuppression;
    if (name == "propulsion") return SubsystemSlot::Propulsion;
    if (name == "navigation") return SubsystemSlot::Navigation;
    return SubsystemSlot::Count;
}

inline constexpr std::string_view subsystem_slot_name(SubsystemSlot slot) {
    switch (slot) {
    case SubsystemSlot::Engine:
        return "engine";
    case SubsystemSlot::FlightControl:
        return "flight_control";
    case SubsystemSlot::Hydraulic:
        return "hydraulic";
    case SubsystemSlot::Fuel:
        return "fuel";
    case SubsystemSlot::Avionics:
        return "avionics";
    case SubsystemSlot::Sensor:
        return "sensor";
    case SubsystemSlot::Weapon:
        return "weapon";
    case SubsystemSlot::Structure:
        return "structure";
    case SubsystemSlot::Crew:
        return "crew";
    case SubsystemSlot::FireSuppression:
        return "fire_suppression";
    case SubsystemSlot::Propulsion:
        return "propulsion";
    case SubsystemSlot::Navigation:
        return "navigation";
    case SubsystemSlot::Count:
        break;
    }
    return {};
}

struct SystemHealth {
    std::unordered_map<std::string, double> systems;
    // Fixed enum-indexed hot-path mirror for standard subsystems (#427).
    std::array<double, kSubsystemSlotCount> slot_health = {
        1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0,
    };
    std::array<bool, kSubsystemSlotCount> slot_present = {};

    bool has_slot(SubsystemSlot slot) const {
        const std::size_t idx = static_cast<std::size_t>(slot);
        return idx < kSubsystemSlotCount && slot_present[idx];
    }

    double get_slot_health(SubsystemSlot slot, double fallback = 1.0) const {
        const std::size_t idx = static_cast<std::size_t>(slot);
        if (idx >= kSubsystemSlotCount || !slot_present[idx]) {
            return fallback;
        }
        return slot_health[idx];
    }

    void set_slot_health(SubsystemSlot slot, double value) {
        const std::size_t idx = static_cast<std::size_t>(slot);
        if (idx >= kSubsystemSlotCount) {
            return;
        }
        slot_health[idx] = value;
        slot_present[idx] = true;
    }

    void sync_slots_from_map() {
        slot_health.fill(1.0);
        slot_present.fill(false);
        for (const auto &[name, value] : systems) {
            const SubsystemSlot slot = subsystem_slot_from_name(name);
            if (slot != SubsystemSlot::Count) {
                const std::size_t idx = static_cast<std::size_t>(slot);
                slot_health[idx] = slot_present[idx] ? std::min(slot_health[idx], value) : value;
                slot_present[idx] = true;
            }
        }
    }

    void set_system_health(std::string_view name, double value) {
        systems[std::string(name)] = value;
        const SubsystemSlot slot = subsystem_slot_from_name(name);
        if (slot != SubsystemSlot::Count) {
            set_slot_health(slot, value);
        }
    }

    double lower_system_health(std::string_view name, double upper_bound) {
        auto &entry = systems[std::string(name)];
        entry = std::min(entry, upper_bound);
        const SubsystemSlot slot = subsystem_slot_from_name(name);
        if (slot != SubsystemSlot::Count) {
            const std::size_t idx = static_cast<std::size_t>(slot);
            slot_health[idx] = slot_present[idx] ? std::min(slot_health[idx], entry) : entry;
            slot_present[idx] = true;
        }
        return entry;
    }

    double get_system_health(std::string_view name, double fallback = 1.0) const {
        const SubsystemSlot slot = subsystem_slot_from_name(name);
        if (slot != SubsystemSlot::Count && has_slot(slot)) {
            return slot_health[static_cast<std::size_t>(slot)];
        }
        const auto it = systems.find(std::string(name));
        return it == systems.end() ? fallback : it->second;
    }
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
    // Fixed enum-indexed minimum integrity summary per standard subsystem (#427).
    std::array<double, kSubsystemSlotCount> slot_min_integrity = {
        1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0,
    };
    std::array<bool, kSubsystemSlotCount> slot_present = {};

    void sync_subsystem_slots() {
        slot_min_integrity.fill(1.0);
        slot_present.fill(false);
        for (const auto &[component_key, integrity] : component_integrity) {
            const auto sys_it = component_system.find(component_key);
            if (sys_it == component_system.end()) {
                continue;
            }
            const SubsystemSlot slot = subsystem_slot_from_name(sys_it->second);
            if (slot != SubsystemSlot::Count) {
                const std::size_t idx = static_cast<std::size_t>(slot);
                const double clamped = std::clamp(integrity, 0.0, 1.0);
                slot_min_integrity[idx] =
                    slot_present[idx] ? std::min(slot_min_integrity[idx], clamped) : clamped;
                slot_present[idx] = true;
            }
        }
    }

    double get_slot_min_integrity(SubsystemSlot slot, double fallback = 1.0) const {
        const std::size_t idx = static_cast<std::size_t>(slot);
        if (idx >= kSubsystemSlotCount || !slot_present[idx]) {
            return fallback;
        }
        return slot_min_integrity[idx];
    }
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
