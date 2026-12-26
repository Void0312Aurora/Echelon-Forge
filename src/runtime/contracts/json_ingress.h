#pragma once

#include "echelon_forge/kernel/json.h"

#include <cstddef>
#include <string_view>

namespace runtime {

// Nesting budget for Runtime manifest, configuration, projection, Authority and
// closed-plan documents (the root is depth zero). It keeps the maintained
// 257-level integer vectors and any wrapped depth-64 request configuration, while
// the recursive passes behind admission stay well inside a 1 MiB thread stack.
inline constexpr std::size_t kMaxJsonDepth = 320;

// The kernel reader leaves budgets to its caller. Every owner that traverses the
// result recursively starts here, so deeper input is its ordinary input error.
[[nodiscard]] inline echelon_forge::kernel::Result<echelon_forge::kernel::JsonDocument>
parse_bounded_json(std::string_view bytes) {
    echelon_forge::kernel::ParseOptions options;
    options.max_depth = kMaxJsonDepth;
    return echelon_forge::kernel::parse_json(bytes, options);
}

} // namespace runtime
