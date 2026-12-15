#pragma once

#include <cstddef>
#include <cstdint>
#include <limits>
#include <span>

namespace echelon_forge::kernel::detail {

// Private numeric leaf used by the real replacement transaction. Check every
// staged suffix slot before changing any; no allocation or narrowed counters.
[[nodiscard]] inline bool advance_scope_generations(std::span<std::uint64_t> staged,
                                                    std::size_t first) noexcept {
    if (first > staged.size()) {
        return false;
    }
    for (std::size_t index = first; index < staged.size(); ++index) {
        if (staged[index] == std::numeric_limits<std::uint64_t>::max()) {
            return false;
        }
    }
    for (std::size_t index = first; index < staged.size(); ++index) {
        ++staged[index];
    }
    return true;
}

} // namespace echelon_forge::kernel::detail
