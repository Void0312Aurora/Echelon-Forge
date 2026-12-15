#pragma once

#include "echelon_forge/kernel/text.h"
#include "runtime/contracts/byte_text.h"
#include "runtime/contracts/simulation_composition_contract.h"

#include <algorithm>
#include <string>
#include <string_view>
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

} // namespace runtime::composition_detail
