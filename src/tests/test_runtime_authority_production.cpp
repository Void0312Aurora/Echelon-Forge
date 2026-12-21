#include <doctest/doctest.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <fstream>

#include "runtime/contracts/authority/runtime_authority_contract.h"

namespace {
nlohmann::json
read_authority_fixture(const char *name,
                       const char *directory = "/tests/architecture/composition/fixtures/") {
    std::ifstream input(std::string(EF_SOURCE_ROOT) + directory + name);
    REQUIRE(input.good());
    return nlohmann::json::parse(input);
}
} // namespace

TEST_SUITE("runtime_authority_production") {
    TEST_CASE("production archive rejects both generations of the retired plan") {
        for (const auto name : {"authority_resolved_composition_plan.v1.json",
                                "authority_resolved_composition_plan.generation2.v1.json"}) {
            const auto vector = read_authority_fixture(name);
            const auto result = runtime::authority_contracts::validate_authority_envelope_json(
                vector.at("envelope_json").get<std::string>(),
                vector.at("canonical_payload_bytes").get<std::string>());
            CHECK_FALSE(result.valid);
            CHECK(result.code == "authority.legacy_qualification_only");
        }
    }

    TEST_CASE("production archive validates actual default and reference closed plans") {
        const auto default_plan = read_authority_fixture("default_resolved_execution_plan.v1.json");
        const auto reference_plan = read_authority_fixture(
            "mechanism_reference_execution_plan.v1.json", "/tests/fixtures/mechanisms/");
        CHECK(
            runtime::authority_contracts::validate_resolved_execution_plan_json(default_plan.dump())
                .valid);
        CHECK(runtime::authority_contracts::validate_resolved_execution_plan_json(
                  reference_plan.dump())
                  .valid);
        for (const auto &plan : {default_plan, reference_plan}) {
            const auto manifest =
                runtime::authority_contracts::resolved_manifest_from_execution_plan_json(
                    plan.dump());
            REQUIRE(manifest);
            CHECK(manifest.value() ==
                  plan.at("authority_payload_bytes").at("resolved_manifest").dump());
        }
    }

    TEST_CASE("validated plan extraction retains complete admission diagnostics") {
        const auto plan = read_authority_fixture("default_resolved_execution_plan.v1.json");
        auto owner_substitution = plan;
        owner_substitution.at("input_bindings").at("catalog_lock_sha256") = std::string(64, '0');
        const std::string rejected[] = {
            "{",
            "{}",
            "\xef\xbb\xbf{}",
            R"({"number":-0})",
            plan.dump() + " ",
            std::string(R"({"pl\u0061n_id":"discarded",)") + plan.dump().substr(1),
            owner_substitution.dump(),
        };
        for (const auto &bytes : rejected) {
            CAPTURE(bytes);
            const auto validation =
                runtime::authority_contracts::validate_resolved_execution_plan_json(bytes);
            const auto manifest =
                runtime::authority_contracts::resolved_manifest_from_execution_plan_json(bytes);
            REQUIRE_FALSE(validation.valid);
            REQUIRE_FALSE(manifest);
            CHECK(manifest.error().code == validation.code);
            CHECK(manifest.error().detail == validation.detail);
        }
    }

    TEST_CASE("late and nested closed plan failures retain specified diagnostics") {
        const auto default_plan = read_authority_fixture("default_resolved_execution_plan.v1.json");
        const auto reference_plan = read_authority_fixture(
            "mechanism_reference_execution_plan.v1.json", "/tests/fixtures/mechanisms/");
        for (const auto &plan : {default_plan, reference_plan}) {
            const auto check_rejection = [](const nlohmann::json &rejected, const char *code,
                                            const char *detail) {
                const auto bytes = rejected.dump();
                const auto validation =
                    runtime::authority_contracts::validate_resolved_execution_plan_json(bytes);
                REQUIRE_FALSE(validation.valid);
                CHECK(validation.code == code);
                CHECK(validation.detail == detail);
                const auto manifest =
                    runtime::authority_contracts::resolved_manifest_from_execution_plan_json(bytes);
                REQUIRE_FALSE(manifest);
                CHECK(manifest.error().code == code);
                CHECK(manifest.error().detail == detail);
            };

            auto rejected = plan;
            auto envelope =
                nlohmann::json::parse(plan.at("authority_envelope_json").get<std::string>());
            envelope.erase("signatures");
            rejected.at("authority_envelope_json") = envelope.dump();
            check_rejection(rejected, "authority.envelope_fields", "envelope fields are not exact");

            rejected = plan;
            rejected.at("authority_payload_bytes").at("backend").at("provider_id") = "";
            envelope = nlohmann::json::parse(plan.at("authority_envelope_json").get<std::string>());
            envelope.at("payload") = rejected.at("authority_payload_bytes");
            rejected.at("authority_envelope_json") = envelope.dump();
            check_rejection(rejected, "authority.payload_type",
                            "execution plan backend is not typed");

            rejected = plan;
            envelope = nlohmann::json::parse(plan.at("authority_envelope_json").get<std::string>());
            envelope.at("payload_sha256") = std::string(64, '0');
            rejected.at("authority_envelope_json") = envelope.dump();
            check_rejection(rejected, "authority.digest", "detached digest mismatch");

            rejected = plan;
            rejected.at("owner_join").at("backend_implementation_version") = "9.9.9";
            check_rejection(
                rejected, "plan.owner_binding",
                "input bindings or owner join disagree with the embedded resolved plan");

            rejected = plan;
            rejected.at("canonical_json") = "{}";
            check_rejection(rejected, "plan.noncanonical_payload",
                            "canonical_json does not match the closed plan payload");

            rejected = plan;
            rejected.at("plan_sha256") = std::string(64, '0');
            check_rejection(rejected, "plan.digest", "closed plan digest mismatch");
        }
    }

    TEST_CASE("production direct execution authority rejects fully resealed owner substitutions") {
        const auto default_plan = read_authority_fixture("default_resolved_execution_plan.v1.json");
        const auto reference_plan = read_authority_fixture(
            "mechanism_reference_execution_plan.v1.json", "/tests/fixtures/mechanisms/");
        for (const auto &plan : {default_plan, reference_plan}) {
            const auto original =
                nlohmann::json::parse(plan.at("authority_envelope_json").get<std::string>());
            REQUIRE(runtime::authority_contracts::validate_authority_envelope_json(
                        original.dump(), original.at("payload").dump())
                        .valid);
            for (const auto mutation :
                 {"backend_capability", "backend_version", "provider_version", "missing_provider",
                  "provider_order", "unknown_provider", "empty_provider_order",
                  "reversed_system_order", "requested_manifest_digest"}) {
                CAPTURE(mutation);
                auto envelope = original;
                auto &payload = envelope.at("payload");
                auto &resolved = payload.at("resolved_manifest");
                const std::string_view kind = mutation;
                if (kind == "backend_capability") {
                    payload.at("backend").at("required_capabilities") =
                        nlohmann::json::array({"attacker.capability"});
                } else if (kind == "backend_version") {
                    payload.at("backend").at("implementation_version") = "9.9.9";
                } else if (kind == "provider_version") {
                    payload.at("provider_versions").front().at("implementation_version") = "9.9.9";
                } else if (kind == "missing_provider") {
                    payload.at("provider_versions").erase(payload.at("provider_versions").begin());
                } else if (kind == "provider_order") {
                    std::reverse(payload.at("provider_versions").begin(),
                                 payload.at("provider_versions").end());
                } else {
                    if (kind == "unknown_provider") {
                        resolved.at("provider_construction_order").front() = "attacker.provider";
                    } else if (kind == "empty_provider_order") {
                        resolved.at("provider_construction_order") = nlohmann::json::array();
                    } else if (kind == "reversed_system_order") {
                        std::reverse(resolved.at("system_registration_order").begin(),
                                     resolved.at("system_registration_order").end());
                    } else {
                        resolved.at("requested_manifest_sha256") = std::string(64, '0');
                        payload.at("requested_manifest_sha256") =
                            resolved.at("requested_manifest_sha256");
                    }
                    auto body = resolved;
                    body.erase("resolved_manifest_sha256");
                    resolved.at("resolved_manifest_sha256") =
                        runtime::authority_contracts::resolved_execution_plan_sha256_hex(
                            body.dump());
                    payload.at("resolved_manifest_sha256") =
                        resolved.at("resolved_manifest_sha256");
                }
                const auto bytes = payload.dump();
                envelope.at("payload_sha256") =
                    runtime::authority_contracts::authority_digest_sha256_hex(
                        envelope.at("domain").get<std::string>(),
                        envelope.at("media_type").get<std::string>(), bytes);
                const auto result = runtime::authority_contracts::validate_authority_envelope_json(
                    envelope.dump(), bytes);
                CHECK_FALSE(result.valid);
                CHECK(result.code == "authority.payload_binding");
            }
        }
    }

    TEST_CASE("production wrapped plan binds the backend join version to its authority") {
        auto plan = read_authority_fixture("default_resolved_execution_plan.v1.json");
        plan.at("owner_join").at("backend_implementation_version") = "9.9.9";
        auto body = plan;
        body.erase("canonical_json");
        body.erase("plan_sha256");
        plan.at("canonical_json") = body.dump();
        plan.at("plan_sha256") =
            runtime::authority_contracts::resolved_execution_plan_sha256_hex(body.dump());
        const auto result =
            runtime::authority_contracts::validate_resolved_execution_plan_json(plan.dump());
        CHECK_FALSE(result.valid);
        CHECK(result.code == "plan.owner_binding");
    }

    TEST_CASE("production archive still validates release rollout and checkpoint envelopes") {
        for (const auto name :
             {"authority_cross_language_vector.v1.json", "authority_rollout_decision.v1.json",
              "authority_state_checkpoint.v1.json"}) {
            const auto vector = read_authority_fixture(name);
            CHECK(runtime::authority_contracts::validate_authority_envelope_json(
                      vector.at("envelope_json").get<std::string>(),
                      vector.at("canonical_payload_bytes").get<std::string>())
                      .valid);
        }
    }
}
