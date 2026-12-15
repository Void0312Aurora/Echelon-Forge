#pragma once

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

} // namespace echelon_forge::kernel
