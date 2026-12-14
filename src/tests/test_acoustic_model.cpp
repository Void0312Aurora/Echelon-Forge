#include "components/basic/common.h"
#include "components/basic/stable_identity.h"
#include "components/domains/naval/platform/ship_platform.h"
#include "components/domains/naval/platform/submarine_platform.h"
#include "components/physics/dynamics.h"
#include "components/systems/sensor.h"
#include "components/systems/sonar.h"
#include "core/engine/native_world_state_codec.h"
#include "core/engine/simulation_kernel.h"
#include "core/interfaces/acoustic_model.h"
#include "core/interfaces/environment_model.h"
#include "systems/system_contribution_registry.h"

#include <bit>
#include <cmath>
#include <doctest/doctest.h>
#include <limits>
#include <nlohmann/json.hpp>
#include <stdexcept>
#include <vector>

namespace {

struct AcousticProbe {
    double snr_db = 0.0;
    std::size_t contacts = 0;
};

AcousticProbe run_passive_probe(double receiver_source_level_db, double target_speed_mps) {
    flecs::world world;
    runtime::systems::register_default_component_contributions(world);
    world.set<StableIdentityState>({3, 42});
    auto owner = world.entity()
                     .set<KeyEntity>({UnitType::Ship})
                     .set<StableEntitySerial>({1})
                     .set<Transform>({0.0, 0.0, -20.0, 0.0, 0.0, 0.0})
                     .set<Velocity>({0.0, 0.0, 0.0});
    world.entity()
        .set<KeyEntity>({UnitType::Submarine})
        .set<StableEntitySerial>({2})
        .set<Transform>({1000.0, 0.0, -60.0, 0.0, 0.0, 0.0})
        .set<Velocity>({target_speed_mps, 0.0, 0.0})
        .set<SubmarinePlatform>({});

    Sonar sonar{};
    sonar.max_range_m = 5000.0;
    sonar.detection_threshold_db = -100.0;
    sonar.ambient_noise_db = 0.0;
    sonar.directivity_gain_db = 0.0;
    sonar.baffle_exclusion_deg = 0.0;
    sonar.source_level_reference_db = receiver_source_level_db;
    sonar.source_level_speed_factor_db = receiver_source_level_db > 0.0 ? 8.0 : 0.0;
    sonar.passive_only = true;
    sonar.mode = static_cast<int>(SonarMode::Passive);

    ContactList contacts{};
    const std::unique_ptr<IAcousticModel> model = make_default_acoustic_model();
    model->scan(world, owner, *owner.get<Transform>(), sonar, contacts, 0.0);

    AcousticProbe out;
    out.contacts = contacts.contacts.size();
    if (!contacts.contacts.empty()) out.snr_db = contacts.contacts.front().snr_db;
    return out;
}

} // namespace

TEST_CASE("passive target source level is invariant to receiver source settings") {
    const AcousticProbe passive_receiver = run_passive_probe(0.0, 10.0);
    const AcousticProbe active_capable_receiver = run_passive_probe(235.0, 10.0);

    REQUIRE(passive_receiver.contacts == 1);
    REQUIRE(active_capable_receiver.contacts == 1);
    CHECK(active_capable_receiver.snr_db == doctest::Approx(passive_receiver.snr_db));
}

TEST_CASE("passive target source level follows target speed") {
    const AcousticProbe slow_target = run_passive_probe(0.0, 10.0);
    const AcousticProbe fast_target = run_passive_probe(0.0, 20.0);

    REQUIRE(slow_target.contacts == 1);
    REQUIRE(fast_target.contacts == 1);
    CHECK(fast_target.snr_db > slow_target.snr_db);
}

namespace {
struct ThermoclineTestEnv final : IEnvironmentModel {
    MaritimeState maritime{};

    AtmosphericData get_atmosphere_at(double, double, double) override {
        return {1.225, 340.0, 101325.0, 288.15, {0.0, 0.0, 0.0}};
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
        return {0.0, SurfaceType::Water, 1.0, 0.0, 0.0, 0.0};
    }
    void clear_zones() override {}
    void add_zone(const std::string &, double, double, double, double, double,
                  SurfaceType) override {}
    MaritimeState get_maritime_state() const override { return maritime; }
};

AcousticProbe run_thermocline_probe(IAcousticModel &model,
                                    const IEnvironmentModel::MaritimeState &m, double owner_z,
                                    double target_z, double slant_range_m,
                                    double sonar_layer_penalty_db = 4.0) {
    flecs::world world;
    runtime::systems::register_default_component_contributions(world);
    world.set<StableIdentityState>({3, 77});
    ThermoclineTestEnv env{};
    env.maritime = m;
    world.set<EnvironmentModelRef>({&env});

    const double dz = target_z - owner_z;
    const double dx = std::sqrt(std::max(1.0, slant_range_m * slant_range_m - dz * dz));
    auto owner = world.entity()
                     .set<KeyEntity>({UnitType::Ship})
                     .set<StableEntitySerial>({1})
                     .set<Transform>({0.0, 0.0, owner_z, 90.0, 0.0, 0.0})
                     .set<Velocity>({0.0, 0.0, 0.0});
    world.entity()
        .set<KeyEntity>({UnitType::Submarine})
        .set<StableEntitySerial>({2})
        .set<Transform>({dx, 0.0, target_z, 0.0, 0.0, 0.0})
        .set<Velocity>({10.0, 0.0, 0.0})
        .set<SubmarinePlatform>({});

    Sonar sonar{};
    sonar.max_range_m = 10000.0;
    sonar.detection_threshold_db = -100.0;
    sonar.ambient_noise_db = 50.0;
    sonar.directivity_gain_db = 0.0;
    sonar.baffle_exclusion_deg = 0.0;
    sonar.layer_break_penalty_db = sonar_layer_penalty_db;
    sonar.passive_only = true;
    sonar.mode = static_cast<int>(SonarMode::Passive);

    ContactList contacts{};
    model.scan(world, owner, *owner.get<Transform>(), sonar, contacts, 0.0);
    AcousticProbe out{};
    out.contacts = contacts.contacts.size();
    if (!contacts.contacts.empty()) out.snr_db = contacts.contacts.front().snr_db;
    return out;
}
} // namespace

TEST_CASE("explicit thermocline attenuates cross-layer targets at equal range while preserving "
          "same-layer and unconfigured behavior") {
    auto model = make_default_acoustic_model();

    IEnvironmentModel::MaritimeState thermocline{};
    thermocline.configured = true;
    thermocline.sea_state = 0.0;
    thermocline.thermocline_configured = true;
    thermocline.sonic_layer_depth_m = 50.0;
    thermocline.thermocline_loss_db = 12.0;

    // Equal slant range (2000 m): shallow target above layer vs deep target below layer.
    const AcousticProbe same_shallow =
        run_thermocline_probe(*model, thermocline, -10.0, -30.0, 2000.0);
    const AcousticProbe cross_layer =
        run_thermocline_probe(*model, thermocline, -10.0, -80.0, 2000.0);
    const AcousticProbe same_deep =
        run_thermocline_probe(*model, thermocline, -70.0, -120.0, 2000.0);

    REQUIRE(same_shallow.contacts == 1);
    REQUIRE(cross_layer.contacts == 1);
    REQUIRE(same_deep.contacts == 1);
    CHECK(same_shallow.snr_db - cross_layer.snr_db == doctest::Approx(12.0));
    CHECK(same_deep.snr_db == doctest::Approx(same_shallow.snr_db));

    // When thermocline_loss_db is 0, fallback to sonar.layer_break_penalty_db across layer.
    thermocline.thermocline_loss_db = 0.0;
    const AcousticProbe fallback_cross =
        run_thermocline_probe(*model, thermocline, -10.0, -80.0, 2000.0, 7.5);
    REQUIRE(fallback_cross.contacts == 1);
    CHECK(same_shallow.snr_db - fallback_cross.snr_db == doctest::Approx(7.5));

    // Unconfigured thermocline preserves legacy |dz| > 45 m behavior.
    IEnvironmentModel::MaritimeState legacy{};
    legacy.configured = true;
    legacy.thermocline_configured = false;
    const AcousticProbe legacy_same =
        run_thermocline_probe(*model, legacy, -10.0, -40.0, 2000.0, 6.0);
    const AcousticProbe legacy_far_dz =
        run_thermocline_probe(*model, legacy, -10.0, -70.0, 2000.0, 6.0);
    REQUIRE(legacy_same.contacts == 1);
    REQUIRE(legacy_far_dz.contacts == 1);
    CHECK(legacy_same.snr_db - legacy_far_dz.snr_db == doctest::Approx(6.0));
}

TEST_CASE("acoustic target query cache stays safe across repeated scans and multiple worlds") {
    auto model = make_default_acoustic_model();
    for (int world_iter = 0; world_iter < 3; ++world_iter) {
        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        world.set<StableIdentityState>({3, static_cast<std::uint64_t>(100 + world_iter)});
        auto owner = world.entity()
                         .set<KeyEntity>({UnitType::Ship})
                         .set<StableEntitySerial>({1})
                         .set<Transform>({0.0, 0.0, -15.0, 90.0, 0.0, 0.0})
                         .set<Velocity>({0.0, 0.0, 0.0});
        world.entity()
            .set<KeyEntity>({UnitType::Submarine})
            .set<StableEntitySerial>({2})
            .set<Transform>({1500.0, 0.0, -30.0, 0.0, 0.0, 0.0})
            .set<Velocity>({8.0, 0.0, 0.0})
            .set<SubmarinePlatform>({});
        Sonar sonar{};
        sonar.max_range_m = 5000.0;
        sonar.detection_threshold_db = -100.0;
        sonar.ambient_noise_db = 50.0;
        sonar.baffle_exclusion_deg = 0.0;
        sonar.passive_only = true;
        sonar.mode = static_cast<int>(SonarMode::Passive);

        ContactList c1{}, c2{};
        CHECK(model->scan(world, owner, *owner.get<Transform>(), sonar, c1, 0.0) ==
              AcousticScanStatus::Completed);
        CHECK(model->scan(world, owner, *owner.get<Transform>(), sonar, c2, 0.0) ==
              AcousticScanStatus::Completed);
        REQUIRE(c1.contacts.size() == 1);
        REQUIRE(c2.contacts.size() == 1);
        CHECK(c1.contacts.front().snr_db == doctest::Approx(c2.contacts.front().snr_db));
    }
}

TEST_CASE("default environment model and SimulationKernel configure, validate, compose, and "
          "persist maritime thermocline state") {
    SimulationKernel kernel;
    kernel.reset(404);

    // Default state leaves both sea-state and thermocline unconfigured.
    auto ms = kernel.get_maritime_state();
    CHECK_FALSE(ms.configured);
    CHECK_FALSE(ms.thermocline_configured);

    // Fail-closed validation rejects invalid thermocline inputs without mutating state.
    CHECK_THROWS_AS(kernel.set_maritime_thermocline(0.0, 10.0), std::invalid_argument);
    CHECK_THROWS_AS(kernel.set_maritime_thermocline(-25.0, 10.0), std::invalid_argument);
    CHECK_THROWS_AS(kernel.set_maritime_thermocline(std::numeric_limits<double>::quiet_NaN(), 10.0),
                    std::invalid_argument);
    CHECK_THROWS_AS(kernel.set_maritime_thermocline(50.0, -1.0), std::invalid_argument);
    CHECK_THROWS_AS(kernel.set_maritime_thermocline(50.0, std::numeric_limits<double>::infinity()),
                    std::invalid_argument);
    ms = kernel.get_maritime_state();
    CHECK_FALSE(ms.configured);
    CHECK_FALSE(ms.thermocline_configured);

    // Configuring thermocline alone keeps sea-state on platform fallback.
    kernel.set_maritime_thermocline(50.0, 11.5);
    ms = kernel.get_maritime_state();
    CHECK_FALSE(ms.configured);
    CHECK(ms.thermocline_configured);
    CHECK(ms.sonic_layer_depth_m == doctest::Approx(50.0));
    CHECK(ms.thermocline_loss_db == doctest::Approx(11.5));

    // Verify acoustic integration through the maintained DefaultEnvironmentModel provider:
    // thermocline_configured=true + configured=false preserves ShipPlatform sea-state fallback
    // while applying the explicit thermocline loss.
    auto default_env = make_default_environment_model();
    default_env->set_maritime_thermocline(50.0, 11.5);
    auto acoustic = make_default_acoustic_model();
    auto scan_with_default_env = [&](double owner_z, double target_z, double ship_sea_state) {
        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        world.set<StableIdentityState>({3, 88});
        world.set<EnvironmentModelRef>({default_env.get()});

        const double dz = target_z - owner_z;
        const double dx = std::sqrt(std::max(1.0, 2000.0 * 2000.0 - dz * dz));
        ShipPlatform ship{};
        ship.sea_state = ship_sea_state;
        ship.wave_period_s = 8.0;
        auto owner = world.entity()
                         .set<KeyEntity>({UnitType::Ship})
                         .set<StableEntitySerial>({1})
                         .set<Transform>({0.0, 0.0, owner_z, 90.0, 0.0, 0.0})
                         .set<Velocity>({0.0, 0.0, 0.0})
                         .set<ShipPlatform>(ship);
        world.entity()
            .set<KeyEntity>({UnitType::Submarine})
            .set<StableEntitySerial>({2})
            .set<Transform>({dx, 0.0, target_z, 0.0, 0.0, 0.0})
            .set<Velocity>({10.0, 0.0, 0.0})
            .set<SubmarinePlatform>({});
        Sonar sonar{};
        sonar.max_range_m = 10000.0;
        sonar.detection_threshold_db = -100.0;
        sonar.ambient_noise_db = 50.0;
        sonar.baffle_exclusion_deg = 0.0;
        sonar.layer_break_penalty_db = 4.0;
        sonar.passive_only = true;
        sonar.mode = static_cast<int>(SonarMode::Passive);
        ContactList contacts{};
        acoustic->scan(world, owner, *owner.get<Transform>(), sonar, contacts, 0.0);
        REQUIRE(contacts.contacts.size() == 1);
        return contacts.contacts.front().snr_db;
    };

    const double calm_same = scan_with_default_env(-10.0, -30.0, 0.0);
    const double calm_cross = scan_with_default_env(-10.0, -80.0, 0.0);
    const double rough_same = scan_with_default_env(-10.0, -30.0, 4.0);
    CHECK(calm_same - calm_cross == doctest::Approx(11.5));
    // Platform sea-state fallback still raises ambient noise when configured=false.
    CHECK(calm_same > rough_same);

    // Setting sea-state override preserves the active thermocline.
    kernel.set_maritime_state(3.0, 135.0, 7.0);
    ms = kernel.get_maritime_state();
    CHECK(ms.configured);
    CHECK(ms.sea_state == doctest::Approx(3.0));
    CHECK(ms.thermocline_configured);
    CHECK(ms.sonic_layer_depth_m == doctest::Approx(50.0));
    CHECK(ms.thermocline_loss_db == doctest::Approx(11.5));

    // Scenario-settings serialization round-trips thermocline state cleanly.
    const std::string encoded = runtime::contracts::serialize_native_scenario_settings(kernel);
    SimulationKernel restored;
    restored.reset(405);
    const std::vector<std::uint8_t> bytes(encoded.begin(), encoded.end());
    REQUIRE(runtime::contracts::restore_native_scenario_settings(restored, bytes));
    const auto restored_ms = restored.get_maritime_state();
    CHECK(restored_ms.configured);
    CHECK(restored_ms.sea_state == doctest::Approx(3.0));
    CHECK(restored_ms.thermocline_configured);
    CHECK(restored_ms.sonic_layer_depth_m == doctest::Approx(50.0));
    CHECK(restored_ms.thermocline_loss_db == doctest::Approx(11.5));

    // Legacy 14-key environment payload (without thermocline keys) still restores cleanly with
    // thermocline_configured=false while preserving sea-state override.
    {
        auto legacy_doc = nlohmann::json::parse(encoded);
        auto &env_obj = legacy_doc.at("environment");
        env_obj.erase("thermocline_configured");
        env_obj.erase("sonic_layer_depth_m");
        env_obj.erase("thermocline_loss_db");
        const std::string legacy_str = legacy_doc.dump();
        const std::vector<std::uint8_t> legacy_bytes(legacy_str.begin(), legacy_str.end());
        SimulationKernel legacy_target;
        legacy_target.reset(406);
        legacy_target.set_maritime_thermocline(80.0, 14.0);
        REQUIRE(runtime::contracts::restore_native_scenario_settings(legacy_target, legacy_bytes));
        const auto legacy_ms = legacy_target.get_maritime_state();
        CHECK(legacy_ms.configured);
        CHECK(legacy_ms.sea_state == doctest::Approx(3.0));
        CHECK_FALSE(legacy_ms.thermocline_configured);
        CHECK(legacy_ms.sonic_layer_depth_m == doctest::Approx(0.0));
        CHECK(legacy_ms.thermocline_loss_db == doctest::Approx(0.0));
    }

    // Semantically invalid serialized maritime/thermocline settings MUST be rejected without
    // mutating existing target state (R2-01).
    {
        auto encode_f64_hex = [](double value) {
            constexpr char hex[] = "0123456789abcdef";
            std::uint64_t bits = std::bit_cast<std::uint64_t>(value);
            std::string out(16, '0');
            for (std::size_t idx = 0; idx < out.size(); ++idx) {
                out[out.size() - idx - 1] = hex[bits & 0xfU];
                bits >>= 4U;
            }
            return out;
        };

        SimulationKernel protected_target;
        protected_target.reset(407);
        protected_target.set_maritime_state(2.0, 90.0, 6.0);
        protected_target.set_maritime_thermocline(75.0, 12.5);

        const auto base_doc = nlohmann::json::parse(encoded);
        const std::vector<std::pair<std::string, nlohmann::json>> invalid_cases = {
            {"zero_depth",
             [&] {
                 auto d = base_doc;
                 d["environment"]["sonic_layer_depth_m"] = encode_f64_hex(0.0);
                 return d;
             }()},
            {"negative_depth",
             [&] {
                 auto d = base_doc;
                 d["environment"]["sonic_layer_depth_m"] = encode_f64_hex(-15.0);
                 return d;
             }()},
            {"nan_depth",
             [&] {
                 auto d = base_doc;
                 d["environment"]["sonic_layer_depth_m"] =
                     encode_f64_hex(std::numeric_limits<double>::quiet_NaN());
                 return d;
             }()},
            {"inf_loss",
             [&] {
                 auto d = base_doc;
                 d["environment"]["thermocline_loss_db"] =
                     encode_f64_hex(std::numeric_limits<double>::infinity());
                 return d;
             }()},
            {"negative_loss",
             [&] {
                 auto d = base_doc;
                 d["environment"]["thermocline_loss_db"] = encode_f64_hex(-1.0);
                 return d;
             }()},
            {"unconfigured_negative_depth",
             [&] {
                 auto d = base_doc;
                 d["environment"]["thermocline_configured"] = false;
                 d["environment"]["sonic_layer_depth_m"] = encode_f64_hex(-5.0);
                 return d;
             }()},
            {"sea_state_out_of_range",
             [&] {
                 auto d = base_doc;
                 d["environment"]["sea_state"] = encode_f64_hex(13.0);
                 return d;
             }()},
            {"wave_period_below_min",
             [&] {
                 auto d = base_doc;
                 d["environment"]["wave_period_s"] = encode_f64_hex(1.0);
                 return d;
             }()},
            {"wave_heading_out_of_range",
             [&] {
                 auto d = base_doc;
                 d["environment"]["wave_heading_deg"] = encode_f64_hex(360.0);
                 return d;
             }()},
            {"nan_sea_state",
             [&] {
                 auto d = base_doc;
                 d["environment"]["maritime_configured"] = false;
                 d["environment"]["sea_state"] =
                     encode_f64_hex(std::numeric_limits<double>::quiet_NaN());
                 return d;
             }()},
        };

        for (const auto &[label, bad_doc] : invalid_cases) {
            CAPTURE(label);
            const std::string bad_str = bad_doc.dump();
            const std::vector<std::uint8_t> bad_bytes(bad_str.begin(), bad_str.end());
            CHECK_FALSE(
                runtime::contracts::restore_native_scenario_settings(protected_target, bad_bytes));
            const auto unchanged = protected_target.get_maritime_state();
            CHECK(unchanged.configured);
            CHECK(unchanged.sea_state == doctest::Approx(2.0));
            CHECK(unchanged.wave_heading_deg == doctest::Approx(90.0));
            CHECK(unchanged.wave_period_s == doctest::Approx(6.0));
            CHECK(unchanged.thermocline_configured);
            CHECK(unchanged.sonic_layer_depth_m == doctest::Approx(75.0));
            CHECK(unchanged.thermocline_loss_db == doctest::Approx(12.5));
        }

        // Direct provider restore_settings() enforces the same validation boundary atomically.
        IEnvironmentModel::Settings exported{};
        REQUIRE(default_env->export_settings(&exported));
        IEnvironmentModel::Settings invalid_direct = exported;
        invalid_direct.maritime_state.thermocline_configured = true;
        invalid_direct.maritime_state.sonic_layer_depth_m = -20.0;
        CHECK_FALSE(default_env->restore_settings(invalid_direct));
        const auto env_after = default_env->get_maritime_state();
        CHECK(env_after.thermocline_configured);
        CHECK(env_after.sonic_layer_depth_m == doctest::Approx(50.0));
        CHECK(env_after.thermocline_loss_db == doctest::Approx(11.5));
    }

    // clear_maritime_thermocline preserves sea-state; clear_maritime_state clears both.
    kernel.clear_maritime_thermocline();
    ms = kernel.get_maritime_state();
    CHECK(ms.configured);
    CHECK_FALSE(ms.thermocline_configured);
    CHECK(ms.sonic_layer_depth_m == doctest::Approx(0.0));
    CHECK(ms.thermocline_loss_db == doctest::Approx(0.0));

    kernel.set_maritime_thermocline(40.0, 9.0);
    kernel.clear_maritime_state();
    ms = kernel.get_maritime_state();
    CHECK_FALSE(ms.configured);
    CHECK_FALSE(ms.thermocline_configured);
}
