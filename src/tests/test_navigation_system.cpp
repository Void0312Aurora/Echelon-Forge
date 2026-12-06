#include "components/systems/navigation.h"
#include "core/interfaces/environment_model.h"
#include "systems/system_contribution_registry.h"
#include "systems/systems/navigation_system.h"

#include <doctest/doctest.h>

#include <limits>

namespace {

struct NavigationTestEnvironment final : IEnvironmentModel {
    double terrain_elevation_m = 0.0;
    double queried_x = 0.0;
    double queried_y = 0.0;

    AtmosphericData get_atmosphere_at(double, double, double) override { return {}; }
    double get_terrain_elevation(double x, double y) override {
        queried_x = x;
        queried_y = y;
        return terrain_elevation_m;
    }
    bool check_line_of_sight(double, double, double, double, double, double) override {
        return true;
    }
    double get_weather_attenuation(double, double, double, double, double, double, int) override {
        return 0.0;
    }
    Vec3 get_sun_direction() override { return {0.0, 0.0, 1.0}; }
    TerrainCell get_terrain_at(double, double) override {
        return {terrain_elevation_m, SurfaceType::Concrete, 1.0, 0.0, 0.0, 0.0};
    }
    void clear_zones() override {}
    void add_zone(const std::string &, double, double, double, double, double,
                  SurfaceType) override {}
};

} // namespace

TEST_SUITE("navigation_system") {
    TEST_CASE("radar altitude measures terrain clearance while barometric altitude stays MSL") {
        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        NavigationTestEnvironment environment;
        world.set<EnvironmentModelRef>({&environment});
        register_navigation_system(world);
        auto aircraft = world.entity().set<EGI>({}).set<Velocity>({});

        struct Sample {
            double terrain_m;
            double altitude_m;
            double expected_agl_m;
        };
        for (const auto sample :
             {Sample{480.0, 500.0, 20.0}, Sample{-100.0, -80.0, 20.0}, Sample{-100.0, 50.0, 150.0},
              Sample{480.0, 480.0, 0.0}, Sample{480.0, 470.0, 0.0}}) {
            CAPTURE(sample.terrain_m);
            CAPTURE(sample.altitude_m);
            environment.terrain_elevation_m = sample.terrain_m;
            aircraft.set<Transform>({1200.0, -3400.0, sample.altitude_m, 0.0, 0.0, 0.0});
            world.progress(0.05f);
            const auto &navigation = *aircraft.get<EGI>();
            CHECK(navigation.alt_radar_m == doctest::Approx(sample.expected_agl_m));
            CHECK(navigation.alt_baro_m == doctest::Approx(sample.altitude_m));
            CHECK(environment.queried_x == doctest::Approx(1200.0));
            CHECK(environment.queried_y == doctest::Approx(-3400.0));
        }
    }

    TEST_CASE("missing or non-finite terrain retains the flat-ground fallback") {
        flecs::world world;
        runtime::systems::register_default_component_contributions(world);
        register_navigation_system(world);
        auto aircraft = world.entity().set<EGI>({}).set<Velocity>({});
        NavigationTestEnvironment environment;
        for (int binding = 0; binding < 3; ++binding) {
            CAPTURE(binding);
            if (binding == 1) world.set<EnvironmentModelRef>({nullptr});
            if (binding == 2) world.set<EnvironmentModelRef>({&environment});
            for (double terrain :
                 {std::numeric_limits<double>::quiet_NaN(), std::numeric_limits<double>::infinity(),
                  -std::numeric_limits<double>::infinity()}) {
                environment.terrain_elevation_m = terrain;
                for (double altitude : {500.0, -80.0}) {
                    aircraft.set<Transform>({0.0, 0.0, altitude, 0.0, 0.0, 0.0});
                    world.progress(0.05f);
                    CHECK(aircraft.get<EGI>()->alt_radar_m ==
                          doctest::Approx(altitude > 0.0 ? altitude : 0.0));
                }
            }
        }
    }
}
