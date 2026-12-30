#pragma once

#include <echelon_forge/kernel/declarations.h>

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

} // namespace runtime::content
