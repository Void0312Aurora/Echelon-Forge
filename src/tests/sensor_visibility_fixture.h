#pragma once

#include "core/interfaces/environment_model.h"
#include <functional>

namespace sensor_fixture {
struct VisibilityEnvironment final : IEnvironmentModel {
    bool visible = true;
    int calls = 0;
    std::function<void(int)> on_los;
    AtmosphericData get_atmosphere_at(double, double, double) override { return {}; }
    double get_terrain_elevation(double, double) override { return 0.0; }
    bool check_line_of_sight(double, double, double, double, double, double) override {
        ++calls;
        if (on_los) on_los(calls);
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
} // namespace sensor_fixture
