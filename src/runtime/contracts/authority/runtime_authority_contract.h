#pragma once

#include "echelon_forge/kernel/result.h"

#include <cstddef>
#include <string>
#include <string_view>
#include <optional>

namespace runtime::authority_contracts {

struct ValidationResult {
    bool valid = false;
    std::string code;
    std::string detail;
};

inline constexpr std::string_view kCanonicalization = "echelon_forge.canonical_json.v2";
inline constexpr std::string_view kEnvelopeVersion = "echelon_forge.authority_envelope.v1";

// Nesting budget for every JSON document admitted here (the root is depth zero).
// It keeps the maintained 257-level integer vectors and any wrapped depth-64
// request configuration, while the recursive passes behind admission stay well
// inside a 1 MiB thread stack. Deeper input is an ordinary input error.
inline constexpr std::size_t kMaxJsonDepth = 320;

// Raw SHA-256 for durable content-addressed bytes.  This is deliberately
// exposed beside the authority digest primitive so native storage adapters do
// not depend on the transitional composition target.
[[nodiscard]] std::string sha256_hex(std::string_view bytes);

[[nodiscard]] std::string authority_digest_sha256_hex(std::string_view domain,
                                                      std::string_view media_type,
                                                      std::string_view payload_bytes);

// Native authority_integer_admission.v1: canonical_json.v2 byte semantics for
// Unicode scalars and safe integer tokens only. Fractions, exponents, lexical -0,
// document BOM and duplicate decoded names are rejected; this is not Runtime v1.
[[nodiscard]] std::optional<std::string> canonical_authority_json(std::string_view json_bytes);

// Native consumes canonical bytes produced by the shared schema/vector owner;
// it never reserializes an admitted payload or creates a second authority.
// Historical resolved_composition_plan envelopes are qualification-only.
[[nodiscard]] ValidationResult
validate_authority_envelope_json(std::string_view envelope_json,
                                 std::string_view canonical_payload_bytes);

// Validate the P5-A closed execution-plan wrapper.  The wrapper is a derived
// admission artifact: its embedded authority envelope remains the sole plan
// authority, while input bindings prevent a consumer from silently joining a
// different request, lock, projection, backend, or manifest.
[[nodiscard]] ValidationResult validate_resolved_execution_plan_json(std::string_view plan_json);

[[nodiscard]] std::string
resolved_execution_plan_sha256_hex(std::string_view canonical_payload_bytes);

// Performs the same complete admission as validation and returns the manifest
// from that parse. Failure retains the validator's exact code/detail; callers
// must not validate the same bytes again just to extract the admitted value.
[[nodiscard]] echelon_forge::kernel::Result<std::string>
resolved_manifest_from_execution_plan_json(std::string_view plan_json);

} // namespace runtime::authority_contracts
