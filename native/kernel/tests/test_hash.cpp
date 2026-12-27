#include "echelon_forge/kernel/hash.h"

#include <doctest/doctest.h>

#include <array>
#include <cstddef>
#include <locale>
#include <ostream>
#include <string>
#include <string_view>

namespace {
struct GroupedDigits final : std::numpunct<char> {
    char do_thousands_sep() const override { return ','; }
    std::string do_grouping() const override { return "\1"; }
};

struct GlobalLocaleGuard {
    const std::locale previous;

    explicit GlobalLocaleGuard(const std::locale &locale) : previous(std::locale::global(locale)) {}
    ~GlobalLocaleGuard() { std::locale::global(previous); }
};
} // namespace

TEST_SUITE("sha256") {
    TEST_CASE("shared primitive matches standard vectors") {
        CHECK(echelon_forge::kernel::sha256_hex("") ==
              "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
        CHECK(echelon_forge::kernel::sha256_hex("abc") ==
              "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
        CHECK(echelon_forge::kernel::sha256_hex("The quick brown fox jumps over the lazy dog") ==
              "d7a8fbb307d7809469ca9abcb0082e4f8d5651e46d3cdb762d02d0bf37c9e592");
    }

    TEST_CASE("shared primitive handles binary and block boundaries") {
        std::string binary(256, '\0');
        for (std::size_t index = 0; index < binary.size(); ++index) {
            binary[index] = static_cast<char>(index);
        }
        CHECK(echelon_forge::kernel::sha256_hex(binary) ==
              "40aff2e9d2d8922e47afd4648e6967497158785fbd1da870e7110266bf944880");

        std::string block_boundary(55, 'a');
        CHECK(echelon_forge::kernel::sha256_hex(block_boundary) ==
              "9f4390f8d30c2dd92ec9f095b65e2b9ae9b0a925a5258e241c9f1e910f734318");
        block_boundary.push_back('a');
        CHECK(echelon_forge::kernel::sha256_hex(block_boundary) ==
              "b35439a4ac6f0948b6d6f9e3c6af0f5f590ce20f1bde7090ef7970686ec6738a");
    }

    TEST_CASE("padding matches standard digests on both sides of every block boundary") {
        struct Vector {
            std::size_t size;
            std::string_view digest;
        };
        const std::array vectors = {
            Vector{57, "f13b2d724659eb3bf47f2dd6af1accc87b81f09f59f2b75e5c0bed6589dfe8c6"},
            Vector{63, "7d3e74a05d7db15bce4ad9ec0658ea98e3f06eeecf16b4c6fff2da457ddc2f34"},
            Vector{64, "ffe054fe7ae0cb6dc65c3af9b61d5209f439851db43d0ba5997337df154668eb"},
            Vector{65, "635361c48bb9eab14198e76ea8ab7f1a41685d6ad62aa9146d301d4f17eb0ae0"},
            Vector{119, "31eba51c313a5c08226adf18d4a359cfdfd8d2e816b13f4af952f7ea6584dcfb"},
            Vector{120, "2f3d335432c70b580af0e8e1b3674a7c020d683aa5f73aaaedfdc55af904c21c"},
            Vector{127, "c57e9278af78fa3cab38667bef4ce29d783787a2f731d4e12200270f0c32320a"},
            Vector{128, "6836cf13bac400e9105071cd6af47084dfacad4e5e302c94bfed24e013afb73e"},
            Vector{1000, "41edece42d63e8d9bf515a9ba6932e1c20cbc9f5a5d134645adb5db1b9737ea3"},
        };
        for (const auto &vector : vectors) {
            CAPTURE(vector.size);
            CHECK(echelon_forge::kernel::sha256_hex(std::string(vector.size, 'a')) ==
                  vector.digest);
        }
        // The final block holds only a NUL: neither length nor data may be trimmed.
        CHECK(echelon_forge::kernel::sha256_hex(std::string(64, 'a') + std::string(1, '\0')) ==
              "597756d4e75277b687fb68b19d52bffc45d496357a969f283d0678de21e9b0b4");
    }

    TEST_CASE("shared primitive is independent of global numeric grouping") {
        const GlobalLocaleGuard locale(std::locale(std::locale::classic(), new GroupedDigits));
        CHECK(echelon_forge::kernel::sha256_hex("") ==
              "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
        CHECK(echelon_forge::kernel::sha256_hex("abc") ==
              "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    }
}
