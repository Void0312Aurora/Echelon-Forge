#include "runtime/contracts/runtime_composition_projection_contract.h"
#include "echelon_forge/kernel/hash.h"

#include <doctest/doctest.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <cstdint>
#include <fstream>
#include <limits>
#include <sstream>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

namespace projection = runtime::projection_contracts;
using Json = nlohmann::json;
using Issue = std::pair<std::string, std::string>;

std::string read_projection_fixture(std::string_view name) {
    const std::string path = std::string(EF_SOURCE_ROOT) +
                             "/tests/architecture/composition/fixtures/" + std::string(name);
    std::ifstream file(path, std::ios::binary);
    REQUIRE(file.is_open());
    std::ostringstream content;
    content << file.rdbuf();
    return content.str();
}

struct ProjectionInputs {
    std::string request = read_projection_fixture("default_runtime_composition_request.v1.json");
    std::string lock = read_projection_fixture("default_admitted_catalog_lock.v1.json");
    std::string authority = read_projection_fixture("owner_authority_registry.v1.json");

    projection::ProjectionValidationResult validate() const {
        return projection::validate_runtime_composition_projection_json(request, lock, authority);
    }

    std::string &ingress(unsigned index) {
        if (index == 0U) return request;
        if (index == 1U) return lock;
        return authority;
    }

    // Reseal only the request-bound lock fields through the checked-in canonical
    // lock payload. No implementation canonicalizer is called by this oracle.
    void bind_configuration(Json configuration) {
        auto request_value = Json::parse(request);
        request_value["configuration"] = std::move(configuration);
        for (const auto field : {"required_capabilities", "required_policies"}) {
            auto &values = request_value[field];
            std::sort(values.begin(), values.end());
        }
        request = request_value.dump();
        const auto digest = echelon_forge::kernel::sha256_hex(request);
        auto lock_value = Json::parse(lock);
        auto payload = Json::parse(lock_value.at("canonical_json").get<std::string>());
        payload["request_sha256"] = digest;
        lock_value["request_sha256"] = digest;
        lock_value["canonical_json"] = payload.dump();
        lock_value["lock_sha256"] = echelon_forge::kernel::sha256_hex(payload.dump());
        lock = lock_value.dump();
    }
};

void check_issue_prefix(const projection::ProjectionValidationResult &result,
                        const std::vector<Issue> &expected) {
    CHECK_FALSE(result.valid);
    REQUIRE(result.issues.size() >= expected.size());
    for (std::size_t index = 0; index < expected.size(); ++index) {
        INFO("issue index: ", index);
        CHECK(result.issues[index].code == expected[index].first);
        CHECK(result.issues[index].path == expected[index].second);
    }
}

bool has_issue(const projection::ProjectionValidationResult &result, std::string_view code) {
    return std::any_of(result.issues.begin(), result.issues.end(),
                       [code](const auto &issue) { return issue.code == code; });
}

std::string request_with_configuration_text(const std::string &request, std::string_view text) {
    auto value = Json::parse(request);
    value["configuration"] = "projection_configuration_marker";
    auto encoded = value.dump();
    const std::string marker = "\"projection_configuration_marker\"";
    const auto position = encoded.find(marker);
    REQUIRE(position != std::string::npos);
    encoded.replace(position, marker.size(), text);
    return encoded;
}

Json nested_configuration(unsigned depth) {
    Json value = "leaf";
    for (unsigned index = 0; index < depth; ++index) {
        Json parent = Json::array();
        parent.push_back(std::move(value));
        value = std::move(parent);
    }
    return value;
}

} // namespace

TEST_SUITE("runtime_composition_projection_ingestion") {

    TEST_CASE("checked-in canonical projection remains valid and request-bound") {
        ProjectionInputs input;
        const auto valid = input.validate();
        CHECK(valid.valid);
        CHECK(valid.issues.empty());

        auto request = Json::parse(input.request);
        request["configuration"]["seed"] = 43;
        input.request = request.dump();
        const auto crossed = input.validate();
        check_issue_prefix(crossed, {{"projection.request_identity_mismatch", "$.request_sha256"}});
    }

    TEST_CASE(
        "each projection ingress rejects raw and escaped duplicates before closed-shape checks") {
        for (unsigned ingress = 0; ingress < 3U; ++ingress) {
            for (const bool escaped : {false, true}) {
                INFO("ingress: ", ingress, ", escaped: ", escaped);
                ProjectionInputs input;
                auto &text = input.ingress(ingress);
                REQUIRE(text.starts_with("{"));
                const std::string prefix =
                    escaped ? R"({"probe":0,"pr\u006fbe":1,)" : R"({"probe":0,"probe":1,)";
                text = prefix + text.substr(1);
                const auto rejected = input.validate();
                check_issue_prefix(rejected, {{"projection.input_error", "$.probe"}});
                REQUIRE(rejected.issues.size() == 1U);
                CHECK(rejected.issues.front().detail == "duplicate decoded object name");
            }
        }
    }

    TEST_CASE("nested configuration duplicate reports decoded unambiguous cursor path") {
        ProjectionInputs input;
        input.request =
            request_with_configuration_text(input.request, R"({"outer":[{"a.b":1,"a\u002eb":2}]})");
        const auto rejected = input.validate();
        check_issue_prefix(rejected,
                           {{"projection.input_error", R"($.configuration.outer[0]["a.b"])"}});
        CHECK(rejected.issues.size() == 1U);
    }

    TEST_CASE("all root objects retain UTF8 extra order then declared missing-field order") {
        const std::vector<std::vector<std::string>> missing = {
            {"request_version", "intent", "configuration"},
            {"contract_version", "lock_version", "entries"},
            {"registry_version", "categories", "registry_sha256"},
        };
        const std::string utf8_extra = "\xc3\xa9_extra";
        for (unsigned ingress = 0; ingress < 3U; ++ingress) {
            INFO("ingress: ", ingress);
            ProjectionInputs input;
            auto value = Json::parse(input.ingress(ingress));
            for (const auto &field : missing[ingress]) {
                REQUIRE(value.erase(field) == 1U);
            }
            value["z_extra"] = true;
            value[utf8_extra] = true;
            value["a_extra"] = true;
            input.ingress(ingress) = value.dump();
            std::vector<Issue> expected = {
                {"projection.unexpected_field", "$.a_extra"},
                {"projection.unexpected_field", "$.z_extra"},
                {"projection.unexpected_field", "$." + utf8_extra},
            };
            for (const auto &field : missing[ingress]) {
                expected.emplace_back("projection.missing_field", "$." + field);
            }
            const auto rejected = input.validate();
            check_issue_prefix(rejected, expected);
            CHECK(rejected.issues.size() == expected.size());
            for (std::size_t index = 0; index < 3U; ++index) {
                CHECK(rejected.issues[index].detail == "field is not in v1 contract");
            }
            for (std::size_t index = 3U; index < expected.size(); ++index) {
                CHECK(rejected.issues[index].detail == "required field is missing");
            }
        }
    }

    TEST_CASE("nested closed shapes preserve declared missing order and accumulated issue prefix") {
        ProjectionInputs input;
        auto request = Json::parse(input.request);
        auto &intent = request["intent"];
        REQUIRE(intent.erase("simulation_id") == 1U);
        REQUIRE(intent.erase("evaluation_id") == 1U);
        intent["z_extra"] = false;
        intent["a_extra"] = false;
        input.request = request.dump();
        check_issue_prefix(input.validate(),
                           {{"projection.unexpected_field", "$.intent.a_extra"},
                            {"projection.unexpected_field", "$.intent.z_extra"},
                            {"projection.missing_field", "$.intent.simulation_id"},
                            {"projection.missing_field", "$.intent.evaluation_id"}});
    }

    TEST_CASE("projection string arrays accumulate item type value and duplicate issues in order") {
        ProjectionInputs input;
        auto request = Json::parse(input.request);
        request["required_capabilities"] = Json::array({false, "", "same", "same", ""});
        input.request = request.dump();
        check_issue_prefix(input.validate(),
                           {{"projection.invalid_json_type", "$.required_capabilities[0]"},
                            {"projection.invalid_string_value", "$.required_capabilities[1]"},
                            {"projection.duplicate_value", "$.required_capabilities"},
                            {"projection.invalid_string_value", "$.required_capabilities[4]"},
                            {"projection.duplicate_value", "$.required_capabilities"}});
    }

    TEST_CASE("projection configuration accepts exact signed int64 boundary canonical bytes") {
        ProjectionInputs input;
        input.bind_configuration({{"minimum", std::numeric_limits<std::int64_t>::min()},
                                  {"maximum", std::numeric_limits<std::int64_t>::max()}});
        const auto valid = input.validate();
        CHECK(valid.valid);
        CHECK(valid.issues.empty());
        CHECK(input.request.find("-9223372036854775808") != std::string::npos);
        CHECK(input.request.find("9223372036854775807") != std::string::npos);
    }

    TEST_CASE("projection configuration accumulates lexical floats overflow and ASCII issues") {
        ProjectionInputs input;
        input.request = request_with_configuration_text(
            input.request,
            R"({"a_float":1.0,"b_overflow":9223372036854775808,"c_text":"\u00e9","d_nested":{"\u00e9":1},"e_exponent":1e0,"f_negative_zero":-0.0})");
        const auto rejected = input.validate();
        check_issue_prefix(
            rejected,
            {{"projection.noncanonical_configuration", "$.configuration.a_float"},
             {"projection.noncanonical_configuration", "$.configuration.b_overflow"},
             {"projection.invalid_string_value", "$.configuration.c_text"},
             {"projection.invalid_string_value", "$.configuration.d_nested.\xc3\xa9"},
             {"projection.noncanonical_configuration", "$.configuration.e_exponent"},
             {"projection.noncanonical_configuration", "$.configuration.f_negative_zero"}});
        CHECK(rejected.issues[0].detail == "floating-point values are forbidden");
        CHECK(rejected.issues[1].detail == "integer outside signed 64-bit range");
        CHECK(rejected.issues[2].detail == "configuration strings must be ASCII");
        CHECK(rejected.issues[3].detail == "configuration keys must be ASCII");
    }

    TEST_CASE(
        "projection configuration depth 64 is admitted and depth 65 keeps exact failure path") {
        ProjectionInputs admitted;
        admitted.bind_configuration(nested_configuration(64U));
        const auto valid = admitted.validate();
        CHECK(valid.valid);
        CHECK(valid.issues.empty());

        ProjectionInputs rejected;
        rejected.bind_configuration(nested_configuration(65U));
        std::string path = "$.configuration";
        for (unsigned index = 0; index < 65U; ++index) {
            path += "[0]";
        }
        const auto deep = rejected.validate();
        check_issue_prefix(deep, {{"projection.configuration_depth_exceeded", path}});
        CHECK(deep.issues.front().detail == "maximum depth is 64");
        CHECK_FALSE(has_issue(deep, "projection.request_identity_mismatch"));
    }

    TEST_CASE("projection nesting past the shared budget is an input error, not a traversal") {
        ProjectionInputs input;
        // The canonical representation is built recursively before the
        // configuration's own depth-64 rule applies, so it needs this bound.
        input.request = request_with_configuration_text(
            input.request, std::string(20'000, '[') + "0" + std::string(20'000, ']'));
        const auto rejected = input.validate();
        check_issue_prefix(rejected, {{"projection.input_error", "$"}});
        CHECK(rejected.issues.front().detail == "value exceeds configured parse depth");
    }

} // TEST_SUITE("runtime_composition_projection_ingestion")
