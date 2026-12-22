#pragma once

#include <echelon_forge/kernel/declarations.h>
#include <echelon_forge/kernel/result.h>
#include <echelon_forge/runtime_contracts/runtime_identity.h>

#include <cstddef>
#include <string>
#include <string_view>
#include <utility>
#include <variant>

namespace echelon_forge::runtime_contracts::identity_artifacts {

// Maintained repository-local passive v1 artifact. This adapter is separate from
// the dependency-free public in-process DTO target. Decode never looks up,
// admits, publishes, or checks the lifetime of a runtime object.
inline constexpr std::string_view kSchemaVersion = "ef.runtime-identity-projection.v1";
inline constexpr std::string_view kDigestProfile = "raw-file-sha256.v1";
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

// The caller selects kind, version and content pin independently of candidate
// bytes. The pin describes exact file bytes, not structural or live identity.
struct IdentityArtifactSelection {
    std::string kind;
    std::string schema_version;
    kernel::ContentPin pin;
};

// Own both bytes and the detached typed value after verification. No public
// mutable view, runtime owner lookup, freshness claim or authority is supplied.
class VerifiedIdentityArtifact {
  public:
    [[nodiscard]] const IdentityArtifactSelection &selection() const & noexcept {
        return selection_;
    }
    [[nodiscard]] const std::string &canonical_bytes() const & noexcept { return bytes_; }
    [[nodiscard]] const PassiveIdentityValue &value() const & noexcept { return value_; }
    const IdentityArtifactSelection &selection() const && = delete;
    const std::string &canonical_bytes() const && = delete;
    const PassiveIdentityValue &value() const && = delete;

  private:
    friend kernel::Result<VerifiedIdentityArtifact>
    read_verified_runtime_identity_artifact(std::string_view bytes,
                                            const IdentityArtifactSelection &selection);

    VerifiedIdentityArtifact(IdentityArtifactSelection selection, std::string bytes,
                             PassiveIdentityValue value)
        : selection_(std::move(selection)), bytes_(std::move(bytes)), value_(std::move(value)) {}

    IdentityArtifactSelection selection_;
    std::string bytes_;
    PassiveIdentityValue value_;
};

[[nodiscard]] kernel::Result<IdentityArtifact>
project_runtime_identity_artifact(const PassiveIdentityValue &value);

// Explicitly selected, pinned authoring JSON (bare value object with exact
// integer tokens, not the artifact envelope). No runtime lookup or validity.
[[nodiscard]] kernel::Result<IdentityArtifact>
project_runtime_identity_source(std::string_view bytes, std::string_view expected_kind,
                                std::string_view expected_source_sha256);
[[nodiscard]] kernel::Result<IdentityArtifact>
project_runtime_identity_source(std::string_view bytes, std::string_view expected_kind,
                                std::string_view expected_schema_version,
                                const kernel::ContentPin &expected_source_pin);

[[nodiscard]] kernel::Result<PassiveIdentityValue>
read_runtime_identity_artifact(std::string_view bytes, std::string_view expected_kind,
                               std::string_view expected_sha256);

// Explicit selected-profile reader for owner-to-owner immutable byte handoff.
[[nodiscard]] kernel::Result<VerifiedIdentityArtifact>
read_verified_runtime_identity_artifact(std::string_view bytes,
                                        const IdentityArtifactSelection &selection);

} // namespace echelon_forge::runtime_contracts::identity_artifacts
