#include <doctest/doctest.h>

#include <nlohmann/json.hpp>

#include <array>
#include <fstream>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "runtime/contracts/authority/runtime_authority_contract.h"
#include "runtime/contracts/authority/runtime_authority_qualification.h"
#include "runtime/contracts/composition/composition_identity.h"
#include "runtime/contracts/composition/composition_json.h"
#include "runtime/contracts/json_ingress.h"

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

authority::ValidationResult validate_unicode_release(Json envelope, bool qualification = false) {
    const auto payload_bytes = envelope.at("payload").dump();
    envelope["payload_sha256"] = authority::authority_digest_sha256_hex(
        envelope.at("domain").get<std::string>(), envelope.at("media_type").get<std::string>(),
        payload_bytes);
    if (qualification)
        return authority::qualification::validate_authority_envelope_json(envelope.dump(),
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

    TEST_CASE("native integer authority profile emits UTF16 objects and exact unnormalized bytes") {
        const std::string input =
            R"({"\ud800\udc00":"\ud83d\ude00","\ue000":{"\ud800\udc00":2,"\ue000":1},"a":["e\u0301","\u00e9","\u0000","\udbff\udfff"]})";
        const std::string expected =
            std::string("{\"a\":[\"e\xCC\x81\",\"\xC3\xA9\",\"\\u0000\",\"\xF4\x8F\xBF\xBF\"],\"") +
            "\xF0\x90\x80\x80\":\"\xF0\x9F\x98\x80\",\"\xEE\x80\x80\":{\"" +
            "\xF0\x90\x80\x80\":2,\"\xEE\x80\x80\":1}}";
        const auto canonical = authority::canonical_authority_json(input);
        REQUIRE(canonical.has_value());
        CHECK(*canonical == expected);
        CHECK(authority::canonical_authority_json(expected) == canonical);
        CHECK(authority::canonical_authority_json(Json::parse(input).dump(-1, ' ', true)) ==
              canonical);
        // The selected integer subset now matches v2 object-key order as well.
        CHECK(canonical->find("\xF0\x90\x80\x80") < canonical->find("\xEE\x80\x80"));
    }

    TEST_CASE("native authority control keys retain exact compact canonical bytes") {
        const std::string input = R"({"\u0001":1,"a":{"\ue000":3,"\ud800\udc00":2},"\u0000":0})";
        const std::string expected = std::string(R"({"\u0000":0,"\u0001":1,"a":{")") +
                                     "\xF0\x90\x80\x80\":2,\"\xEE\x80\x80\":3}}";
        CHECK(authority::canonical_authority_json(input) == expected);
        CHECK(authority::canonical_authority_json(expected) == expected);

        // Reaching the owner's exact-field diagnostic proves admission accepted
        // the UTF-16 ordering, even though the release schema owns these fields.
        auto envelope = unicode_release_envelope();
        envelope["payload"][std::string(1, '\0')] = 0;
        envelope["payload"][std::string(1, '\1')] = 1;
        envelope["payload"]["\xF0\x90\x80\x80"] = 2;
        envelope["payload"]["\xEE\x80\x80"] = 3;
        const auto payload_bytes =
            authority::canonical_authority_json(envelope.at("payload").dump());
        REQUIRE(payload_bytes.has_value());
        envelope["payload_sha256"] = authority::authority_digest_sha256_hex(
            envelope.at("domain").get<std::string>(), envelope.at("media_type").get<std::string>(),
            *payload_bytes);
        const auto envelope_bytes = authority::canonical_authority_json(envelope.dump());
        REQUIRE(envelope_bytes.has_value());
        CHECK(authority::validate_authority_envelope_json(*envelope_bytes, *payload_bytes).code ==
              "authority.payload_fields");
        CHECK(authority::validate_authority_envelope_json(envelope.dump(), *payload_bytes).code ==
              "authority.noncanonical_payload");
    }

    TEST_CASE("every declared authority kind shares the generated exact root-field contract") {
        struct AuthorityCase {
            const char *fixture;
            const char *removed_field;
            const char *detail;
        };
        const std::array cases = {
            AuthorityCase{"authority_cross_language_vector.v1.json", "package_set",
                          "release payload fields are not exact"},
            AuthorityCase{"default_resolved_execution_plan.v1.json", "provider_versions",
                          "execution plan payload fields are not exact"},
            AuthorityCase{"authority_resolved_composition_plan.v1.json", "resolved_plan",
                          "plan payload fields are not exact"},
            AuthorityCase{"authority_rollout_decision.v1.json", "state",
                          "rollout payload fields are not exact"},
            AuthorityCase{"authority_state_checkpoint.v1.json", "world_fragments",
                          "checkpoint payload fields are not exact"},
        };
        for (const auto &fixture : cases) {
            INFO(fixture.fixture);
            std::ifstream input(std::string(EF_SOURCE_ROOT) +
                                "/tests/architecture/composition/fixtures/" + fixture.fixture);
            REQUIRE(input.good());
            const auto vector = Json::parse(input);
            const auto envelope =
                Json::parse(vector
                                .at(vector.contains("envelope_json") ? "envelope_json"
                                                                     : "authority_envelope_json")
                                .get<std::string>());
            CHECK(validate_unicode_release(envelope, true).valid);
            auto missing = envelope;
            missing["payload"].erase(fixture.removed_field);
            const auto missing_result = validate_unicode_release(missing, true);
            CHECK(missing_result.code == "authority.payload_fields");
            CHECK(missing_result.detail == fixture.detail);
            auto extra = envelope;
            extra["payload"]["unknown_root_field"] = true;
            const auto extra_result = validate_unicode_release(extra, true);
            CHECK(extra_result.code == "authority.payload_fields");
            CHECK(extra_result.detail == fixture.detail);
        }
    }

    TEST_CASE("native authority nested safe integers are checked before owner and digest") {
        std::string raw = R"({"max":9007199254740991,"min":-9007199254740991})";
        std::string unsafe = "9007199254740992";
        std::string path = "$";
        for (std::size_t index = 0; index < 128; ++index) {
            raw = "{\"node\":[" + raw + "]}";
            unsafe = "{\"node\":[" + unsafe + "]}";
            path += ".node[0]";
        }
        CHECK(authority::canonical_authority_json(raw) == raw);
        const auto envelope = unicode_release_envelope();
        CHECK(authority::validate_authority_envelope_json(envelope.dump(), raw).code ==
              "authority.noncanonical_payload");
        const auto unsafe_result =
            authority::validate_authority_envelope_json(envelope.dump(), unsafe);
        CHECK(unsafe_result.code == "authority.noncanonical_payload");
        CHECK(unsafe_result.detail.find(path) != std::string::npos);
        CHECK_FALSE(authority::canonical_authority_json(unsafe).has_value());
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

    TEST_CASE("selected authority ingress rejects duplicate decoded names before DOM collapse") {
        const auto valid_envelope = unicode_release_envelope();
        const auto envelope_bytes = valid_envelope.dump();
        const auto payload_bytes = valid_envelope.at("payload").dump();
        for (const auto raw : {R"({"a":1,"a":2})", R"({"a":1,"\u0061":2})",
                               R"({"\u0000":0,"\u0000":0})", R"({"nested":[{"a":0,"\u0061":1}]})",
                               R"({"nested":[{"\ud800\udc00":0,"\uD800\uDC00":1}]})"}) {
            CHECK_FALSE(authority::canonical_authority_json(raw).has_value());
            const auto payload_result =
                authority::validate_authority_envelope_json(envelope_bytes, raw);
            CHECK_FALSE(payload_result.valid);
            CHECK(payload_result.code == "authority.input_error");
            CHECK(payload_result.detail.find("duplicate decoded object name") != std::string::npos);
            const auto envelope_result =
                authority::validate_authority_envelope_json(raw, payload_bytes);
            CHECK_FALSE(envelope_result.valid);
            CHECK(envelope_result.code == "authority.input_error");
        }
        // A duplicate may not be excused by equal values, nor by a later known
        // field hiding an earlier value in an otherwise valid owner envelope.
        auto duplicate_envelope = envelope_bytes;
        duplicate_envelope.insert(1, R"("domain":"discarded",)");
        CHECK(authority::validate_authority_envelope_json(duplicate_envelope, payload_bytes).code ==
              "authority.input_error");
    }

    TEST_CASE("outer closed plan retains its UTF8 profile while rejecting raw duplicate names") {
        std::ifstream input(
            std::string(EF_SOURCE_ROOT) +
            "/tests/architecture/composition/fixtures/default_resolved_execution_plan.v1.json");
        REQUIRE(input.good());
        const auto plan = Json::parse(input);
        const auto bytes = plan.dump();
        CHECK(authority::validate_resolved_execution_plan_json(bytes).valid);
        for (const auto member : {R"("plan_id":"discarded",)", R"("pl\u0061n_id":"discarded",)"}) {
            auto duplicate = bytes;
            duplicate.insert(1, member);
            CHECK(authority::validate_resolved_execution_plan_json(duplicate).code ==
                  "plan.input_error");
        }
        auto nested = plan;
        nested["owner_inputs"]["request"]["duplicate_probe"] = "duplicate_marker";
        auto duplicate = nested.dump();
        const std::string marker = "\"duplicate_marker\"";
        const auto position = duplicate.find(marker);
        REQUIRE(position != std::string::npos);
        duplicate.replace(position, marker.size(), R"({"a":0,"\u0061":1})");
        CHECK(authority::validate_resolved_execution_plan_json(duplicate).code ==
              "plan.input_error");

        // The v2 safe-integer gate applies only to embedded authority material.
        // Unrelated v1 owner inputs still reach their existing digest validator.
        auto wide_owner = plan;
        wide_owner["owner_inputs"]["request"]["legacy_integer"] = 9007199254740992ULL;
        CHECK(authority::validate_resolved_execution_plan_json(wide_owner.dump()).code ==
              "plan.owner_inputs");
    }

    TEST_CASE("Runtime v1 fixture keeps its separate int64 float and ASCII admission domains") {
        std::ifstream input(std::string(EF_SOURCE_ROOT) +
                            "/tests/architecture/composition/fixtures/"
                            "default_compatibility_manifest.resolved.json");
        REQUIRE(input.good());
        const auto fixture = Json::parse(input);
        const auto baseline = runtime::composition::parse_resolved_composition_json(fixture.dump());
        REQUIRE(baseline);
        CHECK(runtime::composition::compute_composition_identity(baseline.value()));

        for (const auto token : {9007199254740992LL, 9223372036854775807LL}) {
            auto value = fixture;
            value["manifest"]["providers"][0]["configuration"] = {{"number", token}};
            const auto parsed = runtime::composition::parse_resolved_composition_json(value.dump());
            REQUIRE(parsed);
            CHECK(parsed.value().manifest.providers.front().canonical_configuration_json ==
                  std::string("{\"number\":") + std::to_string(token) + "}");
            CHECK(runtime::composition::compute_composition_identity(parsed.value()));
        }
        auto floating = fixture;
        floating["manifest"]["providers"][0]["configuration"] = {{"number", 1.5}};
        const auto rejected =
            runtime::composition::parse_resolved_composition_json(floating.dump());
        REQUIRE_FALSE(rejected);
        CHECK(rejected.error().code == runtime::composition_contracts::kErrorNoncanonicalNumber);

        auto unicode = fixture;
        unicode["manifest"]["providers"][0]["configuration"] = {{"text", "\xC3\xA9"}};
        const auto parsed_unicode =
            runtime::composition::parse_resolved_composition_json(unicode.dump());
        REQUIRE(parsed_unicode);
        const auto identity =
            runtime::composition::compute_composition_identity(parsed_unicode.value());
        REQUIRE_FALSE(identity);
        CHECK(identity.error().code == runtime::composition_contracts::kErrorInvalidJsonType);
        CHECK(
            identity.error().detail ==
            "v1 native admission accepts ASCII text only until a shared NFC normalizer is linked");
    }

    TEST_CASE(
        "integer authority profile rejects unsafe values recursively before owner or digest") {
        const auto envelope = unicode_release_envelope();
        const auto envelope_bytes = envelope.dump();
        const auto payload_bytes = envelope.at("payload").dump();
        for (const auto token : {"9007199254740992", "-9007199254740992", "9223372036854775807",
                                 "-9223372036854775808", "18446744073709551615"}) {
            const auto raw = std::string("{\"outer\":[{\"number\":") + token + "}]}";
            CHECK_FALSE(authority::canonical_authority_json(raw).has_value());
            const auto payload_result =
                authority::validate_authority_envelope_json(envelope_bytes, raw);
            CHECK(payload_result.code == "authority.noncanonical_payload");
            CHECK(payload_result.detail.find("$.outer[0].number") != std::string::npos);
            const auto envelope_result =
                authority::validate_authority_envelope_json(raw, payload_bytes);
            CHECK(envelope_result.code == "authority.noncanonical_payload");
        }
        CHECK(
            authority::canonical_authority_json(
                R"({"bounds":[-9007199254740991,9007199254740991],"string":"9007199254740992"})") ==
            R"({"bounds":[-9007199254740991,9007199254740991],"string":"9007199254740992"})");
    }

    TEST_CASE("native authority fraction exponent negative-zero and document BOM stay rejected") {
        const auto envelope = unicode_release_envelope();
        const auto envelope_bytes = envelope.dump();
        const auto payload_bytes = envelope.at("payload").dump();
        for (const auto token : {"1.0", "1.5", "1e0", "1E0", "1e-6", "-0", "-0.0"}) {
            const auto raw = std::string("{\"number\":") + token + "}";
            CHECK_FALSE(authority::canonical_authority_json(raw).has_value());
            CHECK(authority::validate_authority_envelope_json(envelope_bytes, raw).code ==
                  "authority.noncanonical_payload");
            CHECK(authority::validate_authority_envelope_json(raw, payload_bytes).code ==
                  "authority.noncanonical_payload");
        }
        const std::string bom = "\xef\xbb\xbf{}";
        CHECK_FALSE(authority::canonical_authority_json(bom).has_value());
        CHECK(authority::validate_authority_envelope_json(envelope_bytes, bom).code ==
              "authority.noncanonical_payload");
        CHECK(authority::validate_authority_envelope_json(bom, payload_bytes).code ==
              "authority.noncanonical_payload");
    }

    TEST_CASE("authority JSON nesting is bounded before recursive canonicalization") {
        const auto nested = [](std::size_t depth) {
            return std::string(depth, '[') + "0" + std::string(depth, ']');
        };
        const auto limit = runtime::kMaxJsonDepth;
        CHECK(authority::canonical_authority_json(nested(limit)) == nested(limit));
        // The last depth overflows the call stack if it ever reaches the
        // recursive encoder, instead of failing one assertion.
        for (const auto depth : {limit + 1U, std::size_t{20'000}}) {
            INFO(depth);
            CHECK_FALSE(authority::canonical_authority_json(nested(depth)).has_value());
        }

        const auto envelope = unicode_release_envelope();
        const auto envelope_bytes = envelope.dump();
        const auto payload_bytes = envelope.at("payload").dump();
        const auto too_deep = nested(20'000);
        for (const auto &result :
             {authority::validate_authority_envelope_json(too_deep, payload_bytes),
              authority::validate_authority_envelope_json(envelope_bytes, too_deep)}) {
            CHECK_FALSE(result.valid);
            CHECK(result.code == "authority.input_error");
            CHECK(result.detail.ends_with("value exceeds configured parse depth"));
        }
    }

    TEST_CASE("closed plan nesting admits deep owner input and rejects unbounded payloads") {
        std::ifstream input(
            std::string(EF_SOURCE_ROOT) +
            "/tests/architecture/composition/fixtures/default_resolved_execution_plan.v1.json");
        REQUIRE(input.good());
        const auto plan = Json::parse(input);
        const auto nested = [](std::size_t depth) {
            auto value = Json(0);
            while (depth-- != 0U)
                value = Json::array({std::move(value)});
            return value;
        };

        // The deepest admitted request configuration still reaches its owner's
        // digest check: only the nesting budget may not be the reason to refuse it.
        auto deep_configuration = plan;
        deep_configuration["owner_inputs"]["request"]["configuration"] = nested(64);
        CHECK(authority::validate_resolved_execution_plan_json(deep_configuration.dump()).code ==
              "plan.owner_inputs");

        // Splice the text: in an otherwise well-formed plan this payload would
        // reach the recursive encoder and overflow the call stack.
        auto marked = plan;
        marked["authority_payload_bytes"] = {{"nested", "nesting_marker"}};
        auto bytes = marked.dump();
        const std::string marker = "\"nesting_marker\"";
        const auto position = bytes.find(marker);
        REQUIRE(position != std::string::npos);
        bytes.replace(position, marker.size(),
                      std::string(20'000, '[') + "0" + std::string(20'000, ']'));
        const auto result = authority::validate_resolved_execution_plan_json(bytes);
        CHECK(result.code == "plan.input_error");
        CHECK(result.detail.ends_with("value exceeds configured parse depth"));
    }

    TEST_CASE("mechanism reference closed plan preserves canonical embedded authority bytes") {
        std::ifstream input(
            std::string(EF_SOURCE_ROOT) +
            "/tests/fixtures/mechanisms/mechanism_reference_execution_plan.v1.json");
        REQUIRE(input.good());
        const auto plan = Json::parse(input);
        const auto plan_bytes = plan.dump();
        const auto plan_result = authority::validate_resolved_execution_plan_json(plan_bytes);
        INFO(plan_result.code);
        INFO(plan_result.detail);
        REQUIRE(plan_result.valid);
        CHECK(plan.at("canonicalization") == "echelon_forge.sorted_utf8_json.v1");

        const auto envelope_bytes = plan.at("authority_envelope_json").get<std::string>();
        const auto payload_bytes = plan.at("authority_payload_bytes").dump();
        CHECK(authority::canonical_authority_json(envelope_bytes) == envelope_bytes);
        CHECK(authority::canonical_authority_json(payload_bytes) == payload_bytes);
        const auto envelope = Json::parse(envelope_bytes);
        CHECK(envelope.at("payload") == plan.at("authority_payload_bytes"));
        CHECK(envelope.at("payload_sha256") ==
              authority::authority_digest_sha256_hex(envelope.at("domain").get<std::string>(),
                                                     envelope.at("media_type").get<std::string>(),
                                                     payload_bytes));
        const auto authority_result =
            authority::validate_authority_envelope_json(envelope_bytes, payload_bytes);
        INFO(authority_result.code);
        INFO(authority_result.detail);
        CHECK(authority_result.valid);

        const auto resolved = authority::resolved_manifest_from_execution_plan_json(plan_bytes);
        REQUIRE(resolved);
        CHECK(Json::parse(resolved.value()) == plan.at("owner_inputs").at("resolved_manifest"));
    }
}
