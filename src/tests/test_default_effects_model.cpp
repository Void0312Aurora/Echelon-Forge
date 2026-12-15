#include "core/engine/simulation_kernel.h"

#include <doctest/doctest.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <limits>
#include <string>
#include <utility>

#include "components/combat/health.h"
#include "components/combat/scoring.h"
#include "components/domains/air/combat/damage_air.h"
#include "components/domains/ground/combat/damage_ground.h"
#include "core/engine/native_world_state_codec.h"
#include "core/interfaces/effects_model.h"

namespace {

constexpr const char *kDatabasePath = "examples/config/database";

std::string resolve_database_path() {
    const std::filesystem::path source_relative{kDatabasePath};
    if (std::filesystem::exists(source_relative)) {
        return source_relative.string();
    }
    const std::filesystem::path build_relative = std::filesystem::path{".."} / source_relative;
    if (std::filesystem::exists(build_relative)) {
        return build_relative.string();
    }
    return source_relative.string();
}

WarheadProfile make_profiled_warhead(const std::string &family) {
    WarheadProfile profile{};
    profile.family = family;
    profile.mass_kg = 12.0;
    profile.lethal_radius_m = 35.0;
    profile.damage_scalar = family == "continuous_rod" ? 160.0 : 90.0;
    profile.synthetic = true;
    profile.damage_scalar_synthetic = true;
    profile.provenance = "test_default_effects_model";
    return profile;
}

std::pair<flecs::entity, flecs::entity> spawn_structured_f16_pair(SimulationKernel &kernel) {
    auto attacker = kernel.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0, 5000.0, 0.0, 0.0, 0.0,
                                      0.0, 250.0, 0.0);
    auto target = kernel.spawn_unit(Side::Red, "F-16C_Block50", 0.0, 500.0, 5000.0, 180.0, 0.0, 0.0,
                                    0.0, -250.0, 0.0);
    return {attacker, target};
}

RecentEngagementEvents run_profiled_hit(const std::string &family) {
    SimulationKernel kernel;
    kernel.reset(20260620);
    REQUIRE(kernel.load_database(resolve_database_path()));

    auto [attacker, target] = spawn_structured_f16_pair(kernel);
    REQUIRE(attacker.is_valid());
    REQUIRE(target.is_valid());

    const WarheadProfile profile = make_profiled_warhead(family);
    CHECK(kernel.debug_apply_profiled_local_proximity_hit_with_velocity(
        static_cast<std::uint64_t>(attacker.id()), static_cast<std::uint64_t>(target.id()), -0.8,
        4.1, -0.985, profile, 900.0, -250.0, 0.0));

    return kernel.export_recent_engagement_events();
}

struct SeverityHit {
    EffectsResult effects;
    double system_damage = 0.0;
    double hp = 0.0;
    PlatformDamageState platform;
    double structural_integrity = 1.0;
};

// Exercise the production model, not a copy of its scalar helper. The same
// hitbox, profile, initial state and RNG seed isolate damage-scalar sensitivity
// within each domain. This is an engineering fixture, not weapon calibration.
// Match reset's unsigned-int seed domain; Missile::rng_state widens the same fixture seed.
SeverityHit run_severity_hit(UnitType domain, double damage, unsigned int seed = 412,
                             bool authoritative_evidence = false) {
    SimulationKernel kernel;
    kernel.reset(seed);
    auto lease = kernel.acquire_world_lease();
    auto &world = lease.world();
    const auto ground_component = world.component<GroundPlatformDamageState>().id();
    auto model = make_default_effects_model(ground_component);
    auto attacker = world.entity().set<Score>({});
    SystemHealth target_health{};
    target_health.set_system_health("severity_probe", 1.0);
    auto target = world.entity()
                      .set<KeyEntity>({domain})
                      .set<Transform>({0.0, 0.0, 0.0, 0.0, 0.0, 0.0})
                      .set<Health>({10000.0, 10000.0})
                      .set<PlatformDamageState>({})
                      .set<SystemHealth>(target_health);
    Hitbox box{};
    box.id = 1;
    box.dim_l = box.dim_w = box.dim_h = 2.0;
    // Reduce local air coupling to keep the observed system effect below its
    // independent per-hit bound, even at very large base severity.
    box.armor_mm = 100.0;
    box.protected_systems = {"severity_probe"};
    if (authoritative_evidence) {
        DamageComponent component{};
        component.name = "probe_component";
        component.system = "severity_probe";
        component.dim_l = component.dim_w = component.dim_h = 2.0;
        component.armor_mm = 100.0;
        component.threshold_scale = 0.5;
        box.components.push_back(component);
        target.set<ComponentDamageState>({});
    }
    target.set<HitboxConfig>({{box}});
    if (domain == UnitType::Aircraft) {
        target.set<AircraftDamageState>({});
    } else if (domain == UnitType::Ground) {
        target.set<GroundPlatformDamageState>({});
    }
    if (authoritative_evidence) {
        AircraftVulnerabilityProfile vulnerability{};
        vulnerability.synthetic = false;
        vulnerability.calibrated = true;
        vulnerability.evidence_dataset_valid = true;
        vulnerability.effect_scale_authority = true;
        vulnerability.component_failure_probability_authority = true;
        vulnerability.evidence_dataset_ref = "test_fixture_only_not_physical_calibration";
        vulnerability.calibration_status = "calibrated";
        // Deliberately disagree with the row to catch bypass of its authority.
        vulnerability.fragmentation_scale = 1.5;
        AircraftVulnerabilityEvidenceRow row{};
        row.row_id = "issue412_authority_fixture";
        row.weapon_family = "blast_fragmentation";
        row.aspect_bucket = "nose";
        row.closure_bucket = "medium";
        row.miss_distance_bucket = "direct_hit";
        row.effect_scale = 0.6;
        row.has_component_failure_probability = true;
        row.component_failure_probability = 0.23;
        vulnerability.evidence_rows.push_back(row);
        target.set<AircraftVulnerabilityProfile>(vulnerability);
    }

    Missile missile{};
    missile.attacker_id = attacker.id();
    missile.damage = damage;
    missile.rng_state = seed;
    missile.set_warhead_profile_override(make_profiled_warhead("blast_fragmentation"));
    auto missile_entity = world.entity().set<Transform>({0.0, 0.0, 0.0, 0.0, 0.0, 0.0});
    SeverityHit hit{};
    hit.effects = model->on_proximity_hit(world, missile_entity, missile, target);
    REQUIRE(target.is_alive());
    hit.system_damage = 1.0 - target.get<SystemHealth>()->get_system_health("severity_probe", 0.0);
    hit.hp = target.get<Health>()->current_hp;
    hit.platform = *target.get<PlatformDamageState>();
    if (domain == UnitType::Aircraft) {
        hit.structural_integrity = target.get<AircraftDamageState>()->structural_integrity;
    } else if (domain == UnitType::Ground) {
        hit.structural_integrity = target.get<GroundPlatformDamageState>()->structural_integrity;
    }
    return hit;
}

void check_bounded_severity_hit(const SeverityHit &hit) {
    for (const double value :
         {hit.system_damage, hit.structural_integrity, hit.platform.mission_capability,
          hit.platform.mobility_capability, hit.platform.sensor_capability,
          hit.platform.survivability_margin, hit.platform.fire_severity,
          hit.platform.flooding_severity, hit.platform.ongoing_hull_breach}) {
        CHECK(std::isfinite(value));
        CHECK(value >= 0.0);
        CHECK(value <= 1.0);
    }
}

} // namespace

TEST_SUITE("default_effects_model") {

    TEST_CASE("warhead severity distinguishes light heavy SAM and heavy scalar in each domain") {
        // 300 is the authored HHQ-9B engineering damage scalar; 120 and 800
        // reproduce #412. Holding mass/family fixed avoids confounding the base
        // fallback with the existing air-only mechanism-load machinery.
        for (const auto domain :
             {UnitType::Aircraft, UnitType::Ground, UnitType::Ship, UnitType::Submarine}) {
            for (const unsigned int seed : {412U, 20260620U}) {
                CAPTURE(static_cast<int>(domain));
                CAPTURE(seed);
                const auto light = run_severity_hit(domain, 120.0, seed);
                const auto heavy_sam = run_severity_hit(domain, 300.0, seed);
                const auto heavy = run_severity_hit(domain, 800.0, seed);
                CHECK(light.system_damage < heavy_sam.system_damage);
                CHECK(heavy_sam.system_damage < heavy.system_damage);
                const auto replay = run_severity_hit(domain, 800.0, seed);
                CHECK(heavy.system_damage == replay.system_damage);
                CHECK(heavy.effects.component_failure_sample ==
                      replay.effects.component_failure_sample);
                for (const auto *hit : {&light, &heavy_sam, &heavy}) {
                    REQUIRE(hit->effects.direct_hitbox_intersection);
                    check_bounded_severity_hit(*hit);
                    if (domain == UnitType::Aircraft || domain == UnitType::Ground) {
                        CHECK(hit->hp == 10000.0);
                    }
                    if (domain != UnitType::Aircraft) {
                        CHECK(hit->effects.component_hit_count == 0);
                        CHECK(hit->effects.component_response_rows.empty());
                        CHECK(hit->effects.mechanism_fragment_energy_j == 0.0);
                        CHECK(hit->effects.mechanism_blast_overpressure_kpa == 0.0);
                    }
                }
            }
        }
    }

    TEST_CASE("warhead severity preserves low range and joins its tail with continuous slope") {
        // Non-air direct system damage exposes base severity without air scales.
        for (const double damage : {-100.0, 0.0, 1.0, 27.0, 60.0, 90.0, 117.0}) {
            CAPTURE(damage);
            const auto hit = run_severity_hit(UnitType::Ground, damage);
            CHECK(hit.system_damage == doctest::Approx(std::clamp(damage / 180.0, 0.15, 0.65)));
        }
        constexpr double epsilon = 1.0e-3;
        const double below = run_severity_hit(UnitType::Ground, 117.0 - epsilon).system_damage;
        const double join = run_severity_hit(UnitType::Ground, 117.0).system_damage;
        const double above = run_severity_hit(UnitType::Ground, 117.0 + epsilon).system_damage;
        CHECK(join == doctest::Approx(0.65));
        CHECK(below < join);
        CHECK(join < above);
        CHECK((join - below) / epsilon == doctest::Approx(1.0 / 180.0));
        CHECK((above - join) / epsilon == doctest::Approx(1.0 / 180.0).epsilon(2.0e-5));
        // Reference points specify the transparent rational engineering tail.
        CHECK(run_severity_hit(UnitType::Ground, 120.0).system_damage ==
              doctest::Approx(0.6659090909090909));
        CHECK(run_severity_hit(UnitType::Ground, 300.0).system_damage ==
              doctest::Approx(0.9103658536585366));
        CHECK(run_severity_hit(UnitType::Ground, 800.0).system_damage ==
              doctest::Approx(0.95)); // Existing per-hit system bound, not a base cap.
        const auto heavy_ship_hit = run_severity_hit(UnitType::Ship, 800.0);
        // The shared survivability consequence still sees the uncapped base,
        // even when the separate system-health damage has reached 0.95.
        CHECK((1.0 - heavy_ship_hit.platform.survivability_margin - 0.08) / 0.08 ==
              doctest::Approx(0.9704423592493298));
    }

    TEST_CASE("warhead severity keeps zero negative and extreme inputs finite and bounded") {
        for (const auto domain : {UnitType::Aircraft, UnitType::Ground}) {
            for (const double damage :
                 {0.0, -1.0, std::numeric_limits<double>::lowest(),
                  std::numeric_limits<double>::max(), -std::numeric_limits<double>::infinity(),
                  std::numeric_limits<double>::infinity(),
                  std::numeric_limits<double>::quiet_NaN()}) {
                CAPTURE(static_cast<int>(domain));
                CAPTURE(damage);
                const auto hit = run_severity_hit(domain, damage);
                check_bounded_severity_hit(hit);
                CHECK(hit.hp == 10000.0);
                if (std::isnan(damage) || damage <= 0.0) {
                    CHECK(hit.system_damage ==
                          doctest::Approx(run_severity_hit(domain, 0.0).system_damage));
                }
            }
        }
    }

    TEST_CASE("warhead severity leaves vulnerability evidence authority in the air route") {
        for (const double damage : {120.0, 300.0, 800.0}) {
            const auto air = run_severity_hit(UnitType::Aircraft, damage, 412, true);
            CHECK(air.effects.vulnerability_effect_scale_source == "vulnerability_evidence_row");
            CHECK(air.effects.vulnerability_effect_scale_evidence_row_id ==
                  "issue412_authority_fixture");
            CHECK(air.effects.vulnerability_effect_scale == doctest::Approx(0.6));
            REQUIRE(air.effects.component_response_rows.size() == 1);
            const auto &response = air.effects.component_response_rows.front();
            CHECK(response.failure_probability_authority);
            CHECK(response.failure_probability_source == "vulnerability_evidence_row");
            CHECK(response.failure_probability == doctest::Approx(0.23));
            check_bounded_severity_hit(air);
            const auto ground = run_severity_hit(UnitType::Ground, damage, 412, true);
            CHECK_FALSE(ground.effects.vulnerability_profile_present);
            CHECK(ground.effects.component_response_rows.empty());
            CHECK(ground.effects.mechanism_fragment_energy_j == 0.0);
        }
    }

    TEST_CASE("warhead severity does not replace legacy health subtraction or kill scoring") {
        SimulationKernel kernel;
        auto lease = kernel.acquire_world_lease();
        auto &world = lease.world();
        auto model = make_default_effects_model(world.component<GroundPlatformDamageState>().id());
        auto attacker = world.entity().set<Score>({});
        auto missile_entity = world.entity();
        for (const double damage : {0.0, 120.0, 300.0, 800.0}) {
            auto target = world.entity().set<Health>({1000.0, 1000.0});
            Missile missile{};
            missile.attacker_id = attacker.id();
            missile.damage = damage;
            model->on_proximity_hit(world, missile_entity, missile, target);
            REQUIRE(target.is_alive());
            CHECK(target.get<Health>()->current_hp == 1000.0 - damage);
        }
        auto target = world.entity().set<Health>({100.0, 100.0});
        Missile missile{};
        missile.attacker_id = attacker.id();
        missile.damage = 120.0;
        model->on_proximity_hit(world, missile_entity, missile, target);
        CHECK_FALSE(target.is_alive());
        CHECK(attacker.get<Score>()->hits_landed == 5);
        CHECK(attacker.get<Score>()->kills_confirmed == 1);
        CHECK(attacker.get<Score>()->total_reward == doctest::Approx(2340.0));
    }

    TEST_CASE("profiled proximity hit fails closed for invalid entities") {
        SimulationKernel kernel;
        kernel.reset(20260620);
        REQUIRE(kernel.load_database(resolve_database_path()));

        auto [attacker, target] = spawn_structured_f16_pair(kernel);
        REQUIRE(attacker.is_valid());
        REQUIRE(target.is_valid());

        const WarheadProfile profile = make_profiled_warhead("continuous_rod");
        CHECK_FALSE(kernel.debug_apply_profiled_local_proximity_hit(
            0, static_cast<std::uint64_t>(target.id()), -0.8, 4.1, -0.985, profile));
        CHECK_FALSE(kernel.debug_apply_profiled_local_proximity_hit(
            static_cast<std::uint64_t>(attacker.id()), 0, -0.8, 4.1, -0.985, profile));

        const RecentEngagementEvents events = kernel.export_recent_engagement_events();
        CHECK(events.effects_events.empty());
        CHECK(events.warhead_mechanism_events.empty());
        CHECK(events.component_load_events.empty());
    }

    TEST_CASE("continuous rod profile emits rod mechanism facts through default effects") {
        const RecentEngagementEvents events = run_profiled_hit("continuous_rod");
        REQUIRE(events.effects_events.size() == 1);
        REQUIRE(events.warhead_mechanism_events.size() == 1);
        REQUIRE(!events.component_load_events.empty());

        const EffectsEvent &effects = events.effects_events.front();
        const WarheadMechanismEvent &warhead = events.warhead_mechanism_events.front();

        CHECK(effects.trigger_type == "debug_profiled_local_proximity_hit");
        CHECK(effects.effect_family == "continuous_rod");
        CHECK(effects.mechanism_rod_cut_margin > 0.0);
        CHECK(effects.component_primary_mechanism_rod_cut_margin > 0.0);
        CHECK(warhead.header.stage == "warhead_mechanism");
        CHECK(warhead.header.status == "applied");
        CHECK(warhead.header.parent_event_id == effects.event_id);
        CHECK(warhead.header.chain_id == effects.event_id);
        CHECK(warhead.mechanism_family == effects.effect_family);
        CHECK(warhead.rod_cut_margin == doctest::Approx(effects.mechanism_rod_cut_margin));

        REQUIRE(events.component_load_events.size() ==
                effects.component_mechanism_load_rows.size());
        bool saw_positive_rod_load = false;
        bool saw_primary_load = false;
        for (std::size_t index = 0; index < events.component_load_events.size(); ++index) {
            const ComponentLoadEvent &load = events.component_load_events[index];
            const ComponentMechanismLoadRow &row = effects.component_mechanism_load_rows[index];
            CHECK(load.header.stage == "component_load");
            CHECK(load.header.parent_event_id == effects.event_id);
            CHECK(load.header.chain_id == effects.event_id);
            CHECK(load.component_name == row.component_name);
            CHECK(load.component_system == row.component_system);
            CHECK(load.rod_cut_margin == doctest::Approx(row.mechanism_rod_cut_margin));
            const bool known_load_source = load.load_source == "direct_component_hit" ||
                                           load.load_source == "spatial_component_projection";
            CHECK(known_load_source);
            saw_positive_rod_load = saw_positive_rod_load || load.rod_cut_margin > 0.0;
            saw_primary_load =
                saw_primary_load || (load.component_name == effects.component_primary_name &&
                                     load.component_system == effects.component_primary_system);
        }
        CHECK(saw_positive_rod_load);
        CHECK(saw_primary_load);
    }

    TEST_CASE("blast fragmentation profile does not synthesize rod mechanism facts") {
        const RecentEngagementEvents events = run_profiled_hit("blast_fragmentation");
        REQUIRE(events.effects_events.size() == 1);
        REQUIRE(events.warhead_mechanism_events.size() == 1);

        const EffectsEvent &effects = events.effects_events.front();
        const WarheadMechanismEvent &warhead = events.warhead_mechanism_events.front();

        CHECK(effects.effect_family == "blast_fragmentation");
        CHECK(effects.mechanism_rod_cut_margin == doctest::Approx(0.0));
        CHECK(effects.component_primary_mechanism_rod_cut_margin == doctest::Approx(0.0));
        CHECK(warhead.rod_cut_margin == doctest::Approx(0.0));
        for (const ComponentLoadEvent &load : events.component_load_events) {
            CHECK(load.rod_cut_margin == doctest::Approx(0.0));
        }
        for (const ComponentMechanismLoadRow &row : effects.component_mechanism_load_rows) {
            CHECK(row.mechanism_rod_cut_margin == doctest::Approx(0.0));
        }
    }

    TEST_CASE(
        "spawned entities share immutable HitboxConfigRef and AircraftVulnerabilityProfileRef "
        "handles with copy-on-write inline override") {
        SimulationKernel kernel;
        REQUIRE(kernel.load_database(resolve_database_path()));
        kernel.reset(42);

        const auto f16_a_handle = kernel.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0, 3000.0,
                                                    90.0, 0.0, 0.0, 200.0, 0.0, 0.0);
        const auto f16_b_handle = kernel.spawn_unit(Side::Blue, "F-16C_Block50", 500.0, 0.0, 3000.0,
                                                    90.0, 0.0, 0.0, 200.0, 0.0, 0.0);
        REQUIRE(f16_a_handle.is_valid());
        REQUIRE(f16_b_handle.is_valid());

        {
            auto lease = kernel.acquire_world_lease();
            auto f16_a = lease.world().entity(f16_a_handle.id());
            auto f16_b = lease.world().entity(f16_b_handle.id());

            // Catalog-spawned entities carry shared handles rather than inline deep copies.
            CHECK(f16_a.get<HitboxConfig>() == nullptr);
            CHECK(f16_b.get<HitboxConfig>() == nullptr);
            REQUIRE(f16_a.get<HitboxConfigRef>() != nullptr);
            REQUIRE(f16_b.get<HitboxConfigRef>() != nullptr);
            CHECK(resolve_hitbox_config(f16_a) == resolve_hitbox_config(f16_b));
            CHECK(resolve_hitbox_config(f16_a) != nullptr);

            const auto *vuln_a = resolve_aircraft_vulnerability_profile(f16_a);
            REQUIRE(vuln_a != nullptr);
            CHECK(f16_a.get<AircraftVulnerabilityProfile>() == nullptr);
            CHECK(f16_b.get<AircraftVulnerabilityProfile>() == nullptr);
            CHECK(vuln_a == resolve_aircraft_vulnerability_profile(f16_b));

            // Per-entity inline override supersedes only the overridden entity.
            HitboxConfig custom_box = *resolve_hitbox_config(f16_a);
            REQUIRE_FALSE(custom_box.hitboxes.empty());
            custom_box.hitboxes[0].armor_mm = 777.0;
            custom_box.structural_topology_profile = "custom_override_profile";
            f16_a.set<HitboxConfig>(custom_box);
            CHECK(resolve_hitbox_config(f16_a)->structural_topology_profile ==
                  "custom_override_profile");
            CHECK(resolve_hitbox_config(f16_a)->hitboxes[0].armor_mm == doctest::Approx(777.0));
            CHECK(resolve_hitbox_config(f16_b)->structural_topology_profile !=
                  "custom_override_profile");
            CHECK(resolve_hitbox_config(f16_b)->hitboxes[0].armor_mm != doctest::Approx(777.0));
        }

        // Snapshot/restore round-trip serializes catalog-ref.v1 identities (without duplicating
        // hitbox/provenance payloads per entity) and rebinds restored entities to the target
        // factory's shared immutable definitions.
        const std::string snapshot = runtime::contracts::serialize_native_world_state(kernel);
        REQUIRE_FALSE(snapshot.empty());
        const auto snapshot_json = nlohmann::json::parse(snapshot);
        int catalog_hitbox_refs = 0;
        int catalog_vuln_refs = 0;
        for (const auto &res : snapshot_json.at("results")) {
            const auto &comps = res.at("components");
            if (comps.contains("HitboxConfigRef")) {
                const auto &href = comps.at("HitboxConfigRef");
                CHECK(href.at("schema") == "catalog-ref.v1");
                CHECK(href.at("unit_name") == "F-16C_Block50");
                REQUIRE(href.contains("content_sha256"));
                CHECK(href.at("content_sha256").get<std::string>().size() == 64);
                CHECK_FALSE(href.contains("hitboxes"));
                ++catalog_hitbox_refs;
            }
            if (comps.contains("AircraftVulnerabilityProfileRef")) {
                const auto &vref = comps.at("AircraftVulnerabilityProfileRef");
                CHECK(vref.at("schema") == "catalog-ref.v1");
                CHECK(vref.at("unit_name") == "F-16C_Block50");
                REQUIRE(vref.contains("content_sha256"));
                CHECK(vref.at("content_sha256").get<std::string>().size() == 64);
                CHECK_FALSE(vref.contains("provenance"));
                ++catalog_vuln_refs;
            }
        }
        CHECK(catalog_hitbox_refs == 2);
        CHECK(catalog_vuln_refs == 2);

        SimulationKernel restored;
        restored.reset(428);
        REQUIRE(restored.load_database(resolve_database_path()));
        const std::vector<std::uint8_t> bytes(snapshot.begin(), snapshot.end());
        REQUIRE(runtime::contracts::restore_native_world_state(restored, bytes));

        // Spawn a fresh F-16 on the restored kernel and verify restored entities share the
        // EXACT same catalog-owned pointers as the freshly spawned unit.
        const auto fresh_c = restored.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 2000.0, 5000.0,
                                                 0.0, 0.0, 0.0, 0.0, 220.0, 0.0);
        REQUIRE(fresh_c.is_valid());
        {
            auto lease = restored.acquire_world_lease();
            const auto fresh_e = lease.world().entity(fresh_c.id());
            const auto *fresh_hb = resolve_hitbox_config(fresh_e);
            const auto *fresh_vuln = resolve_aircraft_vulnerability_profile(fresh_e);
            REQUIRE(fresh_hb != nullptr);
            REQUIRE(fresh_vuln != nullptr);

            int shared_hb_matches = 0;
            int shared_vuln_matches = 0;
            int override_hb_matches = 0;
            lease.world().each([&](flecs::entity e, const HitboxConfigRef &href) {
                if (e.id() == fresh_c.id()) {
                    return;
                }
                CHECK(href.catalog_unit_name == "F-16C_Block50");
                CHECK(href.config.get() == fresh_hb);
                if (const auto *inline_hb = e.get<HitboxConfig>()) {
                    REQUIRE_FALSE(inline_hb->hitboxes.empty());
                    CHECK(inline_hb->hitboxes[0].armor_mm == doctest::Approx(777.0));
                    CHECK(fresh_hb->hitboxes[0].armor_mm != doctest::Approx(777.0));
                    ++override_hb_matches;
                } else {
                    CHECK(resolve_hitbox_config(e) == fresh_hb);
                    ++shared_hb_matches;
                }
                CHECK(resolve_aircraft_vulnerability_profile(e) == fresh_vuln);
                ++shared_vuln_matches;
            });
            CHECK(shared_hb_matches == 1);
            CHECK(override_hb_matches == 1);
            CHECK(shared_vuln_matches == 2);
        }

        // Fail closed when a catalog-ref.v1 names a missing catalog unit.
        auto bad_json = snapshot_json;
        for (auto &res : bad_json.at("results")) {
            auto &comps = res.at("components");
            if (comps.contains("HitboxConfigRef")) {
                comps.at("HitboxConfigRef").at("unit_name") = "Missing_Catalog_Unit";
                break;
            }
        }
        const std::string bad_dump = bad_json.dump();
        const std::vector<std::uint8_t> bad_bytes(bad_dump.begin(), bad_dump.end());
        CHECK_FALSE(runtime::contracts::restore_native_world_state(restored, bad_bytes));

        // Fail closed when catalog-ref.v1 omits or tampers content_sha256.
        {
            auto tampered_digest_json = snapshot_json;
            for (auto &res : tampered_digest_json.at("results")) {
                auto &comps = res.at("components");
                if (comps.contains("HitboxConfigRef")) {
                    std::string digest = comps.at("HitboxConfigRef").at("content_sha256");
                    digest[0] = (digest[0] == 'a') ? 'b' : 'a';
                    comps.at("HitboxConfigRef").at("content_sha256") = digest;
                    break;
                }
            }
            const std::string td_str = tampered_digest_json.dump();
            const std::vector<std::uint8_t> td_bytes(td_str.begin(), td_str.end());
            CHECK_FALSE(runtime::contracts::restore_native_world_state(restored, td_bytes));

            auto missing_digest_json = snapshot_json;
            for (auto &res : missing_digest_json.at("results")) {
                auto &comps = res.at("components");
                if (comps.contains("HitboxConfigRef")) {
                    comps.at("HitboxConfigRef").erase("content_sha256");
                    break;
                }
            }
            const std::string md_str = missing_digest_json.dump();
            const std::vector<std::uint8_t> md_bytes(md_str.begin(), md_str.end());
            CHECK_FALSE(runtime::contracts::restore_native_world_state(restored, md_bytes));
        }

        // Same-name, different-content catalog definitions MUST be rejected before mutating target
        // world state (R2-03).
        {
            const auto f16_source_path =
                std::filesystem::path(resolve_database_path()) / "aircraft/units/f16c_block50.json";
            nlohmann::json f16_base_doc;
            {
                std::ifstream in(f16_source_path);
                REQUIRE(in.good());
                in >> f16_base_doc;
            }
            const auto tmp_dir =
                std::filesystem::temp_directory_path() / "ef_catalog_ref_content_identity_r2_test";
            std::filesystem::create_directories(tmp_dir);

            auto verify_mismatch_rejected_atomically = [&](const nlohmann::json &mutated_doc,
                                                           const std::string &filename) {
                const auto override_file = tmp_dir / filename;
                {
                    std::ofstream out(override_file);
                    out << mutated_doc;
                }
                SimulationKernel target;
                target.reset(429);
                REQUIRE(target.load_database(resolve_database_path()));
                std::string load_error;
                REQUIRE(target.load_unit_definitions(override_file.string(), &load_error));
                const auto sentinel = target.spawn_unit(Side::Blue, "F-16C_Block50", 1234.0, 567.0,
                                                        4000.0, 0.0, 0.0, 0.0, 0.0, 200.0, 0.0);
                REQUIRE(sentinel.is_valid());
                const std::uint64_t sentinel_id = sentinel.id();

                CHECK_FALSE(runtime::contracts::restore_native_world_state(target, bytes));

                // Pre-existing target state must remain completely untouched after rejection.
                auto lease = target.acquire_world_lease();
                const auto sentinel_entity = lease.world().entity(sentinel_id);
                REQUIRE(sentinel_entity.is_alive());
                const auto *tr = sentinel_entity.get<Transform>();
                REQUIRE(tr != nullptr);
                CHECK(tr->x == doctest::Approx(1234.0));
                CHECK(tr->y == doctest::Approx(567.0));
                int f16_count = 0;
                lease.world().each([&](flecs::entity, const HitboxConfigRef &) { ++f16_count; });
                CHECK(f16_count == 1);
            };

            // Case 1: Same unit_name ("F-16C_Block50") with modified hitbox armor.
            auto modified_hitbox_doc = f16_base_doc;
            modified_hitbox_doc.at("damage_model").at("hitboxes").at(0).at("armor") = 99.0;
            verify_mismatch_rejected_atomically(modified_hitbox_doc, "f16_modified_hitbox.json");

            // Case 2: Same unit_name ("F-16C_Block50") with modified vulnerability profile.
            auto modified_vuln_doc = f16_base_doc;
            modified_vuln_doc.at("damage_model").at("vulnerability").at("blast_scale") = 2.5;
            verify_mismatch_rejected_atomically(modified_vuln_doc, "f16_modified_vuln.json");

            std::filesystem::remove_all(tmp_dir);
        }
    }

    TEST_CASE("WarheadProfileRef and FuzeProfileRef share catalog handles across spawn, fire, "
              "snapshot/restore and fail closed on same-name different-content definitions") {
        SimulationKernel source;
        source.reset(4271);
        REQUIRE(source.load_database(resolve_database_path()));

        const auto m_a = source.spawn_unit(Side::Blue, "AIM-120C-7", 0.0, 0.0, 5000.0, 0.0, 0.0,
                                           0.0, 0.0, 600.0, 0.0);
        const auto m_b = source.spawn_unit(Side::Blue, "AIM-120C-7", 500.0, 0.0, 5000.0, 0.0, 0.0,
                                           0.0, 0.0, 600.0, 0.0);
        REQUIRE(m_a.is_valid());
        REQUIRE(m_b.is_valid());

        // Spawned missiles of the same weapon type share the exact immutable catalog instances.
        const WarheadProfile *source_warhead_ptr = nullptr;
        const FuzeProfile *source_fuze_ptr = nullptr;
        {
            auto lease = source.acquire_world_lease();
            const auto *ma = lease.world().entity(m_a.id()).get<Missile>();
            const auto *mb = lease.world().entity(m_b.id()).get<Missile>();
            REQUIRE(ma != nullptr);
            REQUIRE(mb != nullptr);
            CHECK(ma->warhead_profile_ref.catalog_unit_name == "AIM-120C-7");
            CHECK(mb->warhead_profile_ref.catalog_unit_name == "AIM-120C-7");
            CHECK(ma->fuze_profile_ref.catalog_unit_name == "AIM-120C-7");
            CHECK(mb->fuze_profile_ref.catalog_unit_name == "AIM-120C-7");
            REQUIRE(ma->warhead_profile_ref.profile != nullptr);
            REQUIRE(ma->fuze_profile_ref.profile != nullptr);
            CHECK(ma->warhead_profile_ref.profile.get() == mb->warhead_profile_ref.profile.get());
            CHECK(ma->fuze_profile_ref.profile.get() == mb->fuze_profile_ref.profile.get());
            CHECK(ma->warhead_profile().damage_scalar == doctest::Approx(180.0));
            CHECK(ma->fuze_profile().reliability == doctest::Approx(0.94));
            source_warhead_ptr = ma->warhead_profile_ref.profile.get();
            source_fuze_ptr = ma->fuze_profile_ref.profile.get();

            // Apply explicit per-entity override on m_b without mutating m_a or catalog.
            auto *mb_mut = lease.world().entity(m_b.id()).get_mut<Missile>();
            REQUIRE(mb_mut != nullptr);
            WarheadProfile custom_wh = mb_mut->warhead_profile();
            custom_wh.damage_scalar = 321.5;
            mb_mut->set_warhead_profile_override(std::move(custom_wh));
            CHECK(mb_mut->warhead_profile_ref.catalog_unit_name.empty());
            CHECK(mb_mut->warhead_profile().damage_scalar == doctest::Approx(321.5));
            CHECK(ma->warhead_profile_ref.profile.get() == source_warhead_ptr);
            CHECK(ma->fuze_profile_ref.profile.get() == source_fuze_ptr);
            CHECK(ma->warhead_profile().damage_scalar == doctest::Approx(180.0));
        }

        // Snapshot emits missile-runtime.v6 with compact catalog-ref.v1 + content_sha256 for
        // catalog-backed handles (no provenance blob duplication) and inline-override.v1 for m_b.
        const std::string snapshot_str = runtime::contracts::serialize_native_world_state(source);
        const auto snapshot_json = nlohmann::json::parse(snapshot_str);
        int catalog_wh_refs = 0;
        int override_wh_refs = 0;
        int catalog_fz_refs = 0;
        for (const auto &res : snapshot_json.at("results")) {
            const auto &comps = res.at("components");
            if (!comps.contains("Missile")) {
                continue;
            }
            const auto &mp = comps.at("Missile");
            CHECK(mp.at("schema") == "missile-runtime.v6");
            const auto &wh = mp.at("warhead_profile");
            if (wh.at("schema") == "catalog-ref.v1") {
                CHECK(wh.at("unit_name") == "AIM-120C-7");
                CHECK(wh.at("content_sha256").get<std::string>().size() == 64);
                CHECK_FALSE(wh.contains("provenance"));
                CHECK_FALSE(wh.contains("payload"));
                ++catalog_wh_refs;
            } else {
                CHECK(wh.at("schema") == "inline-override.v1");
                CHECK(wh.contains("payload"));
                ++override_wh_refs;
            }
            const auto &fz = mp.at("fuze_profile");
            CHECK(fz.at("schema") == "catalog-ref.v1");
            CHECK(fz.at("unit_name") == "AIM-120C-7");
            CHECK(fz.at("content_sha256").get<std::string>().size() == 64);
            CHECK_FALSE(fz.contains("provenance"));
            ++catalog_fz_refs;
        }
        CHECK(catalog_wh_refs == 1);
        CHECK(override_wh_refs == 1);
        CHECK(catalog_fz_refs == 2);

        // Restore into a fresh kernel and verify restored catalog handles share the exact pointer
        // address of newly spawned AIM-120C-7 missiles while preserving m_b's inline override.
        const std::vector<std::uint8_t> bytes(snapshot_str.begin(), snapshot_str.end());
        SimulationKernel restored;
        restored.reset(4272);
        REQUIRE(restored.load_database(resolve_database_path()));
        REQUIRE(runtime::contracts::restore_native_world_state(restored, bytes));

        const auto fresh_m = restored.spawn_unit(Side::Blue, "AIM-120C-7", 1000.0, 0.0, 5000.0, 0.0,
                                                 0.0, 0.0, 0.0, 600.0, 0.0);
        REQUIRE(fresh_m.is_valid());
        {
            auto lease = restored.acquire_world_lease();
            const auto *fresh_ptr = lease.world().entity(fresh_m.id()).get<Missile>();
            REQUIRE(fresh_ptr != nullptr);
            const WarheadProfile *fresh_wh = fresh_ptr->warhead_profile_ref.profile.get();
            const FuzeProfile *fresh_fz = fresh_ptr->fuze_profile_ref.profile.get();
            REQUIRE(fresh_wh != nullptr);
            REQUIRE(fresh_fz != nullptr);

            int shared_wh = 0;
            int overridden_wh = 0;
            int shared_fz = 0;
            lease.world().each([&](flecs::entity e, const Missile &m) {
                if (e.id() == fresh_m.id()) {
                    return;
                }
                if (m.warhead_profile_ref.catalog_unit_name == "AIM-120C-7") {
                    CHECK(m.warhead_profile_ref.profile.get() == fresh_wh);
                    ++shared_wh;
                } else {
                    CHECK(m.warhead_profile_ref.catalog_unit_name.empty());
                    CHECK(m.warhead_profile().damage_scalar == doctest::Approx(321.5));
                    ++overridden_wh;
                }
                CHECK(m.fuze_profile_ref.catalog_unit_name == "AIM-120C-7");
                CHECK(m.fuze_profile_ref.profile.get() == fresh_fz);
                ++shared_fz;
            });
            CHECK(shared_wh == 1);
            CHECK(overridden_wh == 1);
            CHECK(shared_fz == 2);
        }

        // Verify fire_missile() weapon-release path also binds the exact same catalog pointers.
        {
            SimulationKernel combat;
            combat.reset(4274);
            REQUIRE(combat.load_database(resolve_database_path()));
            combat.set_time_step(0.05);
            const auto ref_spawn = combat.spawn_unit(Side::Blue, "AIM-120C-7", -5000.0, 0.0, 5000.0,
                                                     0.0, 0.0, 0.0, 0.0, 600.0, 0.0);
            const auto shooter = combat.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0, 4000.0,
                                                   0.0, 0.0, 0.0, 0.0, 220.0, 0.0);
            const auto target = combat.spawn_unit(Side::Red, "F-16C_Block50", 0.0, 12000.0, 4000.0,
                                                  180.0, 0.0, 0.0, 0.0, -220.0, 0.0);
            REQUIRE(ref_spawn.is_valid());
            REQUIRE(shooter.is_valid());
            REQUIRE(target.is_valid());
            combat.set_unit_ammo(shooter.id(), 2, 4);
            combat.set_weapon_cooldown(shooter.id(), 0.0, -1.0);
            MissionCommand mission{};
            mission.active = true;
            mission.authorization_to_fire = true;
            mission.assigned_target_id = target.id();
            mission.engagement_authority_holder_id = shooter.id();
            combat.set_mission_command(shooter.id(), mission);
            PilotAction pilot{};
            pilot.active = true;
            pilot.weapon_select_id = 2; // Station 2 carries AIM-120C-7 on F-16C_Block50
            combat.set_pilot_action(shooter.id(), pilot);
            for (int tick = 0; tick < 60; ++tick) {
                combat.step();
                const auto obs = combat.get_agent_observation(shooter.id());
                bool seen = false;
                for (const auto &c : obs.contacts) {
                    if (c.id == target.id()) {
                        seen = true;
                        break;
                    }
                }
                if (seen) {
                    break;
                }
            }
            const auto launched = combat.fire_missile(shooter.id(), target.id());
            REQUIRE(launched.is_valid());
            auto lease = combat.acquire_world_lease();
            const auto *spawned_m = lease.world().entity(ref_spawn.id()).get<Missile>();
            const auto *fired_m = lease.world().entity(launched.id()).get<Missile>();
            REQUIRE(spawned_m != nullptr);
            REQUIRE(fired_m != nullptr);
            CHECK(fired_m->warhead_profile_ref.catalog_unit_name == "AIM-120C-7");
            CHECK(fired_m->fuze_profile_ref.catalog_unit_name == "AIM-120C-7");
            CHECK(fired_m->warhead_profile_ref.profile.get() ==
                  spawned_m->warhead_profile_ref.profile.get());
            CHECK(fired_m->fuze_profile_ref.profile.get() ==
                  spawned_m->fuze_profile_ref.profile.get());
        }

        // Fail closed when target catalog defines the same weapon unit name ("AIM-120C-7") with
        // different warhead or fuze content; pre-existing target state must remain untouched.
        {
            const auto aim120_path =
                std::filesystem::path(resolve_database_path()) / "weapons/air_to_air/aim_120c.json";
            nlohmann::json aim120_base;
            {
                std::ifstream in(aim120_path);
                REQUIRE(in.good());
                in >> aim120_base;
            }
            const auto tmp_dir =
                std::filesystem::temp_directory_path() / "ef_weapon_ref_content_identity_test";
            std::filesystem::create_directories(tmp_dir);

            auto verify_weapon_mismatch_rejected = [&](const nlohmann::json &mutated_doc,
                                                       const std::string &filename) {
                const auto override_file = tmp_dir / filename;
                {
                    std::ofstream out(override_file);
                    out << mutated_doc;
                }
                SimulationKernel target;
                target.reset(4273);
                REQUIRE(target.load_database(resolve_database_path()));
                std::string load_error;
                REQUIRE(target.load_unit_definitions(override_file.string(), &load_error));
                const auto sentinel = target.spawn_unit(Side::Blue, "AIM-120C-7", 777.0, 888.0,
                                                        5000.0, 0.0, 0.0, 0.0, 0.0, 600.0, 0.0);
                REQUIRE(sentinel.is_valid());
                const std::uint64_t sentinel_id = sentinel.id();

                CHECK_FALSE(runtime::contracts::restore_native_world_state(target, bytes));

                auto lease = target.acquire_world_lease();
                const auto sentinel_entity = lease.world().entity(sentinel_id);
                REQUIRE(sentinel_entity.is_alive());
                const auto *tr = sentinel_entity.get<Transform>();
                REQUIRE(tr != nullptr);
                CHECK(tr->x == doctest::Approx(777.0));
                CHECK(tr->y == doctest::Approx(888.0));
                int missile_count = 0;
                lease.world().each([&](flecs::entity, const Missile &) { ++missile_count; });
                CHECK(missile_count == 1);
            };

            auto modified_wh = aim120_base;
            modified_wh.at("warhead").at("damage") = 250.0;
            verify_weapon_mismatch_rejected(modified_wh, "aim120_modified_warhead.json");

            auto modified_fz = aim120_base;
            modified_fz.at("fuze").at("reliability") = 0.50;
            verify_weapon_mismatch_rejected(modified_fz, "aim120_modified_fuze.json");

            std::filesystem::remove_all(tmp_dir);
        }
    }

    TEST_CASE("SystemHealth uses single authoritative SubsystemSlot storage with dynamic-key "
              "overflow and snapshot consistency") {
        SystemHealth health{};
        health.set_system_health("engine", 0.8);
        health.set_system_health("radar", 0.65);
        health.set_system_health("sensor", 0.72);
        health.set_system_health("flight_control", 0.9);
        health.set_system_health("data_link", 0.85);
        health.set_system_health("custom_probe", 0.4);

        // Standard subsystems live exclusively in fixed enum-indexed slot_health, never duplicated
        // in dynamic_systems; radar and sensor occupy distinct slots with zero collision.
        CHECK(health.has_slot(SubsystemSlot::Engine));
        CHECK(health.has_slot(SubsystemSlot::Radar));
        CHECK(health.has_slot(SubsystemSlot::Sensor));
        CHECK(health.has_slot(SubsystemSlot::FlightControl));
        CHECK(health.has_slot(SubsystemSlot::DataLink));
        CHECK_FALSE(health.has_slot(SubsystemSlot::Weapon));
        CHECK(health.get_slot_health(SubsystemSlot::Engine) == doctest::Approx(0.8));
        CHECK(health.get_slot_health(SubsystemSlot::Radar) == doctest::Approx(0.65));
        CHECK(health.get_slot_health(SubsystemSlot::Sensor) == doctest::Approx(0.72));
        CHECK(health.get_slot_health(SubsystemSlot::FlightControl) == doctest::Approx(0.9));
        CHECK(health.get_slot_health(SubsystemSlot::DataLink) == doctest::Approx(0.85));
        CHECK(health.dynamic_systems.size() == 1);
        CHECK(health.dynamic_systems.count("engine") == 0);
        CHECK(health.dynamic_systems.count("radar") == 0);
        CHECK(health.dynamic_systems.count("sensor") == 0);
        CHECK(health.dynamic_systems.at("custom_probe") == doctest::Approx(0.4));
        CHECK(health.get_system_health("engine") == doctest::Approx(0.8));
        CHECK(health.get_system_health("custom_probe") == doctest::Approx(0.4));

        // Direct slot mutation and lowering keep dynamic_systems free of standard keys.
        CHECK(health.lower_slot_health(SubsystemSlot::Engine, 0.35) == doctest::Approx(0.35));
        CHECK(health.get_slot_health(SubsystemSlot::Engine) == doctest::Approx(0.35));
        CHECK(health.apply_slot_damage(SubsystemSlot::Radar, 0.25) == doctest::Approx(0.40));
        CHECK(health.get_slot_health(SubsystemSlot::Radar) == doctest::Approx(0.40));
        CHECK(health.get_slot_health(SubsystemSlot::Sensor) == doctest::Approx(0.72));
        CHECK(health.dynamic_systems.size() == 1);

        // Serialization boundary projection & restore preserve both standard slots and dynamic keys
        // while keeping standard subsystems strictly out of dynamic_systems.
        const auto serialized = health.to_systems_map();
        CHECK(serialized.size() == 6);
        CHECK(serialized.at("engine") == doctest::Approx(0.35));
        CHECK(serialized.at("radar") == doctest::Approx(0.40));
        CHECK(serialized.at("sensor") == doctest::Approx(0.72));
        CHECK(serialized.at("custom_probe") == doctest::Approx(0.4));
        SystemHealth restored_health{};
        restored_health.assign_from_systems_map(serialized);
        CHECK(restored_health.get_slot_health(SubsystemSlot::Engine) == doctest::Approx(0.35));
        CHECK(restored_health.get_slot_health(SubsystemSlot::Radar) == doctest::Approx(0.40));
        CHECK(restored_health.get_slot_health(SubsystemSlot::Sensor) == doctest::Approx(0.72));
        CHECK(restored_health.get_slot_health(SubsystemSlot::DataLink) == doctest::Approx(0.85));
        CHECK(restored_health.dynamic_systems.size() == 1);
        CHECK(restored_health.dynamic_systems.at("custom_probe") == doctest::Approx(0.4));

        // Runtime hit & full kernel snapshot/restore on a standard-subsystem target must mutate
        // slot_health directly with zero standard keys ever entering dynamic_systems.
        {
            SimulationKernel src_kernel;
            src_kernel.reset(42);
            REQUIRE(src_kernel.load_database(resolve_database_path()));
            const auto target_handle = src_kernel.spawn_unit(Side::Red, "F-16C_Block50", 0.0, 0.0,
                                                             5000.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
            REQUIRE(target_handle.is_valid());
            SystemHealth expected_post_hit{};
            ComponentDamageState expected_post_hit_components{};
            {
                auto lease = src_kernel.acquire_world_lease();
                auto &world = lease.world();
                const auto ground_component = world.component<GroundPlatformDamageState>().id();
                auto model = make_default_effects_model(ground_component);
                auto attacker = world.entity().set<Score>({});
                auto target_ent = world.entity(target_handle.id());
                REQUIRE(target_ent.get<SystemHealth>() != nullptr);
                CHECK(target_ent.get<SystemHealth>()->has_slot(SubsystemSlot::Fuel));
                CHECK(target_ent.get<SystemHealth>()->dynamic_systems.count("fuel") == 0);
                CHECK(target_ent.get<SystemHealth>()->dynamic_systems.count("radar") == 0);
                CHECK(target_ent.get<SystemHealth>()->dynamic_systems.count("engine") == 0);
                const auto *pre_hit_comp = target_ent.get<ComponentDamageState>();
                REQUIRE(pre_hit_comp != nullptr);
                CHECK(pre_hit_comp->subsystem_aggregates.valid);
                CHECK(!pre_hit_comp->component_integrity.empty());

                Missile missile{};
                missile.attacker_id = attacker.id();
                missile.damage = 60.0;
                missile.rng_state = 12345;
                missile.set_warhead_profile_override(make_profiled_warhead("blast_fragmentation"));
                auto missile_ent = world.entity().set<Transform>({0.0, 0.0, 5000.0, 0.0, 0.0, 0.0});
                (void)model->on_proximity_hit(world, missile_ent, missile, target_ent);
                REQUIRE(target_ent.is_alive());
                const auto *post_hit = target_ent.get<SystemHealth>();
                REQUIRE(post_hit != nullptr);
                CHECK(post_hit->dynamic_systems.count("fuel") == 0);
                CHECK(post_hit->dynamic_systems.count("radar") == 0);
                CHECK(post_hit->dynamic_systems.count("engine") == 0);
                CHECK(post_hit->dynamic_systems.count("flight_control") == 0);
                CHECK(post_hit->dynamic_systems.count("hydraulic") == 0);
                expected_post_hit = *post_hit;

                const auto *post_hit_comp = target_ent.get<ComponentDamageState>();
                REQUIRE(post_hit_comp != nullptr);
                CHECK(post_hit_comp->subsystem_aggregates.valid);
                CHECK(post_hit_comp->component_integrity.size() ==
                      pre_hit_comp->component_integrity.size());
                CHECK(post_hit_comp->structural_topology_profile ==
                      pre_hit_comp->structural_topology_profile);
                // Recomputed aggregates must match a fresh full computation bit-for-bit.
                const auto fresh_summary = compute_component_damage_aggregates(*post_hit_comp);
                for (std::size_t idx = 0; idx < kComponentDamageAggregateSlotCount; ++idx) {
                    const auto slot = static_cast<ComponentDamageAggregateSlot>(idx);
                    CHECK(post_hit_comp->subsystem_aggregates.has(slot) == fresh_summary.has(slot));
                    CHECK(post_hit_comp->subsystem_aggregates.get(slot) ==
                          doctest::Approx(fresh_summary.get(slot)));
                }
                expected_post_hit_components = *post_hit_comp;
            }
            const std::string snapshot_str =
                runtime::contracts::serialize_native_world_state(src_kernel);
            const std::vector<std::uint8_t> bytes(snapshot_str.begin(), snapshot_str.end());
            SimulationKernel dst_kernel;
            dst_kernel.reset(99);
            REQUIRE(dst_kernel.load_database(resolve_database_path()));
            REQUIRE(runtime::contracts::restore_native_world_state(dst_kernel, bytes));
            {
                auto dst_lease = dst_kernel.acquire_world_lease();
                int checked_targets = 0;
                dst_lease.world().each([&](flecs::entity, const SystemHealth &dst_h,
                                           const ComponentDamageState &dst_comp) {
                    ++checked_targets;
                    for (std::size_t idx = 0; idx < kSubsystemSlotCount; ++idx) {
                        const auto slot = static_cast<SubsystemSlot>(idx);
                        CHECK(dst_h.has_slot(slot) == expected_post_hit.has_slot(slot));
                        if (expected_post_hit.has_slot(slot)) {
                            CHECK(dst_h.get_slot_health(slot) ==
                                  doctest::Approx(expected_post_hit.get_slot_health(slot)));
                        }
                    }
                    CHECK(dst_h.dynamic_systems == expected_post_hit.dynamic_systems);
                    CHECK(dst_h.dynamic_systems.count("fuel") == 0);
                    CHECK(dst_h.dynamic_systems.count("radar") == 0);
                    CHECK(dst_h.dynamic_systems.count("engine") == 0);

                    CHECK(dst_comp.subsystem_aggregates.valid);
                    CHECK(dst_comp.structural_topology_profile ==
                          expected_post_hit_components.structural_topology_profile);
                    CHECK(dst_comp.component_integrity ==
                          expected_post_hit_components.component_integrity);
                    for (std::size_t idx = 0; idx < kComponentDamageAggregateSlotCount; ++idx) {
                        const auto slot = static_cast<ComponentDamageAggregateSlot>(idx);
                        CHECK(dst_comp.subsystem_aggregates.has(slot) ==
                              expected_post_hit_components.subsystem_aggregates.has(slot));
                        CHECK(dst_comp.subsystem_aggregates.get(slot) ==
                              doctest::Approx(
                                  expected_post_hit_components.subsystem_aggregates.get(slot)));
                    }
                });
                CHECK(checked_targets == 1);
            }
            // Stepping both kernels through AircraftDamageStateUpdate must derive identical
            // AircraftDamageState via the migrated enum-indexed aggregate slots.
            src_kernel.step();
            dst_kernel.step();
            {
                AircraftDamageState src_air{};
                AircraftDamageState dst_air{};
                {
                    auto src_lease = src_kernel.acquire_world_lease();
                    int n = 0;
                    src_lease.world().each([&](flecs::entity, const AircraftDamageState &air) {
                        src_air = air;
                        ++n;
                    });
                    CHECK(n == 1);
                }
                {
                    auto dst_lease = dst_kernel.acquire_world_lease();
                    int n = 0;
                    dst_lease.world().each([&](flecs::entity, const AircraftDamageState &air) {
                        dst_air = air;
                        ++n;
                    });
                    CHECK(n == 1);
                }
                CHECK(dst_air.structural_integrity ==
                      doctest::Approx(src_air.structural_integrity));
                CHECK(dst_air.flight_control_integrity ==
                      doctest::Approx(src_air.flight_control_integrity));
                CHECK(dst_air.roll_control_integrity ==
                      doctest::Approx(src_air.roll_control_integrity));
                CHECK(dst_air.pitch_control_integrity ==
                      doctest::Approx(src_air.pitch_control_integrity));
                CHECK(dst_air.yaw_control_integrity ==
                      doctest::Approx(src_air.yaw_control_integrity));
                CHECK(dst_air.hydraulic_integrity == doctest::Approx(src_air.hydraulic_integrity));
                CHECK(dst_air.hydraulic_pressure_availability ==
                      doctest::Approx(src_air.hydraulic_pressure_availability));
                CHECK(dst_air.propulsion_integrity ==
                      doctest::Approx(src_air.propulsion_integrity));
                CHECK(dst_air.fuel_system_integrity ==
                      doctest::Approx(src_air.fuel_system_integrity));
                CHECK(dst_air.avionics_integrity == doctest::Approx(src_air.avionics_integrity));
                CHECK(dst_air.command_navigation_integrity ==
                      doctest::Approx(src_air.command_navigation_integrity));
                CHECK(dst_air.fire_suppression_integrity ==
                      doctest::Approx(src_air.fire_suppression_integrity));
                CHECK(dst_air.crew_effectiveness == doctest::Approx(src_air.crew_effectiveness));
                CHECK(dst_air.pilot_effectiveness == doctest::Approx(src_air.pilot_effectiveness));
            }
        }

        // Production ComponentDamageState aggregate channels must preserve redundancy-group
        // availability (not raw min integrity), axis-specific control weights, and named
        // fire-suppression aggregation, and stay consistent across invalidation/recompute.
        {
            ComponentDamageState comp{};
            // Twin-engine redundancy group: one engine severely damaged (0.20), twin intact
            // (1.00), group availability = 0.60 -> propulsion aggregate must reflect 0.60, not
            // raw minimum 0.20.
            comp.component_integrity["engine_left"] = 0.20;
            comp.component_system["engine_left"] = "engine";
            comp.component_redundancy_group["engine_left"] = "propulsion_dual";
            comp.component_integrity["engine_right"] = 1.00;
            comp.component_system["engine_right"] = "engine";
            comp.component_redundancy_group["engine_right"] = "propulsion_dual";
            comp.redundancy_group_availability["propulsion_dual"] = 0.60;

            // Axis-specific control surfaces with distinct weights:
            // - left_aileron (0.40) -> roll weight 1.0 -> roll = 0.40
            // - right_elevator (0.50) -> pitch weight 0.70 -> pitch = 1 - 0.7*(0.5) = 0.65
            // - vertical_rudder (0.30) -> yaw weight 1.0 -> yaw = 0.30
            // - left_flap (0.20) -> side-specific flap: roll weight 0.55 (0.56), pitch weight
            //   0.55 (0.56) -> lowers pitch from 0.65 to 0.56, leaves roll at min(0.40, 0.56)=0.40.
            comp.component_integrity["left_aileron"] = 0.40;
            comp.component_system["left_aileron"] = "flight_control";
            comp.component_integrity["right_elevator"] = 0.50;
            comp.component_system["right_elevator"] = "flight_control";
            comp.component_integrity["vertical_rudder"] = 0.30;
            comp.component_system["vertical_rudder"] = "flight_control";
            comp.component_integrity["left_flap"] = 0.20;
            comp.component_system["left_flap"] = "flight_control";

            // Hydraulic, navigation/avionics, crew, fuel, structure, fire suppression:
            comp.component_integrity["hydraulic_pump_a"] = 0.55;
            comp.component_system["hydraulic_pump_a"] = "hydraulic";
            comp.component_integrity["nav_ins"] = 0.62;
            comp.component_system["nav_ins"] = "navigation";
            comp.component_integrity["cockpit_seat"] = 0.70;
            comp.component_system["cockpit_seat"] = "cockpit";
            comp.component_integrity["wing_tank_center"] = 0.48;
            comp.component_system["wing_tank_center"] = "fuel";
            comp.component_integrity["center_fuselage_spar"] = 0.66;
            comp.component_system["center_fuselage_spar"] = "fuselage";
            comp.has_fire_suppression_components = true;
            comp.component_integrity["engine_fire_bottle_a"] = 0.10;
            comp.component_system["engine_fire_bottle_a"] = "fire_suppression";
            comp.component_redundancy_group["engine_fire_bottle_a"] = "fire_bottle_dual";
            comp.redundancy_group_availability["fire_bottle_dual"] = 0.42;

            // Unsynced direct call must lazily recompute and cache into subsystem_aggregates.
            CHECK_FALSE(comp.subsystem_aggregates.valid);
            AircraftDamageState derived{};
            derive_aircraft_damage_from_component_state(comp, derived);
            CHECK(comp.subsystem_aggregates.valid);

            CHECK(comp.subsystem_aggregates.get(ComponentDamageAggregateSlot::Propulsion) ==
                  doctest::Approx(0.60));
            CHECK(derived.propulsion_integrity == doctest::Approx(0.60));
            CHECK(derived.flight_control_integrity == doctest::Approx(0.20));
            CHECK(derived.roll_control_integrity == doctest::Approx(0.40));
            CHECK(derived.pitch_control_integrity == doctest::Approx(0.56));
            CHECK(derived.yaw_control_integrity == doctest::Approx(0.30));
            CHECK(derived.hydraulic_integrity == doctest::Approx(0.55));
            CHECK(derived.hydraulic_pressure_availability == doctest::Approx(0.55));
            CHECK(derived.command_navigation_integrity == doctest::Approx(0.62));
            CHECK(derived.avionics_integrity == doctest::Approx(0.62));
            CHECK(derived.crew_effectiveness == doctest::Approx(0.70));
            CHECK(derived.pilot_effectiveness == doctest::Approx(0.70));
            CHECK(derived.fuel_system_integrity == doctest::Approx(0.48));
            CHECK(derived.structural_integrity == doctest::Approx(0.66));
            CHECK(derived.fire_suppression_integrity == doctest::Approx(0.42));
            CHECK(
                comp.subsystem_aggregates.has(ComponentDamageAggregateSlot::FireSuppressionNamed));
            CHECK(comp.subsystem_aggregates.get(
                      ComponentDamageAggregateSlot::FireSuppressionNamed) == doctest::Approx(0.42));

            // Mutating redundancy-group availability and invalidating must update the O(1)
            // aggregate slot and subsequent const derivation.
            comp.redundancy_group_availability["propulsion_dual"] = 0.35;
            comp.invalidate_aggregates();
            CHECK_FALSE(comp.subsystem_aggregates.valid);
            recompute_component_damage_aggregates(comp);
            CHECK(comp.subsystem_aggregates.valid);
            AircraftDamageState updated{};
            const ComponentDamageState &const_comp = comp;
            derive_aircraft_damage_from_component_state(const_comp, updated);
            CHECK(updated.propulsion_integrity == doctest::Approx(0.35));
            CHECK(updated.roll_control_integrity == doctest::Approx(0.40));
            CHECK(updated.pitch_control_integrity == doctest::Approx(0.56));
            CHECK(updated.yaw_control_integrity == doctest::Approx(0.30));

            // Named fire-suppression component (even under a non-suppression system label)
            // must populate FireSuppressionNamed without colliding with FireSuppression.
            comp.component_integrity["halon_extinguisher_bay"] = 0.33;
            comp.component_system["halon_extinguisher_bay"] = "fuselage";
            recompute_component_damage_aggregates(comp);
            CHECK(comp.subsystem_aggregates.get(ComponentDamageAggregateSlot::FireSuppression) ==
                  doctest::Approx(0.42));
            CHECK(comp.subsystem_aggregates.get(
                      ComponentDamageAggregateSlot::FireSuppressionNamed) == doctest::Approx(0.33));
        }

        CHECK(is_known_part_failure_mode("blast-deformation"));
        CHECK(is_known_part_failure_mode("structural_weakening"));
        CHECK_FALSE(is_known_part_failure_mode("unknown_mode"));
    }

} // TEST_SUITE("default_effects_model")
