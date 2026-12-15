#include "echelon_forge/kernel/text.h"

#include <algorithm>
#include <cstddef>

namespace echelon_forge::kernel {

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
        const auto first = static_cast<unsigned char>(value[index]);
        if (first == 0) {
            return false;
        }
        if (first < 0x80) {
            ++index;
            continue;
        }

        std::size_t continuation_count = 0;
        unsigned char second_min = 0x80;
        unsigned char second_max = 0xbf;
        if (first >= 0xc2 && first <= 0xdf) {
            continuation_count = 1;
        } else if (first >= 0xe0 && first <= 0xef) {
            continuation_count = 2;
            if (first == 0xe0) {
                second_min = 0xa0; // No overlong three-byte sequences.
            } else if (first == 0xed) {
                second_max = 0x9f; // No UTF-16 surrogate scalar values.
            }
        } else if (first >= 0xf0 && first <= 0xf4) {
            continuation_count = 3;
            if (first == 0xf0) {
                second_min = 0x90; // No overlong four-byte sequences.
            } else if (first == 0xf4) {
                second_max = 0x8f; // At most U+10FFFF.
            }
        } else {
            return false;
        }

        if (value.size() - index - 1 < continuation_count) {
            return false;
        }
        const auto second = static_cast<unsigned char>(value[index + 1]);
        if (second < second_min || second > second_max) {
            return false;
        }
        for (std::size_t offset = 2; offset <= continuation_count; ++offset) {
            const auto next = static_cast<unsigned char>(value[index + offset]);
            if (next < 0x80 || next > 0xbf) {
                return false;
            }
        }
        index += continuation_count + 1;
    }
    return true;
}

} // namespace echelon_forge::kernel
