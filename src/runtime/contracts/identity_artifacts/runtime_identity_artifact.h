#pragma once

#include <echelon_forge/kernel/result.h>
#include <echelon_forge/runtime_contracts/runtime_identity.h>

#include <cstddef>
#include <string>
#include <string_view>
#include <variant>

namespace echelon_forge::runtime_contracts::identity_artifacts {

// Passive file artifact proposal. This adapter is deliberately separate from
// the dependency-free public in-process DTO target. Decode never looks up,
// admits, publishes, or checks the lifetime of a runtime object.
inline constexpr std::string_view kSchemaVersion = "ef.runtime-identity-projection.v1";
// The closed v1 shape is much smaller even with every uint64 at maximum.
// Reject oversized or excessively nested non-profile input at ingress.
inline constexpr std::size_t kMaxArtifactBytes = 4096;

using PassiveIdentityValue =
    std::variant<v1::RuntimeIdentity128, v1::RuntimeHostIdentity, v1::RuntimeIncarnationRef,
                 v1::RuntimeWorldRef, v1::RuntimeEntityRef, v1::RuntimeEpisodeRef,
                 v1::RuntimeRequestRef, v1::RuntimeResultRef>;

struct IdentityArtifact {
    std::string canonical_bytes;
    std::string sha256;
};

[[nodiscard]] kernel::Result<IdentityArtifact>
project_runtime_identity_artifact(const PassiveIdentityValue &value);

// Explicitly selected, pinned authoring JSON (bare value object with exact
// integer tokens, not the artifact envelope). No runtime lookup or validity.
[[nodiscard]] kernel::Result<IdentityArtifact>
project_runtime_identity_source(std::string_view bytes, std::string_view expected_kind,
                                std::string_view expected_source_sha256);

[[nodiscard]] kernel::Result<PassiveIdentityValue>
read_runtime_identity_artifact(std::string_view bytes, std::string_view expected_kind,
                               std::string_view expected_sha256);

} // namespace echelon_forge::runtime_contracts::identity_artifacts
