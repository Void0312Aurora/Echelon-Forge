#pragma once

#include <cstdint>

namespace runtime::environment {

// Exact storage permutation, not a numerical resolution or a source admission.
enum class TerrainRasterLayout : std::uint8_t { RowMajor, ColumnMajor };

} // namespace runtime::environment
