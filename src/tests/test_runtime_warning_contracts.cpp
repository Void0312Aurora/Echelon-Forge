#include <doctest/doctest.h>

#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <fstream>
#include <limits>
#include <string>
#include <string_view>
#include <type_traits>

#include "core/engine/simulation_kernel.h"
#include "runtime/contracts/parity_budget_profiles.h"
#include "runtime/contracts/runtime_composition_projection_contract.h"

namespace {

using Json = nlohmann::json;
namespace parity = runtime::parity;
namespace projection = runtime::projection_contracts;

static_assert(std::is_aggregate_v<parity::ParityBudgetComparisonDomain>);
static_assert(std::is_aggregate_v<parity::ParityBudgetRecord>);

Json serialize_domain(const parity::ParityBudgetComparisonDomain &domain) {
    return {
        {"mode", domain.mode},
        {"identity_fields", domain.identity_fields},
        {"envelope_fields", domain.envelope_fields},
        {"structured_fields", domain.structured_fields},
        {"tolerance_requirements", domain.tolerance_requirements},
        {"payload_policy", domain.payload_policy},
        {"prose_policy", domain.prose_policy},
        {"normalization", domain.normalization},
        {"allowed_drift", domain.allowed_drift},
    };
}

Json empty_domain(std::string_view mode) {
    // Pre-fix partial aggregates value-initialized every omitted string/vector.
    return {
        {"mode", std::string(mode)},
        {"identity_fields", Json::array()},
        {"envelope_fields", Json::array()},
        {"structured_fields", Json::array()},
        {"tolerance_requirements", Json::array()},
        {"payload_policy", ""},
        {"prose_policy", ""},
        {"normalization", ""},
        {"allowed_drift", ""},
    };
}

Json warning_fixture(const char *name) {
    std::ifstream input(std::string(EF_SOURCE_ROOT) + "/tests/architecture/composition/fixtures/" +
                        name);
    REQUIRE(input.good());
    return Json::parse(input);
}

bool has_issue(const projection::ProjectionValidationResult &result, std::string_view code,
               std::string_view path) {
    return std::any_of(result.issues.begin(), result.issues.end(),
                       [&](const auto &issue) { return issue.code == code && issue.path == path; });
}

} // namespace

TEST_SUITE("runtime_warning_contracts") {

    TEST_CASE("missile autopilot order retains the integral tuning domain at release") {
        SimulationKernel kernel;
        for (const int order : {-1, 0, 1, 2, std::numeric_limits<int>::max()}) {
            INFO(order);
            kernel.reset(42U);
            MissileTuning tuning{};
            tuning.set_autopilot_order_override(order);
            kernel.set_missile_tuning(tuning);
            const auto shooter = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 3000.0, 0.0,
                                                   0.0, 0.0, 0.0, 200.0, 0.0);
            const auto target = kernel.spawn_unit(Side::Red, "Aircraft", 0.0, 5000.0, 3000.0, 180.0,
                                                  0.0, 0.0, 0.0, -200.0, 0.0);
            REQUIRE(shooter.is_valid());
            REQUIRE(target.is_valid());
            {
                auto lease = kernel.acquire_world_lease();
                Detection contact{};
                contact.target_id = target.id();
                contact.range = 5000.0;
                contact.signal_strength = 1.0;
                contact.local_sensor_hit = true;
                lease.world().entity(shooter.id()).set<ContactList>({{contact}}).set<Ammo>({4, 4});
            }
            const auto missile = kernel.fire_missile(shooter.id(), target.id());
            REQUIRE(missile.is_valid());
            auto lease = kernel.acquire_world_lease();
            const auto *state = lease.world().entity(missile.id()).get<Missile>();
            REQUIRE(state != nullptr);
            // Overlay admission retains only positive orders; 0/negative inputs
            // keep the default. Positive values must not be narrowed via float.
            CHECK(state->autopilot_order == (order >= 1 ? order : 1));
        }
    }

    TEST_CASE("serialized comparison domains retain all pre-fix aggregate defaults") {
        const std::array records = {
            parity::make_cpu_exact_reference_budget(),
            parity::make_gpu_helpers_diagnostics_only_budget(),
            parity::make_gpu_exact_unmaintained_candidate_budget(),
            parity::make_resident_state_unmaintained_candidate_budget(),
            parity::make_shadow_compare_unmaintained_candidate_budget(),
        };
        constexpr std::array<std::array<std::string_view, 5>, 5> modes = {{
            {"exact_identity", "exact_identity", "exact", "exact_envelope",
             "exact_structured_ancestry"},
            {"exact_identity_if_replayed_against_reference",
             "exact_identity_if_snapshot_link_is_reported", "diagnostics_only", "exact_if_present",
             "exact_if_present"},
            {"exact_identity_required_for_promotion", "exact_identity_required_for_promotion",
             "exact_required_for_accelerated_exact", "exact_required_for_promotion",
             "exact_required_for_promotion"},
            {"exact_identity_required_at_declared_barriers",
             "exact_identity_required_for_host_visible_exports",
             "exact_by_default_with_explicit_future_tolerance_only",
             "exact_for_host_visible_exports", "exact_for_host_visible_exports"},
            {"exact_identity_for_reference_stream", "exact_identity_for_reference_links",
             "diagnostics_only_until_promoted", "exact_if_exported",
             "exact_for_shadow_report_ancestry"},
        }};
        for (std::size_t index = 0U; index < records.size(); ++index) {
            const auto &record = records[index];
            INFO(record.budget_id);
            std::array<Json, 5> expected;
            for (std::size_t domain = 0U; domain < expected.size(); ++domain)
                expected[domain] = empty_domain(modes[index][domain]);

            expected[0]["identity_fields"] =
                Json::array({"timestamp", "priority", "event_id", "event_family_membership"});
            expected[0]["allowed_drift"] = "none";
            const bool short_ancestry = index == 1U || index == 4U;
            expected[1]["identity_fields"] =
                short_ancestry
                    ? Json::array({"source_snapshot_version", "barrier_id", "barrier_sequence"})
                    : Json::array({"world_id", "global_version", "barrier_id", "barrier_sequence",
                                   "shard_versions", "lineage"});
            expected[1]["normalization"] = "exported_snapshot_version";
            expected[1]["allowed_drift"] = "none";
            if (index == 1U) {
                expected[2]["tolerance_requirements"] =
                    Json::array({"field_family_comparator_threshold_if_promoted"});
            } else if (index == 3U || index == 4U) {
                expected[2]["tolerance_requirements"] =
                    Json::array({"field_family", "comparator", "threshold"});
            }
            if (!short_ancestry) expected[2]["allowed_drift"] = "none";
            expected[3]["envelope_fields"] =
                Json::array({"schema_version", "field_set", "visibility_label", "provenance",
                             "source_snapshot_version"});
            expected[3]["payload_policy"] = "inherit_numeric_state";
            expected[4]["structured_fields"] =
                short_ancestry
                    ? Json::array({"source_request_id", "event_id", "source_snapshot_version",
                                   "mismatch_code"})
                    : Json::array({"source_request_id", "event_id", "source_snapshot_version",
                                   "resulting_snapshot_version", "mismatch_code"});
            expected[4]["prose_policy"] = "diagnostics_only";

            const Json actual = Json::array({serialize_domain(record.event_order),
                                             serialize_domain(record.snapshot_versions),
                                             serialize_domain(record.numeric_state),
                                             serialize_domain(record.observation_export),
                                             serialize_domain(record.diagnostics_trace)});
            CHECK(actual.dump() == Json(expected).dump());
            CHECK(record.budget_version == 1);
            CHECK(record.mismatch_policy.quarantine_required == !short_ancestry);
            if (index != 3U) {
                CHECK(record.selected_slice_fields.empty());
                CHECK(record.barrier_rules.empty());
            } else {
                CHECK(record.selected_slice_fields ==
                      parity::resident_candidate_selected_slice_field_contract());
                CHECK(record.barrier_rules == parity::resident_candidate_barrier_contract());
            }
        }
    }

    TEST_CASE("projection scalar and array validators intentionally collect independent issues") {
        auto request = warning_fixture("default_runtime_composition_request.v1.json");
        auto lock = warning_fixture("default_admitted_catalog_lock.v1.json");
        auto authority = warning_fixture("owner_authority_registry.v1.json");
        const auto baseline = projection::validate_runtime_composition_projection_json(
            request.dump(), lock.dump(), authority.dump());
        REQUIRE(baseline.valid);
        REQUIRE(baseline.issues.empty());

        request["request_id"] = 17;
        request["request_version"] = "v1";
        for (const auto field : {"composition", "runtime", "content", "stage"})
            request["contract_versions"][field] = "v1";
        for (const auto field : {"simulation_id", "policy_id", "evaluation_id"})
            request["intent"][field] = "Invalid Identifier";
        request["requested_profile"]["profile_id"] = "Invalid Identifier";
        request["requested_profile"]["profile_version"] = "v1";
        request["required_capabilities"] = Json::array({"", "duplicate", "duplicate"});
        request["required_policies"] = Json::array({"", "duplicate", "duplicate"});
        authority["registry_id"] = "Invalid Identifier";
        authority["registry_version"] = "v1";
        lock["lock_id"] = 17;
        lock["lock_version"] = "v1";

        const auto result = projection::validate_runtime_composition_projection_json(
            request.dump(), lock.dump(), authority.dump());
        CHECK_FALSE(result.valid);
        CHECK(has_issue(result, "projection.invalid_json_type", "$.request_id"));
        CHECK(has_issue(result, "projection.invalid_version", "$.request_version"));
        for (const auto field : {"composition", "runtime", "content", "stage"})
            CHECK(has_issue(result, "projection.invalid_version",
                            std::string("$.contract_versions.") + field));
        for (const auto field : {"simulation_id", "policy_id", "evaluation_id"})
            CHECK(has_issue(result, "projection.invalid_identifier",
                            std::string("$.intent.") + field));
        CHECK(has_issue(result, "projection.invalid_identifier", "$.requested_profile.profile_id"));
        CHECK(
            has_issue(result, "projection.invalid_version", "$.requested_profile.profile_version"));
        for (const auto field : {"required_capabilities", "required_policies"}) {
            CHECK(has_issue(result, "projection.invalid_string_value",
                            std::string("$.") + field + "[0]"));
            CHECK(has_issue(result, "projection.duplicate_value", std::string("$.") + field));
        }
        CHECK(has_issue(result, "projection.invalid_identifier", "$.registry_id"));
        CHECK(has_issue(result, "projection.invalid_version", "$.registry_version"));
        CHECK(has_issue(result, "projection.invalid_json_type", "$.lock_id"));
        CHECK(has_issue(result, "projection.invalid_version", "$.lock_version"));
        // Collection continues beyond fields into request/authority cross-bindings.
        CHECK(has_issue(result, "projection.request_identity_mismatch", "$.request_sha256"));
        CHECK(has_issue(result, "projection.authority_registry_mismatch",
                        "$.authority_registry_sha256"));
        CHECK_FALSE(has_issue(result, "projection.input_error", "$"));
    }
}
