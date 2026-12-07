#include <doctest/doctest.h>

#include "components/basic/stable_identity.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/physics/reference_physics.h"
#include "core/engine/simulation_kernel.h"
#include "core/engine/world_batch_runtime.h"
#include "core/interfaces/unit_factory.h"
#include "models/core/default_unit_factory.h"
#include "runtime/contracts/mechanisms/reference_physics.v1.generated.h"
#include "runtime/contracts/runtime_composition_projection_contract.h"
#include "runtime/contracts/world_batch_contracts.h"
#include "runtime/contracts/composition/mechanism_reference_manifest.v1.generated.h"
#include "runtime/contracts/composition/mechanism_reference_execution_plan.v1.generated.h"

#include <nlohmann/json.hpp>

#include <cmath>
#include <limits>
#include <string>
#include <type_traits>

namespace {
namespace reference = runtime::mechanisms::reference_physics;
namespace platform = runtime::platform_capabilities;
using Json = nlohmann::json;
using platform::PlatformSpawnAdmissionError;

std::string sha(std::string_view bytes) {
    return runtime::projection_contracts::canonical_sha256_hex(bytes);
}

std::string reference_manifest() {
    std::string result;
    for (const auto chunk :
         runtime::composition_contracts::generated::kMechanismReferenceResolvedJsonChunks) {
        result += chunk;
    }
    return result;
}

platform::MechanismBindingDescriptor
binding(std::string_view graph_id = reference::kRoomGraphId,
        std::string_view graph_digest = reference::kRoomGraphSha256, std::string parameters = "{}",
        std::string binding_id = "owned-room") {
    platform::MechanismBindingDescriptor result;
    result.binding_id = std::move(binding_id);
    result.graph_id = graph_id;
    result.graph_identity_digest = graph_digest;
    result.parameter_overrides_json = std::move(parameters);
    result.parameter_overrides_sha256 = sha(result.parameter_overrides_json);
    result.identity_digest =
        sha(Json{{"binding_id", result.binding_id},
                 {"graph_id", result.graph_id},
                 {"graph_identity_digest", result.graph_identity_digest},
                 {"parameter_overrides_sha256", result.parameter_overrides_sha256}}
                .dump());
    return result;
}

TypedPlatformSpawnRequest request(SimulationKernel &kernel,
                                  platform::MechanismBindingDescriptor descriptor = binding()) {
    TypedPlatformSpawnRequest result;
    result.request_id = "reference-native-owner";
    result.side = Side::Blue;
    result.source_type_name = "ReferencePhysicsBody";
    auto &plan = result.resolved_spawn_plan;
    plan = kernel.resolve_platform_spawn_plan_for_type_name(result.source_type_name);
    plan.source_request_kind = std::string(platform::kPlatformSpawnRequestKindTypedPlatformRequest);
    plan.materialization_strategy =
        std::string(platform::kPlatformMaterializationStrategyResolvedSpawnBridge);
    plan.type_name_projection_preserved = false;
    plan.mechanism_bindings = {std::move(descriptor)};
    auto &bundle = result.capability_bundle;
    bundle.bundle_id = plan.capability_bundle_id;
    bundle.source_type_name = plan.source_type_name;
    bundle.capabilities = plan.resolved_capabilities;
    bundle.template_evidence_ref = plan.template_evidence_ref;
    bundle.evidence_refs = plan.evidence_refs;
    bundle.type_name_projection_preserved = false;
    result.facade_evidence_refs = {"fixture.reference_native_owner"};
    result.type_name_projection_preserved = false;
    return result;
}
} // namespace

static_assert(!std::is_default_constructible_v<IUnitFactory::AdmittedSpawnPlan>);
static_assert(!std::is_constructible_v<IUnitFactory::AdmittedSpawnPlan, const IUnitFactory *,
                                       platform::ResolvedPlatformSpawnPlan>);

TEST_SUITE("reference_physics_admission") {
    TEST_CASE("structural qualification is distinct from selected native owner admission") {
        SimulationKernel kernel(reference_manifest());
        const auto typed = request(kernel);
        REQUIRE(platform::validate_resolved_platform_spawn_plan_structure(typed.resolved_spawn_plan)
                    .valid);
        CHECK_FALSE(
            platform::validate_resolved_platform_spawn_plan(typed.resolved_spawn_plan).valid);
        CHECK(validate_maintained_typed_platform_spawn_request_structure(typed).valid);
        CHECK_FALSE(validate_maintained_typed_platform_spawn_request(typed).valid);
        DefaultUnitFactory baseline;
        CHECK_FALSE(baseline.get_definition("ReferencePhysicsBody"));
        CHECK_THROWS_AS((void)baseline.admit_spawn_plan(typed.resolved_spawn_plan),
                        PlatformSpawnAdmissionError);
        CHECK(kernel.spawn_typed_platform_unit(typed).is_valid());
    }

    TEST_CASE("owner token copies wire data and retains immutable lowered parameters") {
        DefaultUnitFactory owner(std::string(), true);
        auto plan = owner.resolve_platform_spawn_plan_for_type_name("ReferencePhysicsBody");
        plan.mechanism_bindings = {binding()};
        const auto admitted = owner.admit_spawn_plan(plan);
        REQUIRE(admitted.reference_physics() != nullptr);
        REQUIRE(admitted.reference_physics()->thermal.has_value());
        plan.source_type_name = "Aircraft";
        plan.mechanism_bindings.front() =
            binding(reference::kRoomGraphId, reference::kRoomGraphSha256,
                    R"({"wall_heat_flow":{"conductance_w_per_k":750}})");
        CHECK(admitted.plan().source_type_name == "ReferencePhysicsBody");
        CHECK(admitted.plan().mechanism_bindings.front().parameter_overrides_json == "{}");
        CHECK(admitted.reference_physics()->thermal->conductance_w_per_k == 500.0);
        DefaultUnitFactory different_owner(std::string(), true);
        flecs::world isolated;
        const SpawnParams placement{Side::Blue, 0, 0, 0, 0, 0, 0, 0, 0, 0};
        CHECK_THROWS_AS(different_owner.spawn(isolated, admitted, placement),
                        PlatformSpawnAdmissionError);
    }

    TEST_CASE("binding identity parameters and ambiguous footprints fail before reservation") {
        SimulationKernel kernel(reference_manifest());
        auto typed = request(kernel);
        auto lease = kernel.acquire_world_lease();
        const auto serial_before = lease.world().get<StableIdentityState>()->next_serial;
        const auto reservation =
            lease.world().lookup("__echelon_forge_transfer_reflection_spawn_reservation").id();
        SUBCASE("unknown implementation despite self-consistent digest") {
            typed.resolved_spawn_plan.mechanism_bindings = {
                binding("unknown.graph", std::string(64, 'a'))};
        }
        SUBCASE("known graph different port state or clock closure") {
            typed.resolved_spawn_plan.mechanism_bindings = {
                binding(reference::kRoomGraphId, std::string(64, 'a'))};
        }
        SUBCASE("parameter bytes changed without new hash") {
            typed.resolved_spawn_plan.mechanism_bindings.front().parameter_overrides_json =
                R"({"wall_heat_flow":{"conductance_w_per_k":750}})";
        }
        SUBCASE("wire identity is forged") {
            typed.resolved_spawn_plan.mechanism_bindings.front().identity_digest =
                std::string(64, 'b');
        }
        SUBCASE("unknown model parameter") {
            typed.resolved_spawn_plan.mechanism_bindings = {
                binding(reference::kRoomGraphId, reference::kRoomGraphSha256,
                        R"({"thermal_integrate":{"mass_kg":10}})")};
        }
        SUBCASE("state override is not a model-owned initializer") {
            typed.resolved_spawn_plan.mechanism_bindings = {
                binding(reference::kRoomGraphId, reference::kRoomGraphSha256,
                        R"({"publish":{"temperature_k":999}})")};
        }
        SUBCASE("nonphysical capacity") {
            typed.resolved_spawn_plan.mechanism_bindings = {
                binding(reference::kRoomGraphId, reference::kRoomGraphSha256,
                        R"({"thermal_integrate":{"thermal_capacity_j_per_k":0}})")};
        }
        SUBCASE("boolean is not a number") {
            typed.resolved_spawn_plan.mechanism_bindings = {
                binding(reference::kRoomGraphId, reference::kRoomGraphSha256,
                        R"({"wall_heat_flow":{"conductance_w_per_k":true}})")};
        }
        SUBCASE("duplicate JSON keys") {
            typed.resolved_spawn_plan.mechanism_bindings = {binding(
                reference::kRoomGraphId, reference::kRoomGraphSha256,
                R"({"wall_heat_flow":{"conductance_w_per_k":500,"conductance_w_per_k":750}})")};
        }
        SUBCASE("malformed JSON") {
            typed.resolved_spawn_plan.mechanism_bindings = {
                binding(reference::kRoomGraphId, reference::kRoomGraphSha256, "{")};
        }
        SUBCASE("noncanonical JSON") {
            typed.resolved_spawn_plan.mechanism_bindings = {
                binding(reference::kRoomGraphId, reference::kRoomGraphSha256, "{ }")};
        }
        SUBCASE("two independent graphs do not share an entity footprint") {
            typed.resolved_spawn_plan.mechanism_bindings.push_back(
                binding(reference::kDragGraphId, reference::kDragGraphSha256, "{}", "owned-drag"));
        }
        SUBCASE("two room bindings do not share published state") {
            typed.resolved_spawn_plan.mechanism_bindings.push_back(
                binding(reference::kRoomGraphId, reference::kRoomGraphSha256, "{}", "second-room"));
        }
        SUBCASE("recursive child parameters are not parent-owned") {
            typed.resolved_spawn_plan.mechanism_bindings = {
                binding(reference::kHeatedRoomGraphId, reference::kHeatedRoomGraphSha256,
                        R"({"room":{"initial_temperature_k":300}})")};
        }
        CHECK_THROWS_AS(kernel.spawn_typed_platform_unit(typed), PlatformSpawnAdmissionError);
        CHECK(lease.world().get<StableIdentityState>()->next_serial == serial_before);
        CHECK(lease.world().lookup("__echelon_forge_transfer_reflection_spawn_reservation").id() ==
              reservation);
        CHECK(kernel.spawn_typed_platform_unit(request(kernel)).is_valid());
    }

    TEST_CASE("native parameter lexical spellings retain distinct supplied identity bytes") {
        for (const auto *parameters : {R"({"wall_heat_flow":{"conductance_w_per_k":750}})",
                                       R"({"wall_heat_flow":{"conductance_w_per_k":750.0}})",
                                       R"({"wall_heat_flow":{"conductance_w_per_k":7.5e+02}})"}) {
            auto lowered = reference::lower_reference_physics_bindings(
                {binding(reference::kRoomGraphId, reference::kRoomGraphSha256, parameters)});
            REQUIRE(lowered.thermal);
            CHECK(lowered.thermal->conductance_w_per_k == 750.0);
            CHECK(lowered.thermal->parameter_overrides_sha256 == sha(parameters));
        }
    }

    TEST_CASE("owner-backed heterogeneous entities and recursive room execute once per step") {
        SimulationKernel kernel(reference_manifest());
        kernel.set_time_step(0.5);
        kernel.set_wind(0.0, 0.0);
        auto room = kernel.spawn_typed_platform_unit(request(kernel));
        auto second = kernel.spawn_typed_platform_unit(request(
            kernel,
            binding(
                reference::kRoomGraphId, reference::kRoomGraphSha256,
                R"({"thermal_integrate":{"initial_temperature_k":290,"thermal_capacity_j_per_k":240000},"wall_heat_flow":{"conductance_w_per_k":1000}})",
                "second")));
        auto heated = kernel.spawn_typed_platform_unit(request(
            kernel, binding(reference::kHeatedRoomGraphId, reference::kHeatedRoomGraphSha256,
                            R"({"heater_source":{"power_w":200}})", "heated")));
        auto drag_request =
            request(kernel, binding(reference::kDragGraphId, reference::kDragGraphSha256));
        drag_request.vx = 5.0;
        auto moving = kernel.spawn_typed_platform_unit(drag_request);
        auto lease = kernel.acquire_world_lease();
        CHECK_FALSE(moving.has<Mass>());
        CHECK_FALSE(moving.has<ForceAccumulator>());
        const auto *environment = lease.world().get<EnvironmentModelRef>();
        REQUIRE(environment != nullptr);
        const double ambient = environment->model->get_atmosphere_at(0, 0, 0).temperature;
        kernel.step();
        const auto first_snapshot = *room.get<reference::ThermalState>();
        CHECK(first_snapshot.temperature_k ==
              doctest::Approx(285.15 + 0.5 * 500.0 * (ambient - 285.15) / 120000.0));
        CHECK(second.get<reference::ThermalState>()->temperature_k ==
              doctest::Approx(290.0 + 0.5 * 1000.0 * (ambient - 290.0) / 240000.0));
        CHECK(heated.get<reference::ThermalState>()->temperature_k ==
              doctest::Approx(first_snapshot.temperature_k + 0.5 * 200.0 / 120000.0));
        CHECK(moving.get<reference::MotionState>()->velocity.x == doctest::Approx(4.5));
        CHECK(moving.get<reference::MotionState>()->position.x == doctest::Approx(2.25));
        CHECK(first_snapshot.publication_index == 1);
        CHECK(heated.get<reference::ThermalState>()->publication_index == 1);
        CHECK(moving.get<reference::MotionState>()->publication_index == 1);
        kernel.step();
        CHECK(room.get<reference::ThermalState>()->publication_index == 2);
        CHECK(first_snapshot.publication_index == 1);
        CHECK(moving.get<reference::MotionState>()->velocity.x == doctest::Approx(4.05));
        CHECK(moving.get<reference::MotionState>()->position.x == doctest::Approx(4.275));
    }

    TEST_CASE("kernel translates late reference failure after Flecs cleanup and reset clears it") {
        SimulationKernel kernel(reference_manifest());
        kernel.set_time_step(0.5);
        auto first = kernel.spawn_typed_platform_unit(request(kernel));
        auto second = kernel.spawn_typed_platform_unit(request(kernel));
        kernel.step();
        const auto before = *first.get<reference::ThermalState>();
        second.get_mut<reference::ThermalModel>()->heater_power_w =
            std::numeric_limits<double>::infinity();
        CHECK_THROWS_AS(kernel.step(), std::runtime_error);
        CHECK_FALSE(kernel.has_unfinished_native_pipeline());
        CHECK(first.get<reference::ThermalState>()->temperature_k == before.temperature_k);
        CHECK(first.get<reference::ThermalState>()->publication_index == before.publication_index);
        CHECK_THROWS_AS(kernel.step(), std::runtime_error);
        kernel.reset(19);
        auto restarted = kernel.spawn_typed_platform_unit(request(kernel));
        CHECK_NOTHROW(kernel.step());
        CHECK(restarted.get<reference::ThermalState>()->publication_index == 1);
    }

    TEST_CASE("default-only manual trace cannot silently omit selected reference stages") {
        SimulationKernel kernel(reference_manifest());
        auto room = kernel.spawn_typed_platform_unit(request(kernel));
        CHECK_THROWS_AS(kernel.begin_exact_stage_trace_frame(), std::logic_error);
        CHECK_THROWS_AS(kernel.run_exact_stage_trace_stage("LeapfrogIntegrate"), std::logic_error);
        CHECK_THROWS_AS(kernel.run_exact_stage_direct("EFReferencePublish"), std::logic_error);
        CHECK_THROWS_AS(kernel.restore_exact_replay_world_time(1.0), std::logic_error);
        CHECK_THROWS_AS(kernel.step_exact_stage_traceable_pipeline(), std::logic_error);
        CHECK_FALSE(kernel.has_unfinished_native_pipeline());
        CHECK_NOTHROW(kernel.step());
        CHECK(room.get<reference::ThermalState>()->publication_index == 1);
    }

    TEST_CASE("legacy kinematics replacement rejects model-owned projections before mutation") {
        WorldBatchRuntime runtime(
            1, std::string(
                   runtime::contracts::generated::kMechanismReferenceResolvedExecutionPlanJson));
        auto &kernel = runtime.world_raw_quarantine(0);
        auto drag = request(kernel, binding(reference::kDragGraphId, reference::kDragGraphSha256));
        drag.vx = 5.0;
        const auto moving = runtime.spawn_typed_platform_unit(drag);
        WorldEntityRef ref{0, moving};
        WorldEntityKinematics before{};
        REQUIRE(runtime.try_get_entity_kinematics(ref, &before));
        auto replacement = before;
        replacement.x = 1000.0;
        replacement.vx = 100.0;
        CHECK_FALSE(runtime.try_set_entity_kinematics(ref, replacement));
        WorldEntityKinematics unchanged{};
        REQUIRE(runtime.try_get_entity_kinematics(ref, &unchanged));
        CHECK(unchanged.x == before.x);
        CHECK(unchanged.vx == before.vx);
        CHECK(runtime.batch_healthy());
        runtime.step_batch();
        WorldEntityKinematics advanced{};
        REQUIRE(runtime.try_get_entity_kinematics(ref, &advanced));
        CHECK(advanced.vx < before.vx);
        CHECK(advanced.x < replacement.x);
    }
}
