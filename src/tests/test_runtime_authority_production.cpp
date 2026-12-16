#include <doctest/doctest.h>
#include <nlohmann/json.hpp>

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
