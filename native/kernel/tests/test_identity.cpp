#include "echelon_forge/kernel/identity.h"
#include "echelon_forge/kernel/json.h"
#include "echelon_forge/kernel/text.h"

#include <doctest/doctest.h>

#include <array>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace kernel = echelon_forge::kernel;

TEST_SUITE("kernel_integer_identity") {
    TEST_CASE("integer profile escapes only JSON metacharacters and C0 controls") {
        const auto canonical = [](const std::string &json) {
            const auto document = kernel::parse_json(json);
            REQUIRE(document);
            const auto encoded = kernel::canonical_json_integer_utf16(document.value().root());
            REQUIRE(encoded);
            return encoded.value();
        };
        constexpr std::string_view digits = "0123456789abcdef";
        for (unsigned value = 0; value < 0x20U; ++value) {
            const auto hex = std::string("\\u00") + digits[value >> 4U] + digits[value & 0xfU];
            std::string expected = hex;
            switch (value) {
            case '\b':
                expected = "\\b";
                break;
            case '\t':
                expected = "\\t";
                break;
            case '\n':
                expected = "\\n";
                break;
            case '\f':
                expected = "\\f";
                break;
            case '\r':
                expected = "\\r";
                break;
            default:
                break;
            }
            CAPTURE(value);
            // Alone, and between bytes that are copied verbatim, as name and value.
            CHECK(canonical("\"" + hex + "\"") == "\"" + expected + "\"");
            CHECK(canonical("{\"a" + hex + "b\":\"" + hex + "c" + hex + "\"}") ==
                  "{\"a" + expected + "b\":\"" + expected + "c" + expected + "\"}");
        }
        // Keep raw JSON containing // outside macros for the traditional MSVC preprocessor.
        const auto escaped = canonical(R"("\u0022\u005c\u002f\/")");
        const std::string expected_escapes = R"("\"\\//")";
        CHECK(escaped == expected_escapes);
        // DEL, C1 controls and the JavaScript line separators stay literal UTF-8.
        CHECK(canonical(R"("\u007f\u0080\u2028\u2029")") ==
              "\"\x7f\xc2\x80\xe2\x80\xa8\xe2\x80\xa9\"");
    }

    TEST_CASE("UTF16 sort keys preserve scalar boundaries empty text NUL and no normalization") {
        struct ScalarCase {
            std::string_view utf8;
            std::u16string utf16;
        };
        const std::array cases = {
            ScalarCase{"", {}},
            ScalarCase{std::string_view("\0", 1), {char16_t{0}}},
            ScalarCase{"\x7f", {char16_t{0x7f}}},
            ScalarCase{"\xc2\x80", {char16_t{0x80}}},
            ScalarCase{"\xdf\xbf", {char16_t{0x7ff}}},
            ScalarCase{"\xe0\xa0\x80", {char16_t{0x800}}},
            ScalarCase{"\xed\x9f\xbf", {char16_t{0xd7ff}}},
            ScalarCase{"\xee\x80\x80", {char16_t{0xe000}}},
            ScalarCase{"\xf0\x90\x80\x80", {char16_t{0xd800}, char16_t{0xdc00}}},
            ScalarCase{"\xf4\x8f\xbf\xbf", {char16_t{0xdbff}, char16_t{0xdfff}}},
            ScalarCase{"e\xcc\x81", {char16_t{0x65}, char16_t{0x301}}},
            ScalarCase{"\xc3\xa9", {char16_t{0xe9}}},
        };
        for (const auto &fixture : cases) {
            const auto result = kernel::utf16_sort_key(fixture.utf8);
            REQUIRE(result);
            CHECK(result.value() == fixture.utf16);
        }
        CHECK(kernel::utf16_sort_key("\xf0\x90\x80\x80").value() <
              kernel::utf16_sort_key("\xee\x80\x80").value());
        CHECK_FALSE(kernel::valid_utf8_name(""));
        CHECK_FALSE(kernel::valid_utf8_name(std::string_view("\0", 1)));
        CHECK(kernel::valid_utf8_name("\xf0\x90\x80\x80"));
        for (const auto malformed :
             {"\x80", "\xc0\x80", "\xc2", "\xc2\x20", "\xe0\x80\x80", "\xe0\xa0", "\xed\xa0\x80",
              "\xed\xbf\xbf", "\xf0\x80\x80\x80", "\xf0\x90\x80", "\xf0\x90\x20\x80",
              "\xf4\x90\x80\x80", "\xf5\x80\x80\x80", "\xff"}) {
            const auto result = kernel::utf16_sort_key(malformed);
            REQUIRE_FALSE(result);
            CHECK(result.error().code == "kernel.text.invalid_utf8");
            CHECK(result.error().path == "$");
            CHECK_FALSE(kernel::valid_utf8_name(malformed));
        }
    }

    TEST_CASE("integer profile emits nested UTF16 objects directly with exact scalar bytes") {
        const std::string input =
            R"({"\ue000":{"\ue000":1,"\ud800\udc00":2},"\ud800\udc00":"\ud83d\ude00","a":["e\u0301","\u00e9","\u0000","\udbff\udfff"]})";
        const std::string expected =
            std::string("{\"a\":[\"e\xcc\x81\",\"\xc3\xa9\",\"\\u0000\",\"\xf4\x8f\xbf\xbf\"],\"") +
            "\xf0\x90\x80\x80\":\"\xf0\x9f\x98\x80\",\"\xee\x80\x80\":{\"\xf0\x90\x80\x80\":2,"
            "\"\xee\x80\x80\":1}}";
        const auto document = kernel::parse_json(input);
        REQUIRE(document);
        const auto canonical = kernel::canonical_json_integer_utf16(document.value().root());
        REQUIRE(canonical);
        CHECK(canonical.value() == expected);
        const auto repeated = kernel::parse_json(expected);
        REQUIRE(repeated);
        CHECK(kernel::canonical_json_integer_utf16(repeated.value().root()).value() == expected);

        const auto numeric_keys = kernel::parse_json(
            R"({"2":2,"10":10,"0":0,"4294967295":4294967295,"array":[null,true,false,-1,0,1]})");
        REQUIRE(numeric_keys);
        CHECK(kernel::canonical_json_integer_utf16(numeric_keys.value().root()).value() ==
              R"({"0":0,"10":10,"2":2,"4294967295":4294967295,"array":[null,true,false,-1,0,1]})");
    }

    TEST_CASE("integer profile preserves JSON string escaping without NFC or ASCII admission") {
        const auto document = kernel::parse_json(
            R"({"":"\"\\/\b\f\n\r\t\u0001\u001f\u2028\u2029","\u0000":["e\u0301","\u00e9"]})");
        REQUIRE(document);
        const std::string expected =
            std::string(R"({"":"\"\\/\b\f\n\r\t\u0001\u001f)") +
            "\xe2\x80\xa8\xe2\x80\xa9\",\"\\u0000\":[\"e\xcc\x81\",\"\xc3\xa9\"]}";
        const auto canonical = kernel::canonical_json_integer_utf16(document.value().root());
        REQUIRE(canonical);
        CHECK(canonical.value() == expected);
    }

    TEST_CASE("control object names sort by decoded units rather than their escaped spelling") {
        const auto document = kernel::parse_json(
            R"({"a":4,"\u0001":2,"\u0000":1,"":0,"\t":3,"\ud800\udc00":5,"\ue000":6})");
        REQUIRE(document);
        const std::string expected = std::string(R"({"":0,"\u0000":1,"\u0001":2,"\t":3,"a":4,")") +
                                     "\xf0\x90\x80\x80\":5,\"\xee\x80\x80\":6}";
        const auto canonical = kernel::canonical_json_integer_utf16(document.value().root());
        REQUIRE(canonical);
        CHECK(canonical.value() == expected);
        CHECK(document.value().root().member(std::string_view("\0", 1)));
        CHECK(document.value().root().member(std::string_view("\1", 1)));
    }

    TEST_CASE("nested authority arrays and objects have no inherited Runtime depth budget") {
        std::string input = "{\"z\":9007199254740991,\"a\":-9007199254740991}";
        std::string expected = "{\"a\":-9007199254740991,\"z\":9007199254740991}";
        std::string unsafe = "9007199254740992";
        std::string path = "$";
        for (std::size_t index = 0; index < 128; ++index) {
            input = "{\"node\":[" + input + "]}";
            expected = "{\"node\":[" + expected + "]}";
            unsafe = "{\"node\":[" + unsafe + "]}";
            path += ".node[0]";
        }
        const auto document = kernel::parse_json(input);
        REQUIRE(document);
        const auto canonical = kernel::canonical_json_integer_utf16(document.value().root());
        REQUIRE(canonical);
        CHECK(canonical.value() == expected);
        const auto unsafe_document = kernel::parse_json(unsafe);
        REQUIRE(unsafe_document);
        const auto rejected = kernel::canonical_json_integer_utf16(unsafe_document.value().root());
        REQUIRE_FALSE(rejected);
        CHECK(rejected.error().code == "kernel.identity.number_out_of_range");
        CHECK(rejected.error().path == path);
    }

    TEST_CASE("safe integer enforcement is recursive and does not narrow structural parsing") {
        const auto admitted = kernel::parse_json(
            R"({"bounds":[-9007199254740991,9007199254740991],"empty":{},"list":[]})");
        REQUIRE(admitted);
        CHECK(kernel::canonical_json_integer_utf16(admitted.value().root()).value() ==
              R"({"bounds":[-9007199254740991,9007199254740991],"empty":{},"list":[]})");
        for (const auto token : {"9007199254740992", "-9007199254740992", "9223372036854775807",
                                 "-9223372036854775808", "18446744073709551615"}) {
            const auto document =
                kernel::parse_json(std::string("{\"nested\":[{\"n\":") + token + "}]}");
            REQUIRE(document);
            const auto canonical = kernel::canonical_json_integer_utf16(document.value().root());
            REQUIRE_FALSE(canonical);
            CHECK(canonical.error().code == "kernel.identity.number_out_of_range");
            CHECK(canonical.error().path == "$.nested[0].n");
        }
        for (const auto token : {"1.0", "1e0", "-0.0", "1.5", "1e-6"}) {
            const auto document = kernel::parse_json(std::string("[") + token + "]");
            REQUIRE(document);
            const auto canonical = kernel::canonical_json_integer_utf16(document.value().root());
            REQUIRE_FALSE(canonical);
            CHECK(canonical.error().code == "kernel.identity.noninteger_number");
            CHECK(canonical.error().path == "$[0]");
        }
        // Structural typed reads still preserve their original signed-int64 domain.
        const auto int64_document = kernel::parse_json("9223372036854775807");
        REQUIRE(int64_document);
        CHECK(kernel::read_int64(int64_document.value().root()).value() ==
              std::int64_t{9223372036854775807LL});
        const auto unsigned_document = kernel::parse_json("9007199254740992");
        REQUIRE(unsigned_document);
        CHECK(unsigned_document.value().root().kind() == kernel::JsonKind::unsigned_integer);
        CHECK(kernel::read_int64(unsigned_document.value().root()).value() ==
              std::int64_t{9007199254740992LL});
        CHECK_FALSE(kernel::canonical_json_integer_utf16(unsigned_document.value().root()));

        // Token spelling stays an owner ingress rule, not a new parse_json rule.
        const auto negative_zero = kernel::parse_json("-0");
        REQUIRE(negative_zero);
        CHECK(kernel::canonical_json_integer_utf16(negative_zero.value().root()).value() == "0");
    }

    TEST_CASE("structural BOM acceptance does not establish an owner token profile") {
        const auto document = kernel::parse_json(std::string("\xEF\xBB\xBF") + R"({"n":-0})");
        REQUIRE(document);
        const auto canonical = kernel::canonical_json_integer_utf16(document.value().root());
        REQUIRE(canonical);
        CHECK(canonical.value() == R"({"n":0})");
        // The cursor records the value, not whether the owner rejected source BOM/-0.
        CHECK(kernel::read_int64(document.value().root().member("n").value()).value() == 0);
    }
}
