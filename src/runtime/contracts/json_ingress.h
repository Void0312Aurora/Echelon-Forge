#pragma once

#include "echelon_forge/kernel/json.h"

#include <cstddef>
#include <string_view>

namespace runtime {

// Budgets for Runtime manifest, configuration, projection, Authority and
// closed-plan documents (the root is depth zero). 320 levels keep the maintained
// 257-level integer vectors and any wrapped depth-64 request configuration, while
// the recursive passes behind admission stay well inside a 1 MiB thread stack.
// 8 MiB is about 17 times the largest maintained execution plan.
inline constexpr std::size_t kMaxJsonDepth = 320;
inline constexpr std::size_t kMaxJsonBytes = std::size_t{8} * 1024U * 1024U;

// The one place where Runtime chooses JSON budgets: the kernel reader leaves them
// to its caller. Larger or deeper input is each owner's ordinary input error.
[[nodiscard]] inline echelon_forge::kernel::Result<echelon_forge::kernel::JsonDocument>
parse_bounded_json(std::string_view bytes) {
    echelon_forge::kernel::ParseOptions options;
    options.max_bytes = kMaxJsonBytes;
    options.max_depth = kMaxJsonDepth;
    return echelon_forge::kernel::parse_json(bytes, options);
}

} // namespace runtime
