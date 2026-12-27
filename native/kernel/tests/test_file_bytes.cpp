#include "echelon_forge/kernel/file_bytes.h"

#include <doctest/doctest.h>

#include <chrono>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <string>

namespace {
class TemporaryDirectory {
  public:
    TemporaryDirectory() {
        const auto clock = std::chrono::steady_clock::now().time_since_epoch().count();
        for (int attempt = 0; attempt < 100; ++attempt) {
            path = std::filesystem::temp_directory_path() /
                   ("ef-file-bytes-" + std::to_string(clock) + "-" + std::to_string(attempt));
            if (std::filesystem::create_directory(path)) return;
        }
        throw std::runtime_error("unable to create a unique test directory");
    }

    ~TemporaryDirectory() {
        std::error_code ec;
        std::filesystem::remove_all(path, ec);
    }

    TemporaryDirectory(const TemporaryDirectory &) = delete;
    TemporaryDirectory &operator=(const TemporaryDirectory &) = delete;
    std::filesystem::path path;
};
} // namespace

TEST_SUITE("resource file bytes") {
    TEST_CASE("resolved resource child preserves exact root boundaries") {
        TemporaryDirectory temporary;
        const auto owner = temporary.path / "owner";
        const auto sibling = temporary.path / "owner-outside";
        std::filesystem::create_directory(owner);
        std::filesystem::create_directory(sibling);
        const auto root = std::filesystem::weakly_canonical(owner);
        const auto child = std::filesystem::weakly_canonical(owner / "sample.bin");
        const auto external = std::filesystem::weakly_canonical(sibling / "sample.bin");
        CHECK(echelon_forge::kernel::is_resolved_resource_child(root, child));
        CHECK_FALSE(echelon_forge::kernel::is_resolved_resource_child(root, root));
        CHECK_FALSE(echelon_forge::kernel::is_resolved_resource_child(root, external));
        CHECK_FALSE(echelon_forge::kernel::is_resolved_resource_child(root, temporary.path));
    }

    TEST_CASE("resolved resource child handles trailing separators and filesystem roots") {
        TemporaryDirectory temporary;
        const auto root = std::filesystem::weakly_canonical(temporary.path);
        const auto trailing_root = root / "";
        const auto child = root / "sample.bin";
        CHECK_FALSE(echelon_forge::kernel::is_resolved_resource_child(root, trailing_root));
        CHECK_FALSE(echelon_forge::kernel::is_resolved_resource_child(trailing_root, root));
        CHECK_FALSE(
            echelon_forge::kernel::is_resolved_resource_child(trailing_root, trailing_root));
        CHECK(echelon_forge::kernel::is_resolved_resource_child(trailing_root, child));
        CHECK(echelon_forge::kernel::is_resolved_resource_child(root, child / ""));
        const auto filesystem_root = root.root_path();
        REQUIRE_FALSE(filesystem_root.empty());
        CHECK(echelon_forge::kernel::is_resolved_resource_child(filesystem_root,
                                                                filesystem_root / "sample.bin"));
        CHECK_FALSE(
            echelon_forge::kernel::is_resolved_resource_child(filesystem_root, filesystem_root));
        CHECK_FALSE(echelon_forge::kernel::is_resolved_resource_child({}, child));
#ifdef _WIN32
        CHECK(echelon_forge::kernel::is_resolved_resource_child("C:/", "C:/sample.bin"));
        CHECK_FALSE(echelon_forge::kernel::is_resolved_resource_child("C:/", "D:/sample.bin"));
        CHECK(echelon_forge::kernel::is_resolved_resource_child("//server/share/",
                                                                "//server/share/sample.bin"));
        CHECK_FALSE(
            echelon_forge::kernel::is_resolved_resource_child("//server/share", "//server/share/"));
#else
        CHECK(echelon_forge::kernel::is_resolved_resource_child("/", "/sample.bin"));
#endif
    }

    TEST_CASE("size checked read preserves exact owned binary bytes") {
        TemporaryDirectory temporary;
        const auto path = temporary.path / "sample.bin";
        const std::string expected{"a\0\r\n", 4};
        {
            std::ofstream stream(path, std::ios::binary);
            stream.write(expected.data(), static_cast<std::streamsize>(expected.size()));
            REQUIRE(stream.good());
        }
        std::vector<std::uint8_t> actual;
        REQUIRE(echelon_forge::kernel::read_size_checked_file_bytes(path, expected.size(), actual));
        const std::vector<std::uint8_t> wanted{'a', 0, 13, 10};
        CHECK(actual == wanted);

        // File replacement does not change the bytes already handed to the owner.
        {
            std::ofstream stream(path, std::ios::binary | std::ios::trunc);
            stream << "new!";
            REQUIRE(stream.good());
        }
        CHECK(actual == wanted);
    }

    TEST_CASE("file-kind and length rejections preserve pre-read output") {
        TemporaryDirectory temporary;
        const auto path = temporary.path / "empty.bin";
        {
            std::ofstream stream(path, std::ios::binary);
            REQUIRE(stream.good());
        }
        std::vector<std::uint8_t> actual{42};
        CHECK_FALSE(echelon_forge::kernel::read_size_checked_file_bytes(path, 1, actual));
        CHECK_FALSE(echelon_forge::kernel::read_size_checked_file_bytes(temporary.path, 0, actual));
        CHECK_FALSE(echelon_forge::kernel::read_size_checked_file_bytes(
            temporary.path / "missing.bin", 0, actual));
        CHECK(actual == std::vector<std::uint8_t>{42});
        REQUIRE(echelon_forge::kernel::read_size_checked_file_bytes(path, 0, actual));
        CHECK(actual.empty());
    }
}
