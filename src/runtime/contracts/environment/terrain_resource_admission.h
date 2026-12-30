#pragma once

#include <echelon_forge/kernel/declarations.h>

#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace runtime::environment {

// A selected existing metric resource, not caller-supplied decoded raster data.
// The Environment owner independently fixes population, file closure and geometry.
// The root is only a locator; the expected descriptor pin does not grant access.
struct TerrainResourceRequest {
    std::string resource_id;
    std::string exact_version;
    echelon_forge::kernel::ContentPin descriptor_pin;
    std::string resource_root;
    std::string horizontal_frame;
    std::string vertical_datum;
    std::string elevation_unit;
    std::string coverage_id;
    // Absent means raster only, even when companion files exist at the locator.
    // This is held metadata, never a request to change movement or visibility.
    std::optional<echelon_forge::kernel::ContentPin> field_overlay_pin = std::nullopt;
};

// Internal encoding context, not a selector on a setup/admission request.
// Only complete native history can retain already loaded, held metadata.
enum class TerrainTransferScope : std::uint8_t { TerrainOnly, WorldHistory };

// Receiver-owned, exact selected terrain closure used only by the native
// Environment owner during state transfer. The payload is an owner-defined
// canonical byte stream; the selection facts are kept beside it so bytes alone
// never become a resource identity or a permission.
struct TerrainResourceClosure {
    std::string resource_id;
    std::string exact_version;
    echelon_forge::kernel::ContentPin descriptor_pin;
    std::string horizontal_frame;
    std::string vertical_datum;
    std::string elevation_unit;
    std::string coverage_id;
    std::string payload_sha256;
    std::vector<std::uint8_t> payload;
};

enum class TerrainResourceAdmission : std::uint8_t {
    Admitted,
    UnsupportedBackend,
    UnsupportedSelection,
    SourceNotCurrent,
    ResourceRejected,
};

} // namespace runtime::environment
