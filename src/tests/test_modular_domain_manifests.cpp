#include <doctest/doctest.h>
#include <flecs.h>

#include "components/basic/common.h"
#include "components/combat/common/damage_common.h"
#include "components/combat/health.h"
#include "components/command/mission_command.h"
#include "components/command/pilot_action.h"
#include "components/domains/ground/combat/damage_ground.h"
#include "components/domains/ground/ground_capabilities.h"
#include "components/domains/ground/physiology/endurance_ground.h"
#include "components/domains/naval/command/mission_command_naval.h"
#include "components/domains/naval/platform/ship_platform.h"
#include "components/domains/naval/platform/submarine_platform.h"
#include "components/physics/control_law.h"
#include "components/physics/control_surface.h"
#include "components/physics/dynamics.h"
#include "components/physics/forces.h"
#include "components/physics/instruments.h"
#include "components/physics/performance.h"
#include "components/systems/logistics.h"
#include "core/engine/simulation_kernel.h"
#include "core/engine/world_batch_runtime.h"
#include "core/interfaces/environment_model.h"
#include "runtime/contracts/composition/mechanism_reference_manifest.v1.generated.h"
#include "runtime/contracts/composition/runtime_composition_evidence.v1.generated.h"
#include "systems/system_contribution_registry.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_set>
#include <utility>
#include <vector>

using runtime::systems::ComponentContribution;
using runtime::systems::ContributionDomain;
using runtime::systems::KernelSystemContribution;
using runtime::systems::SystemContribution;
using runtime::systems::TopologyValidationMode;

namespace {
void noop_register(flecs::world &) {}

const SystemContribution *find_system(const std::vector<SystemContribution> &systems,
                                      std::string_view id) {
    for (const auto &row : systems) {
        if (row.contribution_id == id) {
            return &row;
        }
    }
    return nullptr;
}

bool has_component(const std::vector<ComponentContribution> &components, std::string_view id) {
    for (const auto &row : components) {
        if (row.component_id == id) {
            return true;
        }
    }
    return false;
}
} // namespace

TEST_SUITE("modular_domain_manifests") {

    TEST_CASE("per-domain manifests partition the default joint profile without overlap") {
        const auto manifests = runtime::systems::all_domain_contribution_manifests();
        REQUIRE(manifests.size() == 5);

        std::unordered_set<std::string_view> seen_components;
        std::unordered_set<std::string_view> seen_systems;
        std::size_t total_components = 0;
        std::size_t total_systems = 0;

        for (const auto &manifest : manifests) {
            CHECK_FALSE(manifest.domain_name.empty());
            CHECK_FALSE(manifest.components.empty());
            CHECK_FALSE(manifest.systems.empty());
            for (const auto &comp : manifest.components) {
                CHECK(seen_components.insert(comp.component_id).second);
                ++total_components;
            }
            for (const auto &sys : manifest.systems) {
                CHECK(seen_systems.insert(sys.contribution_id).second);
                ++total_systems;
            }
        }

        const auto joint = runtime::systems::selected_contribution_view(
            runtime::systems::BuiltinExecutionProfile::DefaultCompatibility);
        CHECK(total_components == joint.components.size());
        CHECK(total_systems == joint.systems.size());

        for (const auto &comp : joint.components) {
            CHECK(seen_components.contains(comp.component_id));
        }
        for (const auto &sys : joint.systems) {
            CHECK(seen_systems.contains(sys.contribution_id));
        }

        const auto all_composed = runtime::systems::compose_domain_profile(ContributionDomain::All);
        REQUIRE(all_composed.components.size() == joint.components.size());
        REQUIRE(all_composed.systems.size() == joint.systems.size());
        for (std::size_t i = 0; i < joint.components.size(); ++i) {
            CHECK(all_composed.components[i].component_id == joint.components[i].component_id);
        }
        for (std::size_t i = 0; i < joint.systems.size(); ++i) {
            CHECK(all_composed.systems[i].contribution_id == joint.systems[i].contribution_id);
            CHECK(all_composed.systems[i].stage_order == joint.systems[i].stage_order);
            CHECK(all_composed.systems[i].after_contribution_id ==
                  joint.systems[i].after_contribution_id);
        }

        std::string err;
        CHECK(runtime::systems::validate_contribution_topology(
            all_composed.components, all_composed.systems, all_composed.kernel_systems, &err,
            TopologyValidationMode::StrictFullLinearOrder));
    }

    TEST_CASE("domain-scoped profiles compute transitive dependency closure without rewriting "
              "absent historical linear predecessors") {
        const auto air_profile = runtime::systems::compose_domain_profile(ContributionDomain::Core |
                                                                          ContributionDomain::Air);
        const auto ground_profile = runtime::systems::compose_domain_profile(
            ContributionDomain::Core | ContributionDomain::Ground);
        const auto naval_profile = runtime::systems::compose_domain_profile(
            ContributionDomain::Core | ContributionDomain::Naval);
        const auto ew_profile = runtime::systems::compose_domain_profile(ContributionDomain::Core |
                                                                         ContributionDomain::EW);

        std::string err;
        CHECK(runtime::systems::validate_contribution_topology(
            air_profile.components, air_profile.systems, air_profile.kernel_systems, &err,
            TopologyValidationMode::DomainSubsetClosure));
        CHECK(runtime::systems::validate_contribution_topology(
            ground_profile.components, ground_profile.systems, ground_profile.kernel_systems, &err,
            TopologyValidationMode::DomainSubsetClosure));
        CHECK(runtime::systems::validate_contribution_topology(
            naval_profile.components, naval_profile.systems, naval_profile.kernel_systems, &err,
            TopologyValidationMode::DomainSubsetClosure));
        CHECK(runtime::systems::validate_contribution_topology(
            ew_profile.components, ew_profile.systems, ew_profile.kernel_systems, &err,
            TopologyValidationMode::DomainSubsetClosure));

        // Air includes air dynamics, excludes unrelated naval/ground systems.
        CHECK(find_system(air_profile.systems, "builtin.system.aerodynamics") != nullptr);
        CHECK(find_system(air_profile.systems, "builtin.system.ship_motion") == nullptr);
        CHECK(find_system(air_profile.systems, "builtin.system.ground_infantry_movement") ==
              nullptr);

        // Ground closes required system force_clear (needed by leapfrog_integration &
        // ground_contact) and required components, without pulling unrelated air/naval systems and
        // WITHOUT rewriting historical after_contribution_id metadata.
        CHECK(find_system(ground_profile.systems, "builtin.system.ground_infantry_movement") !=
              nullptr);
        CHECK(find_system(ground_profile.systems, "builtin.system.force_clear") != nullptr);
        CHECK(has_component(ground_profile.components, "ForceAccumulator"));
        CHECK(has_component(ground_profile.components, "Propulsion"));
        CHECK(find_system(ground_profile.systems, "builtin.system.aerodynamics") == nullptr);
        CHECK(find_system(ground_profile.systems, "builtin.system.ship_motion") == nullptr);
        const auto *ground_damage =
            find_system(ground_profile.systems, "builtin.system.ground_damage");
        REQUIRE(ground_damage != nullptr);
        CHECK(ground_damage->stage_order == 30);
        CHECK(ground_damage->after_contribution_id == "builtin.system.naval_damage");

        // Naval keeps canonical linear metadata unrewritten and excludes air/ground systems.
        CHECK(find_system(naval_profile.systems, "builtin.system.ship_motion") != nullptr);
        CHECK(find_system(naval_profile.systems, "builtin.system.force_clear") != nullptr);
        CHECK(find_system(naval_profile.systems, "builtin.system.aerodynamics") == nullptr);
        CHECK(find_system(naval_profile.systems, "builtin.system.ground_infantry_movement") ==
              nullptr);
        const auto *naval_damage =
            find_system(naval_profile.systems, "builtin.system.naval_damage");
        REQUIRE(naval_damage != nullptr);
        CHECK(naval_damage->stage_order == 29);
        CHECK(naval_damage->after_contribution_id == "builtin.system.structural_consequence");

        // EW admits the EW kernel pre-update systems and EW components.
        CHECK(find_system(ew_profile.systems, "builtin.system.ew") != nullptr);
        CHECK(ew_profile.kernel_systems.size() == 3);
        CHECK(find_system(ew_profile.systems, "builtin.system.aerodynamics") == nullptr);
    }

    TEST_CASE("populated domain-scoped worlds advance real entities through closed system chains") {
        auto env = make_default_environment_model();
        REQUIRE(env != nullptr);

        SUBCASE("populated ground subset world advances infantry movement and endurance chain") {
            flecs::world ground_world;
            std::vector<std::pair<std::string, std::string>> installed;
            runtime::systems::register_domain_profile(
                ground_world, ContributionDomain::Core | ContributionDomain::Ground, &installed);
            CHECK_FALSE(installed.empty());
            ground_world.set<EnvironmentModelRef>({env.get()});

            GroundInfantryEnduranceProfile profile{};
            profile.max_stamina_units = 10.0;
            profile.initial_stamina_fraction = 1.0;
            profile.movement_cost_units_per_m = 0.5;
            profile.recovery_rate_units_per_s = 0.0;
            profile.recovery_delay_s = 100.0;

            MissionCommand cmd{};
            cmd.active = true;
            cmd.cmd_heading_deg = 90.0;
            cmd.cmd_speed_mps = 2.0;
            cmd.ground_task_mode = GroundTaskMode::MoveStatic;

            auto squad = ground_world.entity("GroundSquad")
                             .set<KeyEntity>({UnitType::Ground})
                             .set<Transform>({0.0, 0.0, 0.0, 0.0, 0.0, 0.0})
                             .set<Velocity>({0.0, 0.0, 0.0})
                             .add<GroundInfantryCapability>()
                             .set<GroundInfantryEnduranceProfile>(profile)
                             .set<GroundInfantryEnduranceState>(
                                 make_ground_infantry_endurance_state(profile))
                             .set<GroundInfantryWorkSample>({})
                             .set<Health>({100.0, 100.0})
                             .set<PlatformDamageState>({})
                             .set<GroundPlatformDamageState>({})
                             .set<MissionCommand>(cmd);

            // Second entity with stale ForceAccumulator proves ClearForces (from
            // transitive closure) zeroes stale forces before LeapfrogIntegrate runs.
            auto rigid_probe = ground_world.entity("RigidForceProbe")
                                   .set<Transform>({0.0, 0.0, 50.0, 0.0, 0.0, 0.0})
                                   .set<Velocity>({0.0, 0.0, 0.0})
                                   .set<Mass>({100.0, 0.0, 0.0, 0.0})
                                   .set<ForceAccumulator>({5000.0, 0.0, 0.0, 0.0, 0.0, 0.0})
                                   .set<GroundState>({});

            for (int tick = 0; tick < 10; ++tick) {
                REQUIRE(ground_world.progress(0.1f));
            }

            const auto *tr = squad.get<Transform>();
            const auto *endurance = squad.get<GroundInfantryEnduranceState>();
            const auto *sample = squad.get<GroundInfantryWorkSample>();
            REQUIRE(tr != nullptr);
            REQUIRE(endurance != nullptr);
            REQUIRE(sample != nullptr);
            CHECK(tr->x > 1.0);
            CHECK(sample->moved_distance_m > 0.0);
            CHECK(endurance->stamina_units < profile.max_stamina_units);

            const auto *probe_tr = rigid_probe.get<Transform>();
            REQUIRE(probe_tr != nullptr);
            CHECK(probe_tr->x == doctest::Approx(0.0));
        }

        SUBCASE("populated naval subset world advances surface ship and submarine motion") {
            flecs::world naval_world;
            std::vector<std::pair<std::string, std::string>> installed;
            runtime::systems::register_domain_profile(
                naval_world, ContributionDomain::Core | ContributionDomain::Naval, &installed);
            CHECK_FALSE(installed.empty());
            naval_world.set<EnvironmentModelRef>({env.get()});

            ShipPlatform ship_cfg{};
            ship_cfg.length_m = 150.0;
            ship_cfg.max_speed_mps = 15.0;
            ship_cfg.max_accel_mps2 = 0.5;
            ship_cfg.max_decel_mps2 = 0.5;
            ship_cfg.steady_turning_diameter_m = 600.0;

            NavalCommandIntent ship_cmd{};
            ship_cmd.active = true;
            ship_cmd.cmd_heading_deg = 90.0;
            ship_cmd.cmd_speed_mps = 10.0;

            auto ship = naval_world.entity("SurfaceDestroyer")
                            .set<Transform>({0.0, 0.0, 0.0, 90.0, 0.0, 0.0})
                            .set<Velocity>({0.0, 0.0, 0.0})
                            .set<AngularVelocity>({0.0, 0.0, 0.0})
                            .set<ShipPlatform>(ship_cfg)
                            .set<NavalCommandIntent>(ship_cmd)
                            .set<Health>({1000.0, 1000.0})
                            .set<PlatformDamageState>({});

            SubmarinePlatform sub_cfg{};
            sub_cfg.max_speed_submerged_mps = 10.0;
            sub_cfg.max_accel_mps2 = 0.5;
            sub_cfg.max_decel_mps2 = 0.5;
            sub_cfg.max_depth_rate_mps = 2.0;
            sub_cfg.max_operating_depth_m = 300.0;

            NavalCommandIntent sub_cmd{};
            sub_cmd.active = true;
            sub_cmd.cmd_heading_deg = 0.0;
            sub_cmd.cmd_speed_mps = 6.0;
            sub_cmd.cmd_depth_m = 60.0;

            auto sub = naval_world.entity("AttackSub")
                           .set<Transform>({0.0, 0.0, -20.0, 0.0, 0.0, 0.0})
                           .set<Velocity>({0.0, 0.0, 0.0})
                           .set<SubmarinePlatform>(sub_cfg)
                           .set<NavalCommandIntent>(sub_cmd)
                           .set<Health>({500.0, 500.0})
                           .set<PlatformDamageState>({});

            for (int tick = 0; tick < 20; ++tick) {
                REQUIRE(naval_world.progress(0.1f));
            }

            const auto *ship_tr = ship.get<Transform>();
            const auto *ship_vel = ship.get<Velocity>();
            REQUIRE(ship_tr != nullptr);
            REQUIRE(ship_vel != nullptr);
            CHECK(ship_tr->x > 0.5);
            CHECK(ship_vel->vx > 0.0);

            const auto *sub_tr = sub.get<Transform>();
            REQUIRE(sub_tr != nullptr);
            CHECK(sub_tr->y > 0.5);
            CHECK(sub_tr->z < -20.5);
        }

        SUBCASE("populated air subset world advances aero, propulsion, integration, instruments, "
                "and fuel consumption") {
            flecs::world air_world;
            std::vector<std::pair<std::string, std::string>> installed;
            runtime::systems::register_domain_profile(
                air_world, ContributionDomain::Core | ContributionDomain::Air, &installed);
            CHECK_FALSE(installed.empty());
            air_world.set<EnvironmentModelRef>({env.get()});

            Propulsion prop{};
            prop.mil_thrust_n = 80000.0;
            prop.ab_thrust_n = 120000.0;

            FuelSystem fuel{};
            fuel.internal_fuel_kg = 3000.0;
            fuel.max_internal_fuel_kg = 3000.0;
            fuel.mil_power_flow_rate = 1.5;
            fuel.ab_flow_rate_multiplier = 3.0;

            PilotAction pilot{};
            pilot.active = true;
            pilot.throttle = 0.8;

            MassProperties mass_props{};
            mass_props.empty_mass_kg = 10000.0;
            mass_props.current_total_mass_kg = 13000.0;
            mass_props.base_drag_index = 0.02;
            mass_props.current_drag_index = 0.02;
            mass_props.reference_area_m2 = 30.0;

            auto aircraft = air_world.entity("Fighter")
                                .set<KeyEntity>({UnitType::Aircraft})
                                .set<Transform>({0.0, 0.0, 2000.0, 90.0, 0.0, 0.0})
                                .set<Velocity>({180.0, 0.0, 0.0})
                                .set<Mass>({10000.0, 3000.0, 0.0, 0.0})
                                .set<MassProperties>(mass_props)
                                .set<Inertia>({10000.0, 20000.0, 25000.0})
                                .set<AngularVelocity>({0.0, 0.0, 0.0})
                                .set<ForceAccumulator>({})
                                .set<AeroState>({})
                                .set<Propulsion>(prop)
                                .set<FlightModel>({})
                                .set<ControlSurfaceState>({})
                                .set<PilotAction>(pilot)
                                .set<FuelSystem>(fuel)
                                .set<InstrumentState>({});

            for (int tick = 0; tick < 10; ++tick) {
                REQUIRE(air_world.progress(0.05f));
            }

            const auto *tr = aircraft.get<Transform>();
            const auto *aero = aircraft.get<AeroState>();
            const auto *inst = aircraft.get<InstrumentState>();
            const auto *fuel_after = aircraft.get<FuelSystem>();
            REQUIRE(tr != nullptr);
            REQUIRE(aero != nullptr);
            REQUIRE(inst != nullptr);
            REQUIRE(fuel_after != nullptr);
            CHECK(tr->x > 50.0);
            CHECK(aero->dynamic_pressure > 0.0);
            CHECK(inst->alt_baro_m > 0.0);
            CHECK(fuel_after->internal_fuel_kg < 3000.0);
        }
    }

    TEST_CASE("structural topology validator rejects missing or misordered required dependencies "
              "without rewriting") {
        // Negative closure tests against real Ground and EW subset compositions.
        const auto ground_profile = runtime::systems::compose_domain_profile(
            ContributionDomain::Core | ContributionDomain::Ground);
        std::string error;

        // 1. Dropping a required predecessor system (endurance_prepare) MUST fail.
        {
            auto missing_prepare = ground_profile.systems;
            missing_prepare.erase(
                std::remove_if(missing_prepare.begin(), missing_prepare.end(),
                               [](const SystemContribution &row) {
                                   return row.contribution_id ==
                                          "builtin.system.ground_infantry_endurance_prepare";
                               }),
                missing_prepare.end());
            CHECK_FALSE(runtime::systems::validate_contribution_topology(
                ground_profile.components, missing_prepare, ground_profile.kernel_systems, &error,
                TopologyValidationMode::DomainSubsetClosure));
            CHECK(error.find("required system dependency") != std::string::npos);
        }

        // 2. Dropping a cross-domain closed dependency (force_clear) MUST fail.
        {
            auto missing_force_clear = ground_profile.systems;
            missing_force_clear.erase(
                std::remove_if(missing_force_clear.begin(), missing_force_clear.end(),
                               [](const SystemContribution &row) {
                                   return row.contribution_id == "builtin.system.force_clear";
                               }),
                missing_force_clear.end());
            CHECK_FALSE(runtime::systems::validate_contribution_topology(
                ground_profile.components, missing_force_clear, ground_profile.kernel_systems,
                &error, TopologyValidationMode::DomainSubsetClosure));
            CHECK(error.find("force_clear") != std::string::npos);
        }

        // 3. Dropping a required component (GroundInfantryCapability) MUST fail.
        {
            auto missing_comp = ground_profile.components;
            missing_comp.erase(std::remove_if(missing_comp.begin(), missing_comp.end(),
                                              [](const ComponentContribution &row) {
                                                  return row.component_id ==
                                                         "GroundInfantryCapability";
                                              }),
                               missing_comp.end());
            CHECK_FALSE(runtime::systems::validate_contribution_topology(
                missing_comp, ground_profile.systems, ground_profile.kernel_systems, &error,
                TopologyValidationMode::DomainSubsetClosure));
            CHECK(error.find("required component dependency") != std::string::npos);
        }

        // 4. Dropping a component required by a kernel system (RWR) MUST fail.
        {
            const auto ew_profile = runtime::systems::compose_domain_profile(
                ContributionDomain::Core | ContributionDomain::EW);
            auto missing_rwr = ew_profile.components;
            missing_rwr.erase(std::remove_if(missing_rwr.begin(), missing_rwr.end(),
                                             [](const ComponentContribution &row) {
                                                 return row.component_id == "RWR";
                                             }),
                              missing_rwr.end());
            CHECK_FALSE(runtime::systems::validate_contribution_topology(
                missing_rwr, ew_profile.systems, ew_profile.kernel_systems, &error,
                TopologyValidationMode::DomainSubsetClosure));
            CHECK(error.find("kernel system required component") != std::string::npos);
        }

        // 5. Synthetic validator edge cases (uniqueness, strict linear order, null fn,
        //    unclosed required_systems / required_components).
        static constexpr std::array<std::string_view, 1> kReqSysA = {"sys.a"};
        static constexpr std::array<std::string_view, 1> kReqCompB = {"CompB"};
        static constexpr std::array<std::string_view, 1> kReqCompMissing = {"CompMissing"};

        const std::vector<ComponentContribution> valid_components = {
            {"CompA", "flecs.component.comp_a", &noop_register},
            {"CompB", "flecs.component.comp_b", &noop_register},
        };
        const std::vector<SystemContribution> valid_systems = {
            {"sys.a", "reg_a", "common", "stage.0", 0, "", &noop_register, {}, {}},
            {"sys.b", "reg_b", "common", "stage.1", 1, "sys.a", &noop_register, kReqSysA,
             kReqCompB},
        };
        const std::vector<KernelSystemContribution> valid_kernel = {
            {"kernel.0", "kernel.pre.0", 0, &noop_register, {}},
        };

        CHECK(runtime::systems::validate_contribution_topology(valid_components, valid_systems,
                                                               valid_kernel, &error));

        // Duplicate component id rejected
        auto dup_components = valid_components;
        dup_components.push_back({"CompA", "flecs.component.comp_a_dup", &noop_register});
        CHECK_FALSE(runtime::systems::validate_contribution_topology(dup_components, valid_systems,
                                                                     valid_kernel, &error));

        // Unsatisfied forward after_contribution_id rejected in both modes
        const std::vector<SystemContribution> bad_order = {
            {"sys.a", "reg_a", "common", "stage.0", 0, "sys.b", &noop_register},
            {"sys.b", "reg_b", "common", "stage.1", 1, "", &noop_register},
        };
        CHECK_FALSE(runtime::systems::validate_contribution_topology(valid_components, bad_order,
                                                                     valid_kernel, &error));
        CHECK_FALSE(runtime::systems::validate_contribution_topology(
            valid_components, bad_order, valid_kernel, &error,
            TopologyValidationMode::DomainSubsetClosure));

        // Missing required_components rejected in subset mode too
        const std::vector<SystemContribution> bad_req_comp = {
            {"sys.a", "reg_a", "common", "stage.0", 0, "", &noop_register, {}, kReqCompMissing},
        };
        CHECK_FALSE(runtime::systems::validate_contribution_topology(
            valid_components, bad_req_comp, valid_kernel, &error,
            TopologyValidationMode::DomainSubsetClosure));

        // Null registration factory rejected
        auto null_fn_systems = valid_systems;
        null_fn_systems[1].register_system = nullptr;
        CHECK_FALSE(runtime::systems::validate_contribution_topology(
            valid_components, null_fn_systems, valid_kernel, &error));
    }

    TEST_CASE("SimulationKernel and WorldBatchRuntime wire domain-profile selection end to end") {
        // String parser / formatter round-trips and fail-closed validation.
        CHECK(runtime::systems::parse_contribution_domain_mask("all") == ContributionDomain::All);
        CHECK(runtime::systems::parse_contribution_domain_mask("joint") == ContributionDomain::All);
        CHECK(runtime::systems::parse_contribution_domain_mask("ground") ==
              (ContributionDomain::Core | ContributionDomain::Ground));
        CHECK(runtime::systems::parse_contribution_domain_mask("air, ew") ==
              (ContributionDomain::Core | ContributionDomain::Air | ContributionDomain::EW));
        CHECK(runtime::systems::contribution_domain_mask_name(ContributionDomain::Ground) ==
              "core,ground");
        CHECK(runtime::systems::contribution_domain_mask_name(ContributionDomain::All) == "all");
        CHECK_THROWS_AS((void)runtime::systems::parse_contribution_domain_mask(""),
                        std::invalid_argument);
        CHECK_THROWS_AS((void)runtime::systems::parse_contribution_domain_mask("core,bogus"),
                        std::invalid_argument);

        // Full default kernel preserves the frozen executable composition graph digest.
        SimulationKernel full_kernel;
        CHECK(full_kernel.domain_mask() == ContributionDomain::All);
        CHECK(full_kernel.executable_composition_graph_sha256() ==
              runtime::composition_evidence_contracts::generated::kExecutableGraphSha256);

        // Ground-scoped SimulationKernel installs only Core + Ground closure systems,
        // omits unrelated Air/Naval systems, produces a deterministic graph digest, and
        // steps real Ground entities cleanly.
        SimulationKernelCompositionOptions ground_opts{
            .domain_mask = ContributionDomain::Core | ContributionDomain::Ground,
            .phase_policy = runtime::systems::PipelinePhasePolicy::SemanticCausalPhases,
        };
        SimulationKernel ground_kernel_a(ground_opts);
        SimulationKernel ground_kernel_b(ground_opts);
        CHECK(ground_kernel_a.domain_mask() ==
              (ContributionDomain::Core | ContributionDomain::Ground));
        CHECK(ground_kernel_a.executable_composition_graph_sha256() ==
              ground_kernel_b.executable_composition_graph_sha256());
        CHECK(ground_kernel_a.executable_composition_graph_sha256() !=
              full_kernel.executable_composition_graph_sha256());

        const auto ground_topology =
            nlohmann::json::parse(ground_kernel_a.realized_cpu_scheduler_topology_json());
        std::unordered_set<std::string> ground_owners;
        for (const auto &entry : ground_topology["topology"]["installed_factory_nodes"]) {
            ground_owners.insert(entry["owner"].get<std::string>());
        }
        CHECK(ground_owners.contains("builtin.system.ground_infantry_movement"));
        CHECK(ground_owners.contains("builtin.system.ground_damage"));
        CHECK(ground_owners.contains("builtin.system.force_clear"));
        CHECK_FALSE(ground_owners.contains("builtin.system.aerodynamics"));
        CHECK_FALSE(ground_owners.contains("builtin.system.ship_motion"));

        // Exact-stage manual tracing is restricted to the full default profile.
        CHECK_THROWS_AS(ground_kernel_a.begin_exact_stage_trace_frame(), std::logic_error);

        // MechanismReferenceV1 rejects subset domain composition fail-closed.
        std::string mechanism_manifest_json;
        for (const std::string_view chunk :
             runtime::composition_contracts::generated::kMechanismReferenceResolvedJsonChunks) {
            mechanism_manifest_json.append(chunk);
        }
        CHECK_THROWS_AS((void)SimulationKernel(mechanism_manifest_json, ground_opts),
                        std::invalid_argument);

        // Step a real Ground infantry unit inside the ground-scoped kernel.
        REQUIRE(ground_kernel_a.load_database(std::string(EF_SOURCE_ROOT) +
                                              "/examples/config/database"));
        ground_kernel_a.set_terrain_type("flat");
        ground_kernel_a.set_time_step(0.1);
        auto squad = ground_kernel_a.spawn_unit(Side::Blue, "Ground_Infantry_Soldier_MVP", 0.0, 0.0,
                                                0.0, 90.0, 0.0, 0.0, 0.0, 0.0, 0.0);
        REQUIRE(squad.is_valid());
        ground_kernel_a.set_command_link(squad.id(), 0.0, 0.0);
        MissionCommand cmd{};
        cmd.active = true;
        cmd.cmd_heading_deg = 90.0;
        cmd.cmd_speed_mps = 2.0;
        cmd.ground_task_mode = GroundTaskMode::MoveStatic;
        ground_kernel_a.set_mission_command(squad.id(), cmd);
        for (int i = 0; i < 10; ++i) {
            ground_kernel_a.step();
        }
        const auto pos = ground_kernel_a.get_unit_position(squad.id());
        REQUIRE(pos.size() == 3);
        CHECK(pos[0] > 0.5);

        // WorldBatchRuntime propagates domain_mask + phase_policy across worlds and resize().
        SimulationKernelCompositionOptions naval_opts{
            .domain_mask = ContributionDomain::Core | ContributionDomain::Naval,
            .phase_policy = runtime::systems::PipelinePhasePolicy::SemanticCausalPhases,
        };
        WorldBatchRuntime naval_batch(1, naval_opts);
        CHECK(naval_batch.domain_mask() == (ContributionDomain::Core | ContributionDomain::Naval));
        CHECK(naval_batch.pipeline_phase_policy() ==
              runtime::systems::PipelinePhasePolicy::SemanticCausalPhases);
        naval_batch.resize(3);
        const auto diags = naval_batch.composition_diagnostics();
        REQUIRE(diags.size() == 3);
        for (const auto &diag : diags) {
            CHECK(diag.executable_graph_sha256 == diags[0].executable_graph_sha256);
            CHECK(diag.executable_graph_sha256 !=
                  ground_kernel_a.executable_composition_graph_sha256());
            CHECK(diag.executable_graph_sha256 !=
                  full_kernel.executable_composition_graph_sha256());
            const auto topo = nlohmann::json::parse(diag.cpu_scheduler_topology_json);
            std::unordered_set<std::string> owners;
            for (const auto &entry : topo["topology"]["installed_factory_nodes"]) {
                owners.insert(entry["owner"].get<std::string>());
            }
            CHECK(owners.contains("builtin.system.ship_motion"));
            CHECK_FALSE(owners.contains("builtin.system.aerodynamics"));
            CHECK_FALSE(owners.contains("builtin.system.ground_infantry_movement"));
        }
        naval_batch.set_time_step(0.1);
        naval_batch.step_batch();
        CHECK(naval_batch.batch_healthy());
    }

} // TEST_SUITE("modular_domain_manifests")
