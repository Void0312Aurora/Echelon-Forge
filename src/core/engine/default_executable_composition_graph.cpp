#include "core/engine/default_executable_composition_graph.h"

#include "runtime/contracts/simulation_composition_contract.h"
#include "runtime/providers/default_simulation_provider_catalog.h"
#include "runtime/contracts/composition/default_compatibility_manifest.v1.generated.h"
#include "runtime/contracts/composition/mechanism_reference_manifest.v1.generated.h"
#include "systems/system_contribution_registry.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <exception>

namespace runtime::engine {

bool admit_builtin_execution_profile(std::string_view resolved_manifest_json,
                                     composition_contracts::BuiltinExecutionProfile *profile,
                                     std::string *error) {
    const auto admission = providers::admit_simulation_composition_profile(resolved_manifest_json);
    if (!admission) {
        if (error != nullptr) {
            *error = admission.error().code + ":" + admission.error().subject + ":" +
                     admission.error().detail;
        }
        return false;
    }
    // Closed-plan hosts pin the complete built-in owner artifact. The legacy
    // native provider extension seam retains its existing admission behavior.
    std::string expected_bytes;
    const auto append = [&](const auto &chunks) {
        for (const auto chunk : chunks)
            expected_bytes.append(chunk);
    };
    if (admission.value() == composition_contracts::BuiltinExecutionProfile::DefaultCompatibility) {
        append(composition_contracts::generated::kDefaultCompatibilityResolvedJsonChunks);
    } else {
        append(composition_contracts::generated::kMechanismReferenceResolvedJsonChunks);
    }
    if (nlohmann::json::parse(resolved_manifest_json) != nlohmann::json::parse(expected_bytes)) {
        if (error != nullptr)
            *error = "closed execution plan does not select the exact built-in owner artifact";
        return false;
    }
    if (profile != nullptr) *profile = admission.value();
    return true;
}

bool validate_default_executable_composition_graph(
    const composition_contracts::ResolvedSimulationComposition &resolved,
    std::string *error) noexcept {
    return validate_executable_composition_graph(
        resolved, systems::BuiltinExecutionProfile::DefaultCompatibility, error);
}

bool validate_executable_composition_graph(
    const composition_contracts::ResolvedSimulationComposition &resolved,
    systems::BuiltinExecutionProfile profile, std::string *error) noexcept {
    try {
        if (!systems::validate_selected_contribution_graph(profile, error)) {
            return false;
        }

        const auto view = systems::selected_contribution_view(profile);
        std::string artifact;
        const auto append = [&](const auto &chunks) {
            for (const auto chunk : chunks)
                artifact.append(chunk);
        };
        if (profile == systems::BuiltinExecutionProfile::DefaultCompatibility) {
            append(composition_contracts::generated::kDefaultCompatibilityResolvedJsonChunks);
        } else {
            append(composition_contracts::generated::kMechanismReferenceResolvedJsonChunks);
        }
        using Json = nlohmann::json;
        const auto expected = Json::parse(artifact);
        Json manifest_components = Json::array();
        for (const auto &row : resolved.manifest.component_contributions) {
            manifest_components.push_back({{"component_id", row.component_id},
                                           {"plugin_id", row.plugin_id},
                                           {"registration_id", row.registration_id}});
        }
        Json manifest_systems = Json::array();
        for (const auto &row : resolved.manifest.system_contributions) {
            manifest_systems.push_back({
                {"contribution_id", row.contribution_id},
                {"plugin_id", row.plugin_id},
                {"registration_factory_id", row.registration_factory_id},
                {"domain", row.domain},
                {"required_services", row.required_services},
                {"required_components", row.required_components},
                {"provided_components", row.provided_components},
                {"semantic_stage_ids", row.semantic_stage_ids},
                {"executable_node_ids", row.executable_node_ids},
                {"read_state_shards", row.read_state_shards},
                {"write_state_shards", row.write_state_shards},
                {"required_barriers", row.required_barriers},
                {"required_capabilities", row.required_capabilities},
                {"conflicts", row.conflicts},
                {"after", row.after},
                {"before", row.before},
            });
        }
        // All execution metadata is owner-bound, including service/component
        // edges and state-shard/barrier declarations, not merely id/count/order.
        if (manifest_components != expected.at("manifest").at("component_contributions") ||
            manifest_systems != expected.at("manifest").at("system_contributions") ||
            Json(resolved.system_registration_order) != expected.at("system_registration_order")) {
            if (error != nullptr) *error = "selected graph differs from the exact owner artifact";
            return false;
        }

        const auto components = view.components;
        if (components.size() != resolved.manifest.component_contributions.size()) {
            if (error != nullptr) *error = "component registry/resolved count mismatch";
            return false;
        }
        for (const auto &native : components) {
            const auto row = std::find_if(resolved.manifest.component_contributions.begin(),
                                          resolved.manifest.component_contributions.end(),
                                          [&](const auto &candidate) {
                                              return candidate.component_id == native.component_id;
                                          });
            if (row == resolved.manifest.component_contributions.end() ||
                row->registration_id != native.registration_id) {
                if (error != nullptr) *error = "component registry/resolved identity mismatch";
                return false;
            }
        }

        const auto native_systems = view.systems;
        if (native_systems.size() != resolved.manifest.system_contributions.size() ||
            native_systems.size() != resolved.system_registration_order.size()) {
            if (error != nullptr) *error = "system registry/resolved count mismatch";
            return false;
        }
        for (std::size_t index = 0; index < native_systems.size(); ++index) {
            const auto &native = native_systems[index];
            if (resolved.system_registration_order[index] != native.contribution_id) {
                if (error != nullptr) *error = "system registry/resolved order mismatch";
                return false;
            }
            const auto row = std::find_if(
                resolved.manifest.system_contributions.begin(),
                resolved.manifest.system_contributions.end(), [&](const auto &candidate) {
                    return candidate.contribution_id == native.contribution_id;
                });
            const bool after_matches =
                native.after_contribution_id.empty()
                    ? row != resolved.manifest.system_contributions.end() && row->after.empty()
                    : row != resolved.manifest.system_contributions.end() &&
                          row->after.size() == 1 &&
                          row->after.front() == native.after_contribution_id;
            if (row == resolved.manifest.system_contributions.end() ||
                row->registration_factory_id != native.registration_factory_id ||
                row->domain != native.domain || !after_matches) {
                if (error != nullptr) {
                    *error = "system registry/resolved execution metadata mismatch";
                }
                return false;
            }
        }
        return true;
    } catch (const std::exception &exception) {
        if (error != nullptr) {
            *error = std::string("default graph admission failed: ") + exception.what();
        }
        return false;
    } catch (...) {
        if (error != nullptr) {
            *error = "default graph admission failed with an unknown exception";
        }
        return false;
    }
}

} // namespace runtime::engine
