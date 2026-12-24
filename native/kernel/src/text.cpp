#include "echelon_forge/kernel/text.h"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <utility>

namespace echelon_forge::kernel {
namespace {

static_assert(sizeof(std::uint32_t) == 4);

[[nodiscard]] bool next_scalar(std::string_view value, std::size_t &index,
                               std::uint32_t &scalar) noexcept {
    const auto first = static_cast<unsigned char>(value[index++]);
    if (first < 0x80) {
        scalar = first;
        return true;
    }

    std::size_t continuation_count = 0;
    std::uint32_t minimum = 0;
    if (first >= 0xc2 && first <= 0xdf) {
        scalar = first & 0x1fU;
        continuation_count = 1;
        minimum = 0x80;
    } else if (first >= 0xe0 && first <= 0xef) {
        scalar = first & 0x0fU;
        continuation_count = 2;
        minimum = 0x800;
    } else if (first >= 0xf0 && first <= 0xf4) {
        scalar = first & 0x07U;
        continuation_count = 3;
        minimum = 0x10000;
    } else {
        return false;
    }
    if (value.size() - index < continuation_count) {
        return false;
    }
    for (std::size_t offset = 0; offset < continuation_count; ++offset) {
        const auto continuation = static_cast<unsigned char>(value[index++]);
        if ((continuation & 0xc0U) != 0x80U) {
            return false;
        }
        scalar = (scalar << 6U) | (continuation & 0x3fU);
    }
    return scalar >= minimum && scalar <= 0x10ffffU && !(scalar >= 0xd800U && scalar <= 0xdfffU);
}

} // namespace

bool Utf8Less::operator()(std::string_view lhs, std::string_view rhs) const noexcept {
    return std::lexicographical_compare(
        lhs.begin(), lhs.end(), rhs.begin(), rhs.end(), [](char left, char right) {
            return static_cast<unsigned char>(left) < static_cast<unsigned char>(right);
        });
}

bool valid_utf8_name(std::string_view value) noexcept {
    if (value.empty()) {
        return false;
    }
    for (std::size_t index = 0; index < value.size();) {
        std::uint32_t scalar = 0;
        if (!next_scalar(value, index, scalar) || scalar == 0) {
            return false;
        }
    }
    return true;
}

Result<std::u16string> utf16_sort_key(std::string_view value) {
    std::u16string result;
    result.reserve(value.size());
    for (std::size_t index = 0; index < value.size();) {
        std::uint32_t scalar = 0;
        if (!next_scalar(value, index, scalar)) {
            return Result<std::u16string>::failure(
                {"kernel.text.invalid_utf8", "$", {}, "invalid UTF-8 scalar sequence"});
        }
        if (scalar <= 0xffffU) {
            result.push_back(static_cast<char16_t>(scalar));
        } else {
            scalar -= 0x10000U;
            result.push_back(static_cast<char16_t>(0xd800U + (scalar >> 10U)));
            result.push_back(static_cast<char16_t>(0xdc00U + (scalar & 0x3ffU)));
        }
    }
    return Result<std::u16string>::success(std::move(result));
}

} // namespace echelon_forge::kernel
