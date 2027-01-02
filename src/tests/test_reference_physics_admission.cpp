#include <doctest/doctest.h>

#include "components/basic/stable_identity.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/physics/reference_physics.h"
#include "core/engine/native_world_state_codec.h"
#include "core/engine/simulation_kernel.h"
#include "core/engine/world_batch_runtime.h"
#include "core/interfaces/unit_factory.h"
#include "models/core/default_unit_factory.h"
#include "runtime/contracts/mechanisms/reference_physics.v1.generated.h"
#include "echelon_forge/kernel/hash.h"
#include "runtime/contracts/world_batch_contracts.h"
#include "runtime/contracts/composition/mechanism_reference_manifest.v1.generated.h"
#include "runtime/contracts/composition/mechanism_reference_execution_plan.v1.generated.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <cmath>
#include <limits>
#include <map>
#include <string>
#include <type_traits>
#include <vector>

namespace {
namespace reference = runtime::mechanisms::reference_physics;
namespace platform = runtime::platform_capabilities;
using Json = nlohmann::json;
using platform::PlatformSpawnAdmissionError;

std::string sha(std::string_view bytes) {
    return echelon_forge::kernel::sha256_hex(bytes);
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

platform::CompiledDefinitionArtifact room_artifact() {
    platform::CompiledDefinitionArtifact result;
    result.key_namespace = "reference_physics";
    result.local_id = "room_temperature";
    result.exact_version = "1";
    result.kind = "static.compiled_definition";
    result.owner_ref = "python.mechanisms.reference_physics.room_temperature_graph";
    result.media_type = "application/json";
    result.format_version = "reference-physics-graph-identity.v1";
    result.digest_profile = "raw-file-sha256.v1";
    result.digest = reference::kRoomGraphSha256;
    result.data = reference::kRoomGraphJson;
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

    TEST_CASE("ordinary room artifact is admitted by the existing owner and retained immutably") {
        auto descriptor = binding();
        descriptor.compiled_definition_artifact = room_artifact();
        DefaultUnitFactory owner(std::string(), true);
        auto plan = owner.resolve_platform_spawn_plan_for_type_name("ReferencePhysicsBody");
        plan.source_request_kind =
            std::string(platform::kPlatformSpawnRequestKindTypedPlatformRequest);
        plan.materialization_strategy =
            std::string(platform::kPlatformMaterializationStrategyResolvedSpawnBridge);
        plan.type_name_projection_preserved = false;
        plan.mechanism_bindings = {descriptor};
        const auto admitted = owner.admit_spawn_plan(plan);
        REQUIRE(admitted.reference_physics() != nullptr);
        plan.mechanism_bindings.front().compiled_definition_artifact->data = "changed";
        const auto &retained = admitted.plan().mechanism_bindings.front();
        REQUIRE(retained.compiled_definition_artifact.has_value());
        CHECK(retained.compiled_definition_artifact->data == reference::kRoomGraphJson);
        CHECK(retained.identity_digest == binding().identity_digest);

        SimulationKernel kernel(reference_manifest());
        kernel.set_time_step(0.5);
        auto typed = request(kernel, descriptor);
        typed.side = Side::Neutral;
        auto legacy = request(kernel);
        legacy.side = Side::Neutral;
        auto from_artifact = kernel.spawn_typed_platform_unit(typed);
        auto from_header = kernel.spawn_typed_platform_unit(legacy);
        REQUIRE(from_artifact.is_valid());
        REQUIRE(from_header.is_valid());
        REQUIRE(from_artifact.has<reference::ThermalState>());
        REQUIRE(from_header.has<reference::ThermalState>());
        CHECK(from_artifact.get<reference::ThermalState>()->publication_index == 0);
        kernel.step();
        CHECK(from_artifact.get<reference::ThermalState>()->publication_index == 1);
        CHECK(from_artifact.get<reference::ThermalState>()->temperature_k ==
              from_header.get<reference::ThermalState>()->temperature_k);
        CHECK(from_artifact.get<reference::ThermalModel>()->identity_digest ==
              from_header.get<reference::ThermalModel>()->identity_digest);
    }

    TEST_CASE("ordinary room artifact rejection precedes reservation and never falls back") {
        SimulationKernel kernel(reference_manifest());
        auto typed = request(kernel);
        typed.side = Side::Neutral;
        auto &descriptor = typed.resolved_spawn_plan.mechanism_bindings.front();
        descriptor.compiled_definition_artifact = room_artifact();
        auto &artifact = *descriptor.compiled_definition_artifact;
        SUBCASE("legacy projection cannot use artifact ingress") {
            typed.type_name_projection_preserved = true;
            typed.capability_bundle.type_name_projection_preserved = true;
            typed.resolved_spawn_plan.type_name_projection_preserved = true;
            typed.resolved_spawn_plan.source_request_kind =
                std::string(platform::kPlatformSpawnRequestKindTypeNameProjection);
            typed.resolved_spawn_plan.materialization_strategy =
                std::string(platform::kPlatformMaterializationStrategyFactoryProjection);
            auto without_artifact = typed.resolved_spawn_plan;
            without_artifact.mechanism_bindings.front().compiled_definition_artifact.reset();
            REQUIRE(
                platform::validate_resolved_platform_spawn_plan_structure(without_artifact).valid);
            const auto validation = platform::validate_resolved_platform_spawn_plan_structure(
                typed.resolved_spawn_plan);
            CHECK_FALSE(validation.valid);
            CHECK(validation.rejection_reason ==
                  platform::kResolvedPlatformSpawnPlanRejectionInvalidMechanismBinding);
            REQUIRE(validation.errors.size() == 1);
            CHECK(validation.errors.front() ==
                  "compiled definition artifact requires maintained typed setup");
        }
        SUBCASE("wrong key namespace") {
            artifact.key_namespace = "unknown";
        }
        SUBCASE("wrong exact key") {
            artifact.local_id = "other";
        }
        SUBCASE("wrong exact version") {
            artifact.exact_version = "2";
        }
        SUBCASE("wrong kind") {
            artifact.kind = "other";
        }
        SUBCASE("wrong product owner") {
            artifact.owner_ref = "other";
        }
        SUBCASE("wrong media type") {
            artifact.media_type = "text/plain";
        }
        SUBCASE("wrong format version") {
            artifact.format_version = "2";
        }
        SUBCASE("wrong digest profile") {
            artifact.digest_profile = "other";
        }
        SUBCASE("wrong claimed pin") {
            artifact.digest = std::string(64, 'a');
        }
        SUBCASE("changed bytes with original pin") {
            artifact.data.push_back(' ');
        }
        SUBCASE("empty bytes cannot fall back to header") {
            artifact.data.clear();
        }
        SUBCASE("self-consistent alternate bytes and pin are not selected") {
            artifact.data.push_back(' ');
            artifact.digest = sha(artifact.data);
            auto alternate = binding(reference::kRoomGraphId, artifact.digest);
            alternate.compiled_definition_artifact = artifact;
            descriptor = std::move(alternate);
        }
        SUBCASE("unsupported graph cannot claim the room artifact") {
            auto alternate = binding("unknown.graph", reference::kRoomGraphSha256);
            alternate.compiled_definition_artifact = artifact;
            descriptor = std::move(alternate);
        }
        auto lease = kernel.acquire_world_lease();
        const auto serial_before = lease.world().get<StableIdentityState>()->next_serial;
        const auto reservation =
            lease.world().lookup("__echelon_forge_transfer_reflection_spawn_reservation").id();
        CHECK_THROWS_AS(kernel.spawn_typed_platform_unit(typed), PlatformSpawnAdmissionError);
        CHECK(lease.world().get<StableIdentityState>()->next_serial == serial_before);
        CHECK(lease.world().lookup("__echelon_forge_transfer_reflection_spawn_reservation").id() ==
              reservation);
        auto valid = binding();
        valid.compiled_definition_artifact = room_artifact();
        auto valid_request = request(kernel, valid);
        valid_request.side = Side::Neutral;
        CHECK(kernel.spawn_typed_platform_unit(valid_request).is_valid());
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

    TEST_CASE("checkpoint preserves exact authored binding, delayed feedback and native windows") {
        using namespace runtime::contracts;
        SimulationKernel source(reference_manifest()), child(reference_manifest());
        source.step();
        source.reset(139); // Flecs cumulative frames do not reset with the episode clock.
        source.set_time_step(0.1);
        auto descriptor = binding(reference::kRoomGraphId, reference::kRoomGraphSha256,
                                  R"({"wall_heat_flow":{"conductance_w_per_k":7.50e2}})");
        descriptor.compiled_definition_artifact = room_artifact();
        const auto room = source.spawn_typed_platform_unit(request(source, descriptor));
        room.set_name("Room");
        auto motion = request(source, binding(reference::kDragGraphId, reference::kDragGraphSha256,
                                              R"({"motion_integrate":{"mass_kg":12.5}})", "drag"));
        motion.vx = 5;
        motion.vy = -2;
        motion.z = 300;
        source.spawn_typed_platform_unit(motion).set_name("Drag");
        source.step();
        source.step();
        source.set_time_step(0.125); // New cadence does not rewrite the previous interval.
        source
            .spawn_typed_platform_unit(request(
                source, binding(reference::kHeatedRoomGraphId, reference::kHeatedRoomGraphSha256,
                                R"({"heater_source":{"power_w":200}})", "heater")))
            .set_name("NewRoom");
        const auto snapshot = serialize_native_world_state(source);
        const auto clock = serialize_native_clock_state(source, 2, 3);
        const auto rng = serialize_native_rng_state(source);
        CHECK(snapshot.find("Workspace") == std::string::npos);
        REQUIRE(restore_native_world_state(child, {snapshot.begin(), snapshot.end()}));
        REQUIRE(restore_native_clock_state(child, {clock.begin(), clock.end()}));
        REQUIRE(restore_native_rng_state(child, {rng.begin(), rng.end()}));
        CHECK(serialize_native_world_state(child) == snapshot);
        CHECK(serialize_native_clock_state(child, 2, 3) == clock);
        {
            auto lease = child.acquire_world_lease();
            auto &ecs = lease.world();
            const auto restored = ecs.lookup("Room");
            REQUIRE(restored.has<reference::ThermalModel>());
            CHECK(*restored.get<reference::ThermalModel>() == *room.get<reference::ThermalModel>());
            CHECK(restored.get<reference::ThermalModel>()->source.selected_room_artifact);
            CHECK(restored.get<reference::ThermalModel>()->source.parameter_overrides_json ==
                  descriptor.parameter_overrides_json);
            CHECK(restored.get<reference::ThermalState>()->last_publication_interval_seconds ==
                  static_cast<double>(0.1f));
            CHECK(ecs.lookup("NewRoom").get<reference::ThermalState>()->publication_index == 0);
            CHECK_FALSE(restored.get<reference::ThermalWorkspace>()->sample_ready);
            CHECK_FALSE(ecs.lookup("Drag").get<reference::MotionWorkspace>()->candidate_ready);
            CHECK(ecs.get<reference::FailureState>()->last_publication_time_s ==
                  2.0 * static_cast<double>(0.1f));
        }
        for (int i = 0; i < 8; ++i) {
            const auto unchanged = serialize_native_world_state(source);
            child.step();
            CHECK(serialize_native_world_state(source) == unchanged);
            source.step();
            CHECK(serialize_native_world_state(child) == serialize_native_world_state(source));
            CHECK(serialize_native_rng_state(child) == serialize_native_rng_state(source));
            CHECK(serialize_native_clock_state(child, i + 3, i + 4) ==
                  serialize_native_clock_state(source, i + 3, i + 4));
        }
        // Actual duplicate system entry must fail on the transferred high-water
        // mark, not because the disposable scratch happened to be empty.
        REQUIRE(restore_native_world_state(child, {snapshot.begin(), snapshot.end()}));
        auto lease = child.acquire_world_lease();
        auto &ecs = lease.world();
        ecs_run(ecs.c_ptr(), ecs.lookup("EFReferencePublish").id(), 0.125f, nullptr);
        REQUIRE(ecs.get<reference::FailureState>()->failed);
        CHECK(ecs.get<reference::FailureState>()->reason.find("already committed") !=
              std::string::npos);
        CHECK_THROWS((void)serialize_native_world_state(child));
        CHECK_THROWS((void)restore_native_world_state(child, {snapshot.begin(), snapshot.end()}));
        child.reset(9);
        CHECK_NOTHROW((void)serialize_native_world_state(child));
    }

    TEST_CASE("episode identity rejects duplicate serials on reference World transfer") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        SimulationKernel source(reference_manifest()), receiver(reference_manifest());
        const auto room = source.spawn_typed_platform_unit(request(source));
        room.set_name("Room");
        auto motion = request(source, binding(reference::kDragGraphId, reference::kDragGraphSha256,
                                              R"({"motion_integrate":{"mass_kg":12.5}})", "drag"));
        const auto body = source.spawn_typed_platform_unit(motion);
        body.set_name("Body");
        const auto good = Codec::serialize_world(source);
        auto document = Json::parse(good);
        auto &rows = document.at("results");
        REQUIRE(rows.size() == 2);
        rows.at(1).at("components").at("StableEntitySerial") =
            rows.at(0).at("components").at("StableEntitySerial");
        const auto bad = document.dump();
        const auto epoch = Codec::snapshot_incarnation(receiver);
        CHECK_FALSE(Codec::restore_world(receiver, {bad.begin(), bad.end()}));
        CHECK_FALSE(epoch.expired());
        REQUIRE(Codec::restore_world(receiver, {good.begin(), good.end()}));
        CHECK(Codec::serialize_world(receiver) == good);
        body.get_mut<StableEntitySerial>()->value = room.get<StableEntitySerial>()->value;
        CHECK_THROWS_WITH_AS((void)Codec::serialize_world(source),
                             "native_state_transfer.invalid_stable_identity", std::runtime_error);
    }

    TEST_CASE("foreign, incomplete and malformed reference state fails before receiver mutation") {
        using namespace runtime::contracts;
        SimulationKernel source(reference_manifest()), target(reference_manifest()), ordinary;
        source.spawn_typed_platform_unit(request(source));
        source.step();
        const auto valid = serialize_native_world_state(source);
        const auto doc = Json::parse(valid);
        const auto before = serialize_native_world_state(target);
        const auto epoch = NativeWorldStateCodec::snapshot_incarnation(target);
        const auto ordinary_world = serialize_native_world_state(ordinary);
        CHECK_FALSE(restore_native_world_state(ordinary, {valid.begin(), valid.end()}));
        CHECK_FALSE(
            restore_native_world_state(target, {ordinary_world.begin(), ordinary_world.end()}));
        const auto reject = [&](auto change) {
            auto bad = doc;
            change(bad);
            const auto bytes = bad.dump();
            CHECK_FALSE(restore_native_world_state(target, {bytes.begin(), bytes.end()}));
            CHECK_FALSE(epoch.expired());
            CHECK(serialize_native_world_state(target) == before);
        };
        reject([](Json &v) { v.erase("reference_physics"); });
        reject([](Json &v) { v["reference_physics"]["last_time_s"] = nullptr; });
        reject([](Json &v) { v["reference_physics"]["frame_count"] = 0; });
        reject([](Json &v) { v["reference_physics"]["time_step"] = 1e-100; });
        reject([](Json &v) { v["results"][0].erase("reference_physics"); });
        reject([](Json &v) { v["results"][0]["components"].erase("Velocity"); });
        reject([](Json &v) { v["results"][0]["reference_physics"]["interval_s"] = nullptr; });
        reject([](Json &v) { v["results"][0]["reference_physics"]["interval_s"] = -1; });
        reject([](Json &v) { v["results"][0]["reference_physics"]["temperature_k"] = -1; });
        reject([](Json &v) { v["results"][0]["reference_physics"]["publication_index"] = 0; });
        reject([](Json &v) { v["results"][0]["reference_physics"]["scratch"] = true; });
        for (const auto *field :
             {"parameter_overrides_json", "graph_id", "binding_id", "identity_digest",
              "parameter_overrides_sha256", "graph_identity_digest", "selected_room_artifact"}) {
            reject([&](Json &v) { v["results"][0]["reference_physics"]["binding"][field] = "x"; });
        }
        const auto other_clock = serialize_native_clock_state(target, 0, 1);
        REQUIRE(restore_native_world_state(target, {valid.begin(), valid.end()}));
        CHECK(epoch.expired());
        CHECK_FALSE(restore_native_clock_state(target, {other_clock.begin(), other_clock.end()}));
        CHECK(serialize_native_world_state(target) == valid);
    }

    TEST_CASE("transfer fences uncommitted windows, detached components and wrong numeric models") {
        using namespace runtime::contracts;
        SimulationKernel source(reference_manifest());
        const auto room = source.spawn_typed_platform_unit(request(source));
        const auto before = serialize_native_world_state(source);
        SUBCASE("model coefficients no longer reproduce the admitted bytes") {
            room.get_mut<reference::ThermalModel>()->thermal_capacity_j_per_k += 1;
        }
        SUBCASE("an orphan model is not a SimObject") {
            room.remove<SimObject>();
        }
        SUBCASE("workspace footprint missing") {
            room.remove<reference::ThermalWorkspace>();
        }
        SUBCASE("motion publication and native pose diverge") {
            auto moving = source.spawn_typed_platform_unit(
                request(source, binding(reference::kDragGraphId, reference::kDragGraphSha256)));
            moving.get_mut<Transform>()->x += 1;
        }
        SUBCASE("a prepared window is not a publication") {
            auto lease = source.acquire_world_lease();
            auto &ecs = lease.world();
            ecs_run(ecs.c_ptr(), ecs.lookup("EFReferenceSampleEnvironment").id(), 0.5f, nullptr);
            CHECK(ecs.get<reference::FailureState>()->window_open);
            CHECK_FALSE(ecs.get<reference::FailureState>()->failed);
            CHECK_THROWS((void)restore_native_world_state(source, {before.begin(), before.end()}));
        }
        CHECK_THROWS((void)serialize_native_world_state(source));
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

    TEST_CASE("selected native publications repeat exactly after reset and reordered allocation") {
        const auto run = [](SimulationKernel &kernel, bool reverse_allocation) {
            kernel.reset(42);
            kernel.set_time_step(0.25);
            std::vector<platform::MechanismBindingDescriptor> descriptors = {
                binding(reference::kRoomGraphId, reference::kRoomGraphSha256, "{}", "room.a"),
                binding(
                    reference::kRoomGraphId, reference::kRoomGraphSha256,
                    R"({"thermal_integrate":{"initial_temperature_k":290,"thermal_capacity_j_per_k":240000}})",
                    "room.b"),
                binding(reference::kHeatedRoomGraphId, reference::kHeatedRoomGraphSha256,
                        R"({"heater_source":{"power_w":200}})", "heated"),
                binding(reference::kDragGraphId, reference::kDragGraphSha256, "{}", "drag.a"),
                binding(
                    reference::kDragGraphId, reference::kDragGraphSha256,
                    R"({"linear_drag_force":{"drag_coefficient_kg_per_s":4},"motion_integrate":{"mass_kg":20}})",
                    "drag.b"),
            };
            if (reverse_allocation) std::reverse(descriptors.begin(), descriptors.end());
            std::map<std::string, flecs::entity> entities;
            for (const auto &descriptor : descriptors) {
                auto typed = request(kernel, descriptor);
                typed.request_id = descriptor.binding_id;
                typed.x = descriptor.binding_id == "drag.b" ? 100.0 : 0.0;
                typed.z = 100.0;
                if (descriptor.graph_id == reference::kDragGraphId) {
                    typed.vx = 5.0;
                    typed.vy = -2.0;
                    typed.vz = 0.25;
                }
                entities.emplace(descriptor.binding_id, kernel.spawn_typed_platform_unit(typed));
            }
            Json snapshots = Json::array();
            for (std::uint64_t step = 0; step < 16; ++step) {
                kernel.set_wind(1.0 + static_cast<double>(step % 4), step % 2 ? 90.0 : 270.0);
                kernel.step();
                Json frame = Json::object();
                for (const auto &[key, entity] : entities) {
                    const auto &pose = *entity.get<Transform>();
                    const auto &velocity = *entity.get<Velocity>();
                    Json record = {
                        {"pose", {pose.x, pose.y, pose.z, pose.heading, pose.pitch, pose.roll}},
                        {"velocity", {velocity.vx, velocity.vy, velocity.vz}}};
                    if (const auto *thermal = entity.get<reference::ThermalState>()) {
                        CHECK(thermal->publication_index == step + 1);
                        record["thermal"] = {thermal->temperature_k, thermal->publication_index};
                    }
                    if (const auto *motion = entity.get<reference::MotionState>()) {
                        CHECK(motion->publication_index == step + 1);
                        record["motion"] = {motion->position.x,       motion->position.y,
                                            motion->position.z,       motion->velocity.x,
                                            motion->velocity.y,       motion->velocity.z,
                                            motion->publication_index};
                        CHECK(pose.x == motion->position.x);
                        CHECK(pose.y == motion->position.y);
                        CHECK(pose.z == motion->position.z);
                        CHECK(velocity.vx == motion->velocity.x);
                        CHECK(velocity.vy == motion->velocity.y);
                        CHECK(velocity.vz == motion->velocity.z);
                    }
                    frame[key] = std::move(record);
                }
                snapshots.push_back(std::move(frame));
            }
            return snapshots;
        };
        SimulationKernel first(reference_manifest());
        const auto expected = run(first, false);
        CHECK(run(first, false) == expected);
        CHECK(run(first, true) == expected);
        SimulationKernel fresh(reference_manifest());
        CHECK(run(fresh, true) == expected);
    }

    TEST_CASE(
        "authored reference node closure matches selected installed and active native order") {
        SimulationKernel kernel(reference_manifest());
        kernel.set_time_step(0.25);
        kernel.spawn_typed_platform_unit(request(kernel));
        kernel.spawn_typed_platform_unit(request(
            kernel, binding(reference::kHeatedRoomGraphId, reference::kHeatedRoomGraphSha256)));
        kernel.spawn_typed_platform_unit(
            request(kernel, binding(reference::kDragGraphId, reference::kDragGraphSha256)));
        kernel.step();
        const std::vector<std::string> suffixes = {"sample_environment", "thermal_flow",
                                                   "thermal_integrate",  "motion_force",
                                                   "motion_integrate",   "publish"};
        const std::vector<std::string> names = {
            "EFReferenceSampleEnvironment", "EFReferenceThermalFlow",
            "EFReferenceThermalIntegrate",  "EFReferenceMotionForce",
            "EFReferenceMotionIntegrate",   "EFReferencePublish"};
        const auto manifest = Json::parse(reference_manifest());
        const auto topology = Json::parse(kernel.realized_cpu_scheduler_topology_json());
        std::vector<std::string> expected_paths;
        for (std::size_t index = 0; index < names.size(); ++index) {
            const std::string owner = "builtin.system.reference." + suffixes[index];
            const auto &rows = manifest.at("manifest").at("system_contributions");
            const auto row = std::find_if(rows.begin(), rows.end(), [&](const Json &candidate) {
                return candidate.at("contribution_id") == owner;
            });
            REQUIRE(row != rows.end());
            CHECK(row->at("executable_node_ids") == Json::array({names[index]}));
            if (index > 0) {
                CHECK(row->at("after") ==
                      Json::array({"builtin.system.reference." + suffixes[index - 1]}));
            }
            const auto path = "::" + names[index];
            expected_paths.push_back(path);
            const auto &installed = topology.at("topology").at("installed_factory_nodes");
            CHECK(std::count_if(installed.begin(), installed.end(), [&](const Json &node) {
                      return node.at("node") == path && node.at("owner") == owner;
                  }) == 1);
        }
        const auto filter_reference = [](const Json &paths) {
            std::vector<std::string> filtered;
            for (const auto &value : paths) {
                const auto path = value.get<std::string>();
                if (path.starts_with("::EFReference")) filtered.push_back(path);
            }
            return filtered;
        };
        CHECK(filter_reference(topology.at("topology").at("pipeline_candidate_order")) ==
              expected_paths);
        CHECK(filter_reference(topology.at("active_pipeline_order")) == expected_paths);
        const auto &nodes = topology.at("topology").at("nodes");
        CHECK(std::count_if(nodes.begin(), nodes.end(), [](const Json &node) {
                  return node.at("path").get<std::string>().starts_with("::EFReference");
              }) == 6);
    }

    TEST_CASE("owner-selected stage manifests survive zero worlds and preserve default catalog") {
        const std::string plan(
            runtime::contracts::generated::kMechanismReferenceResolvedExecutionPlanJson);
        WorldBatchRuntime selected(0, plan);
        WorldBatchRuntime baseline(0);
        const auto check_catalog = [&] {
            const auto actual = selected.maintained_stage_node_manifests();
            REQUIRE(actual.size() == 9);
            const auto validation =
                runtime::scheduler::validate_stage_node_manifest_registry(actual);
            REQUIRE(validation.valid);
            const auto defaults = baseline.maintained_stage_node_manifests();
            REQUIRE(defaults.size() == 3);
            for (const auto &entry : defaults) {
                CHECK_FALSE(entry.node_id.starts_with("reference."));
                CHECK(std::count_if(actual.begin(), actual.end(), [&](const auto &candidate) {
                          return candidate.node_id == entry.node_id;
                      }) == 1);
            }
            std::size_t reference_nodes = 0;
            for (const auto &entry : actual) {
                if (!entry.node_id.starts_with("reference.")) continue;
                ++reference_nodes;
                CHECK(entry.owner_module == "src/systems/physics/reference_physics_systems.cpp");
                CHECK_FALSE(entry.adapter_projection_allowed);
                if (entry.node_id == "reference.publish.v1") {
                    CHECK(entry.write_state_shards.size() == 4);
                    CHECK(entry.write_commit_policy ==
                          runtime::scheduler::kWriteCommitPolicyStagePublish);
                } else {
                    CHECK(entry.write_state_shards.empty());
                }
            }
            CHECK(reference_nodes == 6);
        };
        check_catalog();
        selected.resize(2);
        selected.reset_batch();
        check_catalog();
        selected.resize(0);
        check_catalog();
        selected.resize(1);
        selected.reset_batch();
        check_catalog();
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

    TEST_CASE("ordinary room readout derives representations from the actual published state") {
        const std::string plan(
            runtime::contracts::generated::kMechanismReferenceResolvedExecutionPlanJson);
        WorldBatchRuntime runtime(1, plan);
        auto &kernel = runtime.world_raw_quarantine(0);
        auto typed = request(kernel);
        typed.side = Side::Neutral;
        const auto room = runtime.spawn_typed_platform_unit(typed);
        REQUIRE(room != 0);
        const WorldEntityRef ref{0, room};
        const auto kelvin = runtime.read_room_temperature(ref, "kelvin");
        const auto celsius = kelvin.reproject("celsius");
        CHECK(celsius.ref().world_index == ref.world_index);
        CHECK(celsius.ref().entity_id == ref.entity_id);
        CHECK(celsius.binding_id() == typed.resolved_spawn_plan.mechanism_bindings[0].binding_id);
        CHECK(celsius.graph_identity_digest() == reference::kRoomGraphSha256);
        CHECK(celsius.identity_digest() == kelvin.identity_digest());
        CHECK(celsius.source().kind() == runtime::state::StateKind::Entity);
        CHECK(celsius.source().same_current_source(kelvin.source()));
        CHECK(celsius.parameter_overrides_sha256() == kelvin.parameter_overrides_sha256());
        CHECK(celsius.publication_index() == 0);
        CHECK_FALSE(celsius.source_publication_interval_seconds().has_value());
        CHECK(kelvin.value() == kelvin.source_temperature_kelvin());
        CHECK(celsius.source_temperature_kelvin() == kelvin.source_temperature_kelvin());
        CHECK(celsius.value() == doctest::Approx(12.0));
        CHECK(celsius.reproject("kelvin").value() == kelvin.value());
        CHECK(runtime.room_temperature_readout_is_current(celsius));
        CHECK_THROWS_AS((void)celsius.reproject("aggregate"), std::invalid_argument);
        CHECK_THROWS_AS((void)runtime.read_room_temperature(ref, "fahrenheit"),
                        std::invalid_argument);

        // Independently inspect the actual model-owned state and its distinct
        // step workspace. A pending scratch value is not a published reading.
        {
            auto lease = kernel.acquire_world_lease();
            const auto entity = lease.world().entity(room);
            const auto *state = entity.get<reference::ThermalState>();
            REQUIRE(state != nullptr);
            CHECK(state->temperature_k == kelvin.source_temperature_kelvin());
            auto *scratch = entity.get_mut<reference::ThermalWorkspace>();
            REQUIRE(scratch != nullptr);
            const auto saved = *scratch;
            scratch->candidate_temperature_k = 900.0;
            scratch->candidate_ready = true;
            CHECK(runtime.read_room_temperature(ref, "kelvin").value() == state->temperature_k);
            CHECK(runtime.room_temperature_readout_is_current(celsius));
            CHECK(state->publication_index == 0);
            *scratch = saved;
        }
        runtime.step_batch();
        runtime.step_batch();
        const auto fresh = runtime.read_room_temperature(ref, "kelvin");
        CHECK(fresh.publication_index() == 2);
        CHECK(fresh.source().same_state_instance(kelvin.source()));
        CHECK_FALSE(fresh.source().same_logical_revision(kelvin.source()));
        REQUIRE(fresh.source_publication_interval_seconds().has_value());
        // SimulationKernel::step converts the configured double into Flecs'
        // actual ecs_ftime_t execution interval. The readout must retain the
        // committed native fact exactly, not substitute the nominal double.
        const auto configured_dt = runtime.world_time_step(0);
        CHECK(*fresh.source_publication_interval_seconds() ==
              static_cast<double>(static_cast<ecs_ftime_t>(configured_dt)));
        CHECK(*fresh.source_publication_interval_seconds() == doctest::Approx(configured_dt));
        {
            auto lease = kernel.acquire_world_lease();
            const auto *published = lease.world().entity(room).get<reference::ThermalState>();
            REQUIRE(published != nullptr);
            CHECK(fresh.source_publication_interval_seconds() ==
                  published->last_publication_interval_seconds);
        }
        // A new configured interval is not a new publication. The retained
        // and newly requested projections still describe the same source.
        kernel.set_time_step(0.25);
        CHECK(runtime.read_room_temperature(ref, "kelvin").source_publication_interval_seconds() ==
              fresh.source_publication_interval_seconds());
        CHECK_FALSE(celsius.source_publication_interval_seconds().has_value());
        CHECK(fresh.identity_digest() == kelvin.identity_digest());
        CHECK(runtime.room_temperature_readout_is_current(fresh));
        CHECK_FALSE(runtime.room_temperature_readout_is_current(celsius));
        CHECK(celsius.publication_index() == 0);
        CHECK(celsius.value() == doctest::Approx(12.0));
    }

    TEST_CASE("ordinary room readout rejects unsupported sources and failed owners") {
        WorldBatchRuntime runtime(
            1, std::string(
                   runtime::contracts::generated::kMechanismReferenceResolvedExecutionPlanJson));
        auto &kernel = runtime.world_raw_quarantine(0);
        auto ordinary = request(kernel);
        ordinary.side = Side::Neutral;
        auto composite = request(
            kernel, binding(reference::kHeatedRoomGraphId, reference::kHeatedRoomGraphSha256));
        composite.side = Side::Neutral;
        const auto room = runtime.spawn_typed_platform_unit(ordinary);
        const auto heated = runtime.spawn_typed_platform_unit(composite);
        REQUIRE(room != 0);
        REQUIRE(heated != 0);
        const auto source = runtime.read_room_temperature({0, room}, "kelvin");
        CHECK_THROWS_AS((void)runtime.read_room_temperature({0, heated}, "kelvin"),
                        std::invalid_argument);
        // Inject a neutral reference failure through the existing test-only
        // raw lease; neither old nor newly requested views can qualify afterward.
        {
            auto lease = kernel.acquire_world_lease();
            lease.world().entity(room).get_mut<reference::ThermalModel>()->heater_power_w =
                std::numeric_limits<double>::infinity();
        }
        CHECK_THROWS(runtime.step_batch());
        CHECK_FALSE(runtime.batch_healthy());
        CHECK_THROWS_AS((void)runtime.read_room_temperature({0, room}, "kelvin"), std::logic_error);
        CHECK_THROWS_AS((void)runtime.room_temperature_readout_is_current(source),
                        std::logic_error);
        CHECK(source.publication_index() == 0);
    }

    TEST_CASE("ordinary room readout validity is scoped to the actual owner and lifecycle") {
        const std::string plan(
            runtime::contracts::generated::kMechanismReferenceResolvedExecutionPlanJson);
        WorldBatchRuntime first(1, plan);
        WorldBatchRuntime independent(1, plan);
        auto typed = request(first.world_raw_quarantine(0));
        typed.side = Side::Neutral;
        const auto initial_id = first.spawn_typed_platform_unit(typed);
        const auto other_id = independent.spawn_typed_platform_unit(typed);
        REQUIRE(initial_id != 0);
        REQUIRE(other_id != 0);
        const auto initial = first.read_room_temperature({0, initial_id}, "kelvin");
        CHECK(
            initial.source_temperature_kelvin() ==
            independent.read_room_temperature({0, other_id}, "kelvin").source_temperature_kelvin());
        CHECK_FALSE(independent.room_temperature_readout_is_current(initial));
        CHECK(first.room_temperature_readout_is_current(initial));

        first.reset_world(0, 42);
        const auto replacement = first.spawn_typed_platform_unit(typed);
        const auto new_source = first.read_room_temperature({0, replacement}, "kelvin");
        CHECK(new_source.publication_index() == initial.publication_index());
        CHECK(new_source.identity_digest() == initial.identity_digest());
        CHECK(new_source.source_temperature_kelvin() == initial.source_temperature_kelvin());
        CHECK_FALSE(first.room_temperature_readout_is_current(initial));
        CHECK(first.room_temperature_readout_is_current(new_source));

        CHECK_THROWS_AS((void)first.read_room_temperature({1, replacement}, "kelvin"),
                        std::invalid_argument);
        CHECK_THROWS_AS((void)first.read_room_temperature({0, 0}, "kelvin"), std::invalid_argument);
        WorldBatchRuntime baseline(1);
        CHECK_THROWS_AS((void)baseline.read_room_temperature({0, replacement}, "kelvin"),
                        std::invalid_argument);
        CHECK_FALSE(baseline.room_temperature_readout_is_current(new_source));
        first.resize(0);
        CHECK_FALSE(first.room_temperature_readout_is_current(new_source));
    }

    TEST_CASE("legacy kinematics replacement rejects model-owned projections before mutation") {
        WorldBatchRuntime runtime(
            1, std::string(
                   runtime::contracts::generated::kMechanismReferenceResolvedExecutionPlanJson));
        auto &kernel = runtime.world_raw_quarantine(0);
        kernel.set_wind(0.0, 0.0);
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
