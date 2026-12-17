#include "models/core/default_unit_factory.h"

#include "echelon_forge/kernel/declarations.h"

#include <optional>
#include <stdexcept>

std::string DefaultUnitFactory::validate_default_loadout(const UnitDefinition &def) const {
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
            const auto module_it = definitions_.find(module_name);
            if (module_name.empty() || module_it == definitions_.end()) {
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
