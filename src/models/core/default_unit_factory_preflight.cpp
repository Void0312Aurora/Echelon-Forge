#include "models/core/default_unit_factory.h"

#include "echelon_forge/kernel/declarations.h"

#include <optional>
#include <stdexcept>

std::unique_ptr<IUnitFactory::PreparedUnitCatalog> DefaultUnitFactory::prepare_unit_catalog(
    std::shared_ptr<const content::UnitCatalogSnapshot> snapshot) {
    if (!snapshot || !only_builtin_definitions_ || catalog_snapshot_) {
        throw std::invalid_argument("unit_catalog.factory_not_pristine");
    }
    if (reference_physics_enabled_) {
        throw std::invalid_argument("unit_catalog.reference_profile_not_admitted");
    }
    // A complete selected catalog replaces the lookup population. There is no
    // ambient built-in, old catalog or unselected directory fallback for refs.
    std::unordered_map<std::string, UnitDefinition> staged;
    for (const auto &definition : snapshot->definitions()) {
        staged.emplace(definition.name, definition);
    }
    for (const auto &definition : snapshot->definitions()) {
        const auto error = validate_default_loadout(definition, staged);
        if (!error.empty()) throw std::invalid_argument("unit_catalog." + error);
    }
    class Prepared final : public PreparedUnitCatalog {
      public:
        Prepared(DefaultUnitFactory &owner,
                 std::unordered_map<std::string, UnitDefinition> definitions,
                 std::shared_ptr<const content::UnitCatalogSnapshot> snapshot)
            : owner_(owner), definitions_(std::move(definitions)), snapshot_(std::move(snapshot)) {}
        void commit() noexcept override {
            if (!snapshot_) return;
            owner_.definitions_.swap(definitions_);
            owner_.catalog_snapshot_ = std::move(snapshot_);
            owner_.shared_hitbox_configs_.clear();
            owner_.shared_aircraft_vulnerabilities_.clear();
            owner_.shared_warhead_profiles_.clear();
            owner_.shared_fuze_profiles_.clear();
            owner_.only_builtin_definitions_ = false;
        }

      private:
        DefaultUnitFactory &owner_;
        std::unordered_map<std::string, UnitDefinition> definitions_;
        std::shared_ptr<const content::UnitCatalogSnapshot> snapshot_;
    };
    return std::make_unique<Prepared>(*this, std::move(staged), std::move(snapshot));
}

std::string DefaultUnitFactory::validate_default_loadout(const UnitDefinition &def) const {
    return validate_default_loadout(def, definitions_);
}

std::string DefaultUnitFactory::validate_default_loadout(
    const UnitDefinition &def, const std::unordered_map<std::string, UnitDefinition> &definitions) {
    if (def.default_loadout.empty()) {
        return {};
    }

    namespace kernel = echelon_forge::kernel;
    const auto station_key = [](int station) {
        return kernel::DeclarationKey{"content.native_hardpoint", std::to_string(station),
                                      std::nullopt};
    };
    kernel::DeclarationIndex metadata;
    for (std::size_t i = 0; i < def.hardpoints.size(); ++i) {
        const auto &hardpoint = def.hardpoints[i];
        if (hardpoint.station_id <= 0) {
            return "platform.native_hardpoint_invalid_station";
        }
        const auto result = metadata.register_raw({
            station_key(hardpoint.station_id),
            "hardpoint",
            "native_definition",
            std::nullopt,
            i,
        });
        if (!result) {
            if (result.error().code == "kernel.declaration.duplicate") {
                return "platform.native_hardpoint_duplicate:" +
                       std::to_string(hardpoint.station_id);
            }
            throw std::logic_error(result.error().detail);
        }
    }
    const auto frozen = metadata.freeze();
    if (!frozen) {
        throw std::logic_error(frozen.error().detail);
    }

    // Match materialization order so the first rejection is portable across
    // standard libraries and JSON traversal order.
    std::vector<std::pair<int, std::vector<std::string>>> stations(def.default_loadout.begin(),
                                                                   def.default_loadout.end());
    std::sort(stations.begin(), stations.end(),
              [](const auto &lhs, const auto &rhs) { return lhs.first < rhs.first; });
    for (const auto &[station, module_names] : stations) {
        if (station <= 0) {
            return "platform.native_loadout_invalid_station";
        }
        const auto *record = frozen.value().find(station_key(station));
        if (record == nullptr) {
            return "platform.native_loadout_hardpoint_missing:" + std::to_string(station);
        }
        const double capacity_kg = def.hardpoints[record->payload_index].capacity_kg;
        if (!std::isfinite(capacity_kg) || capacity_kg <= 0.0) {
            return "platform.native_hardpoint_capacity_invalid:" + std::to_string(station);
        }
        if (module_names.empty()) {
            return "platform.native_loadout_stores_empty:" + std::to_string(station);
        }

        double station_load_kg = 0.0;
        for (const auto &module_name : module_names) {
            const auto module_it = definitions.find(module_name);
            if (module_name.empty() || module_it == definitions.end()) {
                return "platform.native_loadout_module_missing:" + std::to_string(station) + ":" +
                       module_name;
            }
            // Every materialized store is a Missile and resolves through
            // the maintained launch service's Missile contract.
            if (module_it->second.type != UnitType::Missile) {
                return "platform.native_loadout_module_type_incompatible:" +
                       std::to_string(station) + ":" + module_name;
            }
            const double store_mass_kg = module_it->second.mass_kg;
            if (!std::isfinite(store_mass_kg) || store_mass_kg <= 0.0) {
                return "platform.native_loadout_module_mass_invalid:" + std::to_string(station) +
                       ":" + module_name;
            }
            station_load_kg += store_mass_kg;
        }
        if (!std::isfinite(station_load_kg) || station_load_kg > capacity_kg) {
            return "platform.native_loadout_capacity_exceeded:" + std::to_string(station);
        }
    }
    return {};
}
