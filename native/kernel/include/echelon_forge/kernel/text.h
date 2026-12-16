#pragma once

#include "echelon_forge/kernel/result.h"

#include <string>
#include <string_view>

namespace echelon_forge::kernel {

// Byte order, independent of char signedness and the process locale.
struct Utf8Less {
    using is_transparent = void;

    [[nodiscard]] bool operator()(std::string_view lhs, std::string_view rhs) const noexcept;
};

// Structural names are nonempty UTF-8 scalar sequences with no embedded NUL.
// This does not impose a domain identifier grammar or Unicode normalization.
[[nodiscard]] bool valid_utf8_name(std::string_view value) noexcept;

// Unicode-scalar UTF-8 to UTF-16 code units, without normalization. Unlike a
// structural name, JSON text may be empty or contain embedded NUL scalars.
[[nodiscard]] Result<std::u16string> utf16_sort_key(std::string_view value);

} // namespace echelon_forge::kernel
