#pragma once

#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <vector>

namespace echelon_forge::kernel {

// Compare the generic spellings of an already resolved resource root and
// candidate, ignoring trailing separators. Filesystem roots are supported;
// all other spelling/case distinctions stay exact. Neither input is resolved here.
// This is strict child containment, not an atomic filesystem open.
[[nodiscard]] bool is_resolved_resource_child(const std::filesystem::path &root,
                                              const std::filesystem::path &candidate);

// Read the existing size-checked regular-file byte span. The caller selects
// and confines the path, compares content pins, maps errors and admits data.
// As with the original owner helper, a failed read can leave a resized output;
// only a successful result authorizes consuming the returned bytes.
[[nodiscard]] bool read_size_checked_file_bytes(const std::filesystem::path &path,
                                                std::size_t expected_bytes,
                                                std::vector<std::uint8_t> &out);

} // namespace echelon_forge::kernel
