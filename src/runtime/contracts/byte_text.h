#pragma once

#include <algorithm>
#include <string_view>

namespace runtime::contract_text {

// These value-contract predicates do not impose nonempty text, an identifier
// grammar, Unicode normalization or any kernel structural-name restriction.
[[nodiscard]] inline bool is_ascii(std::string_view value) noexcept {
    return std::all_of(value.begin(), value.end(),
                       [](unsigned char character) { return character <= 0x7fU; });
}

[[nodiscard]] inline bool is_sha256_hex(std::string_view value) noexcept {
    return value.size() == 64U &&
           std::all_of(value.begin(), value.end(), [](unsigned char character) {
               return (character >= '0' && character <= '9') ||
                      (character >= 'a' && character <= 'f');
           });
}

} // namespace runtime::contract_text
