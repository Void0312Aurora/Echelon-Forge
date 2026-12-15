#include "runtime/contracts/composition/composition_json.h"
#include "runtime/contracts/composition/composition_validation.h"

#include <doctest/doctest.h>

#include <algorithm>
#include <fstream>
#include <sstream>
#include <string>
#include <tuple>

namespace {
namespace composition = runtime::composition;
namespace contracts = runtime::composition_contracts;

contracts::ResolvedSimulationComposition validation_fixture() {
    const std::string path =
        std::string(EF_SOURCE_ROOT) +
        "/tests/architecture/composition/fixtures/default_compatibility_manifest.resolved.json";
    std::ifstream input(path, std::ios::binary);
    REQUIRE(input.is_open());
    std::ostringstream text;
    text << input.rdbuf();
    auto parsed = composition::parse_resolved_composition_json(text.str());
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
}
