#include <doctest/doctest.h>
#include <flecs.h>

#include "components/basic/common.h"
#include "components/command/mission_command.h"
#include "components/command/pilot_action.h"
#include "components/domains/ground/ground_capabilities.h"
#include "components/systems/ew.h"
#include "core/engine/simulation_kernel.h"
#include "systems/system_contribution_registry.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using runtime::systems::BuiltinExecutionProfile;
using runtime::systems::PipelinePhasePolicy;
using runtime::systems::SemanticPhaseHandles;
using runtime::systems::SemanticPipelinePhase;

TEST_SUITE("semantic_pipeline_phases") {

    TEST_CASE("every built-in and reference contribution maps to an explicit semantic phase") {
        for (const auto profile : {BuiltinExecutionProfile::DefaultCompatibility,
                                   BuiltinExecutionProfile::MechanismReferenceV1}) {
            const auto view = runtime::systems::selected_contribution_view(profile);
            for (const auto &row : view.kernel_systems) {
                const auto phase =
                    runtime::systems::semantic_pipeline_phase_for_contribution(row.contribution_id);
                CHECK(phase == SemanticPipelinePhase::PreTickReset);
            }
            for (const auto &row : view.systems) {
                const auto phase =
                    runtime::systems::semantic_pipeline_phase_for_contribution(row.contribution_id);
                CHECK(static_cast<std::size_t>(phase) <
                      runtime::systems::kSemanticPipelinePhaseCount);
                CHECK_FALSE(runtime::systems::semantic_pipeline_phase_name(phase).empty());
            }
        }

        // Verify the three causal-ordering fixes described in #391:
        // 1. EW precedes Sensing, TrackManager, Guidance, and Damage.
        CHECK(static_cast<int>(
                  runtime::systems::semantic_pipeline_phase_for_contribution("builtin.system.ew")) <
              static_cast<int>(runtime::systems::semantic_pipeline_phase_for_contribution(
                  "builtin.system.sensor")));
        CHECK(static_cast<int>(
                  runtime::systems::semantic_pipeline_phase_for_contribution("builtin.system.ew")) <
              static_cast<int>(runtime::systems::semantic_pipeline_phase_for_contribution(
                  "builtin.system.guidance")));

        // 2. Ground movement precedes Sensing and Ground damage (consistent with air/naval motion).
        CHECK(static_cast<int>(runtime::systems::semantic_pipeline_phase_for_contribution(
                  "builtin.system.ground_infantry_movement")) <
              static_cast<int>(runtime::systems::semantic_pipeline_phase_for_contribution(
                  "builtin.system.sensor")));
        CHECK(static_cast<int>(runtime::systems::semantic_pipeline_phase_for_contribution(
                  "builtin.system.ground_infantry_movement")) <
              static_cast<int>(runtime::systems::semantic_pipeline_phase_for_contribution(
                  "builtin.system.ground_damage")));

        // 3. Sensing and TrackFusion/DataLink precede Guidance.
        CHECK(static_cast<int>(runtime::systems::semantic_pipeline_phase_for_contribution(
                  "builtin.system.sensor")) <
              static_cast<int>(runtime::systems::semantic_pipeline_phase_for_contribution(
                  "builtin.system.track_manager")));
        CHECK(static_cast<int>(runtime::systems::semantic_pipeline_phase_for_contribution(
                  "builtin.system.track_manager")) <
              static_cast<int>(runtime::systems::semantic_pipeline_phase_for_contribution(
                  "builtin.system.guidance")));
        CHECK(static_cast<int>(runtime::systems::semantic_pipeline_phase_for_contribution(
                  "builtin.system.data_link")) <
              static_cast<int>(runtime::systems::semantic_pipeline_phase_for_contribution(
                  "builtin.system.guidance")));

        CHECK_THROWS_AS((void)runtime::systems::semantic_pipeline_phase_for_contribution(
                            "builtin.system.bogus"),
                        std::invalid_argument);
    }

    TEST_CASE("semantic phase graph wires Flecs DependsOn chain and executes in strict causal "
              "order during progress") {
        flecs::world world;
        std::vector<std::pair<std::string, std::string>> installed;
        runtime::systems::register_selected_contributions(
            world, BuiltinExecutionProfile::DefaultCompatibility,
            PipelinePhasePolicy::SemanticCausalPhases, &installed);
        REQUIRE_FALSE(installed.empty());

        const SemanticPhaseHandles handles =
            runtime::systems::register_semantic_pipeline_phases(world);

        // Verify Flecs DependsOn edges form the exact 9-phase causal chain.
        flecs::entity prev = world.entity(flecs::PreUpdate);
        for (std::size_t idx = 0; idx < runtime::systems::kSemanticPipelinePhaseCount; ++idx) {
            const auto phase = static_cast<SemanticPipelinePhase>(idx);
            const flecs::entity phase_e = world.entity(handles.id(phase));
            REQUIRE(phase_e.is_valid());
            CHECK(phase_e.has(flecs::Phase));
            CHECK(phase_e.has(flecs::DependsOn, prev));
            prev = phase_e;
        }
        CHECK(world.entity(flecs::OnUpdate).has(flecs::DependsOn, prev));

        // Verify actual built-in systems were rebound to their semantic phases rather than
        // OnUpdate.
        auto find_sys_by_contribution = [&](std::string_view contribution_id) -> flecs::entity {
            for (const auto &[path, owner] : installed) {
                if (owner == contribution_id) {
                    const char *lookup_path =
                        path.starts_with("::") ? path.c_str() + 2 : path.c_str();
                    ecs_entity_t id =
                        ecs_lookup_path_w_sep(world.c_ptr(), 0, lookup_path, "::", nullptr, false);
                    if (id != 0) {
                        return world.entity(id);
                    }
                }
            }
            return flecs::entity{};
        };

        const flecs::entity ew_sys = find_sys_by_contribution("builtin.system.ew");
        const flecs::entity sensor_sys = find_sys_by_contribution("builtin.system.sensor");
        const flecs::entity track_sys = find_sys_by_contribution("builtin.system.track_manager");
        const flecs::entity guidance_sys = find_sys_by_contribution("builtin.system.guidance");
        const flecs::entity ground_move_sys =
            find_sys_by_contribution("builtin.system.ground_infantry_movement");

        REQUIRE(ew_sys.is_valid());
        REQUIRE(sensor_sys.is_valid());
        REQUIRE(track_sys.is_valid());
        REQUIRE(guidance_sys.is_valid());
        REQUIRE(ground_move_sys.is_valid());

        CHECK(ew_sys.has(flecs::DependsOn, handles.id(SemanticPipelinePhase::EWAndEmissions)));
        CHECK_FALSE(ew_sys.has(flecs::DependsOn, flecs::OnUpdate));
        CHECK(ground_move_sys.has(flecs::DependsOn,
                                  handles.id(SemanticPipelinePhase::MotionAndKinematics)));
        CHECK(sensor_sys.has(flecs::DependsOn, handles.id(SemanticPipelinePhase::Sensing)));
        CHECK(track_sys.has(flecs::DependsOn,
                            handles.id(SemanticPipelinePhase::TrackFusionAndDataLink)));
        CHECK(guidance_sys.has(flecs::DependsOn,
                               handles.id(SemanticPipelinePhase::WeaponReleaseAndGuidance)));

        // Register lightweight probes into each semantic phase and verify real
        // Flecs pipeline execution visits them in strict causal order within a tick.
        std::vector<int> visited;
        for (std::size_t idx = 0; idx < runtime::systems::kSemanticPipelinePhaseCount; ++idx) {
            const auto phase = static_cast<SemanticPipelinePhase>(idx);
            const std::string probe_name = "SemanticPhaseProbe_" + std::to_string(idx);
            world.system(probe_name.c_str())
                .kind(world.entity(handles.id(phase)))
                .run([&visited, idx](flecs::iter &) { visited.push_back(static_cast<int>(idx)); });
        }

        REQUIRE(world.progress(0.05f));
        REQUIRE(visited.size() == runtime::systems::kSemanticPipelinePhaseCount);
        for (std::size_t idx = 0; idx < runtime::systems::kSemanticPipelinePhaseCount; ++idx) {
            CHECK(visited[idx] == static_cast<int>(idx));
        }
    }

    TEST_CASE("EW activation takes effect within the same tick before Sensing in semantic phase "
              "mode") {
        flecs::world world;
        runtime::systems::register_selected_contributions(
            world, BuiltinExecutionProfile::DefaultCompatibility,
            PipelinePhasePolicy::SemanticCausalPhases);
        const SemanticPhaseHandles handles =
            runtime::systems::register_semantic_pipeline_phases(world);

        Jammer jammer{};
        jammer.power_watts = 1000.0;
        auto aircraft = world.entity("JammerCarrier")
                            .set<Transform>({0.0, 0.0, 3000.0, 0.0, 0.0, 0.0})
                            .set<Jammer>(jammer)
                            .set<PilotAction>({});
        auto *action = aircraft.get_mut<PilotAction>();
        action->active = true;
        action->jammer_transmit = true;
        action->jammer_mode = 1;

        bool jammer_active_at_sensing = false;
        world.system("SensingProbeForEW")
            .kind(world.entity(handles.id(SemanticPipelinePhase::Sensing)))
            .run([&](flecs::iter &) {
                const auto *j = aircraft.get<Jammer>();
                jammer_active_at_sensing = (j != nullptr && j->is_active);
            });

        REQUIRE(world.progress(0.05f));
        CHECK(jammer_active_at_sensing);
    }

    TEST_CASE("SimulationKernel defaults to SemanticCausalPhases with deterministic causal "
              "pipeline order and preserves explicit legacy opt-out") {
        // Policy parser / formatter round-trips.
        CHECK(runtime::systems::parse_pipeline_phase_policy("semantic") ==
              PipelinePhasePolicy::SemanticCausalPhases);
        CHECK(runtime::systems::parse_pipeline_phase_policy("default") ==
              PipelinePhasePolicy::SemanticCausalPhases);
        CHECK(runtime::systems::parse_pipeline_phase_policy("legacy") ==
              PipelinePhasePolicy::LegacyRegistrationOrder);
        CHECK(runtime::systems::pipeline_phase_policy_name(
                  PipelinePhasePolicy::SemanticCausalPhases) == "semantic_causal_phases");
        CHECK(runtime::systems::pipeline_phase_policy_name(
                  PipelinePhasePolicy::LegacyRegistrationOrder) == "legacy_registration_order");
        CHECK_THROWS_AS((void)runtime::systems::parse_pipeline_phase_policy("unknown_policy"),
                        std::invalid_argument);

        SimulationKernel kernel;
        CHECK(kernel.pipeline_phase_policy() == PipelinePhasePolicy::SemanticCausalPhases);

        const auto snapshot = nlohmann::json::parse(kernel.realized_cpu_scheduler_topology_json());
        const auto order =
            snapshot["topology"]["pipeline_candidate_order"].get<std::vector<std::string>>();
        auto index_of = [&](const std::string &node_path) -> std::ptrdiff_t {
            const auto it = std::find(order.begin(), order.end(), node_path);
            if (it == order.end()) {
                return -1;
            }
            return std::distance(order.begin(), it);
        };

        // Verify exact causal phase ordering across real SimulationKernel pipeline nodes:
        // OnLoad (ClearForces) < PreTickReset (RWR_Reset, ClearCommInbox) < CommandIngress <
        // MotionAndKinematics (GroundInfantryMovement, LeapfrogIntegrate) < EWAndEmissions <
        // Sensing < TrackFusionAndDataLink < WeaponReleaseAndGuidance < EffectsAndDamage <
        // PostTickProjection.
        const auto idx_clear_forces = index_of("::ClearForces");
        const auto idx_rwr_reset = index_of("::RWR_Reset");
        const auto idx_clear_comm = index_of("::ClearCommInbox");
        const auto idx_cmd_link = index_of("::CommandLinkAction");
        const auto idx_ground_move = index_of("::GroundInfantryMovement");
        const auto idx_leapfrog = index_of("::LeapfrogIntegrate");
        const auto idx_ew = index_of("::EW_Jammer_Control");
        const auto idx_sensor = index_of("::SensorSystem");
        const auto idx_track = index_of("::TrackManagerSystem");
        const auto idx_guidance = index_of("::MissileGuidance");
        const auto idx_ground_damage = index_of("::GroundDamageStateUpdate");
        const auto idx_instrument = index_of("::UpdateInstruments");

        REQUIRE(idx_clear_forces >= 0);
        REQUIRE(idx_rwr_reset >= 0);
        REQUIRE(idx_clear_comm >= 0);
        REQUIRE(idx_cmd_link >= 0);
        REQUIRE(idx_ground_move >= 0);
        REQUIRE(idx_leapfrog >= 0);
        REQUIRE(idx_ew >= 0);
        REQUIRE(idx_sensor >= 0);
        REQUIRE(idx_track >= 0);
        REQUIRE(idx_guidance >= 0);
        REQUIRE(idx_ground_damage >= 0);
        REQUIRE(idx_instrument >= 0);

        CHECK(idx_clear_forces < idx_rwr_reset);
        CHECK(idx_rwr_reset < idx_cmd_link);
        CHECK(idx_clear_comm < idx_cmd_link);
        CHECK(idx_cmd_link < idx_ground_move);
        CHECK(idx_cmd_link < idx_leapfrog);
        CHECK(idx_ground_move < idx_ew);
        CHECK(idx_leapfrog < idx_ew);
        CHECK(idx_ew < idx_sensor);
        CHECK(idx_sensor < idx_track);
        CHECK(idx_track < idx_guidance);
        CHECK(idx_guidance < idx_ground_damage);
        CHECK(idx_ground_damage < idx_instrument);

        // Verify explicit LegacyRegistrationOrder opt-out stays available and differs in topology.
        SimulationKernel legacy_kernel(SimulationKernelCompositionOptions{
            .domain_mask = runtime::systems::ContributionDomain::All,
            .phase_policy = PipelinePhasePolicy::LegacyRegistrationOrder,
        });
        CHECK(legacy_kernel.pipeline_phase_policy() ==
              PipelinePhasePolicy::LegacyRegistrationOrder);
        const auto legacy_snapshot =
            nlohmann::json::parse(legacy_kernel.realized_cpu_scheduler_topology_json());
        CHECK(legacy_snapshot["sha256"] != snapshot["sha256"]);
    }

    TEST_CASE("default SemanticCausalPhases SimulationKernel executes deterministically on "
              "multi-domain replay") {
        auto run_replay = [](unsigned int seed) {
            SimulationKernel kernel;
            REQUIRE(
                kernel.load_database(std::string(EF_SOURCE_ROOT) + "/examples/config/database"));
            kernel.set_terrain_type("flat");
            kernel.reset(seed);
            kernel.set_time_step(0.05);
            auto fighter = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 2000.0, 90.0, 0.0,
                                             0.0, 180.0, 0.0, 0.0);
            auto squad = kernel.spawn_unit(Side::Blue, "Ground_Infantry_Soldier_MVP", 500.0, 0.0,
                                           0.0, 90.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            auto ship = kernel.spawn_unit(Side::Red, "Ship", 8000.0, 0.0, 0.0, 270.0, 0.0, 0.0,
                                          -5.0, 0.0, 0.0);
            REQUIRE(fighter.is_valid());
            REQUIRE(squad.is_valid());
            REQUIRE(ship.is_valid());

            PilotAction pilot{};
            pilot.active = true;
            pilot.throttle = 0.8;
            pilot.jammer_transmit = true;
            pilot.jammer_mode = 1;
            kernel.set_pilot_action(fighter.id(), pilot);

            kernel.set_command_link(squad.id(), 0.0, 0.0);
            MissionCommand ground_cmd{};
            ground_cmd.active = true;
            ground_cmd.cmd_heading_deg = 90.0;
            ground_cmd.cmd_speed_mps = 2.0;
            ground_cmd.ground_task_mode = GroundTaskMode::MoveStatic;
            kernel.set_mission_command(squad.id(), ground_cmd);

            for (int tick = 0; tick < 20; ++tick) {
                kernel.step();
            }
            struct ReplaySummary {
                AgentObservation fighter_obs;
                std::vector<double> squad_pos;
                std::vector<double> ship_pos;
            };
            return ReplaySummary{
                kernel.get_agent_observation(fighter.id()),
                kernel.get_unit_position(squad.id()),
                kernel.get_unit_position(ship.id()),
            };
        };

        const auto run_a = run_replay(1337);
        const auto run_b = run_replay(1337);
        CHECK(run_a.fighter_obs.x == run_b.fighter_obs.x);
        CHECK(run_a.fighter_obs.y == run_b.fighter_obs.y);
        CHECK(run_a.fighter_obs.z == run_b.fighter_obs.z);
        CHECK(run_a.fighter_obs.speed == run_b.fighter_obs.speed);
        CHECK(run_a.squad_pos == run_b.squad_pos);
        CHECK(run_a.ship_pos == run_b.ship_pos);
        CHECK(run_a.fighter_obs.x > 50.0);
        CHECK(run_a.squad_pos[0] > 500.5);
    }

    TEST_CASE("default SemanticCausalPhases preserves countermeasure release projection provenance "
              "through PostTickProjection") {
        SimulationKernel kernel;
        kernel.reset(99);
        kernel.set_time_step(0.05);
        auto fighter = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, 3000.0, 90.0, 0.0, 0.0,
                                         200.0, 0.0, 0.0);
        REQUIRE(fighter.is_valid());
        {
            auto lease = kernel.acquire_world_lease();
            Countermeasures cm{};
            cm.chaff_count = 10;
            cm.flare_count = 10;
            cm.release_interval = 0.1;
            lease.world().entity(fighter.id()).set<Countermeasures>(cm);
        }

        // Tick 1: release chaff -> EW runs before PostTickProjection, which must retain
        // countermeasure_release_projection provenance for this release tick.
        PilotAction release_action{};
        release_action.active = true;
        release_action.throttle = 0.7;
        release_action.program_chaff = true;
        kernel.set_pilot_action(fighter.id(), release_action);
        kernel.step();
        const auto after_release = kernel.get_instrument_state(fighter.id());
        CHECK(after_release.countermeasure_chaff_remaining == 9);
        CHECK(std::string(after_release.countermeasure_snapshot_producer()) ==
              "countermeasure_release_projection");
        CHECK(after_release.countermeasure_snapshot_post_ew);

        // Tick 2: no countermeasure release -> PostTickProjection refreshes to
        // instrument_projection on the new tick.
        release_action.program_chaff = false;
        kernel.set_pilot_action(fighter.id(), release_action);
        kernel.step();
        const auto after_quiet = kernel.get_instrument_state(fighter.id());
        CHECK(after_quiet.countermeasure_chaff_remaining == 9);
        CHECK(std::string(after_quiet.countermeasure_snapshot_producer()) ==
              "instrument_projection");
        CHECK_FALSE(after_quiet.countermeasure_snapshot_post_ew);
    }

} // TEST_SUITE("semantic_pipeline_phases")
