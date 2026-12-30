#pragma once

#include <memory>
#include <string>
#include <vector>

#include "content/unit_definition.h"

namespace echelon_forge::kernel {
struct ContentPin;
}

namespace content {

struct UnitCatalogMember {
    std::string path;
    std::string kind;
    std::string bytes;
};

// Immutable parsed content plus the actual retained input closure. Only the
// content owner constructs these; a factory still prepares its own admission.
class UnitCatalogSnapshot {
  public:
    [[nodiscard]] const std::string &catalog_id() const noexcept { return catalog_id_; }
    [[nodiscard]] const std::string &exact_version() const noexcept { return exact_version_; }
    [[nodiscard]] const std::string &manifest_sha256() const noexcept { return manifest_sha256_; }
    [[nodiscard]] const std::vector<UnitDefinition> &definitions() const noexcept {
        return definitions_;
    }

  private:
    UnitCatalogSnapshot() = default;
    friend std::shared_ptr<const UnitCatalogSnapshot>
    read_unit_catalog(const std::string &, const std::string &, const std::string &,
                      const echelon_forge::kernel::ContentPin &);

    std::string catalog_id_;
    std::string exact_version_;
    std::string manifest_sha256_;
    std::string manifest_bytes_;
    std::vector<UnitCatalogMember> members_;
    std::vector<UnitDefinition> definitions_;
};

// No recursive directory walk or name/path fallback. Invalid selected content
// raises invalid_argument before any factory or World is changed.
[[nodiscard]] std::shared_ptr<const UnitCatalogSnapshot>
read_unit_catalog(const std::string &manifest_path, const std::string &catalog_id,
                  const std::string &exact_version,
                  const echelon_forge::kernel::ContentPin &manifest_pin);

} // namespace content
