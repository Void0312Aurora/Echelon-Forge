#include "components/domains/air/combat/damage_air.h"
#include "components/domains/ground/combat/damage_ground.h"
#include "core/engine/simulation_kernel_engagement_event_store.h"
#include "core/interfaces/effects_model.h"
#include "systems/combat/damage_system_common.h"
#include "systems/system_contribution_registry.h"

#include <doctest/doctest.h>

#include <memory>

namespace {
struct ObservedDefaultEffects final : IEffectsModel {
    std::unique_ptr<IEffectsModel> delegate;
    size_t calls = 0;
    uint64_t rng_state = 0;

    explicit ObservedDefaultEffects(flecs::id_t ground_component)
        : delegate(make_default_effects_model(ground_component)) {}

    EffectsResult on_proximity_hit(flecs::world world, flecs::entity munition,
                                   const Missile &missile, flecs::entity target) override {
        ++calls;
        rng_state = missile.rng_state;
        return delegate->on_proximity_hit(world, munition, missile, target);
    }
};

struct FuzeStageFixture {
    flecs::world world;
    SimulationKernelEngagementEventStore recorder{world};
    std::unique_ptr<ObservedDefaultEffects> effects;
    flecs::entity target;
    flecs::entity munition;

    FuzeStageFixture() {
        runtime::systems::register_default_component_contributions(world);
        effects = std::make_unique<ObservedDefaultEffects>(world.id<GroundPlatformDamageState>());
        world.set<EffectsModelRef>({effects.get()});
        world.set<EngagementEventRecorderRef>({&recorder});
        register_damage_system_common(world);
        target = world.entity()
                     .set<Transform>({})
                     .set<KeyEntity>({UnitType::Aircraft})
                     .set<Health>({100.0, 100.0})
                     .set<PlatformDamageState>({})
                     .set<SystemHealth>({})
                     .set<AircraftDamageState>({});
        Hitbox box{};
        box.id = 1;
        box.dim_l = box.dim_w = box.dim_h = 2.0;
        target.set<HitboxConfig>({{box}});
    }

    void launch(const char *type, Transform pose, double delay = 0.0, double reliability = 1.0) {
        Missile missile{};
        missile.target_id = target.id();
        missile.active = true;
        missile.launch_time = 0.0;
        missile.rng_state = 123;
        FuzeProfile fuze{};
        fuze.type = type;
        fuze.delay_s = delay;
        fuze.reliability = reliability;
        fuze.trigger_radius_m = 0.25;
        missile.set_fuze_profile_override(std::move(fuze));
        missile.fuse_distance = 10.0;
        missile.damage = 10.0;
        munition = world.entity().set<Transform>(pose).set<Missile>(missile);
    }

    RecentEngagementEvents events() const { return recorder.export_recent_events_sorted(); }
};

Transform at(double x, double y = 0.0, double z = 0.0) {
    Transform result{};
    result.heading = 90.0;
    result.x = x;
    result.y = y;
    result.z = z;
    return result;
}

void check_single_draw(const FuzeEvaluationEvent &event) {
    uint64_t state = 123;
    const double sample = damage_rand_uniform01(state);
    CHECK(event.sample == doctest::Approx(sample));
}
} // namespace

TEST_SUITE("fuze_stage") {
    TEST_CASE("contact sweeps displaced oriented authored box while still closing") {
        FuzeStageFixture fixture;
        Transform target_pose = at(100.0, 200.0, 300.0);
        target_pose.heading = 37.0;
        target_pose.pitch = 21.0;
        target_pose.roll = 13.0;
        fixture.target.set<Transform>(target_pose);
        auto boxes = *fixture.target.get<HitboxConfig>();
        boxes.hitboxes[0].offset_x = 8.0;
        boxes.hitboxes[0].offset_y = 4.0;
        fixture.target.set<HitboxConfig>(boxes);
        const auto start = damage_local_body_point_to_world(target_pose, 12.0, 4.0, 0.0);
        const auto finish = damage_local_body_point_to_world(target_pose, 4.0, 4.0, 0.0);
        fixture.launch("contact", at(start[0], start[1], start[2]));
        fixture.world.progress(0.1f);
        fixture.munition.set<Transform>(at(finish[0], finish[1], finish[2]));
        fixture.world.progress(0.1f);
        const auto events = fixture.events();
        REQUIRE(events.fuze_evaluation_events.size() == 1);
        REQUIRE(events.effects_events.size() == 1);
        CHECK_FALSE(fixture.munition.is_alive());
        const auto &fuze = events.fuze_evaluation_events.front();
        CHECK(fuze.triggered);
        CHECK(fuze.direct_hitbox_intersection);
        check_single_draw(fuze);
        const auto &effects = events.effects_events.front();
        CHECK(effects.direct_hitbox_intersection);
        CHECK(effects.detonation_time_s == doctest::Approx(0.1375));
        CHECK(fuze.header.source_time_s == doctest::Approx(effects.detonation_time_s));
        CHECK(effects.detonation_local_forward_m == doctest::Approx(9.0));
        CHECK(effects.detonation_local_right_m == doctest::Approx(4.0));
        CHECK(effects.detonation_local_up_m == doctest::Approx(0.0).epsilon(1e-8));
    }

    TEST_CASE("contact uses relative target translation and restores live target pose") {
        FuzeStageFixture fixture;
        fixture.target.set<Transform>(at(0.0));
        fixture.launch("contact", at(5.0));
        fixture.world.progress(0.1f);
        fixture.target.set<Transform>(at(10.0));
        fixture.world.progress(0.1f);
        const auto events = fixture.events();
        REQUIRE(events.effects_events.size() == 1);
        CHECK(events.effects_events[0].direct_hitbox_intersection);
        CHECK(events.effects_events[0].detonation_time_s == doctest::Approx(0.14));
        CHECK(events.effects_events[0].detonation_local_forward_m == doctest::Approx(1.0));
        REQUIRE(fixture.target.is_alive());
        CHECK(fixture.target.get<Transform>()->x == doctest::Approx(10.0));
    }

    TEST_CASE("contact delayed burst consumes reliability once and resolves at due pose") {
        FuzeStageFixture fixture;
        fixture.target.set<Transform>(at(0.0));
        fixture.launch("contact", at(-5.0), 0.25);
        fixture.munition.set<Velocity>({100.0, 0.0, 0.0});
        fixture.world.progress(0.1f);
        fixture.munition.set<Transform>(at(5.0));
        fixture.world.progress(0.1f);
        REQUIRE(fixture.munition.is_alive());
        REQUIRE(fixture.events().fuze_evaluation_events.size() == 1);
        CHECK(fixture.events().effects_events.empty());
        uint64_t expected_state = 123;
        (void)damage_rand_uniform01(expected_state);
        CHECK(fixture.munition.get<Missile>()->rng_state == expected_state);
        CHECK(fixture.munition.get<Missile>()->fuze_detonation_time_s == doctest::Approx(0.39));
        fixture.target.set<Transform>(at(1.0));
        fixture.world.progress(0.1f);
        REQUIRE(fixture.munition.is_alive());
        CHECK(fixture.munition.get<Missile>()->rng_state == expected_state);
        fixture.target.set<Transform>(at(2.0));
        fixture.world.progress(0.1f);
        CHECK_FALSE(fixture.munition.is_alive());
        REQUIRE(fixture.events().effects_events.size() == 1);
        CHECK(fixture.events().fuze_evaluation_events.size() == 1);
        CHECK(fixture.effects->calls == 1);
        CHECK(fixture.effects->rng_state == expected_state);
        const auto event = fixture.events().effects_events[0];
        CHECK(event.detonation_time_s == doctest::Approx(0.39));
        CHECK(event.detonation_local_forward_m == doctest::Approx(22.1));
        CHECK(fixture.target.get<Transform>()->x == doctest::Approx(2.0));
    }

    TEST_CASE("contact rounded tolerance accepts near surface without claiming direct impact") {
        FuzeStageFixture fixture;
        fixture.target.set<Transform>(at(0.0));
        fixture.launch("contact", at(-5.0, 1.2));
        fixture.world.progress(0.1f);
        fixture.munition.set<Transform>(at(5.0, 1.2));
        fixture.world.progress(0.1f);
        const auto events = fixture.events();
        REQUIRE(events.effects_events.size() == 1);
        REQUIRE(events.fuze_evaluation_events.size() == 1);
        CHECK_FALSE(events.effects_events[0].direct_hitbox_intersection);
        CHECK_FALSE(events.fuze_evaluation_events[0].direct_hitbox_intersection);
        CHECK(events.fuze_evaluation_events[0].contact_surface_distance_m == doctest::Approx(0.25));
    }

    TEST_CASE("contact rounded tolerance rejects expanded-box corner false positive") {
        FuzeStageFixture fixture;
        fixture.launch("contact", at(-5.0, 1.2, 1.2));
        fixture.world.progress(0.1f);
        fixture.munition.set<Transform>(at(5.0, 1.2, 1.2));
        fixture.world.progress(0.1f);
        CHECK(fixture.events().effects_events.empty());
        CHECK(fixture.events().fuze_evaluation_events.empty());
        REQUIRE(fixture.munition.is_alive());
        CHECK(fixture.munition.get<Missile>()->rng_state == 123);
    }

    TEST_CASE("contact first-step sweep uses relative velocity when no samples exist") {
        FuzeStageFixture fixture;
        fixture.target.set<Transform>(at(10.0));
        fixture.target.set<Velocity>({100.0, 0.0, 0.0});
        fixture.launch("contact", at(5.0));
        fixture.munition.set<Velocity>({0.0, 0.0, 0.0});
        fixture.world.progress(0.1f);
        const auto events = fixture.events();
        REQUIRE(events.effects_events.size() == 1);
        CHECK(events.effects_events[0].direct_hitbox_intersection);
        CHECK(events.effects_events[0].detonation_time_s == doctest::Approx(0.04));
        CHECK(events.effects_events[0].detonation_local_forward_m == doctest::Approx(1.0));
    }

    TEST_CASE("contact first observation inside authored box resolves immediately") {
        FuzeStageFixture fixture;
        fixture.launch("contact", at(0.0));
        fixture.world.progress(0.1f);
        REQUIRE(fixture.events().effects_events.size() == 1);
        CHECK(fixture.events().effects_events[0].direct_hitbox_intersection);
    }

    TEST_CASE("timed due success resolves in same stage with scheduled relative pose") {
        FuzeStageFixture fixture;
        fixture.launch("timed", at(-3.0), 0.15);
        fixture.world.progress(0.1f);
        CHECK(fixture.events().fuze_evaluation_events.empty());
        REQUIRE(fixture.munition.is_alive());
        CHECK(fixture.munition.get<Missile>()->rng_state == 123);
        fixture.target.set<Transform>(at(1.0));
        fixture.munition.set<Transform>(at(3.0));
        fixture.world.progress(0.1f);
        const auto events = fixture.events();
        REQUIRE(events.fuze_evaluation_events.size() == 1);
        REQUIRE(events.effects_events.size() == 1);
        CHECK_FALSE(fixture.munition.is_alive());
        const auto &effects = events.effects_events[0];
        CHECK(effects.trigger_type == "timed_fuze");
        CHECK(effects.detonation_time_s == doctest::Approx(0.15));
        CHECK(effects.detonation_local_forward_m == doctest::Approx(-0.5));
        CHECK(effects.direct_hitbox_intersection);
        check_single_draw(events.fuze_evaluation_events[0]);
        uint64_t expected_state = 123;
        (void)damage_rand_uniform01(expected_state);
        CHECK(fixture.effects->calls == 1);
        CHECK(fixture.effects->rng_state == expected_state);
        CHECK(events.fuze_evaluation_events[0].header.source_time_s == doctest::Approx(0.15));
        REQUIRE(fixture.target.is_alive());
        CHECK(fixture.target.get<Transform>()->x == doctest::Approx(1.0));
        fixture.world.progress(0.1f);
        CHECK(fixture.events().effects_events.size() == 1);
    }

    TEST_CASE("timed exact deadline resolves without another tick") {
        FuzeStageFixture fixture;
        fixture.launch("timed", at(0.0), 0.125);
        fixture.world.progress(0.125);
        REQUIRE(fixture.events().effects_events.size() == 1);
        REQUIRE(fixture.events().fuze_evaluation_events.size() == 1);
        CHECK(fixture.events().effects_events[0].detonation_time_s == doctest::Approx(0.125));
        CHECK_FALSE(fixture.munition.is_alive());
    }

    TEST_CASE("timed first-sample velocity fallback keeps event causality") {
        FuzeStageFixture fixture;
        fixture.target.set<Transform>(at(1.0));
        fixture.target.set<Velocity>({10.0, 0.0, 0.0});
        fixture.launch("timed", at(2.0), 0.05);
        fixture.munition.set<Velocity>({20.0, 0.0, 0.0});
        fixture.world.progress(0.1f);
        const auto events = fixture.events();
        REQUIRE(events.effects_events.size() == 1);
        CHECK(events.effects_events[0].detonation_time_s == doctest::Approx(0.05));
        CHECK(events.effects_events[0].detonation_local_forward_m == doctest::Approx(0.5));
        CHECK(fixture.target.get<Transform>()->x == doctest::Approx(1.0));
    }

    TEST_CASE(
        "timed evaluation preserves calibrated vulnerability authority through real effects") {
        FuzeStageFixture fixture;
        AircraftVulnerabilityProfile profile{};
        profile.synthetic = false;
        profile.calibrated = true;
        profile.evidence_dataset_valid = true;
        profile.evidence_dataset_ref = "native_fuze_fixture";
        profile.calibration_status = "calibrated";
        profile.pk_authority = true;
        profile.deterministic_fuze_authority = true;
        fixture.target.set<AircraftVulnerabilityProfile>(profile);
        fixture.launch("timed", at(0.0), 0.0, 0.75);
        fixture.world.progress(0.1f);
        const auto events = fixture.events();
        REQUIRE(events.effects_events.size() == 1);
        REQUIRE(events.fuze_evaluation_events.size() == 1);
        CHECK(events.effects_events[0].vulnerability_calibrated_evidence);
        CHECK(events.effects_events[0].vulnerability_pk_authority);
        CHECK(events.effects_events[0].vulnerability_deterministic_fuze_authority);
        CHECK(events.fuze_evaluation_events[0].reliability == doctest::Approx(0.75));
        check_single_draw(events.fuze_evaluation_events[0]);
        CHECK(fixture.target.get<AircraftVulnerabilityProfile>()->pk_authority);
    }

    TEST_CASE("timed dud records one sampled fuze and no-load effects damage report") {
        FuzeStageFixture fixture;
        fixture.launch("timed", at(0.0), 0.0, 0.0);
        fixture.world.progress(0.1f);
        const auto events = fixture.events();
        REQUIRE(events.fuze_evaluation_events.size() == 1);
        REQUIRE(events.effects_events.size() == 1);
        REQUIRE(events.damage_reports.size() == 1);
        CHECK_FALSE(fixture.munition.is_alive());
        const auto &fuze = events.fuze_evaluation_events[0];
        CHECK(fuze.armed);
        CHECK_FALSE(fuze.triggered);
        CHECK(fuze.failure_reason == "fuze_no_detonation");
        CHECK(fuze.expected_detonation_probability == 0.0);
        check_single_draw(fuze);
        REQUIRE(events.nearest_approach_events.size() == 1);
        CHECK(fuze.header.parent_event_id == events.nearest_approach_events[0].header.event_id);
        CHECK(events.damage_reports[0].source_event_id == events.effects_events[0].event_id);
        CHECK(events.effects_events[0].trigger_type == "timed_fuze");
        CHECK(events.effects_events[0].outcome_state == "fuze_no_detonation");
        CHECK(events.effects_events[0].detonation_time_s == doctest::Approx(0.0));
        CHECK(events.damage_reports[0].hp_delta == 0.0);
        CHECK(events.warhead_mechanism_events.empty());
        CHECK(events.spatial_coverage_events.empty());
        CHECK(events.component_load_events.empty());
        CHECK(events.effects_events[0].component_mechanism_load_rows.empty());
        CHECK(fixture.target.get<Health>()->current_hp == 100.0);
        CHECK(fixture.effects->calls == 0);
    }
}
