#pragma once

#include "echelon_forge/kernel/text.h"
#include "runtime/contracts/byte_text.h"
#include "runtime/contracts/simulation_composition_contract.h"

#include <algorithm>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

namespace runtime::composition_detail {

using contract_text::is_ascii;
using contract_text::is_sha256_hex;

// Sorting is not admission or deduplication. The callers retain responsibility
// for their unique-value rules and diagnostic order.
inline void sort_strings(std::vector<std::string> &values) {
    std::sort(values.begin(), values.end(), echelon_forge::kernel::Utf8Less{});
}

[[nodiscard]] inline composition_contracts::CompositionPluginDescriptor
canonical_plugin(composition_contracts::CompositionPluginDescriptor value) {
    sort_strings(value.host_support);
    sort_strings(value.required_capabilities);
    sort_strings(value.conflicts);
    return value;
}

[[nodiscard]] inline composition_contracts::CompositionProviderDescriptor
canonical_provider(composition_contracts::CompositionProviderDescriptor value) {
    sort_strings(value.offered_services);
    sort_strings(value.required_services);
    sort_strings(value.required_capabilities);
    sort_strings(value.conflicts);
    sort_strings(value.after_provider_ids);
    return value;
}

// The one list of manifest fields whose order carries no meaning. Identity bytes
// and replacement comparison both start from it, so a new field is added once.
[[nodiscard]] inline composition_contracts::SimulationCompositionManifest
canonical_manifest(composition_contracts::SimulationCompositionManifest value) {
    const auto sort_by_id = [](auto &rows, auto id) {
        std::sort(rows.begin(), rows.end(), [id](const auto &left, const auto &right) {
            return echelon_forge::kernel::Utf8Less{}(left.*id, right.*id);
        });
    };
    using namespace composition_contracts;
    for (auto &plugin : value.plugins) {
        plugin = canonical_plugin(std::move(plugin));
    }
    sort_by_id(value.plugins, &CompositionPluginDescriptor::plugin_id);
    for (auto &provider : value.providers) {
        provider = canonical_provider(std::move(provider));
    }
    sort_by_id(value.providers, &CompositionProviderDescriptor::provider_id);
    std::sort(value.service_bindings.begin(), value.service_bindings.end(),
              [](const auto &left, const auto &right) {
                  return std::tie(left.consumer_kind, left.consumer_id, left.service_key,
                                  left.provider_id) < std::tie(right.consumer_kind,
                                                               right.consumer_id, right.service_key,
                                                               right.provider_id);
              });
    sort_by_id(value.component_contributions, &CompositionComponentContribution::component_id);
    for (auto &system : value.system_contributions) {
        for (auto *names :
             {&system.required_services, &system.required_components, &system.provided_components,
              &system.semantic_stage_ids, &system.executable_node_ids, &system.read_state_shards,
              &system.write_state_shards, &system.required_barriers, &system.required_capabilities,
              &system.conflicts, &system.after, &system.before}) {
            sort_strings(*names);
        }
    }
    sort_by_id(value.system_contributions, &CompositionSystemContribution::contribution_id);
    std::sort(value.scope_policies.begin(), value.scope_policies.end(),
              [](const auto &left, const auto &right) { return left.scope < right.scope; });
    sort_strings(value.reconfiguration_policy.allowed_barriers);
    sort_strings(value.backend_request.required_capabilities);
    sort_strings(value.compatibility_claims);
    return value;
}

} // namespace runtime::composition_detail
