#pragma once

#include <echelon_forge/kernel/declarations.h>

#include <cstddef>
#include <cstdint>
#include <string>

namespace runtime::content {

// The locator is not identity or executable/spawn authority. Expected facts
// must be selected independently of the candidate manifest and its members.
struct UnitCatalogRequest {
    std::string manifest_path;
    std::string catalog_id;
    std::string exact_version;
    echelon_forge::kernel::ContentPin manifest_pin;
};

enum class UnitCatalogAdmission : std::uint8_t { Admitted, Rejected, UnsupportedBackend };

// A detached outcome, not a current-world handle or a permission grant.
struct UnitCatalogResult {
    UnitCatalogAdmission status = UnitCatalogAdmission::Rejected;
    std::string diagnostic;
    std::string catalog_id;
    std::string exact_version;
    std::string manifest_sha256;
    std::size_t definition_count = 0;

    [[nodiscard]] bool admitted() const noexcept {
        return status == UnitCatalogAdmission::Admitted;
    }
};

} // namespace runtime::content
