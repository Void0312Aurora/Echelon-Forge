#include "echelon_forge/kernel/file_bytes.h"

#include <fstream>
#include <system_error>

namespace echelon_forge::kernel {

bool is_resolved_resource_child(const std::filesystem::path &root,
                                const std::filesystem::path &candidate) {
    auto root_text = root.generic_string();
    auto candidate_text = candidate.generic_string();
    // A trailing separator does not make a directory its own child. Keep the
    // POSIX root separator; a drive or UNC root still matches at its separator.
    while (root_text.size() > 1 && root_text.back() == '/') {
        root_text.pop_back();
    }
    while (candidate_text.size() > 1 && candidate_text.back() == '/') {
        candidate_text.pop_back();
    }
    return !root_text.empty() && candidate_text.size() > root_text.size() &&
           candidate_text.compare(0, root_text.size(), root_text) == 0 &&
           (root_text.back() == '/' || candidate_text[root_text.size()] == '/');
}

bool read_size_checked_file_bytes(const std::filesystem::path &path, std::size_t expected_bytes,
                                  std::vector<std::uint8_t> &out) {
    std::error_code ec;
    if (!std::filesystem::is_regular_file(path, ec) || ec) {
        return false;
    }
    const auto actual_bytes = std::filesystem::file_size(path, ec);
    if (ec || actual_bytes != expected_bytes) {
        return false;
    }
    std::ifstream file(path, std::ios::binary);
    if (!file) return false;
    out.resize(expected_bytes);
    file.read(reinterpret_cast<char *>(out.data()), static_cast<std::streamsize>(expected_bytes));
    return file.good() || file.gcount() == static_cast<std::streamsize>(expected_bytes);
}

} // namespace echelon_forge::kernel
