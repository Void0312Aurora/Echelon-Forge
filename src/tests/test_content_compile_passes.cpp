// Focused tests for the T11 slice-3 ContentCompile passes (I55).
//
// These pin explicit unknown-top-level-key diagnostics and the non-mutating
// deferred-reference tally independently of normal loading. They also preserve
// the parser's byte/behavior parity (a file with an unrecognized top-level key
// loads to the same UnitDefinition as one without it).

#include "components/domains/air/platform/flight_dynamics_tuning.h"
#include "content/content_compile_passes.h"
#include "content/unit_definition_loader.h"
#include "components/basic/stable_identity.h"
#include "components/physics/dynamics.h"
#include "models/core/default_unit_factory.h"
#include "systems/system_contribution_registry.h"

#include <doctest/doctest.h>
#include <nlohmann/json.hpp>

#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <string>
#include <stdexcept>
#include <utility>
#include <vector>

using content_compile::ContentDiagnostic;

namespace {

std::filesystem::path make_temporary_loadout_path() {
    static std::uint64_t sequence = 0;
    return std::filesystem::temp_directory_path() /
           ("ef_loadout_" + std::to_string(++sequence) + ".json");
}

struct TemporaryLoadoutDefinitions {
    std::filesystem::path path = make_temporary_loadout_path();

    explicit TemporaryLoadoutDefinitions(const nlohmann::json &platform) {
        std::ofstream output(path);
        output << platform;
        if (!output.good()) {
            throw std::runtime_error("failed to write temporary loadout fixture");
        }
    }

    ~TemporaryLoadoutDefinitions() {
        std::error_code error;
        std::filesystem::remove(path, error);
    }
};

nlohmann::json loadout_test_platform() {
    return nlohmann::json::parse(R"json({
  "name": "Loadout_Aircraft",
  "type": "Aircraft",
  "airframe": {"empty_mass_kg": 1000.0, "max_fuel_kg": 100.0},
  "flight_model": {"max_speed": 600.0, "max_g": 9.0},
  "hardpoints": [{"station_id": 1, "type": ["Rail"], "capacity_kg": 200.0}],
  "default_loadout": {"1": "Fixture_Missile"}
})json");
}

} // namespace

TEST_SUITE("content_compile_passes") {

    TEST_CASE("native loadout admission rejects a resolved non-missile module") {
        auto platform = loadout_test_platform();
        platform["default_loadout"] = {{"1", "Fixture_Engine"}};
        const TemporaryLoadoutDefinitions fixture(platform);
        const TemporaryLoadoutDefinitions module_fixture(
            {{"name", "Fixture_Engine"}, {"type", "Engine"}, {"mil_thrust_n", 1.0}});

        DefaultUnitFactory factory;
        std::string error;
        REQUIRE(factory.load_definitions(module_fixture.path.string(), &error));
        REQUIRE(factory.load_definitions(fixture.path.string(), &error));

        const auto plan = factory.resolve_platform_spawn_plan_for_type_name("Loadout_Aircraft");
        CHECK_FALSE(plan.admitted);
        CHECK(plan.rejection_reason ==
              "platform.native_loadout_module_type_incompatible:1:Fixture_Engine");

        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        world.set<StableIdentityState>({1, 42});
        const SpawnParams params{Side::Blue, 0.0, 0.0, 1000.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0};
        CHECK_FALSE(factory.spawn(world, "Loadout_Aircraft", params).is_valid());
        CHECK(world.count<KeyEntity>() == 0);
        CHECK(world.get<StableIdentityState>()->next_serial == 1);
    }

    TEST_CASE("validate whitelist recognizes surveyed keys and rejects unknowns") {
        // Spot-checks across the 106 read keys, the present-but-unread keys, and
        // the underscore-annotation convention.
        CHECK(content_compile::is_recognized_top_level_key("type"));
        CHECK(content_compile::is_recognized_top_level_key("guidance"));
        CHECK(content_compile::is_recognized_top_level_key("max_flight_time_s"));
        CHECK(content_compile::is_recognized_top_level_key("fuse")); // dual spelling
        CHECK(content_compile::is_recognized_top_level_key("countermeasures"));
        CHECK(content_compile::is_recognized_top_level_key("ew_suite_ref")); // present-but-unread
        CHECK(
            content_compile::is_recognized_top_level_key("rcs_profile_ref")); // present-but-unread
        CHECK(content_compile::is_recognized_top_level_key("rcs"));           // present-but-unread
        CHECK(content_compile::is_recognized_top_level_key("_provenance"));   // underscore rule
        CHECK(content_compile::is_recognized_top_level_key("_real_world"));
        CHECK_FALSE(content_compile::is_recognized_top_level_key("totally_unknown_key"));
        CHECK_FALSE(content_compile::is_recognized_top_level_key("engine_reff"));
        CHECK_FALSE(content_compile::is_recognized_top_level_key(""));
    }

    TEST_CASE("validate pass flags exactly the unknown top-level key") {
        const nlohmann::json entry = {
            {"type", "Aircraft"},
            {"name", "Validate_Test_Jet"},
            {"mass_kg", 12000.0},
            {"_provenance", "annotation-should-not-warn"},
            {"ew_suite_ref", "present-but-unread-should-not-warn"},
            {"totally_unknown_key", 42},
        };
        const auto diagnostics = content_compile::validate_unit_json_entry(entry, "synthetic.json");
        REQUIRE(diagnostics.size() == 1);
        CHECK(diagnostics[0].code == "unknown_top_level_key");
        CHECK(diagnostics[0].key == "totally_unknown_key");
        CHECK(diagnostics[0].unit_name == "Validate_Test_Jet");
        CHECK(diagnostics[0].source == "synthetic.json");
        CHECK(static_cast<int>(diagnostics[0].severity) ==
              static_cast<int>(ContentDiagnostic::Severity::Warning));
    }

    TEST_CASE("validate pass is silent on a fully recognized entry") {
        const nlohmann::json entry = {
            {"type", "Aircraft"},
            {"name", "Clean_Jet"},
            {"flight_model", {{"max_speed", 600.0}}},
            {"has_command_link", true},
        };
        CHECK(content_compile::validate_unit_json_entry(entry).empty());
    }

    TEST_CASE("validate pass never throws or rejects on non-object input") {
        CHECK(content_compile::validate_unit_json_entry(nlohmann::json::array()).empty());
        CHECK(content_compile::validate_unit_json_entry(nlohmann::json(7)).empty());
        CHECK(content_compile::validate_unit_json_entry(nlohmann::json("scalar")).empty());
    }

    TEST_CASE("validate pass batches diagnostics across entries") {
        std::vector<nlohmann::json> entries = {
            {{"type", "Aircraft"}, {"name", "A"}, {"bogus_a", 1}},
            {{"type", "Ship"}, {"name", "B"}},
            {{"type", "Missile"}, {"name", "C"}, {"bogus_c1", 1}, {"bogus_c2", 2}},
        };
        const auto diagnostics = content_compile::validate_pass(entries, "batch");
        CHECK(diagnostics.size() == 3);
    }

    TEST_CASE("resolve pass is a non-mutating pass-through with a deferred tally") {
        std::vector<UnitDefinition> definitions(2);
        definitions[0].name = "Ship_A";
        definitions[0].sensor_ref = "AN/SPY-1D";
        definitions[0].default_loadout[1] = {"SM-2"};
        definitions[1].name = "Jet_B";
        definitions[1].engine_ref = "F110";
        definitions[1].sensor_refs = {"APG-68"};

        const std::vector<UnitDefinition> before = definitions;
        const auto report = content_compile::resolve_pass(definitions);

        // Pass-through: no mutation of the definitions.
        REQUIRE(definitions.size() == before.size());
        CHECK(definitions[0].name == before[0].name);
        CHECK(definitions[0].sensor_ref == before[0].sensor_ref);
        CHECK(definitions[0].default_loadout.size() == before[0].default_loadout.size());
        CHECK(definitions[1].engine_ref == before[1].engine_ref);
        CHECK(definitions[1].sensor_refs.size() == before[1].sensor_refs.size());

        // Deferred-edge tally reflects the inputs (resolution still happens later).
        CHECK(report.definitions == 2);
        CHECK(report.sensor_ref == 1);
        CHECK(report.sensor_refs == 1);
        CHECK(report.engine_ref == 1);
        CHECK(report.default_loadout == 1);
        CHECK(report.definitions_with_deferred_refs == 2);
    }

    TEST_CASE("native loadout admission rejects before entity or identity publication") {
        auto platform = loadout_test_platform();
        std::string expected;
        SUBCASE("missing hardpoint") {
            platform["default_loadout"] = {{"2", "Fixture_Missile"}};
            expected = "platform.native_loadout_hardpoint_missing:2";
        }
        SUBCASE("missing module") {
            platform["default_loadout"] = {{"1", "Missing_Missile"}};
            expected = "platform.native_loadout_module_missing:1:Missing_Missile";
        }
        SUBCASE("empty module") {
            platform["default_loadout"] = {{"1", ""}};
            expected = "platform.native_loadout_module_missing:1:";
        }
        SUBCASE("invalid loadout station") {
            platform["default_loadout"] = {{"0", "Fixture_Missile"}};
            expected = "platform.native_loadout_invalid_station";
        }
        SUBCASE("invalid hardpoint station") {
            platform["hardpoints"][0]["station_id"] = 0;
            expected = "platform.native_hardpoint_invalid_station";
        }
        SUBCASE("duplicate hardpoint station") {
            platform["hardpoints"].push_back(platform["hardpoints"][0]);
            expected = "platform.native_hardpoint_duplicate:1";
        }
        SUBCASE("deterministic first rejection follows numeric station order") {
            platform["default_loadout"] = {{"10", "Fixture_Missile"}, {"2", "Missing_Missile"}};
            expected = "platform.native_loadout_hardpoint_missing:2";
        }
        SUBCASE("loadout requires declared hardpoints") {
            platform.erase("hardpoints");
            expected = "platform.native_loadout_hardpoint_missing:1";
        }
        SUBCASE("multi-store aggregate exceeds station capacity") {
            platform["hardpoints"][0]["capacity_kg"] = 15.0;
            platform["default_loadout"]["1"] = {"Fixture_Missile", "Fixture_Missile"};
            expected = "platform.native_loadout_capacity_exceeded:1";
        }
        SUBCASE("used station requires a positive finite capacity") {
            platform["hardpoints"][0]["capacity_kg"] = 0.0;
            expected = "platform.native_hardpoint_capacity_invalid:1";
        }
        SUBCASE("used station cannot declare an empty store list") {
            platform["default_loadout"]["1"] = nlohmann::json::array();
            expected = "platform.native_loadout_stores_empty:1";
        }

        const TemporaryLoadoutDefinitions fixture(platform);
        const TemporaryLoadoutDefinitions module_fixture(
            {{"name", "Fixture_Missile"}, {"type", "Missile"}, {"mass_kg", 10.0}});

        DefaultUnitFactory factory;
        std::string error;
        REQUIRE(factory.load_definitions(module_fixture.path.string(), &error));
        REQUIRE(factory.load_definitions(fixture.path.string(), &error));
        const auto plan = factory.resolve_platform_spawn_plan_for_type_name("Loadout_Aircraft");
        CHECK_FALSE(plan.admitted);
        CHECK(plan.rejection_reason == expected);
        CHECK(plan.diagnostics_reason == expected);

        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        world.set<StableIdentityState>({1, 42});
        const auto sentinel = world.entity().set<Mass>({25.0, 0.0, 0.0});
        const auto key_count = world.count<KeyEntity>();
        const auto munition_count = world.count<Munition>();
        const auto mass_count = world.count<Mass>();
        const SpawnParams params{Side::Blue, 0.0, 0.0, 1000.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0};
        CHECK_FALSE(factory.spawn(world, "Loadout_Aircraft", params).is_valid());
        CHECK(world.count<KeyEntity>() == key_count);
        CHECK(world.count<Munition>() == munition_count);
        CHECK(world.count<Mass>() == mass_count);
        CHECK(world.get<StableIdentityState>()->next_serial == 1);
        CHECK(sentinel.get<Mass>()->empty_mass_kg == 25.0);
    }

    TEST_CASE("valid native loadout preserves stores and legacy unarmed spawn") {
        auto platform = loadout_test_platform();
        bool armed = true;
        std::size_t store_count = 1;
        SUBCASE("declared station and resolved module") {}
        SUBCASE("explicit same-station multi-store list") {
            platform["default_loadout"]["1"] = {"Fixture_Missile", "Fixture_Missile"};
            store_count = 2;
        }
        SUBCASE("legacy unarmed platform") {
            platform.erase("default_loadout");
            platform.erase("hardpoints");
            armed = false;
        }
        const TemporaryLoadoutDefinitions fixture(platform);
        const TemporaryLoadoutDefinitions module_fixture(
            {{"name", "Fixture_Missile"}, {"type", "Missile"}, {"mass_kg", 10.0}});
        DefaultUnitFactory factory;
        std::string error;
        REQUIRE(factory.load_definitions(module_fixture.path.string(), &error));
        REQUIRE(factory.load_definitions(fixture.path.string(), &error));
        CHECK(factory.resolve_platform_spawn_plan_for_type_name("Loadout_Aircraft").admitted);

        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        world.set<StableIdentityState>({1, 42});
        const SpawnParams params{Side::Blue, 0.0, 0.0, 1000.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0};
        const auto entity = factory.spawn(world, "Loadout_Aircraft", params);
        REQUIRE(entity.is_valid());
        REQUIRE(entity.get<Mass>() != nullptr);
        CHECK(entity.get<Mass>()->stores_mass_kg == (armed ? 10.0 * store_count : 0.0));
        CHECK(world.count<Munition>() == (armed ? store_count : 0));
        if (armed) {
            const auto child = entity.lookup("Loadout_Aircraft_Stn_1");
            REQUIRE(child.is_valid());
            REQUIRE(child.get<Munition>() != nullptr);
            CHECK(child.get<Munition>()->station_id == 1);
            CHECK(child.get<KeyEntity>()->type == UnitType::Missile);
            if (store_count > 1) {
                const auto second_child = entity.lookup("Loadout_Aircraft_Stn_1_Store_2");
                REQUIRE(second_child.is_valid());
                REQUIRE(second_child.get<Munition>() != nullptr);
                CHECK(second_child.get<Munition>()->station_id == 1);
                CHECK(second_child.get<KeyEntity>()->type == UnitType::Missile);
            }
        }
    }

    TEST_CASE("orchestrator loads identically with an unknown top-level key") {
        // The validate pass must never change the load result: a file carrying an
        // unrecognized top-level key loads to the same UnitDefinition as one
        // without it (parse ignores unknown keys; validate only warns; the
        // warning is discarded by the loader).
        namespace fs = std::filesystem;
        const fs::path directory = fs::temp_directory_path() / "ef_content_compile_pass_test";
        fs::remove_all(directory);
        fs::create_directories(directory);

        const std::string clean = R"json({
  "name": "Orchestrator_Parity_Jet",
  "type": "Aircraft",
  "mass_kg": 9000.0,
  "flight_model": { "max_speed": 610.0, "max_g": 9.0 },
  "has_command_link": true
})json";
        const std::string with_unknown = R"json({
  "name": "Orchestrator_Parity_Jet",
  "type": "Aircraft",
  "mass_kg": 9000.0,
  "flight_model": { "max_speed": 610.0, "max_g": 9.0 },
  "has_command_link": true,
  "totally_unknown_key": {"nested": [1, 2, 3]}
})json";

        const fs::path clean_path = directory / "clean.json";
        const fs::path unknown_path = directory / "unknown.json";
        std::ofstream(clean_path) << clean;
        std::ofstream(unknown_path) << with_unknown;

        std::vector<UnitDefinition> clean_definitions;
        std::vector<UnitDefinition> unknown_definitions;
        std::string clean_error;
        std::string unknown_error;
        REQUIRE(load_unit_definitions_json(clean_path.string(), clean_definitions, &clean_error));
        REQUIRE(
            load_unit_definitions_json(unknown_path.string(), unknown_definitions, &unknown_error));
        REQUIRE(clean_definitions.size() == 1);
        REQUIRE(unknown_definitions.size() == 1);

        const UnitDefinition &a = clean_definitions[0];
        const UnitDefinition &b = unknown_definitions[0];
        CHECK(a.name == b.name);
        CHECK(static_cast<int>(a.type) == static_cast<int>(b.type));
        CHECK(a.mass_kg == doctest::Approx(b.mass_kg));
        CHECK(a.has_flight_model == b.has_flight_model);
        CHECK(a.flight_model.max_speed == doctest::Approx(b.flight_model.max_speed));
        CHECK(a.flight_model.max_g == doctest::Approx(b.flight_model.max_g));
        CHECK(a.has_command_link == b.has_command_link);

        // The validate pass sees the unknown key and would warn (result ignored
        // by the loader); the load still succeeds and matches the clean load.
        const nlohmann::json unknown_json = nlohmann::json::parse(with_unknown);
        const auto diagnostics =
            content_compile::validate_unit_json_entry(unknown_json, "unknown.json");
        REQUIRE(diagnostics.size() == 1);
        CHECK(diagnostics[0].key == "totally_unknown_key");

        fs::remove_all(directory);
    }

    TEST_CASE("normal content loading never publishes a partially parsed array") {
        const nlohmann::json seed = {{"name", "Synthetic"}, {"type", "Aircraft"}};
        const TemporaryLoadoutDefinitions initial(seed);
        std::vector<UnitDefinition> definitions;
        std::string error;
        REQUIRE(load_unit_definitions_json(initial.path.string(), definitions, &error));
        REQUIRE(definitions.size() == 1);

        const nlohmann::json prefix = {
            {"name", "OtherSynthetic"},
            {"type", "Aircraft"},
            {"unknown_display_annotation", 0},
        };
        const nlohmann::json malformed = {{"name", "MissingType"}};
        const TemporaryLoadoutDefinitions mixed(
            {{"units", nlohmann::json::array({prefix, malformed})}});

        CHECK_FALSE(load_unit_definitions_json(mixed.path.string(), definitions, &error));
        CHECK(error == "Unit entry missing string 'type'.");
        REQUIRE(definitions.size() == 1);
        CHECK(definitions.front().name == "Synthetic");

        const auto diagnostics =
            content_compile::validate_unit_json_entry(prefix, "synthetic.json");
        REQUIRE(diagnostics.size() == 1);
        CHECK(diagnostics.front().code == "unknown_top_level_key");
        CHECK(diagnostics.front().key == "unknown_display_annotation");
        CHECK(content_compile::resolve_pass(definitions).definitions == 1);
    }

    TEST_CASE("authored EW and seeker discrimination values reject invalid content") {
        namespace fs = std::filesystem;
        const fs::path directory = fs::temp_directory_path() / "ef_decoy_content_validation_test";
        fs::remove_all(directory);
        fs::create_directories(directory);

        const std::vector<std::pair<std::string, nlohmann::json>> cases = {
            {"chaff_rcs_m2", nlohmann::json{{"type", "Aircraft"}}},
            {"flare_ir_intensity", nlohmann::json{{"type", "Aircraft"}}},
            {"chaff_lifetime_s", nlohmann::json{{"type", "Aircraft"}}},
            {"flare_lifetime_s", nlohmann::json{{"type", "Aircraft"}}},
            {"decoy_rejection", nlohmann::json{{"type", "Missile"}}},
            {"resolution_cell_m", nlohmann::json{{"type", "Missile"}}},
        };
        for (const auto &[field, base] : cases) {
            nlohmann::json entry = base;
            entry["name"] = "Invalid_" + field;
            if (field == "decoy_rejection" || field == "resolution_cell_m") {
                entry["guidance"] = {{field, field == "decoy_rejection" ? 1.1 : -1.0}};
            } else {
                entry["countermeasures"] = {{field, 0.0}};
            }
            const fs::path path = directory / (field + ".json");
            std::ofstream(path) << entry.dump(2);

            std::vector<UnitDefinition> definitions;
            std::string error;
            CHECK_FALSE(load_unit_definitions_json(path.string(), definitions, &error));
            CHECK(error.find(field) != std::string::npos);
        }

        fs::remove_all(directory);
    }

    TEST_CASE("missile tuning parse: all 52 helper keys map to their members") {
        // Synthetic-face parity for the I58 table-driven parse: a Missile entry
        // whose nested missile_tuning object carries every one of the 52 keys
        // with a distinct sentinel must land each value on the matching
        // MissileTuningDefinition member (a mis-wired key/member would collide
        // or miss). No warhead/fuze/fuse/guidance/sensor blocks are present, so
        // the 52 helper reads are the only writers.
        namespace fs = std::filesystem;
        const fs::path directory = fs::temp_directory_path() / "ef_missile_tuning_all_keys_test";
        fs::remove_all(directory);
        fs::create_directories(directory);

        const std::string all_keys = R"json({
  "type": "Missile",
  "name": "Synthetic_All_Keys_Missile",
  "missile_tuning": {
    "max_speed": 1.5,
    "turn_rate": 2.5,
    "fuse_distance": 3.5,
    "damage": 4.5,
    "seeker_fov_deg": 5.5,
    "seeker_lock_range": 6.5,
    "guidance_delay_s": 7.5,
    "guidance_update_period_s": 8.5,
    "max_flight_time_s": 9.5,
    "nav_gain": 10.5,
    "apn_target_accel_gain": 11.5,
    "sensor_max_range": 12.5,
    "sensor_fov_deg": 13.5,
    "sensor_scan_period": 14.5,
    "sensor_detection_prob": 15.5,
    "sensor_bearing_noise_std": 16.5,
    "sensor_range_noise_std": 17.5,
    "sensor_track_memory_s": 18.5,
    "seeker_type": 7,
    "seeker_activation_range_m": 20.5,
    "seeker_gimbal_limit_deg": 21.5,
    "seeker_ifov_deg": 22.5,
    "bearing_filter_tau_s": 23.5,
    "elevation_filter_tau_s": 24.5,
    "range_filter_tau_s": 25.5,
    "track_break_time_s": 26.5,
    "boost_time_s": 27.5,
    "sustain_time_s": 28.5,
    "boost_thrust_n": 29.5,
    "sustain_thrust_n": 30.5,
    "reference_area_m2": 31.5,
    "cd0_subsonic": 32.5,
    "cd0_supersonic": 33.5,
    "induced_drag_k": 34.5,
    "cd0_mach_breakpoints": [1.0, 2.0, 3.0],
    "cd0_mach_values": [4.0, 5.0],
    "induced_drag_k_mach_breakpoints": [6.0],
    "induced_drag_k_mach_values": [7.0, 8.0, 9.0, 10.0],
    "propellant_mass_kg": 39.5,
    "max_lateral_g": 40.5,
    "autopilot_tau_s": 41.5,
    "autopilot_damping": 42.5,
    "autopilot_order": 9,
    "max_accel_response_g_per_s": 44.5,
    "mach_transonic_start": 45.5,
    "mach_transonic_end": 46.5,
    "cd0_power_on_ratio": 47.5,
    "min_launch_range_m": 48.5,
    "max_launch_off_boresight_deg": 49.5,
    "lobl_required": true,
    "midcourse_datalink_supported": true,
    "use_kalman_seeker": true
  }
})json";

        const fs::path path = directory / "all_keys.json";
        std::ofstream(path) << all_keys;

        std::vector<UnitDefinition> defs;
        std::string error;
        REQUIRE(load_unit_definitions_json(path.string(), defs, &error));
        REQUIRE(defs.size() == 1);
        REQUIRE(defs[0].has_missile_tuning);
        const MissileTuningDefinition &mt = defs[0].missile_tuning;

        CHECK(mt.max_speed == doctest::Approx(1.5));
        CHECK(mt.turn_rate == doctest::Approx(2.5));
        CHECK(mt.fuse_distance == doctest::Approx(3.5));
        CHECK(mt.damage == doctest::Approx(4.5));
        CHECK(mt.seeker_fov_deg == doctest::Approx(5.5));
        CHECK(mt.seeker_lock_range == doctest::Approx(6.5));
        CHECK(mt.guidance_delay_s == doctest::Approx(7.5));
        CHECK(mt.guidance_update_period_s == doctest::Approx(8.5));
        CHECK(mt.max_flight_time_s == doctest::Approx(9.5));
        CHECK(mt.nav_gain == doctest::Approx(10.5));
        CHECK(mt.apn_target_accel_gain == doctest::Approx(11.5));
        CHECK(mt.sensor_max_range == doctest::Approx(12.5));
        CHECK(mt.sensor_fov_deg == doctest::Approx(13.5));
        CHECK(mt.sensor_scan_period == doctest::Approx(14.5));
        CHECK(mt.sensor_detection_prob == doctest::Approx(15.5));
        CHECK(mt.sensor_bearing_noise_std == doctest::Approx(16.5));
        CHECK(mt.sensor_range_noise_std == doctest::Approx(17.5));
        CHECK(mt.sensor_track_memory_s == doctest::Approx(18.5));
        CHECK(mt.seeker_type == 7);
        CHECK(mt.seeker_activation_range_m == doctest::Approx(20.5));
        CHECK(mt.seeker_gimbal_limit_deg == doctest::Approx(21.5));
        CHECK(mt.seeker_ifov_deg == doctest::Approx(22.5));
        CHECK(mt.bearing_filter_tau_s == doctest::Approx(23.5));
        CHECK(mt.elevation_filter_tau_s == doctest::Approx(24.5));
        CHECK(mt.range_filter_tau_s == doctest::Approx(25.5));
        CHECK(mt.track_break_time_s == doctest::Approx(26.5));
        CHECK(mt.boost_time_s == doctest::Approx(27.5));
        CHECK(mt.sustain_time_s == doctest::Approx(28.5));
        CHECK(mt.boost_thrust_n == doctest::Approx(29.5));
        CHECK(mt.sustain_thrust_n == doctest::Approx(30.5));
        CHECK(mt.reference_area_m2 == doctest::Approx(31.5));
        CHECK(mt.cd0_subsonic == doctest::Approx(32.5));
        CHECK(mt.cd0_supersonic == doctest::Approx(33.5));
        CHECK(mt.induced_drag_k == doctest::Approx(34.5));
        CHECK(mt.cd0_mach_breakpoints == std::vector<double>{1.0, 2.0, 3.0});
        CHECK(mt.cd0_mach_values == std::vector<double>{4.0, 5.0});
        CHECK(mt.induced_drag_k_mach_breakpoints == std::vector<double>{6.0});
        CHECK(mt.induced_drag_k_mach_values == std::vector<double>{7.0, 8.0, 9.0, 10.0});
        CHECK(mt.propellant_mass_kg == doctest::Approx(39.5));
        CHECK(mt.max_lateral_g == doctest::Approx(40.5));
        CHECK(mt.autopilot_tau_s == doctest::Approx(41.5));
        CHECK(mt.autopilot_damping == doctest::Approx(42.5));
        CHECK(mt.autopilot_order == 9);
        CHECK(mt.max_accel_response_g_per_s == doctest::Approx(44.5));
        CHECK(mt.mach_transonic_start == doctest::Approx(45.5));
        CHECK(mt.mach_transonic_end == doctest::Approx(46.5));
        CHECK(mt.cd0_power_on_ratio == doctest::Approx(47.5));
        CHECK(mt.min_launch_range_m == doctest::Approx(48.5));
        CHECK(mt.max_launch_off_boresight_deg == doctest::Approx(49.5));
        CHECK(mt.lobl_required);
        CHECK(mt.midcourse_datalink_supported);
        CHECK(mt.use_kalman_seeker);

        // The four members not read by the helper stay at their struct defaults.
        CHECK_FALSE(mt.has_warhead_profile);
        CHECK_FALSE(mt.has_fuze_profile);

        fs::remove_all(directory);
    }

    TEST_CASE("missile tuning parse: three-source override order, seed, and missing-key default") {
        // Parity for the call-side entry -> missile_tuning -> guidance merge: the
        // same helper runs on each source in order, so the last writer wins.
        // reference_area_m2 / boost_time_s are pure helper reads (not guidance
        // aliases), so guidance overrides the nested value; damage is set by
        // source 1 then source 2; max_speed is only seeded from flight_model;
        // sustain_time_s is unset everywhere and keeps its NaN default.
        namespace fs = std::filesystem;
        const fs::path directory = fs::temp_directory_path() / "ef_missile_tuning_merge_test";
        fs::remove_all(directory);
        fs::create_directories(directory);

        const std::string merged = R"json({
  "type": "Missile",
  "name": "Synthetic_Merge_Missile",
  "flight_model": { "max_speed": 900.0 },
  "damage": 1.0,
  "missile_tuning": { "damage": 2.0, "boost_time_s": 20.0 },
  "guidance": { "boost_time_s": 30.0, "reference_area_m2": 3.0 }
})json";

        const fs::path path = directory / "merged.json";
        std::ofstream(path) << merged;

        std::vector<UnitDefinition> defs;
        std::string error;
        REQUIRE(load_unit_definitions_json(path.string(), defs, &error));
        REQUIRE(defs.size() == 1);
        REQUIRE(defs[0].has_missile_tuning);
        const MissileTuningDefinition &mt = defs[0].missile_tuning;

        CHECK(mt.damage == doctest::Approx(2.0));            // source 2 over source 1
        CHECK(mt.boost_time_s == doctest::Approx(30.0));     // source 3 over source 2
        CHECK(mt.reference_area_m2 == doctest::Approx(3.0)); // source 3 only
        CHECK(mt.max_speed == doctest::Approx(900.0));       // flight_model seed, never overridden
        CHECK(std::isnan(mt.sustain_time_s));                // unset key keeps default

        fs::remove_all(directory);
    }

    TEST_CASE("direct fields parse: mechanical scalar subset maps to member and keeps default") {
        // Synthetic-face parity for the I61 table-driven direct-scalar migration
        // (content/detail/unit_definition_direct_fields.inc). The converged
        // purely-mechanical subset is {mass_kg, data_link_network_id}: present
        // keys must land on their matching UnitDefinition members, and omitted
        // keys must keep the exact literal defaults used by the pre-I61 reads.
        // A mis-wired phase macro (wrong member/default) fails these checks.
        namespace fs = std::filesystem;
        const fs::path directory = fs::temp_directory_path() / "ef_unit_direct_fields_test";
        fs::remove_all(directory);
        fs::create_directories(directory);

        const std::string present_json = R"json({
  "type": "Aircraft",
  "name": "Synthetic_Direct_Present",
  "mass_kg": 4242.5,
  "data_link_network_id": 37
})json";
        const std::string absent_json = R"json({
  "type": "Aircraft",
  "name": "Synthetic_Direct_Absent"
})json";

        const fs::path present = directory / "present.json";
        const fs::path absent = directory / "absent.json";
        std::ofstream(present) << present_json;
        std::ofstream(absent) << absent_json;

        std::vector<UnitDefinition> present_defs;
        std::vector<UnitDefinition> absent_defs;
        std::string error;
        REQUIRE(load_unit_definitions_json(present.string(), present_defs, &error));
        REQUIRE(load_unit_definitions_json(absent.string(), absent_defs, &error));
        REQUIRE(present_defs.size() == 1);
        REQUIRE(absent_defs.size() == 1);

        CHECK(present_defs[0].mass_kg == doctest::Approx(4242.5)); // table-driven read
        CHECK(absent_defs[0].mass_kg == doctest::Approx(0.0));     // literal default preserved
        CHECK(present_defs[0].data_link_network_id == 37);         // late-phase read
        CHECK(absent_defs[0].data_link_network_id == 0);           // literal default preserved

        fs::remove_all(directory);
    }

    TEST_CASE("direct fields parse: phase expansion preserves malformed-key fail-first order") {
        // Successful-input parity is insufficient: nlohmann conversions throw,
        // so moving a table-driven read across another read changes which bad
        // key fails first. These two probes pin mass_kg's early phase and the
        // data-link field's original position between has_data_link and the
        // clamped data_link_max_reports_per_update read.
        namespace fs = std::filesystem;
        const fs::path directory = fs::temp_directory_path() / "ef_unit_direct_fields_order_test";
        fs::remove_all(directory);
        fs::create_directories(directory);

        const std::string before_data_link_json = R"json({
  "type": "Aircraft",
  "name": "Synthetic_Direct_Order_Before",
  "engine_ref": 17,
  "data_link_network_id": "bad-network-id"
})json";
        const std::string within_data_link_json = R"json({
  "type": "Aircraft",
  "name": "Synthetic_Direct_Order_Within",
  "data_link_network_id": [],
  "data_link_max_reports_per_update": {}
})json";

        const fs::path before_data_link = directory / "before_data_link.json";
        const fs::path within_data_link = directory / "within_data_link.json";
        std::ofstream(before_data_link) << before_data_link_json;
        std::ofstream(within_data_link) << within_data_link_json;

        const auto thrown_message = [](const fs::path &path) {
            std::vector<UnitDefinition> defs;
            std::string error;
            try {
                (void)load_unit_definitions_json(path.string(), defs, &error);
            } catch (const std::exception &ex) {
                return std::string(ex.what());
            }
            return std::string{};
        };

        const std::string before_message = thrown_message(before_data_link);
        const std::string within_message = thrown_message(within_data_link);
        CHECK(before_message.find("type must be string, but is number") != std::string::npos);
        CHECK(within_message.find("type must be number, but is array") != std::string::npos);

        fs::remove_all(directory);
    }

    TEST_CASE("aero tuning parse: all 49 table-driven keys map to their members") {
        // Synthetic-face parity for the table-driven aero parse
        // (content/detail/aero_tuning_fields.inc, T11 slice 4 bundle 3). An
        // Aircraft entry whose top-level aero_tuning object carries every one of
        // the 49 migrated keys with a distinct sentinel must land each value on
        // the matching AeroTuning member (a mis-wired key/member would collide
        // or miss). The two-pass X-macro include is what emits these reads, so a
        // dropped pass drops either the 42 scalars or the 7 vectors.
        namespace fs = std::filesystem;
        const fs::path directory = fs::temp_directory_path() / "ef_aero_tuning_all_keys_test";
        fs::remove_all(directory);
        fs::create_directories(directory);

        const std::string all_keys = R"json({
  "type": "Aircraft",
  "name": "Synthetic_All_Keys_Aero",
  "aero_tuning": {
    "cl_alpha_per_deg": 1.5,
    "cl0": 2.5,
    "cd0_clean": 3.5,
    "induced_drag_k": 4.5,
    "flap_lift_coefficient_per_full_deflection": 5.5,
    "stores_drag_coefficient_per_drag_index": 6.5,
    "landing_gear_drag_coefficient_per_extension": 7.5,
    "speedbrake_drag_coefficient_per_full_extension": 8.5,
    "flaps_drag_coefficient_per_full_deflection": 9.5,
    "cm_alpha_per_rad": 10.5,
    "cm_q": 11.5,
    "alpha_stall_clean_deg": 12.5,
    "alpha_stall_flaps_full_deg": 13.5,
    "alpha_peak_offset_deg": 14.5,
    "alpha_deep_offset_deg": 15.5,
    "cl_peak_clean": 16.5,
    "cl_peak_flaps_full": 17.5,
    "cl_deep_clean": 18.5,
    "cl_deep_flaps_full": 19.5,
    "pitch_break_onset_deg": 20.5,
    "pitch_break_full_deg": 21.5,
    "pitch_break_cm_nose_down": 22.5,
    "post_stall_damp_floor": 23.5,
    "aoa_rate_pitch_break_gain": 24.5,
    "elevator_max_deflection_deg": 25.5,
    "aileron_max_deflection_deg": 26.5,
    "rudder_max_deflection_deg": 27.5,
    "cm_delta_e_per_rad": 28.5,
    "cl_delta_a_per_rad": 29.5,
    "cn_delta_r_per_rad": 30.5,
    "fbw_elevator_cmd_per_rate_err": 31.5,
    "fbw_aileron_cmd_per_rate_err": 32.5,
    "fbw_rudder_cmd_per_rate_err": 33.5,
    "ari_rudder_cmd_per_aileron_cmd": 34.5,
    "fbw_g_command_enabled": false,
    "fbw_g_command_neutral": 36.5,
    "fbw_g_command_max": 37.5,
    "fbw_g_command_min": 38.5,
    "fbw_pitch_rate_per_g_err": 39.5,
    "actuator_tau_elevator_s": 40.5,
    "actuator_tau_aileron_s": 41.5,
    "actuator_tau_rudder_s": 42.5,
    "mach_breakpoints": [1.0, 2.0, 3.0],
    "cl_alpha_scale_vs_mach": [4.0, 5.0],
    "cd0_add_vs_mach": [6.0],
    "induced_drag_scale_vs_mach": [7.0, 8.0, 9.0, 10.0],
    "cm_alpha_scale_vs_mach": [11.0],
    "stall_alpha_delta_deg_vs_mach": [12.0, 13.0],
    "control_effectiveness_scale_vs_mach": [14.0, 15.0, 16.0]
  }
})json";

        const fs::path path = directory / "all_keys.json";
        std::ofstream(path) << all_keys;

        std::vector<UnitDefinition> defs;
        std::string error;
        REQUIRE(load_unit_definitions_json(path.string(), defs, &error));
        REQUIRE(defs.size() == 1);
        REQUIRE(defs[0].airframe.has_tuning);
        const AeroTuning &at = defs[0].airframe.tuning;

        CHECK(at.cl_alpha_per_deg == doctest::Approx(1.5));
        CHECK(at.cl0 == doctest::Approx(2.5));
        CHECK(at.cd0_clean == doctest::Approx(3.5));
        CHECK(at.induced_drag_k == doctest::Approx(4.5));
        CHECK(at.flap_lift_coefficient_per_full_deflection == doctest::Approx(5.5));
        CHECK(at.stores_drag_coefficient_per_drag_index == doctest::Approx(6.5));
        CHECK(at.landing_gear_drag_coefficient_per_extension == doctest::Approx(7.5));
        CHECK(at.speedbrake_drag_coefficient_per_full_extension == doctest::Approx(8.5));
        CHECK(at.flaps_drag_coefficient_per_full_deflection == doctest::Approx(9.5));
        CHECK(at.cm_alpha_per_rad == doctest::Approx(10.5));
        CHECK(at.cm_q == doctest::Approx(11.5));
        CHECK(at.alpha_stall_clean_deg == doctest::Approx(12.5));
        CHECK(at.alpha_stall_flaps_full_deg == doctest::Approx(13.5));
        CHECK(at.alpha_peak_offset_deg == doctest::Approx(14.5));
        CHECK(at.alpha_deep_offset_deg == doctest::Approx(15.5));
        CHECK(at.cl_peak_clean == doctest::Approx(16.5));
        CHECK(at.cl_peak_flaps_full == doctest::Approx(17.5));
        CHECK(at.cl_deep_clean == doctest::Approx(18.5));
        CHECK(at.cl_deep_flaps_full == doctest::Approx(19.5));
        CHECK(at.pitch_break_onset_deg == doctest::Approx(20.5));
        CHECK(at.pitch_break_full_deg == doctest::Approx(21.5));
        CHECK(at.pitch_break_cm_nose_down == doctest::Approx(22.5));
        CHECK(at.post_stall_damp_floor == doctest::Approx(23.5));
        CHECK(at.aoa_rate_pitch_break_gain == doctest::Approx(24.5));
        CHECK(at.elevator_max_deflection_deg == doctest::Approx(25.5));
        CHECK(at.aileron_max_deflection_deg == doctest::Approx(26.5));
        CHECK(at.rudder_max_deflection_deg == doctest::Approx(27.5));
        CHECK(at.cm_delta_e_per_rad == doctest::Approx(28.5));
        CHECK(at.cl_delta_a_per_rad == doctest::Approx(29.5));
        CHECK(at.cn_delta_r_per_rad == doctest::Approx(30.5));
        CHECK(at.fbw_elevator_cmd_per_rate_err == doctest::Approx(31.5));
        CHECK(at.fbw_aileron_cmd_per_rate_err == doctest::Approx(32.5));
        CHECK(at.fbw_rudder_cmd_per_rate_err == doctest::Approx(33.5));
        CHECK(at.ari_rudder_cmd_per_aileron_cmd == doctest::Approx(34.5));
        CHECK_FALSE(at.fbw_g_command_enabled);
        CHECK(at.fbw_g_command_neutral == doctest::Approx(36.5));
        CHECK(at.fbw_g_command_max == doctest::Approx(37.5));
        CHECK(at.fbw_g_command_min == doctest::Approx(38.5));
        CHECK(at.fbw_pitch_rate_per_g_err == doctest::Approx(39.5));
        CHECK(at.actuator_tau_elevator_s == doctest::Approx(40.5));
        CHECK(at.actuator_tau_aileron_s == doctest::Approx(41.5));
        CHECK(at.actuator_tau_rudder_s == doctest::Approx(42.5));
        CHECK(at.mach_breakpoints == std::vector<double>{1.0, 2.0, 3.0});
        CHECK(at.cl_alpha_scale_vs_mach == std::vector<double>{4.0, 5.0});
        CHECK(at.cd0_add_vs_mach == std::vector<double>{6.0});
        CHECK(at.induced_drag_scale_vs_mach == std::vector<double>{7.0, 8.0, 9.0, 10.0});
        CHECK(at.cm_alpha_scale_vs_mach == std::vector<double>{11.0});
        CHECK(at.stall_alpha_delta_deg_vs_mach == std::vector<double>{12.0, 13.0});
        CHECK(at.control_effectiveness_scale_vs_mach == std::vector<double>{14.0, 15.0, 16.0});

        // `enabled` stays hand-written with a literal `true` default: it is not
        // present in the JSON above, yet the merge must still come out enabled.
        CHECK(at.enabled);

        fs::remove_all(directory);
    }

    TEST_CASE("aero tuning parse: preset seed survives, absent keys keep the seeded value") {
        // The other half of the parity contract. `aero_tuning` seeds from
        // flight_dynamics::default_aero_tuning() and then merges, so an object
        // carrying only two keys must override exactly those two and leave every
        // other member at the preset value -- the "missing key preserves the
        // existing value" semantics that the scalar macro's
        // src.value(key, current) expansion carries (the .inc's default_value
        // token is parity-only and never reaches the parse).
        namespace fs = std::filesystem;
        const fs::path directory = fs::temp_directory_path() / "ef_aero_tuning_preset_test";
        fs::remove_all(directory);
        fs::create_directories(directory);

        const std::string sparse = R"json({
  "type": "Aircraft",
  "name": "Synthetic_Sparse_Aero",
  "aero_tuning": { "cd0_clean": 0.099, "mach_breakpoints": [0.5, 0.9] }
})json";

        const fs::path path = directory / "sparse.json";
        std::ofstream(path) << sparse;

        std::vector<UnitDefinition> defs;
        std::string error;
        REQUIRE(load_unit_definitions_json(path.string(), defs, &error));
        REQUIRE(defs.size() == 1);
        REQUIRE(defs[0].airframe.has_tuning);
        const AeroTuning &at = defs[0].airframe.tuning;
        const AeroTuning &preset = flight_dynamics::default_aero_tuning();

        CHECK(at.cd0_clean == doctest::Approx(0.099));               // overridden
        CHECK(at.mach_breakpoints == std::vector<double>{0.5, 0.9}); // replaced wholesale
        CHECK(at.cl_alpha_per_deg == doctest::Approx(preset.cl_alpha_per_deg));
        CHECK(at.flap_lift_coefficient_per_full_deflection == doctest::Approx(0.35));
        CHECK(at.stores_drag_coefficient_per_drag_index == doctest::Approx(0.001));
        CHECK(at.landing_gear_drag_coefficient_per_extension == doctest::Approx(0.04));
        CHECK(at.speedbrake_drag_coefficient_per_full_extension == doctest::Approx(0.08));
        CHECK(at.flaps_drag_coefficient_per_full_deflection == doctest::Approx(0.02));
        CHECK(at.cm_q == doctest::Approx(preset.cm_q));
        CHECK(at.actuator_tau_rudder_s == doctest::Approx(preset.actuator_tau_rudder_s));
        CHECK(at.fbw_g_command_enabled == preset.fbw_g_command_enabled);
        CHECK(at.cl_alpha_scale_vs_mach == preset.cl_alpha_scale_vs_mach);
        CHECK(at.control_effectiveness_scale_vs_mach == preset.control_effectiveness_scale_vs_mach);
        CHECK(at.enabled);

        fs::remove_all(directory);
    }

    TEST_CASE(
        "platform fields parse: full-field fixture parity and struct defaults (this iteration)") {
        // Synthetic-face parity for the table-driven ship_platform /
        // submarine_platform inner scalar migration
        // (content/detail/ship_platform_fields.inc,
        // content/detail/submarine_platform_fields.inc). A full-field fixture
        // must land every JSON key on its matching member; an absent-object
        // fixture must keep the presence flags false and every member at its
        // struct default; a partial-object fixture must keep the missing keys
        // at their struct defaults (the sp.value(key, current) semantics). A
        // mis-wired macro (wrong member, wrong key, lost row) fails these.
        namespace fs = std::filesystem;
        const fs::path directory = fs::temp_directory_path() / "ef_platform_fields_test";
        fs::remove_all(directory);
        fs::create_directories(directory);

        const std::string full_json = R"json({ "units": [
{
  "type": "Ship",
  "name": "Synthetic_Ship_Full",
  "ship_platform": {
    "displacement_light_kg": 1000.5,
    "displacement_full_load_kg": 2000.5,
    "length_m": 150.5,
    "beam_m": 20.5,
    "draft_m": 6.5,
    "height_above_waterline_m": 12.5,
    "max_speed_mps": 15.5,
    "economical_speed_mps": 8.5,
    "range_nm": 4500.5,
    "range_speed_mps": 9.5,
    "max_accel_mps2": 0.35,
    "max_decel_mps2": 0.45,
    "steady_turning_diameter_m": 610.5,
    "nomoto_time_constant": 0.85,
    "steady_turn_speed_ratio": 0.55,
    "steerageway_speed_mps": 1.5,
    "sea_state": 4.5,
    "wave_heading_deg": 45.5,
    "wave_period_s": 9.5,
    "max_roll_deg_sea_state_6": 10.5,
    "max_pitch_deg_sea_state_6": 4.5,
    "added_resistance_fraction_sea_state_6": 0.65,
    "crew": 314
  }
},
{
  "type": "Submarine",
  "name": "Synthetic_Submarine_Full",
  "submarine_platform": {
    "submerged_displacement_kg": 3000.5,
    "length_m": 73.5,
    "beam_m": 9.75,
    "draft_m": 6.25,
    "max_speed_submerged_mps": 10.25,
    "quiet_speed_mps": 2.5,
    "max_accel_mps2": 0.15,
    "max_decel_mps2": 0.25,
    "max_turn_rate_deg_s": 1.75,
    "max_depth_rate_mps": 4.5,
    "nominal_patrol_depth_m": 120.5,
    "max_operating_depth_m": 350.5,
    "acoustic_stealth_bias_db": -6.5,
    "self_noise_per_speed_db": 1.75,
    "crew": 52
  }
}
] })json";
        const std::string absent_json = R"json({ "units": [
{ "type": "Ship", "name": "Synthetic_Ship_Absent" },
{ "type": "Submarine", "name": "Synthetic_Submarine_Absent" }
] })json";
        const std::string partial_json = R"json({ "units": [
{
  "type": "Ship",
  "name": "Synthetic_Ship_Partial",
  "ship_platform": { "length_m": 88.5 }
},
{
  "type": "Submarine",
  "name": "Synthetic_Submarine_Partial",
  "submarine_platform": { "length_m": 66.5 }
}
] })json";

        const fs::path full = directory / "full.json";
        const fs::path absent = directory / "absent.json";
        const fs::path partial = directory / "partial.json";
        std::ofstream(full) << full_json;
        std::ofstream(absent) << absent_json;
        std::ofstream(partial) << partial_json;

        std::vector<UnitDefinition> full_defs;
        std::vector<UnitDefinition> absent_defs;
        std::vector<UnitDefinition> partial_defs;
        std::string error;
        REQUIRE(load_unit_definitions_json(full.string(), full_defs, &error));
        REQUIRE(load_unit_definitions_json(absent.string(), absent_defs, &error));
        REQUIRE(load_unit_definitions_json(partial.string(), partial_defs, &error));
        REQUIRE(full_defs.size() == 2);
        REQUIRE(absent_defs.size() == 2);
        REQUIRE(partial_defs.size() == 2);

        // Full-field ship fixture: every table row maps to its member.
        REQUIRE(full_defs[0].has_ship_platform);
        const ShipPlatform &ship = full_defs[0].ship_platform;
        CHECK(ship.displacement_light_kg == doctest::Approx(1000.5));
        CHECK(ship.displacement_full_load_kg == doctest::Approx(2000.5));
        CHECK(ship.length_m == doctest::Approx(150.5));
        CHECK(ship.beam_m == doctest::Approx(20.5));
        CHECK(ship.draft_m == doctest::Approx(6.5));
        CHECK(ship.height_above_waterline_m == doctest::Approx(12.5));
        CHECK(ship.max_speed_mps == doctest::Approx(15.5));
        CHECK(ship.economical_speed_mps == doctest::Approx(8.5));
        CHECK(ship.range_nm == doctest::Approx(4500.5));
        CHECK(ship.range_speed_mps == doctest::Approx(9.5));
        CHECK(ship.max_accel_mps2 == doctest::Approx(0.35));
        CHECK(ship.max_decel_mps2 == doctest::Approx(0.45));
        CHECK(ship.steady_turning_diameter_m == doctest::Approx(610.5));
        CHECK(ship.nomoto_time_constant == doctest::Approx(0.85));
        CHECK(ship.steady_turn_speed_ratio == doctest::Approx(0.55));
        CHECK(ship.steerageway_speed_mps == doctest::Approx(1.5));
        CHECK(ship.sea_state == doctest::Approx(4.5));
        CHECK(ship.wave_heading_deg == doctest::Approx(45.5));
        CHECK(ship.wave_period_s == doctest::Approx(9.5));
        CHECK(ship.max_roll_deg_sea_state_6 == doctest::Approx(10.5));
        CHECK(ship.max_pitch_deg_sea_state_6 == doctest::Approx(4.5));
        CHECK(ship.added_resistance_fraction_sea_state_6 == doctest::Approx(0.65));
        CHECK(ship.crew == 314);

        // Full-field submarine fixture: every table row maps to its member.
        REQUIRE(full_defs[1].has_submarine_platform);
        const SubmarinePlatform &sub = full_defs[1].submarine_platform;
        CHECK(sub.submerged_displacement_kg == doctest::Approx(3000.5));
        CHECK(sub.length_m == doctest::Approx(73.5));
        CHECK(sub.beam_m == doctest::Approx(9.75));
        CHECK(sub.draft_m == doctest::Approx(6.25));
        CHECK(sub.max_speed_submerged_mps == doctest::Approx(10.25));
        CHECK(sub.quiet_speed_mps == doctest::Approx(2.5));
        CHECK(sub.max_accel_mps2 == doctest::Approx(0.15));
        CHECK(sub.max_decel_mps2 == doctest::Approx(0.25));
        CHECK(sub.max_turn_rate_deg_s == doctest::Approx(1.75));
        CHECK(sub.max_depth_rate_mps == doctest::Approx(4.5));
        CHECK(sub.nominal_patrol_depth_m == doctest::Approx(120.5));
        CHECK(sub.max_operating_depth_m == doctest::Approx(350.5));
        CHECK(sub.acoustic_stealth_bias_db == doctest::Approx(-6.5));
        CHECK(sub.self_noise_per_speed_db == doctest::Approx(1.75));
        CHECK(sub.crew == 52);

        // Absent-object fixture: flags stay false, members keep struct
        // defaults (spot the non-zero ones so a lost default goes red).
        CHECK_FALSE(absent_defs[0].has_ship_platform);
        CHECK(absent_defs[0].ship_platform.max_accel_mps2 == doctest::Approx(0.12));
        CHECK(absent_defs[0].ship_platform.max_decel_mps2 == doctest::Approx(0.18));
        CHECK(absent_defs[0].ship_platform.steady_turning_diameter_m == doctest::Approx(0.0));
        CHECK(absent_defs[0].ship_platform.nomoto_time_constant == doctest::Approx(1.0));
        CHECK(absent_defs[0].ship_platform.steady_turn_speed_ratio == doctest::Approx(1.0));
        CHECK(absent_defs[0].ship_platform.steerageway_speed_mps == doctest::Approx(0.5));
        CHECK(absent_defs[0].ship_platform.wave_period_s == doctest::Approx(8.0));
        CHECK(absent_defs[0].ship_platform.max_roll_deg_sea_state_6 == doctest::Approx(8.0));
        CHECK(absent_defs[0].ship_platform.max_pitch_deg_sea_state_6 == doctest::Approx(3.0));
        CHECK(absent_defs[0].ship_platform.added_resistance_fraction_sea_state_6 ==
              doctest::Approx(0.12));
        CHECK(absent_defs[0].ship_platform.crew == 0);
        CHECK_FALSE(absent_defs[1].has_submarine_platform);
        CHECK(absent_defs[1].submarine_platform.max_accel_mps2 == doctest::Approx(0.05));
        CHECK(absent_defs[1].submarine_platform.max_decel_mps2 == doctest::Approx(0.08));
        CHECK(absent_defs[1].submarine_platform.max_turn_rate_deg_s == doctest::Approx(1.5));
        CHECK(absent_defs[1].submarine_platform.max_depth_rate_mps == doctest::Approx(3.0));
        CHECK(absent_defs[1].submarine_platform.nominal_patrol_depth_m == doctest::Approx(60.0));
        CHECK(absent_defs[1].submarine_platform.max_operating_depth_m == doctest::Approx(300.0));
        CHECK(absent_defs[1].submarine_platform.self_noise_per_speed_db == doctest::Approx(1.2));
        CHECK(absent_defs[1].submarine_platform.crew == 0);

        // Partial-object fixture: present key lands, missing keys keep struct
        // defaults (missing-key-keeps-existing-value semantics).
        REQUIRE(partial_defs[0].has_ship_platform);
        CHECK(partial_defs[0].ship_platform.length_m == doctest::Approx(88.5));
        CHECK(partial_defs[0].ship_platform.max_accel_mps2 == doctest::Approx(0.12));
        REQUIRE(partial_defs[1].has_submarine_platform);
        CHECK(partial_defs[1].submarine_platform.length_m == doctest::Approx(66.5));
        CHECK(partial_defs[1].submarine_platform.max_accel_mps2 == doctest::Approx(0.05));

        fs::remove_all(directory);
    }

    TEST_CASE("platform fields parse: malformed-key fail-first order (this iteration)") {
        // Successful-input parity is insufficient: nlohmann conversions throw,
        // so reordering a table-driven read changes which bad key fails first.
        // Probe 1 pins within-ship-block order (beam_m before crew), probe 2
        // pins within-submarine-block order (quiet_speed_mps before crew), and
        // probe 3 pins the ship block running before the submarine block.
        namespace fs = std::filesystem;
        const fs::path directory = fs::temp_directory_path() / "ef_platform_fields_order_test";
        fs::remove_all(directory);
        fs::create_directories(directory);

        const std::string within_ship_json = R"json({
  "type": "Ship",
  "name": "Synthetic_Ship_Order_Within",
  "ship_platform": { "beam_m": [], "crew": {} }
})json";
        const std::string within_submarine_json = R"json({
  "type": "Submarine",
  "name": "Synthetic_Submarine_Order_Within",
  "submarine_platform": { "quiet_speed_mps": {}, "crew": [] }
})json";
        const std::string across_blocks_json = R"json({
  "type": "Ship",
  "name": "Synthetic_Platform_Order_Across",
  "ship_platform": { "crew": "bad-crew" },
  "submarine_platform": { "length_m": [] }
})json";

        const fs::path within_ship = directory / "within_ship.json";
        const fs::path within_submarine = directory / "within_submarine.json";
        const fs::path across_blocks = directory / "across_blocks.json";
        std::ofstream(within_ship) << within_ship_json;
        std::ofstream(within_submarine) << within_submarine_json;
        std::ofstream(across_blocks) << across_blocks_json;

        const auto thrown_message = [](const fs::path &path) {
            std::vector<UnitDefinition> defs;
            std::string error;
            try {
                (void)load_unit_definitions_json(path.string(), defs, &error);
            } catch (const std::exception &ex) {
                return std::string(ex.what());
            }
            return std::string{};
        };

        const std::string within_ship_message = thrown_message(within_ship);
        const std::string within_submarine_message = thrown_message(within_submarine);
        const std::string across_blocks_message = thrown_message(across_blocks);
        CHECK(within_ship_message.find("type must be number, but is array") != std::string::npos);
        CHECK(within_submarine_message.find("type must be number, but is object") !=
              std::string::npos);
        CHECK(across_blocks_message.find("type must be number, but is string") !=
              std::string::npos);

        fs::remove_all(directory);
    }

    TEST_CASE("engine tuning parse: all 16 table-driven keys map to their members") {
        // Synthetic-face parity for the table-driven engine parse
        // (content/detail/engine_tuning_fields.inc, T11 / this iteration). An
        // Aircraft entry whose top-level engine_tuning object carries every one
        // of the 16 migrated keys with a distinct sentinel must land each value
        // on the matching EngineTuning member (a mis-wired key/member would
        // collide or miss). The single-pass X-macro include is what emits these
        // reads, so a dropped include drops all 16.
        namespace fs = std::filesystem;
        const fs::path directory = fs::temp_directory_path() / "ef_engine_tuning_all_keys_test";
        fs::remove_all(directory);
        fs::create_directories(directory);

        const std::string all_keys = R"json({
  "type": "Aircraft",
  "name": "Synthetic_All_Keys_Engine",
  "engine_tuning": {
    "mil_thrust_n": 1.5,
    "ab_thrust_n": 2.5,
    "throttle_ab_threshold": 3.5,
    "throttle_idle_bias": 4.5,
    "tau_spool_up_s": 5.5,
    "tau_spool_down_s": 6.5,
    "tau_ab_light_s": 7.5,
    "tau_ab_extinguish_s": 8.5,
    "ram_rise_gain": 9.5,
    "ram_rise_mach_cap": 10.5,
    "ram_decay_start_mach": 11.5,
    "ram_decay_gain": 12.5,
    "thrust_sigma_exponent": 13.5,
    "thrust_theta_exponent": 14.5,
    "tsfc_mil_kg_per_nh": 15.5,
    "tsfc_ab_kg_per_nh": 16.5
  }
})json";

        const fs::path path = directory / "all_keys.json";
        std::ofstream(path) << all_keys;

        std::vector<UnitDefinition> defs;
        std::string error;
        REQUIRE(load_unit_definitions_json(path.string(), defs, &error));
        REQUIRE(defs.size() == 1);
        REQUIRE(defs[0].engine_data.has_tuning);
        const EngineTuning &et = defs[0].engine_data.tuning;

        CHECK(et.mil_thrust_n == doctest::Approx(1.5));
        CHECK(et.ab_thrust_n == doctest::Approx(2.5));
        CHECK(et.throttle_ab_threshold == doctest::Approx(3.5));
        CHECK(et.throttle_idle_bias == doctest::Approx(4.5));
        CHECK(et.tau_spool_up_s == doctest::Approx(5.5));
        CHECK(et.tau_spool_down_s == doctest::Approx(6.5));
        CHECK(et.tau_ab_light_s == doctest::Approx(7.5));
        CHECK(et.tau_ab_extinguish_s == doctest::Approx(8.5));
        CHECK(et.ram_rise_gain == doctest::Approx(9.5));
        CHECK(et.ram_rise_mach_cap == doctest::Approx(10.5));
        CHECK(et.ram_decay_start_mach == doctest::Approx(11.5));
        CHECK(et.ram_decay_gain == doctest::Approx(12.5));
        CHECK(et.thrust_sigma_exponent == doctest::Approx(13.5));
        CHECK(et.thrust_theta_exponent == doctest::Approx(14.5));
        CHECK(et.tsfc_mil_kg_per_nh == doctest::Approx(15.5));
        CHECK(et.tsfc_ab_kg_per_nh == doctest::Approx(16.5));

        // `enabled` stays hand-written with a literal `true` default: it is not
        // present in the JSON above, yet the merge must still come out enabled.
        CHECK(et.enabled);

        fs::remove_all(directory);
    }

    TEST_CASE("engine tuning parse: preset seed survives, absent keys keep the seeded value") {
        // The other half of the parity contract. `engine_tuning` seeds from
        // flight_dynamics::default_engine_tuning() and then merges, so an object
        // carrying only two keys must override exactly those two and leave every
        // other member at the preset value -- the "missing key preserves the
        // existing value" semantics that the macro's src.value(key, current)
        // expansion carries (the .inc's default_value token is parity-only and
        // never reaches the parse).
        namespace fs = std::filesystem;
        const fs::path directory = fs::temp_directory_path() / "ef_engine_tuning_preset_test";
        fs::remove_all(directory);
        fs::create_directories(directory);

        const std::string sparse = R"json({
  "type": "Aircraft",
  "name": "Synthetic_Sparse_Engine",
  "engine_tuning": { "tau_spool_up_s": 9.25, "tsfc_ab_kg_per_nh": 0.5 }
})json";

        const fs::path path = directory / "sparse.json";
        std::ofstream(path) << sparse;

        std::vector<UnitDefinition> defs;
        std::string error;
        REQUIRE(load_unit_definitions_json(path.string(), defs, &error));
        REQUIRE(defs.size() == 1);
        REQUIRE(defs[0].engine_data.has_tuning);
        const EngineTuning &et = defs[0].engine_data.tuning;
        const EngineTuning &preset = flight_dynamics::default_engine_tuning();

        CHECK(et.tau_spool_up_s == doctest::Approx(9.25));   // overridden
        CHECK(et.tsfc_ab_kg_per_nh == doctest::Approx(0.5)); // overridden
        CHECK(et.mil_thrust_n == doctest::Approx(preset.mil_thrust_n));
        CHECK(et.throttle_ab_threshold == doctest::Approx(preset.throttle_ab_threshold));
        CHECK(et.throttle_idle_bias == doctest::Approx(preset.throttle_idle_bias));
        CHECK(et.ram_decay_gain == doctest::Approx(preset.ram_decay_gain));
        CHECK(et.thrust_sigma_exponent == doctest::Approx(preset.thrust_sigma_exponent));
        CHECK(et.tsfc_mil_kg_per_nh == doctest::Approx(preset.tsfc_mil_kg_per_nh));
        CHECK(et.enabled);

        fs::remove_all(directory);
    }

    TEST_CASE("engine tuning parse: table expansion preserves malformed-key fail-first order") {
        // Successful-input parity is insufficient: nlohmann conversions throw,
        // so moving a table-driven read across another read changes which bad
        // key fails first (the I61 direct-fields discipline). These two probes
        // pin the hand-written `enabled` read's position before the table and
        // the first table row's position before the last.
        namespace fs = std::filesystem;
        const fs::path directory = fs::temp_directory_path() / "ef_engine_tuning_order_test";
        fs::remove_all(directory);
        fs::create_directories(directory);

        const std::string enabled_before_table_json = R"json({
  "type": "Aircraft",
  "name": "Synthetic_Engine_Order_Enabled",
  "engine_tuning": { "enabled": "bad-enabled", "mil_thrust_n": [] }
})json";
        const std::string first_row_before_last_json = R"json({
  "type": "Aircraft",
  "name": "Synthetic_Engine_Order_Rows",
  "engine_tuning": { "mil_thrust_n": "bad-thrust", "tsfc_ab_kg_per_nh": [] }
})json";

        const fs::path enabled_before_table = directory / "enabled_before_table.json";
        const fs::path first_row_before_last = directory / "first_row_before_last.json";
        std::ofstream(enabled_before_table) << enabled_before_table_json;
        std::ofstream(first_row_before_last) << first_row_before_last_json;

        const auto thrown_message = [](const fs::path &path) {
            std::vector<UnitDefinition> defs;
            std::string error;
            try {
                (void)load_unit_definitions_json(path.string(), defs, &error);
            } catch (const std::exception &ex) {
                return std::string(ex.what());
            }
            return std::string{};
        };

        const std::string enabled_message = thrown_message(enabled_before_table);
        const std::string row_message = thrown_message(first_row_before_last);
        CHECK(enabled_message.find("type must be boolean, but is string") != std::string::npos);
        CHECK(row_message.find("type must be number, but is string") != std::string::npos);

        fs::remove_all(directory);
    }

    TEST_CASE("F-16C content exposes stabilator surface receivers separately") {
        namespace fs = std::filesystem;
        const fs::path path = fs::path("examples/config/database/aircraft/units/f16c_block50.json");
        REQUIRE(fs::exists(path));

        std::vector<UnitDefinition> definitions;
        std::string error;
        REQUIRE(load_unit_definitions_json(path.string(), definitions, &error));
        REQUIRE(definitions.size() == 1);

        const UnitDefinition &f16 = definitions.front();
        bool left_surface = false;
        bool right_surface = false;
        bool legacy_receiver = false;
        for (const auto &hitbox : f16.damage_model.hitboxes) {
            for (const auto &component : hitbox.components) {
                left_surface = left_surface || component.name == "left_stabilator_surface";
                right_surface = right_surface || component.name == "right_stabilator_surface";
                legacy_receiver =
                    legacy_receiver ||
                    component.name == "left_horizontal_tail_actuator_or_surface_component" ||
                    component.name == "right_horizontal_tail_actuator_or_surface_component";
            }
        }
        CHECK(left_surface);
        CHECK(right_surface);
        CHECK_FALSE(legacy_receiver);
    }

    TEST_CASE("aircraft failure-mode content rejects unknown and malformed authored entries") {
        namespace fs = std::filesystem;
        const fs::path directory = fs::temp_directory_path() / "ef_failure_mode_validation_test";
        fs::remove_all(directory);
        fs::create_directories(directory);

        const auto make_entry = [](const nlohmann::json &component_fields) {
            nlohmann::json entry = {{"type", "Aircraft"},
                                    {"name", "Synthetic_Failure_Mode_Validation"},
                                    {"damage_model", {}}};
            entry["damage_model"]["hitboxes"] = {
                {{"components", {{{"name", "left_wing"}, {"system", "wing"}}}}}};
            entry["damage_model"]["hitboxes"][0]["components"][0].update(component_fields);
            return entry;
        };

        const nlohmann::json valid_entry = make_entry({
            {"failure_modes", {"fuel-leak"}},
            {"failure_mode_weights", {{"structural-weakening", 1.5}, {"cut", 0.25}}},
        });
        const fs::path valid_path = directory / "valid.json";
        std::ofstream(valid_path) << valid_entry.dump(2);

        std::vector<UnitDefinition> valid_definitions;
        std::string error;
        REQUIRE(load_unit_definitions_json(valid_path.string(), valid_definitions, &error));
        REQUIRE(valid_definitions.size() == 1);
        REQUIRE(valid_definitions[0].damage_model.hitboxes.size() == 1);
        REQUIRE(valid_definitions[0].damage_model.hitboxes[0].components.size() == 1);
        const auto &weights =
            valid_definitions[0].damage_model.hitboxes[0].components[0].failure_mode_weights;
        CHECK(weights.at("fuel_leak") == doctest::Approx(1.0));
        CHECK(weights.at("structural_weakening") == doctest::Approx(1.5));
        CHECK(weights.at("cut") == doctest::Approx(0.25));

        const fs::path object_path = directory / "valid_object.json";
        {
            std::ofstream(object_path)
                << make_entry({{"failure_modes", {{"structural-weakening", 1.5}}}}).dump(2);
        }
        std::vector<UnitDefinition> object_definitions;
        REQUIRE(load_unit_definitions_json(object_path.string(), object_definitions, &error));
        REQUIRE(object_definitions.size() == 1);
        CHECK(object_definitions[0].damage_model.hitboxes[0].components[0].failure_mode_weights.at(
                  "structural_weakening") == doctest::Approx(1.5));

        const std::vector<std::pair<std::string, nlohmann::json>> invalid_entries = {
            {"array_unknown", {{"failure_modes", {"structural_weakning"}}}},
            {"array_non_string", {{"failure_modes", {"cut", 7}}}},
            {"object_unknown", {{"failure_modes", {{"structural_weakning", 1.0}}}}},
            {"object_non_numeric", {{"failure_modes", {{"cut", "high"}}}}},
            {"weights_unknown", {{"failure_mode_weights", {{"structural_weakning", 1.0}}}}},
            {"weights_non_numeric", {{"failure_mode_weights", {{"cut", "high"}}}}},
        };

        for (const auto &[name, component_fields] : invalid_entries) {
            const fs::path path = directory / (name + ".json");
            std::ofstream(path) << make_entry(component_fields).dump(2);
            std::vector<UnitDefinition> definitions;
            std::string load_error;
            CHECK_FALSE(load_unit_definitions_json(path.string(), definitions, &load_error));
            CHECK(definitions.empty());
            CHECK(load_error.find("Synthetic_Failure_Mode_Validation") != std::string::npos);
            CHECK(load_error.find("left_wing") != std::string::npos);
            CHECK(load_error.find("damage_model.hitboxes[0].components[0]") != std::string::npos);
            CHECK(load_error.find("failure_mode") != std::string::npos);
            const bool includes_offending_value =
                load_error.find("structural_weakning") != std::string::npos ||
                load_error.find("high") != std::string::npos ||
                load_error.find("7") != std::string::npos;
            CHECK(includes_offending_value);
        }

        fs::remove_all(directory);
    }

} // TEST_SUITE content_compile_passes
