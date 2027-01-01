#include <doctest/doctest.h>

#include "components/basic/common.h"
#include "components/physics/reference_physics.h"
#include "core/interfaces/environment_model.h"
#include "systems/system_contribution_registry.h"

#include <flecs.h>

#include <cmath>
#include <functional>
#include <limits>
#include <new>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {

namespace reference = runtime::mechanisms::reference_physics;

struct ReferenceEnvironment final : IEnvironmentModel {
    double temperature_k = 293.15;
    Vec3 wind{1.0, 0.0, 0.0};
    bool invalid_second_room = false;
    bool throw_on_sample = false;
    bool throw_bad_alloc = false;
    bool throw_nonstandard = false;
    std::function<void()> on_sample;
    std::vector<Vec3> sampled_positions;

    AtmosphericData get_atmosphere_at(double x, double y, double z) override {
        sampled_positions.push_back({x, y, z});
        if (on_sample) on_sample();
        if (throw_on_sample) {
            throw std::runtime_error("synthetic environment child fault");
        }
        if (throw_bad_alloc) {
            throw std::bad_alloc();
        }
        if (throw_nonstandard) {
            throw 458;
        }
        const double temperature = invalid_second_room && x > 50.0
                                       ? std::numeric_limits<double>::quiet_NaN()
                                       : temperature_k;
        return {1.225, 340.0, 101325.0, temperature, wind};
    }
    double get_terrain_elevation(double, double) override { return 0.0; }
    bool check_line_of_sight(double, double, double, double, double, double) override {
        return true;
    }
    double get_weather_attenuation(double, double, double, double, double, double, int) override {
        return 0.0;
    }
    Vec3 get_sun_direction() override { return {0.0, 0.0, 1.0}; }
    TerrainCell get_terrain_at(double, double) override {
        return {0.0, SurfaceType::Concrete, 1.0, 0.0, 0.0, 0.0};
    }
    void clear_zones() override {}
    void add_zone(const std::string &, double, double, double, double, double,
                  SurfaceType) override {}
};

struct ReferenceRig {
    flecs::world world;
    ReferenceEnvironment environment;

    ReferenceRig() {
        // Use the same complete registration sequence as a selected kernel:
        // default components/systems and transfer reflection precede reference
        // types, preserving Flecs' process-global C++ type ID cache ordering.
        std::vector<std::pair<std::string, std::string>> installed_nodes;
        runtime::systems::register_selected_contributions(
            world, runtime::systems::BuiltinExecutionProfile::MechanismReferenceV1,
            &installed_nodes);
        // This isolated execution fixture supplies only an environment service.
        // Keep the real phase graph but disable all unrelated installed tasks.
        for (const auto &[node, owner] : installed_nodes) {
            if (!owner.starts_with("builtin.system.reference.")) {
                world.lookup(node.c_str()).disable();
            }
        }
        world.set<EnvironmentModelRef>({&environment});
    }

    flecs::entity room(double x, const reference::ThermalModel &model = {}) {
        return world.entity()
            .set<Transform>({x, 0.0, 0.0, 0.0, 0.0, 0.0})
            .set<reference::ThermalModel>(model)
            .set<reference::ThermalState>({model.initial_temperature_k, 0})
            .set<reference::ThermalWorkspace>({});
    }

    flecs::entity motion(const reference::MotionModel &model = {}) {
        return world.entity()
            .set<Transform>({0.0, 0.0, 0.0, 37.0, 0.0, 0.0})
            .set<Velocity>({5.0, 0.0, 0.0})
            .set<reference::MotionModel>(model)
            .set<reference::MotionState>({{0.0, 0.0, 0.0}, {5.0, 0.0, 0.0}, 0})
            .set<reference::MotionWorkspace>({});
    }

    const reference::FailureState &failure() const { return *world.get<reference::FailureState>(); }

    void between(const char *predecessor, const char *successor, std::function<void()> callback) {
        const auto gate = world.entity("ReferenceBindingMutationPhase")
                              .add(flecs::Phase)
                              .depends_on(world.lookup(predecessor));
        world.lookup(successor).depends_on(gate);
        world.system<>("ReferenceBindingMutation")
            .kind(gate)
            .immediate()
            .run([callback = std::move(callback)](flecs::iter &) { callback(); });
    }
};

} // namespace

TEST_SUITE("reference_physics_execution") {

    TEST_CASE("configuration identity and runtime binding cannot change inside a prepared window") {
        for (const bool thermal : {false, true}) {
            for (const bool change_identity : {false, true}) {
                ReferenceRig rig;
                const auto room = rig.room(100);
                const auto moving = rig.motion();
                rig.between("ReferencePhysicsSampleEnvironmentPhase",
                            "ReferencePhysicsThermalFlowPhase", [&] {
                                if (thermal) {
                                    auto &model = *room.get_mut<reference::ThermalModel>();
                                    if (change_identity)
                                        model.binding_id = "different.binding";
                                    else
                                        model.heater_power_w = 42;
                                } else {
                                    auto &model = *moving.get_mut<reference::MotionModel>();
                                    if (change_identity)
                                        model.identity_digest = "different.configuration";
                                    else
                                        model.mass_kg = 20;
                                }
                            });
                REQUIRE(rig.world.progress(0.5f));
                REQUIRE(rig.failure().failed);
                CHECK(rig.failure().reason.find("configuration or runtime binding changed") !=
                      std::string::npos);
                CHECK(room.get<reference::ThermalState>()->publication_index == 0);
                CHECK(moving.get<reference::MotionState>()->publication_index == 0);
                CHECK(moving.get<Velocity>()->vx == 5);
            }
        }
    }

    TEST_CASE("motion source values and actual interval are checked beyond a matching publication "
              "index") {
        for (int mutation = 0; mutation != 6; ++mutation) {
            ReferenceRig rig;
            const auto room = rig.room(100), moving = rig.motion();
            rig.between("ReferencePhysicsMotionIntegratePhase", "ReferencePhysicsPublishPhase",
                        [&] {
                            auto &pending = *moving.get_mut<reference::MotionWorkspace>();
                            REQUIRE(pending.candidate_ready);
                            switch (mutation) {
                            case 0:
                                pending.previous_position.x += 1;
                                break;
                            case 1:
                                pending.previous_velocity.x += 1;
                                break;
                            case 2:
                                pending.dt_seconds = 0.25;
                                break;
                            case 3:
                                pending.window_time_s += 1;
                                break;
                            case 4:
                                moving.get_mut<Transform>()->x = 99;
                                break;
                            case 5:
                                moving.get_mut<Velocity>()->vx = 99;
                                break;
                            }
                        });
            REQUIRE(rig.world.progress(0.5f));
            REQUIRE(rig.failure().failed);
            CHECK(room.get<reference::ThermalState>()->publication_index == 0);
            CHECK(moving.get<reference::MotionState>()->publication_index == 0);
            CHECK(moving.get<reference::MotionState>()->velocity.x == 5);
            // Trusted foreign projection writes are detected, not rolled back.
            CHECK(moving.get<Transform>()->x == (mutation == 4 ? 99 : 0));
            CHECK(moving.get<Velocity>()->vx == (mutation == 5 ? 99 : 5));
        }
    }

    TEST_CASE("callback source mutation is rejected before a dependent contribution") {
        ReferenceRig rig;
        const auto room = rig.room(100), moving = rig.motion();
        rig.environment.on_sample = [&] {
            if (rig.environment.sampled_positions.size() == 2)
                moving.get_mut<reference::MotionState>()->velocity.x = 7;
        };
        REQUIRE(rig.world.progress(0.5f));
        REQUIRE(rig.failure().failed);
        CHECK(room.get<reference::ThermalState>()->publication_index == 0);
        CHECK(moving.get<reference::MotionState>()->publication_index == 0);
        CHECK(moving.get<reference::MotionState>()->velocity.x == 7);
        CHECK(moving.get<Velocity>()->vx == 5);
    }

    TEST_CASE("motion contributors reject competing candidates at each preparation boundary") {
        for (const bool integration : {false, true}) {
            ReferenceRig rig;
            const auto moving = rig.motion();
            rig.between(integration ? "ReferencePhysicsMotionForcePhase"
                                    : "ReferencePhysicsSampleEnvironmentPhase",
                        integration ? "ReferencePhysicsMotionIntegratePhase"
                                    : "ReferencePhysicsMotionForcePhase",
                        [&] {
                            auto &pending = *moving.get_mut<reference::MotionWorkspace>();
                            if (integration)
                                pending.candidate_ready = true;
                            else
                                pending.force_ready = true;
                        });
            REQUIRE(rig.world.progress(0.5f));
            REQUIRE(rig.failure().failed);
            CHECK(rig.failure().reason.find("competing candidate") != std::string::npos);
            CHECK(moving.get<reference::MotionState>()->publication_index == 0);
        }
    }

    TEST_CASE("same timestamp cannot publish a prepared reference population twice") {
        ReferenceRig rig;
        const auto room = rig.room(0), moving = rig.motion();
        REQUIRE(rig.world.progress(0.5f));
        REQUIRE_FALSE(rig.failure().failed);
        const auto before = *moving.get<reference::MotionState>();
        // Actual native system reentry at the same world time, not a forged DTO.
        ecs_run(rig.world.c_ptr(), rig.world.lookup("EFReferencePublish").id(), 0.5f, nullptr);
        REQUIRE(rig.failure().failed);
        CHECK(rig.failure().reason.find("already committed") != std::string::npos);
        CHECK(room.get<reference::ThermalState>()->publication_index == 1);
        CHECK(moving.get<reference::MotionState>()->publication_index == 1);
        CHECK(moving.get<reference::MotionState>()->position.x == before.position.x);
    }

    TEST_CASE("fixed stage systems and phase dependency chain are realized") {
        ReferenceRig rig;
        for (const char *name : {"EFReferenceSampleEnvironment", "EFReferenceThermalFlow",
                                 "EFReferenceThermalIntegrate", "EFReferenceMotionForce",
                                 "EFReferenceMotionIntegrate", "EFReferencePublish"}) {
            REQUIRE(rig.world.lookup(name).is_valid());
            CHECK(rig.world.lookup(name).has(flecs::System));
        }
        const auto sample = rig.world.lookup("ReferencePhysicsSampleEnvironmentPhase");
        const auto flow = rig.world.lookup("ReferencePhysicsThermalFlowPhase");
        const auto thermal = rig.world.lookup("ReferencePhysicsThermalIntegratePhase");
        const auto force = rig.world.lookup("ReferencePhysicsMotionForcePhase");
        const auto motion = rig.world.lookup("ReferencePhysicsMotionIntegratePhase");
        const auto publish = rig.world.lookup("ReferencePhysicsPublishPhase");
        CHECK(sample.has(flecs::DependsOn, flecs::PostUpdate));
        CHECK(flow.has(flecs::DependsOn, sample));
        CHECK(thermal.has(flecs::DependsOn, flow));
        CHECK(force.has(flecs::DependsOn, thermal));
        CHECK(motion.has(flecs::DependsOn, force));
        CHECK(publish.has(flecs::DependsOn, motion));
        CHECK(rig.world.progress(0.5)); // An empty reference branch is valid.
        CHECK(rig.failure().reason.empty());
    }

    TEST_CASE("same world room variants share implementation but isolate parameters and state") {
        ReferenceRig rig;
        auto first = rig.room(0.0);
        reference::ThermalModel second_model;
        second_model.thermal_capacity_j_per_k = 240000.0;
        second_model.initial_temperature_k = 290.0;
        second_model.heater_power_w = 100.0; // Exact heated-room child lowering.
        auto second = rig.room(100.0, second_model);
        REQUIRE(rig.world.progress(60.0));
        REQUIRE(rig.failure().reason.empty());
        CHECK(first.get<reference::ThermalState>()->temperature_k == doctest::Approx(287.15));
        const double second_expected = 290.0 + 60.0 * (500.0 * (293.15 - 290.0) + 100.0) / 240000.0;
        CHECK(second.get<reference::ThermalState>()->temperature_k ==
              doctest::Approx(second_expected));
        CHECK(first.get<reference::ThermalState>()->publication_index == 1);
        CHECK(second.get<reference::ThermalState>()->publication_index == 1);
        const auto retained_first = *first.get<reference::ThermalState>();
        rig.environment.temperature_k = 303.15;
        REQUIRE(rig.world.progress(60.0));
        CHECK(first.get<reference::ThermalState>()->temperature_k == doctest::Approx(291.15));
        CHECK(first.get<reference::ThermalState>()->publication_index == 2);
        CHECK(retained_first.temperature_k == doctest::Approx(287.15));
        CHECK(retained_first.publication_index == 1);
        CHECK(rig.environment.sampled_positions.size() == 4);
    }

    TEST_CASE("W3 ordinary room commits temporal facts only at its existing terminal boundary") {
        ReferenceRig rig;
        double fixed_step_seconds = 60.0;
        SUBCASE("one minute fixed step") {}
        SUBCASE("different independently initialized fixed step") {
            fixed_step_seconds = 30.0;
        }
        const auto room = rig.room(0.0);
        // A consumer may sample on demand at publication 0 and 2 while the
        // producer executes every native window. No consumer scheduling or
        // numerical rate conversion is introduced.
        const auto retained = *room.get<reference::ThermalState>();
        CHECK(retained.publication_index == 0);
        CHECK_FALSE(retained.last_publication_interval_seconds.has_value());
        std::uint64_t expected_previous_index = 0;
        double expected_previous_temperature = retained.temperature_k;
        const auto inspect_phase =
            rig.world.entity("ReferenceW3InspectBeforePublishPhase")
                .add(flecs::Phase)
                .depends_on(rig.world.lookup("ReferencePhysicsThermalIntegratePhase"));
        rig.world.lookup("ReferencePhysicsPublishPhase").depends_on(inspect_phase);
        rig.world.system<>("ReferenceW3InspectBeforePublish")
            .kind(inspect_phase)
            .immediate()
            .run([&](flecs::iter &) {
                const auto &state = *room.get<reference::ThermalState>();
                const auto &pending = *room.get<reference::ThermalWorkspace>();
                CHECK(pending.candidate_ready);
                CHECK(pending.dt_seconds == fixed_step_seconds);
                CHECK(state.publication_index == expected_previous_index);
                CHECK(state.temperature_k == expected_previous_temperature);
                if (expected_previous_index == 0) {
                    CHECK_FALSE(state.last_publication_interval_seconds.has_value());
                } else {
                    CHECK(state.last_publication_interval_seconds.has_value());
                    if (state.last_publication_interval_seconds) {
                        CHECK(*state.last_publication_interval_seconds == fixed_step_seconds);
                    }
                }
            });
        for (int step = 0; step < 2; ++step) {
            // Unchanged closed owner formula, not a new timing model.
            const double expected =
                expected_previous_temperature +
                fixed_step_seconds * 500.0 *
                    (rig.environment.temperature_k - expected_previous_temperature) / 120000.0;
            REQUIRE(rig.world.progress(fixed_step_seconds));
            REQUIRE_FALSE(rig.failure().failed);
            const auto &current = *room.get<reference::ThermalState>();
            CHECK(current.temperature_k == doctest::Approx(expected));
            CHECK(current.publication_index == static_cast<std::uint64_t>(step + 1));
            REQUIRE(current.last_publication_interval_seconds.has_value());
            CHECK(*current.last_publication_interval_seconds == fixed_step_seconds);
            expected_previous_index = current.publication_index;
            expected_previous_temperature = current.temperature_k;
        }
        const auto refreshed = *room.get<reference::ThermalState>();
        CHECK(refreshed.publication_index == 2);
        CHECK(refreshed.temperature_k != retained.temperature_k);
        CHECK(retained.publication_index == 0);
        CHECK_FALSE(retained.last_publication_interval_seconds.has_value());
        CHECK(rig.environment.sampled_positions.size() == 2);
    }

    TEST_CASE(
        "W3 invalid typed thermal candidate window preserves every committed publication fact") {
        ReferenceRig rig;
        const auto first = rig.room(0.0);
        const auto second = rig.room(100.0);
        REQUIRE(rig.world.progress(60.0));
        REQUIRE_FALSE(rig.failure().failed);
        const auto before_first = *first.get<reference::ThermalState>();
        const auto before_second = *second.get<reference::ThermalState>();
        REQUIRE(before_first.last_publication_interval_seconds.has_value());
        REQUIRE(before_second.last_publication_interval_seconds.has_value());
        bool wrong_interval = false;
        SUBCASE("candidate refers to a competing interval") {
            wrong_interval = true;
        }
        SUBCASE("candidate refers to a different source temperature at same version") {}
        const auto invalid_phase =
            rig.world.entity("ReferenceW3ConflictingCandidatePhase")
                .add(flecs::Phase)
                .depends_on(rig.world.lookup("ReferencePhysicsThermalIntegratePhase"));
        rig.world.lookup("ReferencePhysicsPublishPhase").depends_on(invalid_phase);
        rig.world.system<>("ReferenceW3ConflictingCandidate")
            .kind(invalid_phase)
            .immediate()
            .run([&](flecs::iter &) {
                auto &pending = *second.get_mut<reference::ThermalWorkspace>();
                CHECK(pending.candidate_ready);
                if (wrong_interval) {
                    // Even a finite positive, stable interval cannot claim
                    // this different fixed-step publication window.
                    pending.dt_seconds = 30.0;
                } else {
                    // Matching version alone is not sufficient to certify the
                    // typed source scalar used by the pending calculation.
                    pending.previous_temperature_k += 0.25;
                }
            });
        REQUIRE(rig.world.progress(60.0));
        REQUIRE(rig.failure().failed);
        CHECK(rig.failure().failed_entity_id == second.id());
        CHECK(rig.failure().reason.find(wrong_interval
                                            ? "publication window"
                                            : "state changed after sampling") != std::string::npos);
        for (const auto &pair :
             {std::pair{first, before_first}, std::pair{second, before_second}}) {
            const auto &current = *pair.first.get<reference::ThermalState>();
            CHECK(current.temperature_k == pair.second.temperature_k);
            CHECK(current.publication_index == pair.second.publication_index);
            CHECK(current.last_publication_interval_seconds ==
                  pair.second.last_publication_interval_seconds);
        }
        // Existing fail-stop, not a newly scheduled retry.
        REQUIRE(rig.world.progress(60.0));
        CHECK(first.get<reference::ThermalState>()->publication_index == 1);
        CHECK(second.get<reference::ThermalState>()->publication_index == 1);
    }

    TEST_CASE("W3 competing typed candidate is rejected rather than overwritten by integration") {
        ReferenceRig rig;
        auto first = rig.room(0.0);
        auto second = rig.room(100.0);
        const auto before_first = *first.get<reference::ThermalState>();
        const auto before_second = *second.get<reference::ThermalState>();
        const auto conflict_phase =
            rig.world.entity("ReferenceW3CompetingProducerPhase")
                .add(flecs::Phase)
                .depends_on(rig.world.lookup("ReferencePhysicsThermalFlowPhase"));
        rig.world.lookup("ReferencePhysicsThermalIntegratePhase").depends_on(conflict_phase);
        rig.world.system<>("ReferenceW3CompetingProducer")
            .kind(conflict_phase)
            .immediate()
            .run([&](flecs::iter &) {
                // Fault injection of an unauthorized second candidate before
                // the already-admitted fixed integrator; this is not a new
                // supported writer or executable graph.
                auto &pending = *second.get_mut<reference::ThermalWorkspace>();
                CHECK(pending.flow_ready);
                pending.candidate_temperature_k = 286.15;
                pending.candidate_ready = true;
            });
        REQUIRE(rig.world.progress(60.0));
        REQUIRE(rig.failure().failed);
        CHECK(rig.failure().failed_entity_id == second.id());
        CHECK(rig.failure().reason.find("thermal integration has a competing candidate") !=
              std::string::npos);
        for (const auto &pair :
             {std::pair{first, before_first}, std::pair{second, before_second}}) {
            const auto &state = *pair.first.get<reference::ThermalState>();
            CHECK(state.temperature_k == pair.second.temperature_k);
            CHECK(state.publication_index == pair.second.publication_index);
            CHECK(state.last_publication_interval_seconds ==
                  pair.second.last_publication_interval_seconds);
        }
    }

    TEST_CASE("W3 unsupported thermal publication timing facts fail closed") {
        ReferenceRig rig;
        auto room = rig.room(0.0);
        auto &state = *room.get_mut<reference::ThermalState>();
        SUBCASE("initializer cannot claim a completed interval") {
            state.last_publication_interval_seconds = 60.0;
        }
        SUBCASE("published version requires an actual interval") {
            state.publication_index = 1;
        }
        SUBCASE("nonfinite interval cannot be published") {
            state.publication_index = 1;
            state.last_publication_interval_seconds = std::numeric_limits<double>::quiet_NaN();
        }
        const auto before = state;
        REQUIRE(rig.world.progress(60.0));
        REQUIRE(rig.failure().failed);
        CHECK(rig.failure().reason.find("interval is inconsistent") != std::string::npos);
        CHECK(state.temperature_k == before.temperature_k);
        CHECK(state.publication_index == before.publication_index);
        CHECK(state.last_publication_interval_seconds.has_value() ==
              before.last_publication_interval_seconds.has_value());
        if (before.last_publication_interval_seconds.has_value()) {
            if (std::isnan(*before.last_publication_interval_seconds)) {
                CHECK(std::isnan(*state.last_publication_interval_seconds));
            } else {
                CHECK(*state.last_publication_interval_seconds ==
                      *before.last_publication_interval_seconds);
            }
        }
        CHECK(rig.environment.sampled_positions.empty());
    }

    TEST_CASE("thermal and ENU drag execute together with live wind and terminal projections") {
        ReferenceRig rig;
        auto room = rig.room(100.0);
        auto moving = rig.motion();
        REQUIRE(rig.world.progress(0.5));
        REQUIRE(rig.failure().reason.empty());
        // Independent first-step oracle: F=-2*(5-1)=-8 N, a=-0.8 m/s^2.
        CHECK(moving.get<reference::MotionState>()->velocity.x == doctest::Approx(4.6));
        CHECK(moving.get<reference::MotionState>()->position.x == doctest::Approx(2.3));
        CHECK(moving.get<Transform>()->x == doctest::Approx(2.3));
        CHECK(moving.get<Transform>()->heading == 37.0);
        CHECK(moving.get<Velocity>()->vx == doctest::Approx(4.6));
        CHECK(room.get<reference::ThermalState>()->publication_index == 1);
        rig.environment.wind = {2.0, 0.0, 0.0};
        REQUIRE(rig.world.progress(0.5));
        CHECK(moving.get<reference::MotionState>()->velocity.x == doctest::Approx(4.34));
        CHECK(moving.get<reference::MotionState>()->position.x == doctest::Approx(4.47));
        CHECK(moving.get<reference::MotionState>()->publication_index == 2);
        CHECK(rig.environment.sampled_positions.size() == 4);
        CHECK(rig.environment.sampled_positions.back().x == doctest::Approx(2.3));
    }

    TEST_CASE(
        "package samples PostUpdate environment and preserves old state until terminal publish") {
        ReferenceRig rig;
        auto room = rig.room(100.0);
        auto moving = rig.motion();
        const auto room_before = *room.get<reference::ThermalState>();
        const auto motion_before = *moving.get<reference::MotionState>();
        bool environment_changed = false;
        bool observed_before_publish = false;
        rig.world.system<>("ReferenceTestPostUpdateEnvironment")
            .kind(flecs::PostUpdate)
            .immediate()
            .run([&](flecs::iter &) {
                rig.environment.temperature_k = 303.15;
                rig.environment.wind = {2.0, 0.0, 0.0};
                environment_changed = true;
            });
        const auto inspect_phase =
            rig.world.entity("ReferenceTestInspectBeforePublishPhase")
                .add(flecs::Phase)
                .depends_on(rig.world.lookup("ReferencePhysicsMotionIntegratePhase"));
        rig.world.lookup("ReferencePhysicsPublishPhase").depends_on(inspect_phase);
        rig.world.system<>("ReferenceTestInspectBeforePublish")
            .kind(inspect_phase)
            .immediate()
            .run([&](flecs::iter &) {
                observed_before_publish = true;
                CHECK(environment_changed);
                const auto &thermal = *room.get<reference::ThermalWorkspace>();
                const auto &motion = *moving.get<reference::MotionWorkspace>();
                CHECK(thermal.sample_ready);
                CHECK(thermal.candidate_ready);
                CHECK(thermal.ambient_temperature_k == 303.15);
                CHECK(thermal.dt_seconds == 0.5);
                CHECK(motion.candidate_ready);
                CHECK(motion.wind_velocity_mps.x == 2.0);
                CHECK(motion.dt_seconds == 0.5);
                CHECK(room.get<reference::ThermalState>()->temperature_k ==
                      room_before.temperature_k);
                CHECK(room.get<reference::ThermalState>()->publication_index ==
                      room_before.publication_index);
                CHECK(moving.get<reference::MotionState>()->position.x == motion_before.position.x);
                CHECK(moving.get<reference::MotionState>()->velocity.x == motion_before.velocity.x);
                CHECK(moving.get<reference::MotionState>()->publication_index ==
                      motion_before.publication_index);
                CHECK(moving.get<Transform>()->x == motion_before.position.x);
                CHECK(moving.get<Velocity>()->vx == motion_before.velocity.x);
            });
        REQUIRE(rig.world.progress(0.5));
        CHECK(observed_before_publish);
        CHECK_FALSE(rig.failure().failed);
        CHECK(room.get<reference::ThermalState>()->temperature_k ==
              doctest::Approx(285.15 + 0.5 * 500.0 * (303.15 - 285.15) / 120000.0));
        CHECK(room.get<reference::ThermalState>()->publication_index == 1);
        CHECK(moving.get<reference::MotionState>()->velocity.x == doctest::Approx(4.7));
        CHECK(moving.get<reference::MotionState>()->position.x == doctest::Approx(2.35));
        CHECK(moving.get<reference::MotionState>()->publication_index == 1);
        CHECK(moving.get<Transform>()->x == doctest::Approx(2.35));
        CHECK(moving.get<Velocity>()->vx == doctest::Approx(4.7));
    }

    TEST_CASE("invalid second room withholds all publication and failure persists") {
        ReferenceRig rig;
        auto first = rig.room(0.0);
        auto second = rig.room(100.0);
        auto moving = rig.motion();
        REQUIRE(rig.world.progress(0.5));
        const auto before_first = *first.get<reference::ThermalState>();
        const auto before_second = *second.get<reference::ThermalState>();
        const auto before_motion = *moving.get<reference::MotionState>();
        rig.environment.invalid_second_room = true;
        REQUIRE(rig.world.progress(0.5));
        CHECK_FALSE(rig.failure().reason.empty());
        CHECK(rig.failure().failed_entity_id == second.id());
        CHECK(first.get<reference::ThermalState>()->temperature_k == before_first.temperature_k);
        CHECK(first.get<reference::ThermalState>()->publication_index ==
              before_first.publication_index);
        CHECK(second.get<reference::ThermalState>()->temperature_k == before_second.temperature_k);
        CHECK(second.get<reference::ThermalState>()->publication_index ==
              before_second.publication_index);
        CHECK(moving.get<reference::MotionState>()->position.x == before_motion.position.x);
        CHECK(moving.get<reference::MotionState>()->publication_index ==
              before_motion.publication_index);
        // A corrected child input does not silently clear the poisoned world.
        rig.environment.invalid_second_room = false;
        REQUIRE(rig.world.progress(0.5));
        CHECK(first.get<reference::ThermalState>()->publication_index ==
              before_first.publication_index);
        CHECK(moving.get<reference::MotionState>()->publication_index ==
              before_motion.publication_index);
    }

    TEST_CASE("late motion overflow withholds already integrated room candidates") {
        ReferenceRig rig;
        auto room = rig.room(0.0);
        auto moving = rig.motion();
        moving.get_mut<reference::MotionState>()->position.x = std::numeric_limits<double>::max();
        moving.get_mut<reference::MotionState>()->velocity.x = std::numeric_limits<double>::max();
        reference::MotionModel ballistic;
        ballistic.drag_coefficient_kg_per_s = 0.0;
        moving.set<reference::MotionModel>(ballistic);
        REQUIRE(rig.world.progress(1.0));
        CHECK_FALSE(rig.failure().reason.empty());
        CHECK(rig.failure().failed_entity_id == moving.id());
        CHECK(room.get<reference::ThermalWorkspace>()->candidate_ready);
        CHECK(room.get<reference::ThermalState>()->publication_index == 0);
        CHECK(room.get<reference::ThermalState>()->temperature_k == 285.15);
        CHECK(moving.get<reference::MotionState>()->publication_index == 0);
        CHECK(moving.get<Transform>()->x == 0.0);
    }

    TEST_CASE("environment child exceptions are recorded without escaping Flecs callbacks") {
        ReferenceRig rig;
        auto room = rig.room(0.0);
        rig.environment.throw_on_sample = true;
        CHECK_NOTHROW(rig.world.progress(0.5));
        CHECK(rig.failure().reason.find("synthetic environment child fault") != std::string::npos);
        CHECK(room.get<reference::ThermalState>()->publication_index == 0);
    }

    TEST_CASE("allocation and nonstandard child faults latch before publication") {
        ReferenceRig rig;
        auto first = rig.room(0.0);
        auto second = rig.room(100.0);
        auto moving = rig.motion();
        REQUIRE(rig.world.progress(0.5));
        const auto first_before = *first.get<reference::ThermalState>();
        const auto second_before = *second.get<reference::ThermalState>();
        const auto motion_before = *moving.get<reference::MotionState>();
        SUBCASE("environment throws std::bad_alloc") {
            rig.environment.throw_bad_alloc = true;
        }
        SUBCASE("environment throws a non-std exception") {
            rig.environment.throw_nonstandard = true;
        }
        CHECK_NOTHROW(rig.world.progress(0.5));
        CHECK(rig.failure().failed);
        CHECK(first.get<reference::ThermalState>()->temperature_k == first_before.temperature_k);
        CHECK(first.get<reference::ThermalState>()->publication_index ==
              first_before.publication_index);
        CHECK(second.get<reference::ThermalState>()->temperature_k == second_before.temperature_k);
        CHECK(second.get<reference::ThermalState>()->publication_index ==
              second_before.publication_index);
        CHECK(moving.get<reference::MotionState>()->position.x == motion_before.position.x);
        CHECK(moving.get<reference::MotionState>()->velocity.x == motion_before.velocity.x);
        CHECK(moving.get<reference::MotionState>()->publication_index ==
              motion_before.publication_index);
        CHECK(moving.get<Transform>()->x == motion_before.position.x);
        CHECK(moving.get<Velocity>()->vx == motion_before.velocity.x);
    }

    TEST_CASE(
        "publication barrier rejects a late invalid candidate before committing another room") {
        ReferenceRig rig;
        auto first = rig.room(0.0);
        auto second = rig.room(100.0);
        const auto invalidate_phase =
            rig.world.entity("ReferenceTestInvalidatePhase")
                .add(flecs::Phase)
                .depends_on(rig.world.lookup("ReferencePhysicsMotionIntegratePhase"));
        rig.world.lookup("ReferencePhysicsPublishPhase").depends_on(invalidate_phase);
        rig.world.system<>("ReferenceTestInvalidCandidate")
            .kind(invalidate_phase)
            .immediate()
            .run([second](flecs::iter &) {
                second.get_mut<reference::ThermalWorkspace>()->candidate_temperature_k =
                    std::numeric_limits<double>::quiet_NaN();
            });
        REQUIRE(rig.world.progress(0.5));
        CHECK(rig.failure().reason.find("thermal candidate") != std::string::npos);
        CHECK(rig.failure().failed_entity_id == second.id());
        CHECK(first.get<reference::ThermalState>()->publication_index == 0);
        CHECK(first.get<reference::ThermalState>()->temperature_k == 285.15);
        CHECK(second.get<reference::ThermalState>()->publication_index == 0);
    }

    TEST_CASE("missing native environment and exhausted state version do not publish") {
        for (const bool exhausted : {false, true}) {
            ReferenceRig rig;
            auto room = rig.room(0.0);
            if (exhausted) {
                room.get_mut<reference::ThermalState>()->publication_index =
                    std::numeric_limits<std::uint64_t>::max();
            } else {
                rig.world.set<EnvironmentModelRef>({nullptr});
            }
            REQUIRE(rig.world.progress(0.5));
            CHECK_FALSE(rig.failure().reason.empty());
            CHECK(room.get<reference::ThermalState>()->temperature_k == 285.15);
            CHECK(room.get<reference::ThermalState>()->publication_index ==
                  (exhausted ? std::numeric_limits<std::uint64_t>::max() : 0));
        }
    }

    TEST_CASE("unstable thermal step and invalid heater fail before publication") {
        for (const bool invalid_heater : {false, true}) {
            ReferenceRig rig;
            reference::ThermalModel model;
            if (invalid_heater) {
                model.heater_power_w = -1.0;
            }
            auto room = rig.room(0.0, model);
            REQUIRE(rig.world.progress(invalid_heater ? 1.0f : 300.0f));
            CHECK_FALSE(rig.failure().reason.empty());
            CHECK(room.get<reference::ThermalState>()->publication_index == 0);
            CHECK(room.get<reference::ThermalState>()->temperature_k == 285.15);
        }
    }

} // TEST_SUITE("reference_physics_execution")
