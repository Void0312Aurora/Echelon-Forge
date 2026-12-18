#include "echelon_forge/kernel/file_bytes.h"

#include <fstream>
#include <system_error>

namespace echelon_forge::kernel {

bool is_resolved_resource_child(const std::filesystem::path &root,
                                const std::filesystem::path &candidate) {
    const auto root_text = root.generic_string();
    const auto candidate_text = candidate.generic_string();
    return candidate_text.size() > root_text.size() &&
           candidate_text.compare(0, root_text.size(), root_text) == 0 &&
           candidate_text[root_text.size()] == '/';
}

bool read_size_checked_file_bytes(const std::filesystem::path &path, std::size_t expected_bytes,
                                  std::vector<std::uint8_t> &out) {
    std::error_code ec;
    if (!std::filesystem::is_regular_file(path, ec) ||
        std::filesystem::file_size(path, ec) != expected_bytes) {
        return false;
    }
    std::ifstream file(path, std::ios::binary);
    if (!file) return false;
    out.resize(expected_bytes);
    file.read(reinterpret_cast<char *>(out.data()), static_cast<std::streamsize>(expected_bytes));
    return file.good() || file.gcount() == static_cast<std::streamsize>(expected_bytes);
}

} // namespace echelon_forge::kernel
