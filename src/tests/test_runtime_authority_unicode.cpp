#include <doctest/doctest.h>

#include <nlohmann/json.hpp>

#include <array>
#include <fstream>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "runtime/contracts/authority/runtime_authority_contract.h"

namespace {

using Json = nlohmann::json;
namespace authority = runtime::authority_contracts;

Json unicode_release_envelope() {
    std::ifstream input(
        std::string(EF_SOURCE_ROOT) +
        "/tests/architecture/composition/fixtures/authority_cross_language_vector.v1.json");
    REQUIRE(input.good());
    const auto fixture = Json::parse(input);
    return Json::parse(fixture.at("envelope_json").get<std::string>());
}

authority::ValidationResult validate_unicode_release(Json envelope) {
    const auto payload_bytes = envelope.at("payload").dump();
    envelope["payload_sha256"] = authority::authority_digest_sha256_hex(
        envelope.at("domain").get<std::string>(), envelope.at("media_type").get<std::string>(),
        payload_bytes);
    return authority::validate_authority_envelope_json(envelope.dump(), payload_bytes);
}

void set_unicode_release_names(Json &envelope, const std::vector<std::string> &names) {
    envelope["payload"]["supported_rows"] = names;
    auto packages = Json::array();
    for (const auto &name : names)
        packages.push_back({{"name", name}, {"sha256", std::string(64U, 'a')}});
    envelope["payload"]["package_set"] = std::move(packages);
}

std::vector<std::string> utf16_ordered_names() {
    return {
        std::string(1U, '\0'),
        "\x01",
        "a",
        std::string("a\0", 2U),
        std::string("a\0b", 3U),
        "aa",
        "e\xCC\x81", // Decomposed e + combining acute; no normalization.
        "\x7F",
        "\xC2\x80",         // U+0080: minimum two-byte scalar.
        "\xC3\xA9",         // U+00E9: distinct from decomposed spelling.
        "\xDF\xBF",         // U+07FF: maximum two-byte scalar.
        "\xE0\xA0\x80",     // U+0800: minimum three-byte scalar.
        "\xED\x9F\xBF",     // U+D7FF: last scalar before surrogate range.
        "\xF0\x90\x80\x80", // U+10000 -> D800 DC00, before U+E000 in UTF-16.
        "\xF0\x90\x80\x81", // U+10001 -> D800 DC01.
        "\xF0\x90\x8F\xBF", // U+103FF -> D800 DFFF.
        "\xF0\x90\x90\x80", // U+10400 -> D801 DC00.
        "\xF0\x9F\x98\x80", // U+1F600: supplementary-plane emoji.
        "\xF4\x8F\xBF\xBF", // U+10FFFF: maximum scalar, DBFF DFFF.
        "\xEE\x80\x80",     // U+E000 follows all supplementary scalars in UTF-16.
        "\xEF\xBB\xBF",     // U+FEFF within a string is not a document BOM.
        "\xEF\xBF\xBD",     // U+FFFD is a valid scalar, not a replacement operation.
        "\xEF\xBF\xBE",     // Noncharacters remain valid Unicode scalar values.
        "\xEF\xBF\xBF",
    };
}

} // namespace

TEST_SUITE("runtime_authority_unicode") {

    TEST_CASE("authority arrays and package names retain UTF16 code-unit ordering") {
        auto envelope = unicode_release_envelope();
        const auto names = utf16_ordered_names();
        set_unicode_release_names(envelope, names);
        const auto result = validate_unicode_release(envelope);
        INFO(result.code);
        INFO(result.detail);
        REQUIRE(result.valid);

        // Every adjacent boundary must be strictly ordered in both call sites.
        for (std::size_t index = 1U; index < names.size(); ++index) {
            INFO(index);
            auto reversed_rows = envelope;
            std::swap(reversed_rows["payload"]["supported_rows"][index - 1U],
                      reversed_rows["payload"]["supported_rows"][index]);
            const auto row_result = validate_unicode_release(reversed_rows);
            CHECK_FALSE(row_result.valid);
            CHECK(row_result.code == "authority.payload_type");

            auto reversed_packages = envelope;
            std::swap(reversed_packages["payload"]["package_set"][index - 1U],
                      reversed_packages["payload"]["package_set"][index]);
            const auto package_result = validate_unicode_release(reversed_packages);
            CHECK_FALSE(package_result.valid);
            CHECK(package_result.code == "authority.payload_type");
        }
    }

    TEST_CASE("authority arrays and packages reject duplicate Unicode keys and empty names") {
        for (const auto &name : utf16_ordered_names()) {
            auto envelope = unicode_release_envelope();
            set_unicode_release_names(envelope, {name, name});
            const auto duplicate_rows = validate_unicode_release(envelope);
            CHECK_FALSE(duplicate_rows.valid);
            CHECK(duplicate_rows.code == "authority.payload_type");

            envelope["payload"]["supported_rows"] = Json::array({name});
            const auto duplicate_packages = validate_unicode_release(envelope);
            CHECK_FALSE(duplicate_packages.valid);
            CHECK(duplicate_packages.code == "authority.payload_type");
        }
        auto empty_name = unicode_release_envelope();
        set_unicode_release_names(empty_name, {""});
        CHECK_FALSE(validate_unicode_release(empty_name).valid);
    }

    TEST_CASE("canonical Unicode objects retain UTF8 ordering and exact unnormalized bytes") {
        const std::string input =
            R"({"\ud800\udc00":"\ud83d\ude00","\ue000":{"\ud800\udc00":2,"\ue000":1},"a":["e\u0301","\u00e9","\u0000","\udbff\udfff"]})";
        const std::string expected =
            std::string("{\"a\":[\"e\xCC\x81\",\"\xC3\xA9\",\"\\u0000\",\"\xF4\x8F\xBF\xBF\"],\"") +
            "\xEE\x80\x80\":{\"\xEE\x80\x80\":1,\"\xF0\x90\x80\x80\":2},\"" +
            "\xF0\x90\x80\x80\":\"\xF0\x9F\x98\x80\"}";
        const auto canonical = authority::canonical_authority_json(input);
        REQUIRE(canonical.has_value());
        CHECK(*canonical == expected);
        CHECK(authority::canonical_authority_json(expected) == canonical);
        CHECK(authority::canonical_authority_json(Json::parse(input).dump(-1, ' ', true)) ==
              canonical);
        // UTF-8 object order is deliberately different from UTF-16 array order.
        CHECK(canonical->find("\xEE\x80\x80") < canonical->find("\xF0\x90\x80\x80"));
    }

    TEST_CASE("valid escaped surrogate pairs retain the same authority identity as raw UTF8") {
        auto envelope = unicode_release_envelope();
        set_unicode_release_names(envelope, {"\xF0\x90\x80\x80", "\xEE\x80\x80"});
        const auto payload_bytes = envelope.at("payload").dump();
        envelope["payload_sha256"] = authority::authority_digest_sha256_hex(
            envelope.at("domain").get<std::string>(), envelope.at("media_type").get<std::string>(),
            payload_bytes);
        const auto escaped_payload = envelope.at("payload").dump(-1, ' ', true);
        const auto escaped_envelope = envelope.dump(-1, ' ', true);
        const auto canonical_payload = authority::canonical_authority_json(escaped_payload);
        const auto canonical_envelope = authority::canonical_authority_json(escaped_envelope);
        REQUIRE(canonical_payload.has_value());
        REQUIRE(canonical_envelope.has_value());
        CHECK(*canonical_payload == payload_bytes);
        CHECK(*canonical_envelope == envelope.dump());
        CHECK(authority::validate_authority_envelope_json(*canonical_envelope, *canonical_payload)
                  .valid);
        // Escaped input still needs canonicalization before authority admission.
        CHECK_FALSE(
            authority::validate_authority_envelope_json(escaped_envelope, escaped_payload).valid);
    }

    TEST_CASE("malformed UTF8 and unpaired surrogate escapes retain input-error rejection") {
        const std::array malformed_utf8 = {
            std::string("\x80"),     // Stray continuation.
            std::string("\xC0\x80"), // Overlong ASCII NUL.
            std::string("\xC1\xBF"),
            std::string("\xC2"),             // Truncated two-byte sequence.
            std::string("\xC2\x20"),         // Non-continuation byte.
            std::string("\xE0\x80\x80"),     // Overlong three-byte sequence.
            std::string("\xE0\xA0"),         // Truncated three-byte sequence.
            std::string("\xED\xA0\x80"),     // Encoded high surrogate.
            std::string("\xED\xBF\xBF"),     // Encoded low surrogate.
            std::string("\xF0\x80\x80\x80"), // Overlong four-byte sequence.
            std::string("\xF0\x90\x80"),     // Truncated four-byte sequence.
            std::string("\xF0\x90\x20\x80"),
            std::string("\xF4\x90\x80\x80"), // Above U+10FFFF.
            std::string("\xF5\x80\x80\x80"),
            std::string("\xFF"),
        };
        const auto valid_envelope = unicode_release_envelope();
        const auto valid_envelope_bytes = valid_envelope.dump();
        const auto valid_payload_bytes = valid_envelope.at("payload").dump();
        const auto check_rejected = [&](const std::string &malformed_json) {
            CHECK_FALSE(authority::canonical_authority_json(malformed_json).has_value());
            const auto bad_payload =
                authority::validate_authority_envelope_json(valid_envelope_bytes, malformed_json);
            CHECK_FALSE(bad_payload.valid);
            CHECK(bad_payload.code == "authority.input_error");
            const auto bad_envelope =
                authority::validate_authority_envelope_json(malformed_json, valid_payload_bytes);
            CHECK_FALSE(bad_envelope.valid);
            CHECK(bad_envelope.code == "authority.input_error");
        };
        for (const auto &bytes : malformed_utf8) {
            check_rejected("{\"value\":\"" + bytes + "\"}");
            check_rejected("{\"" + bytes + "\":0}");
        }
        for (const auto escape : {R"(\ud800)", R"(\udfff)", R"(\ud800x)", R"(\ud800\u0041)",
                                  R"(\ud800\ud800)", R"(\udc00\ud800)"}) {
            check_rejected(std::string("{\"value\":\"") + escape + "\"}");
            check_rejected(std::string("{\"") + escape + "\":0}");
        }
    }
}
