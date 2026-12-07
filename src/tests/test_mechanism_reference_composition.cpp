#include <doctest/doctest.h>

#include "core/engine/default_executable_composition_graph.h"
#include "core/engine/simulation_kernel.h"
#include "core/engine/state_transfer_component_reflection.h"
#include "components/physics/reference_physics.h"
#include "runtime/composition/composition_identity.h"
#include "runtime/composition/composition_json.h"
#include "runtime/contracts/composition/default_compatibility_manifest.v1.generated.h"
#include "runtime/contracts/composition/mechanism_reference_manifest.v1.generated.h"
#include "runtime/contracts/composition/runtime_composition_evidence.v1.generated.h"
#include "systems/system_contribution_registry.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <optional>
#include <string>

namespace {
using Profile = runtime::systems::BuiltinExecutionProfile;
namespace composition = runtime::composition;
namespace generated = runtime::composition_contracts::generated;
using Json = nlohmann::json;

std::string reference_manifest_json() {
    std::string result;
    for (auto chunk : generated::kMechanismReferenceResolvedJsonChunks)
        result.append(chunk);
    return result;
}

std::string default_manifest_json() {
    std::string result;
    for (auto chunk : generated::kDefaultCompatibilityResolvedJsonChunks)
        result.append(chunk);
    return result;
}

std::optional<Profile> admit_profile(std::string_view json) {
    Profile profile;
    if (!runtime::engine::admit_builtin_execution_profile(json, &profile)) return std::nullopt;
    return profile;
}

void refresh_identity(Json &candidate) {
    auto parsed = composition::parse_resolved_composition_json(candidate.dump());
    REQUIRE(parsed);
    auto identity = composition::compute_composition_identity(parsed.value());
    REQUIRE(identity);
    candidate["requested_manifest_sha256"] = identity.value().requested_manifest_sha256;
    candidate["resolved_manifest_sha256"] = identity.value().resolved_manifest_sha256;
}
} // namespace

TEST_CASE("reference selected view retains the exact default function-mapped prefix") {
    const auto baseline =
        runtime::systems::selected_contribution_view(Profile::DefaultCompatibility);
    const auto reference =
        runtime::systems::selected_contribution_view(Profile::MechanismReferenceV1);
    CHECK(baseline.components.size() == 94);
    CHECK(baseline.systems.size() == 37);
    CHECK(baseline.kernel_systems.size() == 3);
    CHECK(reference.components.size() == 101);
    CHECK(reference.systems.size() == 43);
    CHECK(reference.kernel_systems.data() == baseline.kernel_systems.data());
    REQUIRE(runtime::systems::validate_selected_contribution_graph(Profile::MechanismReferenceV1));
    for (std::size_t i = 0; i < baseline.components.size(); ++i) {
        CHECK(reference.components[i].component_id == baseline.components[i].component_id);
        CHECK(reference.components[i].registration_id == baseline.components[i].registration_id);
        CHECK(reference.components[i].register_component ==
              baseline.components[i].register_component);
    }
    for (std::size_t i = 0; i < baseline.systems.size(); ++i) {
        CHECK(reference.systems[i].contribution_id == baseline.systems[i].contribution_id);
        CHECK(reference.systems[i].register_system == baseline.systems[i].register_system);
        CHECK(reference.systems[i].stage_order == i);
    }
    CHECK_THROWS_AS((void)runtime::systems::selected_contribution_view(static_cast<Profile>(99)),
                    std::invalid_argument);
    CHECK_FALSE(runtime::systems::validate_selected_contribution_graph(static_cast<Profile>(99)));
}

TEST_CASE("reference artifact is owner admitted and default gate stays closed") {
    auto reference = composition::parse_resolved_composition_json(reference_manifest_json());
    REQUIRE(reference);
    auto admitted = admit_profile(reference_manifest_json());
    REQUIRE(admitted);
    CHECK(admitted.value() == Profile::MechanismReferenceV1);
    CHECK(runtime::engine::validate_executable_composition_graph(reference.value(),
                                                                 Profile::MechanismReferenceV1));
    CHECK_FALSE(runtime::engine::validate_default_executable_composition_graph(reference.value()));
    auto identity = composition::compute_composition_identity(reference.value());
    REQUIRE(identity);
    CHECK(identity.value().requested_manifest_sha256 ==
          generated::kMechanismReferenceRequestedSha256);
    CHECK(identity.value().resolved_manifest_sha256 ==
          generated::kMechanismReferenceResolvedSha256);
}

TEST_CASE("self-consistent reference graph and provider tampering does not grant execution") {
    const Json original = Json::parse(reference_manifest_json());
    const auto sample_index = [&]() {
        const auto &rows = original.at("manifest").at("system_contributions");
        for (std::size_t i = 0; i < rows.size(); ++i) {
            if (rows[i].at("contribution_id") == "builtin.system.reference.sample_environment")
                return i;
        }
        return rows.size();
    }();
    REQUIRE(sample_index < original.at("manifest").at("system_contributions").size());
    for (const auto *field :
         {"required_services", "required_components", "semantic_stage_ids", "executable_node_ids",
          "read_state_shards", "write_state_shards", "required_barriers", "after"}) {
        INFO(field);
        Json candidate = original;
        candidate["manifest"]["system_contributions"][sample_index][field] = Json::array();
        refresh_identity(candidate);
        CHECK_FALSE(admit_profile(candidate.dump()));
        auto parsed = composition::parse_resolved_composition_json(candidate.dump());
        REQUIRE(parsed);
        CHECK_FALSE(runtime::engine::validate_executable_composition_graph(
            parsed.value(), Profile::MechanismReferenceV1));
    }
    SUBCASE("caller profile name is not authority") {
        auto candidate = Json::parse(default_manifest_json());
        candidate["manifest"]["requested_profile"]["profile_id"] = "builtin.mechanism_reference.v1";
        refresh_identity(candidate);
        CHECK_FALSE(admit_profile(candidate.dump()));
        CHECK_THROWS_AS(SimulationKernel(candidate.dump()), std::runtime_error);
    }
    SUBCASE("unknown and future versions fail before registration") {
        for (const auto *id : {"builtin.unmaintained", "builtin.mechanism_reference.v2"}) {
            auto candidate = original;
            candidate["manifest"]["requested_profile"]["profile_id"] = id;
            refresh_identity(candidate);
            CHECK_FALSE(admit_profile(candidate.dump()));
        }
        auto candidate = original;
        candidate["manifest"]["requested_profile"]["profile_version"] = "2.0.0";
        refresh_identity(candidate);
        CHECK_FALSE(admit_profile(candidate.dump()));
    }
    SUBCASE("provider configuration and claimed hashes are pinned") {
        auto candidate = original;
        for (auto &provider : candidate["manifest"]["providers"]) {
            if (provider["provider_id"] == "builtin.unit_factory.default")
                provider["configuration"] = Json::object();
        }
        refresh_identity(candidate);
        CHECK_FALSE(admit_profile(candidate.dump()));
        candidate = original;
        candidate["resolved_manifest_sha256"] = std::string(64, '0');
        CHECK_FALSE(admit_profile(candidate.dump()));
    }
}

TEST_CASE("kernel installs and hashes the admitted view without changing the default") {
    SimulationKernel baseline;
    CHECK(baseline.requested_composition_sha256() ==
          generated::kDefaultCompatibilityRequestedSha256);
    CHECK(baseline.resolved_composition_sha256() == generated::kDefaultCompatibilityResolvedSha256);
    CHECK(baseline.executable_composition_graph_sha256() ==
          runtime::composition_evidence_contracts::generated::kExecutableGraphSha256);
    SimulationKernel reference(reference_manifest_json());
    CHECK(reference.requested_composition_sha256() ==
          generated::kMechanismReferenceRequestedSha256);
    CHECK(reference.resolved_composition_sha256() == generated::kMechanismReferenceResolvedSha256);
    CHECK(reference.executable_composition_graph_sha256() ==
          generated::kMechanismReferenceExecutableGraphSha256);
    CHECK(reference.executable_composition_graph_sha256() !=
          baseline.executable_composition_graph_sha256());
    const auto topology = reference.realized_cpu_scheduler_topology_json();
    for (const auto *node :
         {"EFReferenceSampleEnvironment", "EFReferenceThermalFlow", "EFReferenceThermalIntegrate",
          "EFReferenceMotionForce", "EFReferenceMotionIntegrate", "EFReferencePublish"}) {
        CHECK(topology.find(node) != std::string::npos);
        CHECK(baseline.realized_cpu_scheduler_topology_json().find(node) == std::string::npos);
    }
}

TEST_CASE("reference failure latch survives missing diagnostics without advancing on retry") {
    namespace reference = runtime::mechanisms::reference_physics;
    SimulationKernel kernel(reference_manifest_json());
    auto lease = kernel.acquire_world_lease();
    auto *failure = lease.world().get_mut<reference::FailureState>();
    REQUIRE(failure != nullptr);
    const auto time_before = ecs_get_world_info(lease.world().c_ptr())->world_time_total;
    failure->failed = true;
    failure->reason.clear();
    CHECK_THROWS_WITH_AS(kernel.step(),
                         "reference_physics execution failed: reference stage failure",
                         std::runtime_error);
    CHECK_FALSE(kernel.has_unfinished_native_pipeline());
    CHECK(failure->failed);
    CHECK(ecs_get_world_info(lease.world().c_ptr())->world_time_total == time_before);
    kernel.reset(42);
    REQUIRE(lease.world().get<reference::FailureState>() != nullptr);
    CHECK_FALSE(lease.world().get<reference::FailureState>()->failed);
    CHECK_NOTHROW(kernel.step());
}

TEST_CASE("mixed profile worlds preserve common C++ type identity in either construction order") {
    namespace reference = runtime::mechanisms::reference_physics;
    const auto check_common_identity = [](SimulationKernel &first, SimulationKernel &second) {
        auto left = first.acquire_world_lease();
        auto right = second.acquire_world_lease();
        const auto left_string = left.world().id<std::string>();
        const auto right_string = right.world().id<std::string>();
        CHECK(left_string == right_string);
        CHECK(std::string(ecs_get_symbol(left.world().c_ptr(), left_string)) ==
              ecs_get_symbol(right.world().c_ptr(), right_string));
        CHECK(left.world().id<Transform>() == right.world().id<Transform>());
    };
    SUBCASE("default then reference, both live") {
        SimulationKernel baseline;
        SimulationKernel reference(reference_manifest_json());
        check_common_identity(baseline, reference);
        CHECK_NOTHROW(baseline.step());
        CHECK_NOTHROW(reference.step());
    }
    SUBCASE("reference then default, both live") {
        SimulationKernel reference(reference_manifest_json());
        SimulationKernel baseline;
        check_common_identity(reference, baseline);
        CHECK_NOTHROW(reference.step());
        CHECK_NOTHROW(baseline.step());
    }
    SUBCASE("raw selected bootstrap then default then reference") {
        flecs::world raw;
        runtime::systems::register_selected_contributions(raw, Profile::MechanismReferenceV1);
        const auto reference_id = raw.id<reference::ThermalModel>();
        CHECK(reference_id != raw.id<std::string>());
        SimulationKernel baseline;
        SimulationKernel reference(reference_manifest_json());
        check_common_identity(baseline, reference);
        auto lease = reference.acquire_world_lease();
        CHECK(lease.world().id<reference::ThermalModel>() == reference_id);
    }
    SUBCASE("destroyed reference then default then regrown reference") {
        {
            SimulationKernel reference(reference_manifest_json());
        }
        SimulationKernel baseline;
        SimulationKernel reference(reference_manifest_json());
        check_common_identity(baseline, reference);
        CHECK_NOTHROW(reference.step());
    }
}
