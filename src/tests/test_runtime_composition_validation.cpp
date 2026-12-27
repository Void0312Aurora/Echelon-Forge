#include "runtime/contracts/composition/composition_identity.h"
#include "runtime/contracts/composition/composition_json.h"
#include "runtime/contracts/composition/composition_validation.h"
#include "runtime/contracts/json_ingress.h"

#include <doctest/doctest.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <cstddef>
#include <fstream>
#include <sstream>
#include <string>
#include <tuple>

namespace {
namespace composition = runtime::composition;
namespace contracts = runtime::composition_contracts;

std::string validation_fixture_text() {
    const std::string path =
        std::string(EF_SOURCE_ROOT) +
        "/tests/architecture/composition/fixtures/default_compatibility_manifest.resolved.json";
    std::ifstream input(path, std::ios::binary);
    REQUIRE(input.is_open());
    std::ostringstream text;
    text << input.rdbuf();
    return text.str();
}

contracts::ResolvedSimulationComposition validation_fixture() {
    auto parsed = composition::parse_resolved_composition_json(validation_fixture_text());
    REQUIRE(parsed.ok());
    return std::move(parsed).value();
}

bool contains_issue(const contracts::CompositionValidationResult &report, std::string_view code,
                    std::string_view path) {
    return std::any_of(report.issues.begin(), report.issues.end(),
                       [&](const auto &issue) { return issue.code == code && issue.path == path; });
}
} // namespace

TEST_SUITE("runtime_composition_value_validation") {
    TEST_CASE("authority-side value validation has no factory or lifecycle dependency") {
        const auto resolved = validation_fixture();
        const auto report = composition::validate_resolved_composition_value(resolved);
        CHECK(report.valid);
        CHECK(report.issues.empty());
    }

    TEST_CASE("value validation keeps duplicate and required-slot diagnostics independent") {
        auto resolved = validation_fixture();
        REQUIRE_FALSE(resolved.manifest.providers.empty());
        REQUIRE_FALSE(resolved.manifest.plugins.empty());
        REQUIRE_FALSE(resolved.manifest.service_bindings.empty());
        const auto binding = resolved.manifest.service_bindings.front();
        SUBCASE("duplicate declaration and reference slot") {
            resolved.manifest.plugins.push_back(resolved.manifest.plugins.front());
            resolved.manifest.service_bindings.push_back(binding);
            const auto report = composition::validate_resolved_composition_value(resolved);
            CHECK_FALSE(report.valid);
            CHECK(contains_issue(report, contracts::kErrorDuplicateId, "$.manifest.plugins"));
            CHECK(contains_issue(report, contracts::kErrorAmbiguousServiceBinding,
                                 binding.consumer_kind == "provider"
                                     ? "$.manifest.providers.required_services"
                                     : "$.manifest.system_contributions.required_services"));
        }
        SUBCASE("missing explicit binding") {
            resolved.manifest.service_bindings.erase(resolved.manifest.service_bindings.begin());
            const auto report = composition::validate_resolved_composition_value(resolved);
            CHECK(contains_issue(report, contracts::kErrorMissingServiceBinding,
                                 binding.consumer_kind == "provider"
                                     ? "$.manifest.providers.required_services"
                                     : "$.manifest.system_contributions.required_services"));
        }
        SUBCASE("unknown target retains its owner path") {
            resolved.manifest.service_bindings.front().provider_id = "missing.provider";
            const auto report = composition::validate_resolved_composition_value(resolved);
            CHECK(contains_issue(report, contracts::kErrorUnknownProvider,
                                 "$.manifest.service_bindings.provider_id"));
        }
        SUBCASE("system required slots keep missing and ambiguous diagnostics") {
            const auto found =
                std::find_if(resolved.manifest.service_bindings.begin(),
                             resolved.manifest.service_bindings.end(),
                             [](const auto &row) { return row.consumer_kind == "system"; });
            REQUIRE(found != resolved.manifest.service_bindings.end());
            const auto system_binding = *found;
            const auto position =
                static_cast<std::size_t>(found - resolved.manifest.service_bindings.begin());
            resolved.manifest.service_bindings.push_back(system_binding);
            CHECK(contains_issue(composition::validate_resolved_composition_value(resolved),
                                 contracts::kErrorAmbiguousServiceBinding,
                                 "$.manifest.system_contributions.required_services"));
            resolved.manifest.service_bindings.pop_back();
            resolved.manifest.service_bindings.erase(resolved.manifest.service_bindings.begin() +
                                                     position);
            CHECK(contains_issue(composition::validate_resolved_composition_value(resolved),
                                 contracts::kErrorMissingServiceBinding,
                                 "$.manifest.system_contributions.required_services"));
        }
        SUBCASE("unknown target and consumer accumulate before required-slot diagnostics") {
            auto &row = resolved.manifest.service_bindings.front();
            row.provider_id = "missing.provider";
            row.consumer_id = "missing.consumer";
            const auto report = composition::validate_resolved_composition_value(resolved);
            CHECK(contains_issue(report, contracts::kErrorUnknownProvider,
                                 "$.manifest.service_bindings.provider_id"));
            CHECK(contains_issue(report, contracts::kErrorUnknownConsumer,
                                 "$.manifest.service_bindings.consumer_id"));
            CHECK(contains_issue(report, contracts::kErrorMissingServiceBinding,
                                 "$.manifest.providers.required_services"));
        }
        SUBCASE("invalid typed identity remains diagnostic-valued") {
            resolved.manifest.providers.front().provider_id = std::string("bad\0name", 8);
            resolved.manifest.providers.push_back(resolved.manifest.providers.front());
            contracts::CompositionValidationResult report;
            CHECK_NOTHROW(report = composition::validate_resolved_composition_value(resolved));
            CHECK(
                contains_issue(report, contracts::kErrorInvalidIdentifier, "$.manifest.providers"));
            CHECK(contains_issue(report, contracts::kErrorDuplicateId, "$.manifest.providers"));
        }
        const auto report = composition::validate_resolved_composition_value(resolved);
        CHECK(std::is_sorted(
            report.issues.begin(), report.issues.end(), [](const auto &a, const auto &b) {
                return std::tie(a.code, a.path, a.detail) < std::tie(b.code, b.path, b.detail);
            }));
        CHECK(std::adjacent_find(report.issues.begin(), report.issues.end(),
                                 [](const auto &a, const auto &b) {
                                     return std::tie(a.code, a.path, a.detail) ==
                                            std::tie(b.code, b.path, b.detail);
                                 }) == report.issues.end());
        CHECK(std::none_of(report.issues.begin(), report.issues.end(),
                           [](const auto &issue) { return issue.path == "$.catalog"; }));
    }

    TEST_CASE("typed value ingress retains canonical number scope hash and cycle rejection") {
        auto resolved = validation_fixture();
        SUBCASE("unsorted configuration") {
            resolved.manifest.plugins.front().canonical_configuration_json = "{\"z\":0,\"a\":1}";
            CHECK(contains_issue(composition::validate_resolved_composition_value(resolved),
                                 contracts::kErrorInvalidJsonType,
                                 "$.manifest.plugins.configuration"));
        }
        SUBCASE("floating configuration") {
            resolved.manifest.providers.front().canonical_configuration_json = "{\"x\":1.5}";
            CHECK(contains_issue(composition::validate_resolved_composition_value(resolved),
                                 contracts::kErrorNoncanonicalNumber,
                                 "$.manifest.providers.configuration"));
        }
        SUBCASE("out of signed-int64 configuration") {
            resolved.manifest.providers.front().canonical_configuration_json =
                "{\"x\":9223372036854775808}";
            CHECK(contains_issue(composition::validate_resolved_composition_value(resolved),
                                 contracts::kErrorNoncanonicalNumber,
                                 "$.manifest.providers.configuration"));
        }
        SUBCASE("invalid typed scope") {
            resolved.manifest.providers.front().scope =
                static_cast<contracts::CompositionScope>(99);
            CHECK(contains_issue(composition::validate_resolved_composition_value(resolved),
                                 contracts::kErrorInvalidScopePolicy,
                                 "$.manifest.providers.scope"));
        }
        SUBCASE("stale identity") {
            resolved.requested_manifest_sha256 = std::string(64, '0');
            CHECK(contains_issue(composition::validate_resolved_composition_value(resolved),
                                 composition::kErrorManifestHashMismatch,
                                 "$.requested_manifest_sha256"));
        }
        SUBCASE("self dependency") {
            auto &provider = resolved.manifest.providers.front();
            provider.after_provider_ids.push_back(provider.provider_id);
            CHECK(contains_issue(composition::validate_resolved_composition_value(resolved),
                                 contracts::kErrorProviderDependencyCycle, "$.manifest.providers"));
        }
    }

    TEST_CASE("a resolved manifest is admitted up to the shared byte budget") {
        auto text = validation_fixture_text();
        text.resize(runtime::kMaxJsonBytes, ' ');
        CHECK(composition::parse_resolved_composition_json(text));
        const auto oversized = composition::parse_resolved_composition_json(text + ' ');
        REQUIRE_FALSE(oversized);
        CHECK(oversized.error().code == contracts::kErrorInvalidJsonType);
        CHECK(oversized.error().detail == "input exceeds configured parse byte budget");
    }

    TEST_CASE("manifest and typed configurations bound nesting before recursive traversal") {
        const auto nested = [](std::size_t depth) {
            return std::string(depth, '[') + "0" + std::string(depth, ']');
        };
        auto fixture = nlohmann::json::parse(validation_fixture_text());
        fixture["manifest"]["providers"][0]["configuration"] = "nesting_marker";
        const auto with_configuration = [&](const nlohmann::json &document, std::size_t depth) {
            const std::string marker = "\"nesting_marker\"";
            auto text = document.dump();
            const auto position = text.find(marker);
            REQUIRE(position != std::string::npos);
            return text.replace(position, marker.size(), nested(depth));
        };
        // $.manifest.providers[0].configuration is itself four levels deep. The
        // last depth overflows the call stack if it reaches the traversal.
        const auto admitted = runtime::kMaxJsonDepth - 4U;
        CHECK(composition::parse_resolved_composition_json(with_configuration(fixture, admitted)));
        for (const auto depth : {admitted + 1U, std::size_t{20'000}}) {
            CAPTURE(depth);
            const auto resolved =
                composition::parse_resolved_composition_json(with_configuration(fixture, depth));
            REQUIRE_FALSE(resolved);
            CHECK(resolved.error().code == contracts::kErrorInvalidJsonType);
            CHECK(resolved.error().detail == "value exceeds configured parse depth");
        }
        const auto requested = composition::parse_simulation_composition_manifest_json(
            with_configuration(fixture["manifest"], 20'000));
        REQUIRE_FALSE(requested);
        CHECK(requested.error().code == contracts::kErrorInvalidJsonType);

        auto typed = validation_fixture();
        auto &configuration = typed.manifest.providers.front().canonical_configuration_json;
        configuration = nested(runtime::kMaxJsonDepth);
        CHECK(composition::compute_composition_identity(typed));
        configuration = nested(20'000);
        const auto identity = composition::compute_composition_identity(typed);
        REQUIRE_FALSE(identity);
        CHECK(identity.error().code == contracts::kErrorInvalidJsonType);
        CHECK(contains_issue(composition::validate_resolved_composition_value(typed),
                             contracts::kErrorInvalidJsonType,
                             "$.manifest.providers.configuration"));
    }
}
