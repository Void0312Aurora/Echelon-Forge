#pragma once

#include "echelon_forge/kernel/result.h"

#include <string>

namespace echelon_forge::kernel {
class JsonCursor;
}

namespace runtime::composition {

// Runtime v1 owns these bytes and their signed-int64/no-float number profile.
// Structural decoding, duplicate rejection and cursor paths belong to kernel.
// This helper does not impose the later identity boundary's ASCII admission.
[[nodiscard]] echelon_forge::kernel::Result<std::string>
canonical_runtime_configuration(const echelon_forge::kernel::JsonCursor &value);

} // namespace runtime::composition
