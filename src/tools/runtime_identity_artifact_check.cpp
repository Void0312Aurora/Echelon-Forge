// Standalone passive artifact maintainer consumer; no host/runtime lookup.
#include "runtime/contracts/identity_artifacts/runtime_identity_artifact.h"

#include <echelon_forge/kernel/file_bytes.h>

#include <filesystem>
#include <iostream>
#include <optional>
#include <string>
#include <system_error>
#include <vector>

namespace artifact = echelon_forge::runtime_contracts::identity_artifacts;

namespace {

std::optional<std::string> read_bounded(const std::filesystem::path &path, std::size_t limit) {
    std::error_code error;
    const auto size = std::filesystem::file_size(path, error);
    if (error || size == 0 || size > limit) {
        return std::nullopt;
    }
    std::vector<std::uint8_t> bytes;
    if (!echelon_forge::kernel::read_size_checked_file_bytes(path, static_cast<std::size_t>(size),
                                                             bytes)) {
        return std::nullopt;
    }
    return std::string(bytes.begin(), bytes.end());
}

bool is_digest(std::string_view text) {
    if (text.size() != 64) {
        return false;
    }
    for (char c : text) {
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) {
            return false;
        }
    }
    return true;
}

} // namespace

int main(int argc, char **argv) {
    if ((argc == 5 || argc == 7) && std::string_view(argv[1]) == "project-source") {
        const std::string_view expected_sha256(argv[4]);
        if (!is_digest(expected_sha256)) {
            std::cerr << "expected source digest must be lowercase SHA-256 text\n";
            return 1;
        }
        const auto bytes =
            read_bounded(std::filesystem::path(argv[2]), artifact::kMaxArtifactBytes);
        if (!bytes) {
            std::cerr << "cannot read bounded identity source bytes\n";
            return 1;
        }
        const std::string_view schema =
            argc == 7 ? std::string_view(argv[5]) : artifact::kSchemaVersion;
        const std::string_view profile =
            argc == 7 ? std::string_view(argv[6]) : artifact::kDigestProfile;
        auto result = artifact::project_runtime_identity_source(
            *bytes, argv[3], schema, {std::string(profile), std::string(expected_sha256)});
        if (!result) {
            std::cerr << result.error().code << " at " << result.error().path << '\n';
            return 1;
        }
        // The payload is exact ASCII with no newline; use the existing
        // staged Python publisher for file-pair publication.
        std::cout << result.value().canonical_bytes;
        std::cout.flush();
        return std::cout ? 0 : 1;
    }
    const bool read_pair = argc == 7 && std::string_view(argv[1]) == "read-pair";
    if (argc != 4 && !read_pair) {
        std::cerr << "usage: ef_runtime_identity_artifact_check <directory> <kind> <sha256>\n"
                     "       ef_runtime_identity_artifact_check project-source <source> <kind> "
                     "<source-sha256> [<schema-version> <digest-profile>]\n"
                     "       ef_runtime_identity_artifact_check read-pair <directory> <kind> "
                     "<schema-version> <digest-profile> <sha256>\n";
        return 2;
    }
    const auto directory = std::filesystem::path(argv[read_pair ? 2 : 1]);
    const std::string_view expected_kind(argv[read_pair ? 3 : 2]);
    const std::string_view expected_sha256(argv[read_pair ? 6 : 3]);
    const artifact::IdentityArtifactSelection selection{
        std::string(expected_kind),
        std::string(read_pair ? std::string_view(argv[4]) : artifact::kSchemaVersion),
        {std::string(read_pair ? std::string_view(argv[5]) : artifact::kDigestProfile),
         std::string(expected_sha256)},
    };
    if (!is_digest(expected_sha256)) {
        std::cerr << "expected digest must be lowercase SHA-256 text\n";
        return 1;
    }
    const auto sidecar = read_bounded(directory / "identity.sha256", 65);
    if (!sidecar || *sidecar != std::string(expected_sha256) + "\n") {
        std::cerr << "detached digest does not match independently selected expectation\n";
        return 1;
    }
    const auto bytes = read_bounded(directory / "identity.json", artifact::kMaxArtifactBytes);
    if (!bytes) {
        std::cerr << "cannot read bounded identity artifact bytes\n";
        return 1;
    }
    auto verified = artifact::read_verified_runtime_identity_artifact(*bytes, selection);
    if (!verified) {
        std::cerr << verified.error().code << " at " << verified.error().path << '\n';
        return 1;
    }
    // Exercise the actual native producer on the detached typed value; neither
    // the digest nor the decoded value permits live runtime reference access.
    auto reproduced = artifact::project_runtime_identity_artifact(verified.value().value());
    if (!reproduced || reproduced.value().canonical_bytes != verified.value().canonical_bytes() ||
        reproduced.value().sha256 != expected_sha256) {
        std::cerr << "native artifact reproduction mismatch\n";
        return 1;
    }
    if (read_pair) {
        // A real consumer can hand off these exact, independently selected,
        // verified bytes without reopening the original pair or using a new
        // serialization of the typed value. No extra newline is added.
        std::cout << verified.value().canonical_bytes();
        std::cout.flush();
        return std::cout ? 0 : 1;
    }
    std::cout << "verified passive identity artifact\n";
    return 0;
}
