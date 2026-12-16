#pragma once

#include "runtime/contracts/authority/runtime_authority_contract.h"

// Defined solely in the independently compiled native test qualification library.
namespace runtime::authority_contracts::qualification {
[[nodiscard]] ValidationResult
validate_authority_envelope_json(std::string_view envelope_json,
                                 std::string_view canonical_payload_bytes);
}
