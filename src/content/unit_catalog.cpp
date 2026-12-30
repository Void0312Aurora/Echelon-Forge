#include "content/unit_catalog.h"

#include "content/unit_definition_loader.h"
#include "echelon_forge/kernel/declarations.h"
#include "echelon_forge/kernel/file_bytes.h"
#include "echelon_forge/kernel/hash.h"
#include "echelon_forge/kernel/json.h"

#include <filesystem>
#include <nlohmann/json.hpp>
#include <stdexcept>
#include <unordered_set>

namespace content {
namespace {
namespace kernel = echelon_forge::kernel;
namespace fs = std::filesystem;

void require(bool condition, std::string message) {
    if (!condition) throw std::invalid_argument("unit_catalog." + std::move(message));
}

void require_raw_pin(const kernel::ContentPin &pin) {
    require(pin.profile == "raw-file-sha256.v1" && pin.digest.size() == 64 &&
                pin.digest.find_first_not_of("0123456789abcdef") == std::string::npos,
            "raw_pin_required");
}

std::string read_bytes(const fs::path &path) {
    // This version admits local regular JSON inputs of at most 16 MiB each.
    const auto size = fs::file_size(path);
    require(size > 0 && size <= 16 * 1024 * 1024, "file_size_invalid:" + path.string());
    std::vector<std::uint8_t> bytes;
    require(kernel::read_size_checked_file_bytes(path, static_cast<std::size_t>(size), bytes),
            "file_read_failed:" + path.string());
    return std::string(bytes.begin(), bytes.end());
}

void validate_json(const std::string &bytes) {
    // Reuse the structural ingress for UTF-8 and decoded duplicate-key checks;
    // the existing content mapper remains the sole domain interpreter.
    const auto parsed = kernel::parse_json(bytes);
    require(static_cast<bool>(parsed), "json_invalid");
}

void exact_fields(const nlohmann::json &value, std::initializer_list<const char *> fields) {
    require(value.is_object() && value.size() == fields.size(), "object_fields_invalid");
    for (const auto *field : fields)
        require(value.contains(field), "object_fields_invalid");
}
} // namespace

std::shared_ptr<const UnitCatalogSnapshot>
read_unit_catalog(const std::string &manifest_path, const std::string &catalog_id,
                  const std::string &exact_version, const kernel::ContentPin &manifest_pin) {
    require_raw_pin(manifest_pin);
    require(!catalog_id.empty() && !exact_version.empty(), "selection_identity_required");
    auto snapshot = std::shared_ptr<UnitCatalogSnapshot>(new UnitCatalogSnapshot);
    try {
        const auto path = fs::canonical(manifest_path);
        const auto root_path = path.parent_path();
        snapshot->manifest_bytes_ = read_bytes(path);
        snapshot->manifest_sha256_ = kernel::sha256_hex(snapshot->manifest_bytes_);
        require(snapshot->manifest_sha256_ == manifest_pin.digest, "manifest_pin_mismatch");
        validate_json(snapshot->manifest_bytes_);
        const auto manifest = nlohmann::json::parse(snapshot->manifest_bytes_);
        exact_fields(manifest, {"schema_version", "catalog_id", "exact_version", "members"});
        require(manifest.at("schema_version") == "echelon_forge.unit_catalog.v1",
                "schema_version_unsupported");
        require(manifest.at("catalog_id") == catalog_id &&
                    manifest.at("exact_version") == exact_version,
                "selection_identity_mismatch");
        const auto &members = manifest.at("members");
        require(members.is_array() && !members.empty() && members.size() <= 4096,
                "members_required");
        std::unordered_set<std::string> paths;
        for (const auto &member : members) {
            exact_fields(member, {"path", "kind", "content_pin"});
            const auto name = member.at("path").get<std::string>();
            const fs::path relative(name);
            require(!name.empty() && !relative.is_absolute() &&
                        name.find_first_of("\\:") == std::string::npos &&
                        name.find('\0') == std::string::npos && relative.generic_string() == name,
                    "member_path_invalid");
            for (const auto &part : relative) {
                require(part != "." && part != ".." && !part.empty(), "member_path_invalid");
            }
            require(paths.insert(name).second, "member_path_duplicate:" + name);
            const auto kind = member.at("kind").get<std::string>();
            require(kind == "unit_definitions" || kind == "vulnerability_evidence",
                    "member_kind_unsupported:" + kind);
            const auto &pin_json = member.at("content_pin");
            exact_fields(pin_json, {"profile", "digest"});
            const kernel::ContentPin pin{pin_json.at("profile").get<std::string>(),
                                         pin_json.at("digest").get<std::string>()};
            require_raw_pin(pin);
            const auto resolved = fs::canonical(root_path / relative);
            require(kernel::is_resolved_resource_child(root_path, resolved) && resolved != path,
                    "member_path_outside_root:" + name);
            auto bytes = read_bytes(resolved);
            require(kernel::sha256_hex(bytes) == pin.digest, "member_pin_mismatch:" + name);
            validate_json(bytes);
            snapshot->members_.push_back({name, kind, std::move(bytes)});
        }
        std::string error;
        if (!parse_selected_unit_catalog_members(snapshot->members_, snapshot->definitions_,
                                                 &error)) {
            throw std::invalid_argument("unit_catalog.content_rejected:" + error);
        }
    } catch (const fs::filesystem_error &error) {
        throw std::invalid_argument("unit_catalog.file_unavailable:" + std::string(error.what()));
    } catch (const nlohmann::json::exception &error) {
        throw std::invalid_argument("unit_catalog.json_invalid:" + std::string(error.what()));
    } catch (const std::out_of_range &error) {
        throw std::invalid_argument("unit_catalog.content_value_invalid:" +
                                    std::string(error.what()));
    }
    snapshot->catalog_id_ = catalog_id;
    snapshot->exact_version_ = exact_version;
    return snapshot;
}

} // namespace content
