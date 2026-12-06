#include "core/engine/simulation_kernel.h"
#include "core/interfaces/environment_model.h"
#include "core/interfaces/sensor_model.h"
#include "components/systems/ew.h"
#include "content/unit_definition_loader.h"

#include <doctest/doctest.h>
#include <cmath>

namespace {
struct VisibilityEnvironment final : IEnvironmentModel {
    bool visible = true;
    AtmosphericData get_atmosphere_at(double, double, double) override { return {}; }
    double get_terrain_elevation(double, double) override { return 0.0; }
    bool check_line_of_sight(double, double, double, double, double, double) override {
        return visible;
    }
    double get_weather_attenuation(double, double, double, double, double, double, int) override {
        return 0.0;
    }
    Vec3 get_sun_direction() override { return {0.0, 0.0, -1.0}; }
    TerrainCell get_terrain_at(double, double) override { return {}; }
    void clear_zones() override {}
    void add_zone(const std::string &, double, double, double, double, double,
                  SurfaceType) override {}
};

struct ScanRig {
    SimulationKernel kernel;
    VisibilityEnvironment environment;
    flecs::entity owner, target;
    ScanRig() {
        kernel.reset(186);
        owner = kernel.spawn_unit(Side::Blue, "Aircraft", 0, 0, 5000, 0, 0, 0, 0, 200, 0);
        target = kernel.spawn_unit(Side::Red, "Aircraft", 0, 1000, 4000, 180, 0, 0, 0, 200, 0);
        auto lease = kernel.acquire_world_lease();
        lease.world().set<EnvironmentModelRef>({&environment});
        target.set<RWR>({}).remove<Jammer>().remove<RCSProfile>();
    }
    Sensor probe(SensorType type = SensorType::Radar) {
        auto s = make_unit_definition_default_sensor();
        s.type = static_cast<int>(type);
        s.max_range = 100000;
        s.fov_deg = 120;
        s.detection_prob = 1.0;
        s.reference_range_m = 1000;
        s.reference_snr_db = 100;
        s.reference_rcs_m2 = 5;
        s.range_power = 8;
        s.aspect_influence = 0;
        s.bearing_noise_std = 0;
        s.range_noise_std = 0;
        s.velocity_noise_std = 0;
        s.doppler_notch_width = 25;
        s.sea_clutter_enabled = false;
        s.antenna_height_m = 0;
        s.target_height_bias_m = 0;
        return s;
    }
    ContactList scan(const Sensor &s) {
        auto lease = kernel.acquire_world_lease();
        ContactList contacts;
        lease.world().get<SensorModelRef>()->model->scan(lease.world(), owner,
                                                         *owner.get<Transform>(), s, contacts, 0.0);
        return contacts;
    }
    void place_target(double y, double z = 5000) {
        auto t = *target.get<Transform>();
        t.y = y;
        t.z = z;
        target.set<Transform>(t);
    }
};
} // namespace

TEST_SUITE("sensor_scan_boundaries") {
    TEST_CASE("only authored air look-down radar uses target-ground clutter notch") {
        for (auto type :
             {SensorType::Radar, SensorType::Infrared, SensorType::Visual, SensorType::ESM}) {
            CAPTURE(type);
            ScanRig rig;
            auto s = rig.probe(type);
            if (type == SensorType::ESM) {
                rig.owner.set<ESMReceiver>({});
                rig.target.set<Sensor>(rig.probe());
            }
            // Matched-speed tail chase has zero relative closing rate, but the
            // target's radial ground speed is well outside the clutter notch.
            const auto moving = rig.scan(s);
            REQUIRE(moving.contacts.size() == 1);
            rig.target.set<Velocity>({200, 0, 0});
            const auto beaming = rig.scan(s);
            REQUIRE(beaming.contacts.size() == 1);
            const double loss = moving.contacts.front().snr_db - beaming.contacts.front().snr_db;
            CHECK(loss == doctest::Approx(type == SensorType::Radar ? 10.0 : 0.0));
            if (type == SensorType::Radar) {
                s.environment_domain = static_cast<int>(SensorEnvironmentDomain::SurfaceMaritime);
                REQUIRE(rig.scan(s).contacts.size() == 1);
                CHECK(rig.scan(s).contacts.front().snr_db ==
                      doctest::Approx(moving.contacts.front().snr_db));
                s.environment_domain = static_cast<int>(SensorEnvironmentDomain::Air);
                s.doppler_notch_width = 0;
                CHECK(rig.scan(s).contacts.front().snr_db ==
                      doctest::Approx(moving.contacts.front().snr_db));
                s.doppler_notch_width = 25;
                rig.place_target(1000, 6000); // Look-up has no ground clutter.
                CHECK(rig.scan(s).contacts.front().snr_db ==
                      doctest::Approx(moving.contacts.front().snr_db));
            }
        }
    }

    TEST_CASE("one-way illumination survives missing returns and self-protection jamming") {
        for (int mode = 0; mode < 3; ++mode) {
            CAPTURE(mode);
            ScanRig rig;
            auto s = rig.probe();
            s.max_range = 10000;
            rig.place_target(mode == 0 ? 12500 : 5000);
            if (mode == 1) s.detection_prob = 0;
            if (mode == 2) {
                Jammer jammer{};
                jammer.is_active = true;
                jammer.power_watts = 10000;
                jammer.bandwidth_mhz = 100;
                jammer.effective_angle = 360;
                jammer.burn_through_reference_m = 1;
                rig.target.set<Jammer>(jammer);
            }
            CHECK(rig.scan(s).contacts.empty());
            const auto *rwr = rig.target.get<RWR>();
            REQUIRE(rwr->detected_radar_ids.size() == 1);
            CHECK(rwr->detected_radar_ids.front() == rig.owner.id());
            CHECK(rwr->locking_radar_ids.empty());
        }
    }

    TEST_CASE("illumination still requires range beam horizon and line of sight") {
        for (int mode = 0; mode < 4; ++mode) {
            CAPTURE(mode);
            ScanRig rig;
            auto s = rig.probe();
            s.max_range = 10000;
            rig.place_target(12500);
            if (mode == 0) rig.place_target(16000);
            if (mode == 1) rig.owner.set<Transform>({0, 0, 5000, 180, 0, 0});
            if (mode == 2) rig.environment.visible = false;
            if (mode == 3) {
                rig.owner.set<Transform>({0, 0, 0, 0, 0, 0});
                rig.place_target(12500, 0);
            }
            CHECK(rig.scan(s).contacts.empty());
            CHECK(rig.target.get<RWR>()->detected_radar_ids.empty());
        }
    }

    TEST_CASE("decoy signatures remain modality-specific") {
        ScanRig rig;
        Decoy decoy{};
        decoy.kind = DecoyKind::Flare;
        decoy.signature = 500;
        rig.target.set<Decoy>(decoy);
        CHECK(rig.scan(rig.probe()).contacts.empty());
        CHECK(rig.scan(rig.probe(SensorType::Infrared)).contacts.size() == 1);
        decoy.kind = DecoyKind::Chaff;
        rig.target.set<Decoy>(decoy);
        CHECK(rig.scan(rig.probe()).contacts.size() == 1);
        CHECK(rig.scan(rig.probe(SensorType::Infrared)).contacts.empty());
    }
}
