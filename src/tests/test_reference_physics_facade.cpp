#include <doctest/doctest.h>

#include "core/engine/world_batch_runtime.h"
#include "models/core/default_unit_factory.h"
#include "runtime/contracts/authority/runtime_authority_contract.h"
#include "runtime/contracts/composition/mechanism_reference_execution_plan.v1.generated.h"
#include "runtime/contracts/composition/mechanism_reference_manifest.v1.generated.h"
#include "runtime/contracts/composition/resolved_execution_plan.v1.generated.h"
#include "runtime/contracts/composition/runtime_composition_evidence.v1.generated.h"
#include "runtime/contracts/mechanisms/reference_physics.v1.generated.h"
#include "echelon_forge/kernel/hash.h"
#include "runtime/facade/runtime_facade.h"

#include <nlohmann/json.hpp>

#include <stdexcept>
#include <string>

namespace {
using Json = nlohmann::json;
namespace generated = runtime::contracts::generated;
namespace platform = runtime::platform_capabilities;
namespace reference = runtime::mechanisms::reference_physics;

std::string reference_plan() {
    return std::string(generated::kMechanismReferenceResolvedExecutionPlanJson);
}

TypedPlatformSpawnRequest drag_request(std::uint64_t world_index, double drag = 2.0) {
    // Author against a native definition; acceptance and execution below use
    // only the maintained facade, never the raw-world quarantine surface.
    DefaultUnitFactory author(std::string(), true);
    TypedPlatformSpawnRequest request;
    request.world_index = world_index;
    request.side = Side::Blue;
    request.request_id = "facade.drag." + std::to_string(world_index) + "." + std::to_string(drag);
    request.source_type_name = "ReferencePhysicsBody";
    request.vx = 10.0;
    request.z = 100.0;
    request.type_name_projection_preserved = false;
    request.facade_evidence_refs = {"fixture.reference_facade"};
    auto &plan = request.resolved_spawn_plan;
    plan = author.resolve_platform_spawn_plan_for_type_name(request.source_type_name);
    plan.source_request_kind = "typed_platform_request";
    plan.materialization_strategy = "resolved_spawn_plan_bridge";
    plan.type_name_projection_preserved = false;
    platform::MechanismBindingDescriptor binding;
    binding.binding_id = "body.drag";
    binding.graph_id = reference::kDragGraphId;
    binding.graph_identity_digest = reference::kDragGraphSha256;
    binding.parameter_overrides_json =
        Json{{"linear_drag_force", {{"drag_coefficient_kg_per_s", drag}}}}.dump();
    binding.parameter_overrides_sha256 =
        echelon_forge::kernel::sha256_hex(binding.parameter_overrides_json);
    binding.identity_digest = echelon_forge::kernel::sha256_hex(Json{
        {"binding_id", binding.binding_id},
        {"graph_id", binding.graph_id},
        {"graph_identity_digest", binding.graph_identity_digest},
        {"parameter_overrides_sha256",
         binding.parameter_overrides_sha256}}.dump());
    plan.mechanism_bindings = {std::move(binding)};
    auto &bundle = request.capability_bundle;
    bundle.bundle_id = plan.capability_bundle_id;
    bundle.source_type_name = plan.source_type_name;
    bundle.capabilities = plan.resolved_capabilities;
    bundle.template_evidence_ref = plan.template_evidence_ref;
    bundle.evidence_refs = plan.evidence_refs;
    bundle.type_name_projection_preserved = false;
    return request;
}

void check_reference_identity(const RuntimeCompositionEvidenceResult &result, std::size_t worlds) {
    REQUIRE_MESSAGE(result.available, result.error_code, ":", result.error_detail);
    const auto plan = Json::parse(reference_plan());
    const auto &bindings = plan.at("input_bindings");
    const auto &value = result.evidence;
    CHECK(value.composition_id == "builtin.mechanism_reference.v1");
    CHECK(value.requested_profile_id == "builtin.mechanism_reference.v1");
    CHECK(value.runtime_request_sha256 == bindings.at("request_sha256").get<std::string>());
    CHECK(value.catalog_lock_sha256 == bindings.at("catalog_lock_sha256").get<std::string>());
    CHECK(value.profile_projection_sha256 ==
          bindings.at("profile_projection_sha256").get<std::string>());
    CHECK(value.requested_manifest_sha256 ==
          bindings.at("requested_manifest_sha256").get<std::string>());
    CHECK(value.resolved_manifest_sha256 ==
          bindings.at("resolved_manifest_sha256").get<std::string>());
    CHECK(value.executable_graph_sha256 ==
          runtime::composition_contracts::generated::kMechanismReferenceExecutableGraphSha256);
    CHECK(value.world_instances.size() == worlds);
    REQUIRE(result.cpu_scheduler_topology_json.size() == worlds);
    for (const auto &topology : result.cpu_scheduler_topology_json) {
        CHECK(topology.find("EFReferencePublish") != std::string::npos);
        CHECK(topology.find("EFReferenceMotionIntegrate") != std::string::npos);
    }
}
} // namespace

TEST_SUITE("reference_physics_facade") {
    TEST_CASE("default ctor and explicit default closed plan have identical owner evidence") {
        RuntimeFacade baseline(1);
        RuntimeFacade explicit_default(1,
                                       std::string(generated::kDefaultResolvedExecutionPlanJson));
        const auto expected = baseline.export_composition_evidence();
        const auto actual = explicit_default.export_composition_evidence();
        REQUIRE(expected.available);
        REQUIRE(actual.available);
        // Generation instance identifiers are realized facts, not frozen plan anchors.
        auto normalized = actual.evidence;
        normalized.world_instances = expected.evidence.world_instances;
        normalized.canonical_json = expected.evidence.canonical_json;
        normalized.evidence_sha256 = expected.evidence.evidence_sha256;
        CHECK(normalized == expected.evidence);
        CHECK(actual.evidence.requested_profile_id == "builtin.default_compatibility");
        CHECK(actual.evidence.executable_graph_sha256 ==
              runtime::composition_evidence_contracts::generated::kExecutableGraphSha256);
        CHECK(actual.cpu_scheduler_topology_json.front().find("EFReference") == std::string::npos);
        namespace defaults = runtime::composition_evidence_contracts::generated;
        CHECK(actual.evidence.runtime_request_sha256 == defaults::kRuntimeRequestSha256);
        CHECK(actual.evidence.requested_manifest_sha256 == defaults::kRequestedManifestSha256);
        CHECK(actual.evidence.resolved_manifest_sha256 == defaults::kResolvedManifestSha256);
        CHECK(actual.evidence.catalog_lock_sha256 == defaults::kCatalogLockSha256);
        CHECK(actual.evidence.profile_projection_sha256 == defaults::kProfileProjectionSha256);
        BatchWorldSetupRequest setup;
        setup.seeds = {42};
        setup.time_steps = {0.05};
        WorldSpawnRequest facility;
        facility.type_name = "Facility";
        facility.side = Side::Blue;
        facility.x = 100.0;
        facility.z = 500.0;
        WorldSpawnRequest aircraft = facility;
        aircraft.type_name = "Aircraft";
        aircraft.x = 1000.0;
        aircraft.z = 1500.0;
        aircraft.vx = 100.0;
        setup.spawn_requests = {facility, aircraft};
        const auto baseline_spawn = baseline.apply_world_setup(setup);
        const auto explicit_spawn = explicit_default.apply_world_setup(setup);
        REQUIRE(baseline_spawn.entity_ids.size() == 2);
        REQUIRE(explicit_spawn.entity_ids.size() == 2);
        const std::vector<WorldEntityRef> baseline_refs = {{0, baseline_spawn.entity_ids[0]},
                                                           {0, baseline_spawn.entity_ids[1]}};
        const std::vector<WorldEntityRef> explicit_refs = {{0, explicit_spawn.entity_ids[0]},
                                                           {0, explicit_spawn.entity_ids[1]}};
        for (int step = 0; step < 3; ++step) {
            baseline.step_batch();
            explicit_default.step_batch();
            const auto left = baseline.get_agent_observations_batch(baseline_refs);
            const auto right = explicit_default.get_agent_observations_batch(explicit_refs);
            const auto left_instruments = baseline.get_instrument_states_batch(baseline_refs);
            const auto right_instruments =
                explicit_default.get_instrument_states_batch(explicit_refs);
            for (std::size_t i = 0; i < left.size(); ++i) {
                CHECK(left[i].x == right[i].x);
                CHECK(left[i].y == right[i].y);
                CHECK(left[i].z == right[i].z);
                CHECK(left[i].vx == right[i].vx);
                CHECK(left[i].vy == right[i].vy);
                CHECK(left[i].vz == right[i].vz);
                CHECK(left[i].health == right[i].health);
                CHECK(left_instruments[i].ias_mps == right_instruments[i].ias_mps);
                CHECK(left_instruments[i].engine_rpm_pct == right_instruments[i].engine_rpm_pct);
                CHECK(left_instruments[i].fuel_internal_kg ==
                      right_instruments[i].fuel_internal_kg);
            }
        }
    }

    TEST_CASE(
        "closed reference plan preserves CPU backend and binds all selected owner identities") {
        const auto validation =
            runtime::authority_contracts::validate_resolved_execution_plan_json(reference_plan());
        REQUIRE_MESSAGE(validation.valid, validation.code, ":", validation.detail);
        RuntimeFacade baseline(1);
        RuntimeFacade selected(2, reference_plan());
        const auto actual = selected.export_composition_evidence();
        check_reference_identity(actual, 2);
        const auto expected = baseline.export_composition_evidence();
        REQUIRE(expected.available);
        CHECK(actual.evidence.backend == expected.evidence.backend);
        CHECK(actual.evidence.requested_manifest_sha256 !=
              expected.evidence.requested_manifest_sha256);
        CHECK(actual.evidence.runtime_request_sha256 != expected.evidence.runtime_request_sha256);
        CHECK(actual.evidence.catalog_lock_sha256 != expected.evidence.catalog_lock_sha256);
        CHECK(actual.evidence.profile_projection_sha256 !=
              expected.evidence.profile_projection_sha256);
        CHECK_FALSE(selected.compare_composition_evidence(expected.evidence).compatible);
    }

    TEST_CASE(
        "zero world selection survives grow reset shrink and regrow without default fallback") {
        RuntimeFacade selected(0, reference_plan());
        CHECK_FALSE(selected.export_composition_evidence().available);
        selected.resize(2);
        const auto before = selected.export_composition_evidence();
        check_reference_identity(before, 2);
        selected.reset_batch();
        const auto reset = selected.export_composition_evidence();
        check_reference_identity(reset, 2);
        // Episode reset preserves the selected composition and realized owners;
        // only destruction/recreation advances provider scope generations.
        CHECK(reset.evidence.world_instances == before.evidence.world_instances);
        CHECK(reset.evidence.evidence_sha256 == before.evidence.evidence_sha256);
        selected.resize(0);
        CHECK_FALSE(selected.export_composition_evidence().available);
        selected.resize(3);
        const auto regrown = selected.export_composition_evidence();
        check_reference_identity(regrown, 3);
        CHECK(regrown.evidence.world_instances.front().scope_generations.front().instance_id !=
              before.evidence.world_instances.front().scope_generations.front().instance_id);
    }

    TEST_CASE("explicit admission rejects malformed noncanonical detached and raw manifest plans") {
        for (std::size_t world_count : {0u, 1u}) {
            CHECK_THROWS_AS(RuntimeFacade(world_count, "{}"), std::invalid_argument);
            CHECK_THROWS_AS(RuntimeFacade(world_count, reference_plan() + "\n"),
                            std::invalid_argument);
            auto plan = Json::parse(reference_plan());
            CHECK_THROWS_AS(
                RuntimeFacade(world_count, plan.at("owner_inputs").at("resolved_manifest").dump()),
                std::invalid_argument);
            plan["owner_inputs"]["request"]["requested_profile"]["profile_id"] =
                "builtin.default_compatibility";
            CHECK_THROWS_AS(RuntimeFacade(world_count, plan.dump()), std::invalid_argument);
            plan = Json::parse(reference_plan());
            plan["input_bindings"]["profile_projection_sha256"] = std::string(64, '0');
            CHECK_THROWS_AS(RuntimeFacade(world_count, plan.dump()), std::invalid_argument);
        }
    }

    TEST_CASE("facade and batch preserve closed plan rejection exception messages") {
        const auto default_plan = Json::parse(generated::kDefaultResolvedExecutionPlanJson);
        const auto reference = Json::parse(reference_plan());
        for (const auto &plan : {default_plan, reference}) {
            for (std::size_t world_count : {0u, 1u}) {
                const auto check_rejection = [world_count](const Json &rejected,
                                                           const char *message) {
                    const auto bytes = rejected.dump();
                    CHECK_THROWS_WITH_AS(RuntimeFacade(world_count, bytes), message,
                                         std::invalid_argument);
                    CHECK_THROWS_WITH_AS(WorldBatchRuntime(world_count, bytes), message,
                                         std::invalid_argument);
                };

                auto rejected = plan;
                auto envelope = Json::parse(plan.at("authority_envelope_json").get<std::string>());
                envelope.erase("signatures");
                rejected.at("authority_envelope_json") = envelope.dump();
                check_rejection(rejected,
                                "authority.envelope_fields:envelope fields are not exact");

                rejected = plan;
                rejected.at("authority_payload_bytes").at("backend").at("provider_id") = "";
                envelope = Json::parse(plan.at("authority_envelope_json").get<std::string>());
                envelope.at("payload") = rejected.at("authority_payload_bytes");
                rejected.at("authority_envelope_json") = envelope.dump();
                check_rejection(rejected,
                                "authority.payload_type:execution plan backend is not typed");

                rejected = plan;
                envelope = Json::parse(plan.at("authority_envelope_json").get<std::string>());
                envelope.at("payload_sha256") = std::string(64, '0');
                rejected.at("authority_envelope_json") = envelope.dump();
                check_rejection(rejected, "authority.digest:detached digest mismatch");

                rejected = plan;
                rejected.at("canonical_json") = "{}";
                check_rejection(rejected, "plan.noncanonical_payload:canonical_json does not match "
                                          "the closed plan payload");

                rejected = plan;
                rejected.at("plan_sha256") = std::string(64, '0');
                check_rejection(rejected, "plan.digest:closed plan digest mismatch");
            }
        }
    }

    TEST_CASE("maintained typed setup executes heterogeneous entity bindings across worlds") {
        RuntimeFacade selected(2, reference_plan());
        BatchWorldSetupRequest setup;
        setup.seeds = {42, 43};
        setup.time_steps = {0.25, 0.25};
        setup.wind_assignments = {{.world_index = 0, .speed_mps = 0.0, .shear_mps_per_km = 0.0},
                                  {.world_index = 1, .speed_mps = 0.0, .shear_mps_per_km = 0.0}};
        setup.typed_platform_spawn_requests = {drag_request(0, 2.0), drag_request(0, 4.0),
                                               drag_request(1, 2.0)};
        const auto spawned = selected.apply_world_setup(setup);
        CHECK(spawned.entity_ids.empty()); // Legacy spawn projection remains separate.
        REQUIRE(spawned.typed_platform_spawn_results.size() == 3);
        std::vector<WorldEntityRef> refs;
        for (std::size_t i = 0; i < spawned.typed_platform_spawn_results.size(); ++i) {
            const auto &result = spawned.typed_platform_spawn_results[i];
            REQUIRE(result.materialized);
            CHECK(result.admitted);
            CHECK_FALSE(result.fail_closed);
            CHECK(result.setup_surface == "maintained_typed_setup");
            refs.push_back({setup.typed_platform_spawn_requests[i].world_index, result.entity_id});
        }
        selected.step_batch();
        const auto observed = selected.get_agent_observations_batch(refs);
        REQUIRE(observed.size() == 3);
        CHECK(observed[0].vx == doctest::Approx(9.5));
        CHECK(observed[1].vx == doctest::Approx(9.0));
        CHECK(observed[2].vx == doctest::Approx(9.5));
        CHECK(observed[0].x == doctest::Approx(2.375));
        CHECK(observed[1].x == doctest::Approx(2.25));
        CHECK(selected.batch_failure_status().healthy);
        check_reference_identity(selected.export_composition_evidence(), 2);
        RuntimeFacade baseline(2);
        const auto rejected = baseline.apply_world_setup(setup);
        CHECK(rejected.entity_ids.empty());
        REQUIRE(rejected.typed_platform_spawn_results.size() == 3);
        for (const auto &result : rejected.typed_platform_spawn_results) {
            CHECK_FALSE(result.materialized);
            CHECK(result.fail_closed);
        }
        CHECK(baseline.batch_failure_status().healthy);
    }

    TEST_CASE("admitted unstable physics step poisons the batch and reset reopens execution") {
        RuntimeFacade selected(1, reference_plan());
        BatchWorldSetupRequest setup;
        setup.seeds = {42};
        setup.time_steps = {0.25};
        setup.wind_assignments = {{.world_index = 0, .speed_mps = 0.0, .shear_mps_per_km = 0.0}};
        // This finite positive model passes owner preflight; dt*c/m > 1
        // breaches the runtime's bounded nonoscillating integration contract.
        setup.typed_platform_spawn_requests = {drag_request(0, 100.0)};
        const auto spawned = selected.apply_world_setup(setup);
        CHECK(spawned.entity_ids.empty());
        REQUIRE(spawned.typed_platform_spawn_results.size() == 1);
        REQUIRE(spawned.typed_platform_spawn_results.front().materialized);
        CHECK(selected.batch_failure_status().healthy);
        CHECK_THROWS_AS(selected.step_batch(), std::runtime_error);
        CHECK_FALSE(selected.batch_failure_status().healthy);
        CHECK_THROWS((void)selected.native_snapshot_expectation());
        CHECK_THROWS((void)selected.fork_native_branch(0, std::string(64, 'a'), 1));
        CHECK(selected.batch_failure_status().failure_reason.find("stability contract") !=
              std::string::npos);
        CHECK_THROWS(selected.step_batch());
        selected.reset_batch();
        CHECK(selected.batch_failure_status().healthy);
        CHECK_NOTHROW(selected.step_batch());
        check_reference_identity(selected.export_composition_evidence(), 1);
    }

    TEST_CASE("reference forks preserve the selected profile and future across checkpoints") {
        RuntimeFacade selected(1, reference_plan());
        const std::string digest(64, 'a');
        for (bool populated : {false, true}) {
            std::vector<WorldEntityRef> refs;
            if (populated) {
                BatchWorldSetupRequest setup;
                setup.time_steps = {0.25};
                setup.wind_assignments = {
                    {.world_index = 0, .speed_mps = 0.0, .shear_mps_per_km = 0.0}};
                setup.typed_platform_spawn_requests = {drag_request(0), drag_request(0, 3.5)};
                const auto spawned = selected.apply_world_setup(setup);
                CHECK(spawned.entity_ids.empty());
                REQUIRE(spawned.typed_platform_spawn_results.size() == 2);
                for (const auto &body : spawned.typed_platform_spawn_results) {
                    REQUIRE(body.materialized);
                    refs.push_back({0, body.entity_id});
                }
                selected.step_batch();
            }
            const auto expected = selected.native_snapshot_expectation();
            auto result = selected.fork_native_branch_if_current(0, expected, digest, 6);
            REQUIRE_MESSAGE(result.branch != nullptr, result.diagnostic);
            auto &branch = *result.branch;
            CHECK(branch.snapshot_facts() == expected.facts());
            CHECK_FALSE(branch.runtime_world_ref_is_current(selected.runtime_world_ref()));
            if (populated) {
                WorldPilotActionAssignment unsupported{};
                unsupported.entity_id = refs.front().entity_id;
                unsupported.action.active = true;
                CHECK_FALSE(branch.step_pilot_actions({unsupported}));
                CHECK(branch.snapshot_facts() == expected.facts());
            }
            REQUIRE(branch.step_pilot_actions({}));
            CHECK(selected.validate_native_snapshot_expectation(0, expected).current());
            auto checkpoint = branch.checkpoint();
            REQUIRE(checkpoint != nullptr);
            selected.step_batch();
            CHECK(selected.fork_native_branch_if_current(0, expected, digest, 1).status ==
                  RuntimeNativeBranchForkStatus::StaleState);
            for (int i = 0; i < 5; ++i) {
                REQUIRE(branch.step_pilot_actions({}));
                REQUIRE(checkpoint->step_pilot_actions({}));
                selected.step_batch();
                CHECK(branch.snapshot_facts() == selected.native_snapshot_facts());
                CHECK(checkpoint->snapshot_facts() == selected.native_snapshot_facts());
                if (populated) {
                    const auto packet = checkpoint->read_observation_packet(refs);
                    const auto current = selected.get_agent_observations_batch(refs);
                    REQUIRE(packet.agent_observations.size() == refs.size());
                    for (std::size_t j = 0; j < refs.size(); ++j) {
                        CHECK(packet.agent_observations[j].id == refs[j].entity_id);
                        CHECK(packet.agent_observations[j].x == current[j].x);
                        CHECK(packet.agent_observations[j].vx == current[j].vx);
                    }
                }
            }
            CHECK_FALSE(checkpoint->step_pilot_actions({}));
            CHECK(selected.batch_failure_status().healthy);
            check_reference_identity(selected.export_composition_evidence(), 1);
        }
    }
}
