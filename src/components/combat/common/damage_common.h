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
// storage and lookups. Standard subsystem names map 1-to-1 to SubsystemSlot;
// string maps are materialized only at serialization/diagnostic boundaries, and
// non-standard dynamic subsystem keys live exclusively in `dynamic_systems`.
enum class SubsystemSlot : std::uint8_t {
    Engine = 0,
    FlightControl = 1,
    Hydraulic = 2,
    Fuel = 3,
    Avionics = 4,
    Sensor = 5,
    Radar = 6,
    Weapon = 7,
    Structure = 8,
    Crew = 9,
    FireSuppression = 10,
    Propulsion = 11,
    Navigation = 12,
    DataLink = 13,
    Cockpit = 14,
    Command = 15,
    Engineering = 16,
    Count = 17,
};

inline constexpr std::size_t kSubsystemSlotCount = static_cast<std::size_t>(SubsystemSlot::Count);

inline constexpr std::array<double, kSubsystemSlotCount> make_subsystem_slot_array(double value) {
    std::array<double, kSubsystemSlotCount> values{};
    for (std::size_t i = 0; i < kSubsystemSlotCount; ++i) {
        values[i] = value;
    }
    return values;
}

inline constexpr SubsystemSlot subsystem_slot_from_name(std::string_view name) {
    if (name == "engine") return SubsystemSlot::Engine;
    if (name == "flight_control") return SubsystemSlot::FlightControl;
    if (name == "hydraulic") return SubsystemSlot::Hydraulic;
    if (name == "fuel") return SubsystemSlot::Fuel;
    if (name == "avionics") return SubsystemSlot::Avionics;
    if (name == "sensor") return SubsystemSlot::Sensor;
    if (name == "radar") return SubsystemSlot::Radar;
    if (name == "weapon") return SubsystemSlot::Weapon;
    if (name == "structure") return SubsystemSlot::Structure;
    if (name == "crew") return SubsystemSlot::Crew;
    if (name == "fire_suppression") return SubsystemSlot::FireSuppression;
    if (name == "propulsion") return SubsystemSlot::Propulsion;
    if (name == "navigation") return SubsystemSlot::Navigation;
    if (name == "data_link") return SubsystemSlot::DataLink;
    if (name == "cockpit") return SubsystemSlot::Cockpit;
    if (name == "command") return SubsystemSlot::Command;
    if (name == "engineering") return SubsystemSlot::Engineering;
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
    case SubsystemSlot::Radar:
        return "radar";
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
    case SubsystemSlot::DataLink:
        return "data_link";
    case SubsystemSlot::Cockpit:
        return "cockpit";
    case SubsystemSlot::Command:
        return "command";
    case SubsystemSlot::Engineering:
        return "engineering";
    case SubsystemSlot::Count:
        break;
    }
    return {};
}

struct SystemHealth {
    // Single authoritative fixed enum-indexed storage for all standard subsystems (#427).
    std::array<double, kSubsystemSlotCount> slot_health = make_subsystem_slot_array(1.0);
    std::array<bool, kSubsystemSlotCount> slot_present = {};
    // Sparse dynamic-key overflow strictly for non-standard platform-specific
    // subsystem keys (`subsystem_slot_from_name(key) == SubsystemSlot::Count`).
    // Standard SubsystemSlot entries are NEVER duplicated in this map.
    std::unordered_map<std::string, double> dynamic_systems;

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

    double lower_slot_health(SubsystemSlot slot, double upper_bound) {
        const std::size_t idx = static_cast<std::size_t>(slot);
        if (idx >= kSubsystemSlotCount) {
            return upper_bound;
        }
        const double current = slot_present[idx] ? slot_health[idx] : 0.0;
        slot_health[idx] = std::min(current, upper_bound);
        slot_present[idx] = true;
        return slot_health[idx];
    }

    double apply_slot_damage(SubsystemSlot slot, double damage_delta) {
        const std::size_t idx = static_cast<std::size_t>(slot);
        if (idx >= kSubsystemSlotCount) {
            return 0.0;
        }
        const double current = slot_present[idx] ? slot_health[idx] : 0.0;
        slot_health[idx] = std::max(0.0, current - damage_delta);
        slot_present[idx] = true;
        return slot_health[idx];
    }

    bool has_dynamic_system(std::string_view name) const {
        return dynamic_systems.find(std::string(name)) != dynamic_systems.end();
    }

    double get_dynamic_system_health(std::string_view name, double fallback = 1.0) const {
        const auto it = dynamic_systems.find(std::string(name));
        return it == dynamic_systems.end() ? fallback : it->second;
    }

    void set_dynamic_system_health(std::string_view name, double value) {
        dynamic_systems[std::string(name)] = value;
    }

    double lower_dynamic_system_health(std::string_view name, double upper_bound) {
        auto &entry = dynamic_systems[std::string(name)];
        entry = std::min(entry, upper_bound);
        return entry;
    }

    double apply_dynamic_system_damage(std::string_view name, double damage_delta) {
        auto &entry = dynamic_systems[std::string(name)];
        entry = std::max(0.0, entry - damage_delta);
        return entry;
    }

    bool has_system(std::string_view name) const {
        const SubsystemSlot slot = subsystem_slot_from_name(name);
        if (slot != SubsystemSlot::Count) {
            return has_slot(slot);
        }
        return has_dynamic_system(name);
    }

    void set_system_health(std::string_view name, double value) {
        const SubsystemSlot slot = subsystem_slot_from_name(name);
        if (slot != SubsystemSlot::Count) {
            set_slot_health(slot, value);
            return;
        }
        set_dynamic_system_health(name, value);
    }

    double lower_system_health(std::string_view name, double upper_bound) {
        const SubsystemSlot slot = subsystem_slot_from_name(name);
        if (slot != SubsystemSlot::Count) {
            return lower_slot_health(slot, upper_bound);
        }
        return lower_dynamic_system_health(name, upper_bound);
    }

    double apply_system_damage(std::string_view name, double damage_delta) {
        const SubsystemSlot slot = subsystem_slot_from_name(name);
        if (slot != SubsystemSlot::Count) {
            return apply_slot_damage(slot, damage_delta);
        }
        return apply_dynamic_system_damage(name, damage_delta);
    }

    double get_system_health(std::string_view name, double fallback = 1.0) const {
        const SubsystemSlot slot = subsystem_slot_from_name(name);
        if (slot != SubsystemSlot::Count) {
            return get_slot_health(slot, fallback);
        }
        return get_dynamic_system_health(name, fallback);
    }

    void clear() {
        slot_health = make_subsystem_slot_array(1.0);
        slot_present.fill(false);
        dynamic_systems.clear();
    }

    // Serialization / diagnostic boundary projection: materializes standard slots
    // plus dynamic keys into a single map without retaining duplicate live state.
    std::unordered_map<std::string, double> to_systems_map() const {
        std::unordered_map<std::string, double> out = dynamic_systems;
        for (std::size_t idx = 0; idx < kSubsystemSlotCount; ++idx) {
            if (slot_present[idx]) {
                out.emplace(std::string(subsystem_slot_name(static_cast<SubsystemSlot>(idx))),
                            slot_health[idx]);
            }
        }
        return out;
    }

    void assign_from_systems_map(const std::unordered_map<std::string, double> &entries) {
        clear();
        for (const auto &[name, value] : entries) {
            set_system_health(name, value);
        }
    }
};

enum class ComponentDamageAggregateSlot : std::uint8_t {
    FlightControl = 0,
    RollControl,
    PitchControl,
    YawControl,
    Hydraulic,
    Avionics,
    CommandNavigation,
    Propulsion,
    FuelSystem,
    Structure,
    FireSuppression,
    FireSuppressionNamed,
    Crew,
    Count,
};

inline constexpr std::size_t kComponentDamageAggregateSlotCount =
    static_cast<std::size_t>(ComponentDamageAggregateSlot::Count);

constexpr std::array<double, kComponentDamageAggregateSlotCount>
make_component_damage_aggregate_array(double initial_value) {
    std::array<double, kComponentDamageAggregateSlotCount> values{};
    values.fill(initial_value);
    return values;
}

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

    // Fixed enum-indexed production subsystem-health aggregate channels (#427).
    // Populated by compute/recompute_component_damage_aggregates from the
    // dynamic physical component topology and redundancy-group availability, and
    // consumed directly in O(1) by aircraft damage derivation on every tick.
    struct AggregateSummary {
        std::array<double, kComponentDamageAggregateSlotCount> availability =
            make_component_damage_aggregate_array(1.0);
        std::array<bool, kComponentDamageAggregateSlotCount> present = {};
        bool valid = false;

        void reset() {
            availability = make_component_damage_aggregate_array(1.0);
            present.fill(false);
            valid = false;
        }

        void record(ComponentDamageAggregateSlot slot, double value) {
            const std::size_t idx = static_cast<std::size_t>(slot);
            if (idx >= kComponentDamageAggregateSlotCount) {
                return;
            }
            const double clamped = std::clamp(value, 0.0, 1.0);
            availability[idx] = present[idx] ? std::min(availability[idx], clamped) : clamped;
            present[idx] = true;
        }

        bool has(ComponentDamageAggregateSlot slot) const {
            const std::size_t idx = static_cast<std::size_t>(slot);
            return idx < kComponentDamageAggregateSlotCount && present[idx];
        }

        double get(ComponentDamageAggregateSlot slot, double fallback = 1.0) const {
            const std::size_t idx = static_cast<std::size_t>(slot);
            if (idx >= kComponentDamageAggregateSlotCount || !present[idx]) {
                return fallback;
            }
            return availability[idx];
        }
    };
    AggregateSummary subsystem_aggregates;

    void invalidate_aggregates() { subsystem_aggregates.valid = false; }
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
