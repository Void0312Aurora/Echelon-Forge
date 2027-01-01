#pragma once

#include <cstddef>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

// The selected terrain closure and its native envelope share only these
// little-endian fields. Each owner checks its own schema and population.
namespace environment::terrain_bytes {

template <typename Buffer> void append_u32(Buffer &out, std::uint32_t value) {
    for (unsigned shift = 0; shift < 32; shift += 8)
        out.push_back(static_cast<typename Buffer::value_type>((value >> shift) & 0xffU));
}

template <typename Buffer> void append_u64(Buffer &out, std::uint64_t value) {
    for (unsigned shift = 0; shift < 64; shift += 8)
        out.push_back(static_cast<typename Buffer::value_type>((value >> shift) & 0xffU));
}

template <typename Buffer> void append_string(Buffer &out, std::string_view value) {
    if (value.size() > std::numeric_limits<std::uint32_t>::max())
        throw std::length_error("terrain transfer string is too large");
    append_u32(out, static_cast<std::uint32_t>(value.size()));
    out.insert(out.end(), value.begin(), value.end());
}

// Failed reads leave both the destination and the cursor unchanged.
inline bool read_u32(const std::vector<std::uint8_t> &bytes, std::size_t &cursor,
                     std::uint32_t &value) {
    if (cursor > bytes.size() || bytes.size() - cursor < 4) return false;
    value = 0;
    for (unsigned shift = 0; shift < 32; shift += 8)
        value |= static_cast<std::uint32_t>(bytes[cursor++]) << shift;
    return true;
}

inline bool read_u64(const std::vector<std::uint8_t> &bytes, std::size_t &cursor,
                     std::uint64_t &value) {
    if (cursor > bytes.size() || bytes.size() - cursor < 8) return false;
    value = 0;
    for (unsigned shift = 0; shift < 64; shift += 8)
        value |= static_cast<std::uint64_t>(bytes[cursor++]) << shift;
    return true;
}

inline bool read_string(const std::vector<std::uint8_t> &bytes, std::size_t &cursor,
                        std::string &value) {
    auto start = cursor;
    std::uint32_t size = 0;
    if (!read_u32(bytes, start, size) || size > bytes.size() - start) return false;
    value.assign(reinterpret_cast<const char *>(bytes.data() + start), size);
    cursor = start + size;
    return true;
}

} // namespace environment::terrain_bytes
