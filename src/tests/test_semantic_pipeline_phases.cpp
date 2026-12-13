#include <doctest/doctest.h>
#include <flecs.h>

#include "components/basic/common.h"
#include "components/command/pilot_action.h"
#include "components/domains/ground/ground_capabilities.h"
#include "components/systems/ew.h"
#include "systems/system_contribution_registry.h"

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

} // TEST_SUITE("semantic_pipeline_phases")
