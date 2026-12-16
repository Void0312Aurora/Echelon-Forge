#pragma once

#include "runtime/contracts/authority/runtime_authority_contract.h"

// Private owner declaration: defined solely in the independently compiled
// native test qualification library; never part of the installed public SDK.
namespace runtime::authority_contracts::qualification {
[[nodiscard]] ValidationResult
validate_authority_envelope_json(std::string_view envelope_json,
                                 std::string_view canonical_payload_bytes);
}
