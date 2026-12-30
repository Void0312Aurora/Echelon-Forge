#include "core/interfaces/environment_model.h"
#include "models/environment/default_environment_resources.h"
#include "models/environment/default_environment_snapshot.h"
#include "models/environment/eastern_plain_fixture_data.h"
#include "echelon_forge/kernel/file_bytes.h"
#include "echelon_forge/kernel/hash.h"

#ifdef EF_ENVIRONMENT_TESTING
#include "models/environment/testing/default_environment_test_access.h"
#endif

#include <bit>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <vector>
#include <algorithm>
#include <cctype>
#include <limits>
#include <stdexcept>
#include <numbers>
#include <type_traits>

#include <nlohmann/json.hpp>

#include "models/environment/elevation_partition_index.h"

namespace {

struct WeatherZoneImpl {
    Vec3 center;
    double radius;
    double visual_attenuation;
    double ir_attenuation;
};

struct Zone {
    std::string name;
    Vec3 center;
    double width;   // X-size or Diameter
    double length;  // Y-size (0 if circle)
    double heading; // Degrees
    int type;       // 0=Rect, 1=Circle

    // Properties
    IEnvironmentModel::SurfaceType surface;
    double friction;
    double roughness;
    double vegetation_density;
    double runway_heading; // If runway
    int z_order;           // Higher = Top (Overlays others)
};

using environment::TerrainFeatureGeometry;
using environment::TerrainGridGeometry;
using environment::TerrainRasterData;
namespace frozen = environment::eastern_plain;
using runtime::environment::TerrainTransferScope;
constexpr std::string_view kTerrainClosure = "terrain-closure.v1";
constexpr std::string_view kHeldOverlayClosure = "terrain-closure.held-overlay.v1";

struct RasterGrid {
    IEnvironmentModel::TerrainRasterLayout layout =
        IEnvironmentModel::TerrainRasterLayout::RowMajor;
    Vec3 origin;       // Bottom-Left Corner (Min X, Min Y)
    double resolution; // Meters per cell
    double step_x = 0.0;
    double step_y = 0.0;
    int width;  // Number of columns (X)
    int height; // Number of rows (Y)
    std::vector<IEnvironmentModel::SurfaceType>
        data; // Row-major (y * width + x) (Or standard image layout)
    std::vector<double> elevation;
    std::vector<std::uint8_t> landcover;
    std::vector<TerrainFeatureGeometry> river_features;
    std::vector<TerrainFeatureGeometry> bridge_features;
    std::vector<TerrainFeatureGeometry> tree_line_features;
    std::vector<TerrainFeatureGeometry> settlement_features;
    // Exact owner-verified bytes are the selection. Geometry is rebuilt from
    // these on restore, not accepted as an independently editable layer.
    std::vector<std::uint8_t> field_overlay_bytes;
    [[nodiscard]] bool has_field_overlay() const noexcept { return !field_overlay_bytes.empty(); }
    bool metric_source_raster = false;
    bool eastern_plain_fixture = false;
    std::string horizontal_frame;
    std::string vertical_datum;
    std::string elevation_source;
    std::string surface_source;
    std::string tile_id;
    // Immutable logical-cell summaries survive exact storage permutations.
    // A new raster starts without this disposable, lazily built query cache.
    mutable std::shared_ptr<const environment::ElevationPartitionIndex> elevation_partitions;

    const environment::ElevationPartitionIndex &partition_index() const {
        if (!elevation_partitions) {
            auto candidate = std::make_shared<const environment::ElevationPartitionIndex>(
                width, height, [this](int col, int row) {
                    return elevation[storage_index(static_cast<std::size_t>(col),
                                                   static_cast<std::size_t>(row))];
                });
            elevation_partitions = std::move(candidate);
        }
        return *elevation_partitions;
    }

    std::optional<std::array<double, 2>>
    elevation_range(runtime::environment::TerrainCellBounds bounds) const {
        return partition_index().range(bounds, [this](int col, int row) {
            return elevation[storage_index(static_cast<std::size_t>(col),
                                           static_cast<std::size_t>(row))];
        });
    }

    static double distance_squared_to_segment(double x, double y, double x1, double y1, double x2,
                                              double y2) {
        const double dx = x2 - x1;
        const double dy = y2 - y1;
        const double length_squared = dx * dx + dy * dy;
        const double projection =
            length_squared > 0.0
                ? std::clamp(((x - x1) * dx + (y - y1) * dy) / length_squared, 0.0, 1.0)
                : 0.0;
        const double nearest_x = x1 + projection * dx;
        const double nearest_y = y1 + projection * dy;
        const double offset_x = x - nearest_x;
        const double offset_y = y - nearest_y;
        return offset_x * offset_x + offset_y * offset_y;
    }

    static bool point_in_polygon(double x, double y,
                                 const std::vector<std::pair<double, double>> &points) {
        bool inside = false;
        if (points.size() < 3) return false;
        for (std::size_t i = 0, j = points.size() - 1; i < points.size(); j = i++) {
            const auto &[xi, yi] = points[i];
            const auto &[xj, yj] = points[j];
            const bool crosses =
                ((yi > y) != (yj > y)) && (x < (xj - xi) * (y - yi) / (yj - yi) + xi);
            if (crosses) inside = !inside;
        }
        return inside;
    }

    static bool contains(const TerrainFeatureGeometry &feature, double x, double y) {
        if (feature.polygon && point_in_polygon(x, y, feature.points)) return true;
        const double radius = std::max(0.0, feature.width_m * 0.5);
        const double threshold = radius * radius;
        for (std::size_t i = 1; i < feature.points.size(); ++i) {
            if (distance_squared_to_segment(x, y, feature.points[i - 1].first,
                                            feature.points[i - 1].second, feature.points[i].first,
                                            feature.points[i].second) <= threshold) {
                return true;
            }
        }
        return false;
    }

    bool bridge_at(double x, double y) const {
        return std::any_of(bridge_features.begin(), bridge_features.end(),
                           [x, y](const auto &feature) { return contains(feature, x, y); });
    }

    bool river_at(double x, double y) const {
        return std::any_of(river_features.begin(), river_features.end(),
                           [x, y](const auto &feature) { return contains(feature, x, y); });
    }

    double cell_step_x() const { return step_x != 0.0 ? step_x : resolution; }
    double cell_step_y() const { return step_y != 0.0 ? step_y : resolution; }

    std::size_t storage_index(std::size_t col, std::size_t row) const {
        return layout == IEnvironmentModel::TerrainRasterLayout::RowMajor
                   ? row * static_cast<std::size_t>(width) + col
                   : col * static_cast<std::size_t>(height) + row;
    }

    // The cell containing (x, y). Every raster lookup (surface, elevation,
    // landcover, slope) resolves through this one cell definition.
    bool cell_for(double x, double y, long long &col, long long &row) const {
        const double sx = cell_step_x();
        const double sy = cell_step_y();
        if (!std::isfinite(sx) || !std::isfinite(sy) || sx == 0.0 || sy == 0.0 || width <= 0 ||
            height <= 0) {
            return false;
        }
        const double col_f = (x - origin.x) / sx;
        const double row_f = (y - origin.y) / sy;
        if (!std::isfinite(col_f) || !std::isfinite(row_f) || col_f <= -0.5 || row_f <= -0.5 ||
            col_f >= static_cast<double>(width) - 0.5 ||
            row_f >= static_cast<double>(height) - 0.5) {
            return false;
        }
        col = static_cast<long long>(std::llround(col_f));
        row = static_cast<long long>(std::llround(row_f));
        return col >= 0 && row >= 0 && col < width && row < height &&
               std::abs(col_f - static_cast<double>(col)) <= 0.51 &&
               std::abs(row_f - static_cast<double>(row)) <= 0.51;
    }

    bool index_for(double x, double y, std::size_t &index) const {
        long long col = 0;
        long long row = 0;
        if (!cell_for(x, y, col, row)) return false;
        index = storage_index(static_cast<std::size_t>(col), static_cast<std::size_t>(row));
        return index < static_cast<std::size_t>(width) * static_cast<std::size_t>(height);
    }

    // Elevation gradient (dz/dx, dz/dy) at the cell containing (x, y), read
    // from raster cells only. Per axis the half window is `half_span_m` in
    // whole cells of that axis (at least one, the finest difference the grid
    // holds) and is clamped to the raster, so no sample lies outside it: at an
    // edge cell the difference is one-sided, and the window always contains
    // the query cell. The divisor is the metric distance between the two
    // sampled cell centres. Returns false off the raster, or when an axis
    // holds a single cell, since no in-raster difference then exists.
    bool elevation_gradient(double x, double y, double half_span_m, double &east_gradient,
                            double &north_gradient) const {
        long long col = 0;
        long long row = 0;
        if (!cell_for(x, y, col, row) || !std::isfinite(half_span_m) || half_span_m <= 0.0 ||
            elevation.size() !=
                static_cast<std::size_t>(width) * static_cast<std::size_t>(height)) {
            return false;
        }
        const auto clamped_window = [half_span_m](long long centre, long long count, double step,
                                                  long long &low, long long &high) {
            const long long half =
                std::max<long long>(1, std::llround(half_span_m / std::abs(step)));
            low = std::max<long long>(0, centre - half);
            high = std::min<long long>(count - 1, centre + half);
            return high > low;
        };
        long long west = 0;
        long long east = 0;
        long long first_row = 0;
        long long last_row = 0;
        if (!clamped_window(col, width, cell_step_x(), west, east) ||
            !clamped_window(row, height, cell_step_y(), first_row, last_row)) {
            return false;
        }
        const auto at = [this](long long sample_col, long long sample_row) {
            return elevation[storage_index(static_cast<std::size_t>(sample_col),
                                           static_cast<std::size_t>(sample_row))];
        };
        // Rows advance by the signed `step_y`, so this is dz/dy in the world frame.
        east_gradient =
            (at(east, row) - at(west, row)) / (static_cast<double>(east - west) * cell_step_x());
        north_gradient = (at(col, last_row) - at(col, first_row)) /
                         (static_cast<double>(last_row - first_row) * cell_step_y());
        return std::isfinite(east_gradient) && std::isfinite(north_gradient);
    }

    // Helper: World (x,y) -> Grid Index
    bool get_surface(double x, double y, IEnvironmentModel::SurfaceType &out_type) const {
        std::size_t idx = 0;
        if (index_for(x, y, idx) && idx < data.size()) {
            out_type = data[idx];
            return true;
        }
        return false;
    }

    bool get_elevation(double x, double y, double &out_elevation) const {
        std::size_t idx = 0;
        if (index_for(x, y, idx) && idx < elevation.size()) {
            out_elevation = elevation[idx];
            return std::isfinite(out_elevation);
        }
        return false;
    }

    bool get_landcover(double x, double y, std::uint8_t &out_code) const {
        std::size_t idx = 0;
        if (index_for(x, y, idx) && idx < landcover.size()) {
            out_code = landcover[idx];
            return true;
        }
        return false;
    }
};

using Json = nlohmann::json;

std::optional<IEnvironmentModel::TerrainSurfaceClass> terrain_surface_class(std::uint8_t code) {
    using Surface = IEnvironmentModel::TerrainSurfaceClass;
    switch (code) {
    case 10:
        return Surface::TreeCover;
    case 20:
        return Surface::Shrubland;
    case 30:
        return Surface::Grassland;
    case 40:
        return Surface::Cropland;
    case 50:
        return Surface::BuiltUp;
    case 60:
        return Surface::BareGround;
    case 70:
        return Surface::SnowIce;
    case 80:
        return Surface::Water;
    case 90:
        return Surface::Wetland;
    case 95:
        return Surface::Mangroves;
    case 100:
        return Surface::MossLichen;
    default:
        return std::nullopt;
    }
}

bool json_finite_pair(const Json &value, double &first, double &second) {
    if (!value.is_array() || value.size() != 2 || !value[0].is_number() || !value[1].is_number()) {
        return false;
    }
    first = value[0].get<double>();
    second = value[1].get<double>();
    return std::isfinite(first) && std::isfinite(second);
}

bool matches_fixed_file(const std::vector<std::uint8_t> &bytes, const frozen::FilePin &pin) {
    return bytes.size() == pin.byte_length &&
           echelon_forge::kernel::sha256_hex(
               {reinterpret_cast<const char *>(bytes.data()), bytes.size()}) == pin.sha256;
}

// Hash and interpret the same owned read; descriptor/vector originals are
// identity evidence only and never select runtime metadata or payload paths.
bool read_fixed_file(const std::filesystem::path &root, const frozen::FilePin &pin,
                     std::vector<std::uint8_t> &bytes) {
    std::error_code error;
    const auto path = std::filesystem::canonical(root / pin.relative_path, error);
    if (error || !echelon_forge::kernel::is_resolved_resource_child(root, path) ||
        !echelon_forge::kernel::read_size_checked_file_bytes(path, pin.byte_length, bytes)) {
        return false;
    }
    return matches_fixed_file(bytes, pin);
}

bool fixed_fixture_root(const std::filesystem::path &selected, std::filesystem::path &root) {
    std::error_code error;
    root = std::filesystem::canonical(selected, error);
    return !error && std::filesystem::is_directory(root, error) && !error;
}

std::vector<float> decode_elevation_f32le(const std::vector<std::uint8_t> &bytes) {
    static_assert(sizeof(float) == 4 && std::numeric_limits<float>::is_iec559);
    std::vector<float> values(bytes.size() / 4);
    for (std::size_t i = 0; i < values.size(); ++i) {
        const std::size_t offset = i * 4;
        const auto bits = static_cast<std::uint32_t>(bytes[offset]) |
                          (static_cast<std::uint32_t>(bytes[offset + 1]) << 8) |
                          (static_cast<std::uint32_t>(bytes[offset + 2]) << 16) |
                          (static_cast<std::uint32_t>(bytes[offset + 3]) << 24);
        values[i] = std::bit_cast<float>(bits);
    }
    return values;
}

bool valid_grid(const TerrainGridGeometry &grid, std::size_t &cells) {
    if (grid.rows <= 0 || grid.columns <= 0 || grid.rows > std::numeric_limits<int>::max() ||
        grid.columns > std::numeric_limits<int>::max() || !std::isfinite(grid.origin_x_m) ||
        !std::isfinite(grid.origin_y_m) || !std::isfinite(grid.step_x_m) ||
        !std::isfinite(grid.step_y_m) || grid.step_x_m == 0.0 || grid.step_y_m == 0.0) {
        return false;
    }
    const auto rows = static_cast<std::size_t>(grid.rows);
    const auto columns = static_cast<std::size_t>(grid.columns);
    if (rows > std::numeric_limits<std::size_t>::max() / columns) return false;
    cells = rows * columns;
    if (cells > std::numeric_limits<std::size_t>::max() / sizeof(double)) return false;
    return std::isfinite(grid.origin_x_m + static_cast<double>(grid.columns - 1) * grid.step_x_m) &&
           std::isfinite(grid.origin_y_m + static_cast<double>(grid.rows - 1) * grid.step_y_m);
}

bool validate_features(std::vector<TerrainFeatureGeometry> &features) {
    for (auto &feature : features) {
        if (!std::isfinite(feature.width_m) || feature.width_m < 0.0 ||
            feature.points.size() < (feature.polygon ? 3U : 2U) ||
            (!feature.polygon && feature.width_m == 0.0)) {
            return false;
        }
        for (const auto &[x, y] : feature.points) {
            if (!std::isfinite(x) || !std::isfinite(y)) return false;
        }
        if (feature.polygon && feature.points.front() != feature.points.back()) {
            feature.points.push_back(feature.points.front());
        }
    }
    return true;
}

bool field_overlay_evidence_is_held(const Json &evidence) {
    if (!evidence.is_object()) return false;
    for (const char *key :
         {"metadata_only", "no_runtime_setup_application", "no_movement_release",
          "no_passability_release", "no_los_cover_release", "no_fire_control_release"}) {
        if (!evidence.value(key, false)) return false;
    }
    return true;
}

bool decode_field_overlay(const std::vector<std::uint8_t> &bytes, const RasterGrid &base,
                          std::vector<TerrainFeatureGeometry> &tree_lines,
                          std::vector<TerrainFeatureGeometry> &settlements) {
    const Json root = Json::parse(bytes.begin(), bytes.end());
    if (root.value("contract_version", "") != "field_overlay.v1" ||
        !field_overlay_evidence_is_held(root.value("evidence", Json{}))) {
        return false;
    }
    const auto &entries = root.value("entries", Json{});
    if (!entries.is_array()) return false;

    const double min_x = std::min(base.origin.x, base.origin.x + (base.width - 1) * base.step_x);
    const double min_y = std::min(base.origin.y, base.origin.y + (base.height - 1) * base.step_y);
    const double extent_x = std::abs(base.step_x) * static_cast<double>(base.width - 1);
    const double extent_y = std::abs(base.step_y) * static_cast<double>(base.height - 1);
    constexpr double kOverlayExtentToleranceM = 2.0;
    auto translated_point = [&](const Json &value, std::pair<double, double> &out) {
        double logical_x = 0.0;
        double logical_y = 0.0;
        if (!json_finite_pair(value, logical_x, logical_y) ||
            logical_x < -kOverlayExtentToleranceM || logical_y < -kOverlayExtentToleranceM ||
            logical_x > extent_x + kOverlayExtentToleranceM ||
            logical_y > extent_y + kOverlayExtentToleranceM) {
            return false;
        }
        out = {min_x + logical_x, min_y + logical_y};
        return true;
    };

    for (const auto &entry : entries) {
        if (!entry.is_object()) return false;
        const std::string kind = entry.value("overlay_kind", "");
        if (kind != "tree_line" && kind != "settlement_anchor" && kind != "settlement_structure") {
            continue;
        }
        if (!field_overlay_evidence_is_held(entry.value("evidence", Json{}))) return false;
        const auto &geometry = entry.value("geometry", Json{});
        if (!geometry.is_object()) return false;
        const std::string geometry_type = geometry.value("geometry_type", "");
        TerrainFeatureGeometry parsed;
        parsed.polygon = geometry_type == "polygon";
        if (geometry_type == "point") {
            std::pair<double, double> point;
            if (!translated_point(geometry.value("point", Json{}), point)) return false;
            parsed.points.push_back(point);
        } else if (geometry_type == "line" || parsed.polygon) {
            const auto &raw_points = geometry.value("points", Json{});
            if (!raw_points.is_array() || raw_points.size() < 2) return false;
            for (const auto &raw_point : raw_points) {
                std::pair<double, double> point;
                if (!translated_point(raw_point, point)) return false;
                parsed.points.push_back(point);
            }
            if (parsed.polygon && parsed.points.front() != parsed.points.back()) {
                parsed.points.push_back(parsed.points.front());
            }
        } else {
            return false;
        }
        if (kind == "tree_line") {
            tree_lines.push_back(std::move(parsed));
        } else {
            settlements.push_back(std::move(parsed));
        }
    }
    return !tree_lines.empty() || !settlements.empty();
}

double distance_squared_to_field_feature(const TerrainFeatureGeometry &feature, double x, double y,
                                         bool &inside, double &nearest_x, double &nearest_y) {
    inside = false;
    if (feature.points.empty()) return std::numeric_limits<double>::infinity();
    if (feature.points.size() == 1) {
        nearest_x = feature.points.front().first;
        nearest_y = feature.points.front().second;
        return RasterGrid::distance_squared_to_segment(x, y, nearest_x, nearest_y, nearest_x,
                                                       nearest_y);
    }
    if (feature.polygon && RasterGrid::point_in_polygon(x, y, feature.points)) {
        inside = true;
        nearest_x = x;
        nearest_y = y;
        return 0.0;
    }
    double best = std::numeric_limits<double>::infinity();
    for (std::size_t i = 1; i < feature.points.size(); ++i) {
        const double x1 = feature.points[i - 1].first;
        const double y1 = feature.points[i - 1].second;
        const double x2 = feature.points[i].first;
        const double y2 = feature.points[i].second;
        const double dx = x2 - x1;
        const double dy = y2 - y1;
        const double length_squared = dx * dx + dy * dy;
        const double projection =
            length_squared > 0.0
                ? std::clamp(((x - x1) * dx + (y - y1) * dy) / length_squared, 0.0, 1.0)
                : 0.0;
        const double candidate_x = x1 + projection * dx;
        const double candidate_y = y1 + projection * dy;
        const double candidate = RasterGrid::distance_squared_to_segment(x, y, x1, y1, x2, y2);
        if (candidate < best) {
            best = candidate;
            nearest_x = candidate_x;
            nearest_y = candidate_y;
        }
    }
    return best;
}

IEnvironmentModel::SurfaceType surface_for_landcover(std::uint8_t code) {
    switch (code) {
    case 80: // permanent water
        return IEnvironmentModel::SurfaceType::Water;
    case 0: // unknown/nodata must not become silently traversable
        return IEnvironmentModel::SurfaceType::Obstacle;
    case 50: // built-up
        return IEnvironmentModel::SurfaceType::HardPacked;
    default:
        return IEnvironmentModel::SurfaceType::SoftDirt;
    }
}

double vegetation_density_for_landcover(std::uint8_t code) {
    switch (code) {
    case 10: // tree cover
        return 0.90;
    case 20: // shrubland
        return 0.70;
    case 30: // grassland
        return 0.35;
    case 40: // cropland
        return 0.45;
    case 90: // herbaceous wetland
    case 95: // mangroves
        return 0.80;
    default:
        return 0.50;
    }
}

class DefaultEnvironmentModel : public IEnvironmentModel {
    std::vector<WeatherZoneImpl> weather_zones_;
    std::vector<Zone> zones_;
    RasterGrid raster_layer_;
    double base_wind_speed_mps_ = 10.0;
    double base_wind_dir_from_deg_ = 270.0; // Wind "from" West => blowing to East (+X)
    double wind_shear_mps_per_km_ = 4.0;    // Matches legacy (h/250 => +4 m/s per km)
    // Defaults match the historical fixed sun vector {0, 0.7071, 0.7071}.
    double sun_azimuth_deg_ = 0.0;    // NAV: 0=North, CW positive
    double sun_elevation_deg_ = 45.0; // above horizon
    MaritimeState maritime_state_{};
    geodesy::GeodeticAnchor geodetic_anchor_ = geodesy::kDefaultGeodeticAnchor;
    bool flat_terrain_ = false;
    std::shared_ptr<const void> elevation_epoch_ = std::make_shared<const int>(0);
    std::uint64_t elevation_revision_ = 0;
    std::uint64_t elevation_representation_revision_ = 0;
    std::shared_ptr<const void> wind_epoch_ = std::make_shared<const int>(0);
    std::uint64_t wind_revision_ = 0;

#ifdef EF_ENVIRONMENT_TESTING
    friend class environment::DefaultEnvironmentTestAccess;
#endif
    friend bool environment::export_eastern_plain_terrain_closure(
        IEnvironmentModel &, runtime::environment::TerrainResourceClosure *, TerrainTransferScope);
    friend bool environment::restore_eastern_plain_terrain_closure(
        IEnvironmentModel &, const runtime::environment::TerrainResourceClosure &);
    friend bool environment::export_eastern_plain_companion_settings(IEnvironmentModel &,
                                                                     IEnvironmentModel::Settings *,
                                                                     TerrainTransferScope);
    friend bool environment::restore_eastern_plain_environment(
        IEnvironmentModel &, const IEnvironmentModel::Settings &,
        const runtime::environment::TerrainResourceClosure &, TerrainTransferScope);

    bool replace_raster(TerrainRasterData data, bool eastern_plain_fixture = false,
                        std::vector<std::uint8_t> overlay = {}) {
        const auto &grid = data.elevation_grid;
        const auto &landcover_grid = data.landcover_grid;
        std::size_t cells = 0;
        std::size_t landcover_cells = 0;
        if (!valid_grid(grid, cells) || !valid_grid(landcover_grid, landcover_cells) ||
            grid.rows != landcover_grid.rows || grid.columns != landcover_grid.columns ||
            std::abs(grid.origin_x_m - landcover_grid.origin_x_m) > 1.0e-6 ||
            std::abs(grid.origin_y_m - landcover_grid.origin_y_m) > 1.0e-6 ||
            std::abs(grid.step_x_m - landcover_grid.step_x_m) > 1.0e-9 ||
            std::abs(grid.step_y_m - landcover_grid.step_y_m) > 1.0e-9 ||
            data.elevation.size() != cells || data.landcover.size() != landcover_cells) {
            return false;
        }
        try {
            if (!validate_features(data.rivers) || !validate_features(data.bridges)) return false;
            RasterGrid candidate;
            candidate.origin = {grid.origin_x_m, grid.origin_y_m, 0.0};
            candidate.resolution = std::abs(grid.step_x_m);
            candidate.step_x = grid.step_x_m;
            candidate.step_y = grid.step_y_m;
            candidate.width = static_cast<int>(grid.columns);
            candidate.height = static_cast<int>(grid.rows);
            candidate.metric_source_raster = true;
            candidate.eastern_plain_fixture = eastern_plain_fixture;
            candidate.horizontal_frame = std::move(data.horizontal_frame);
            candidate.vertical_datum = std::move(data.vertical_datum);
            candidate.elevation_source = std::move(data.elevation_source);
            candidate.surface_source = std::move(data.surface_source);
            candidate.tile_id = std::move(data.tile_id);
            candidate.river_features = std::move(data.rivers);
            candidate.bridge_features = std::move(data.bridges);
            candidate.landcover = std::move(data.landcover);
            candidate.elevation.resize(cells);
            candidate.data.resize(cells);
            for (std::size_t i = 0; i < cells; ++i) {
                if (!std::isfinite(data.elevation[i])) return false;
                candidate.elevation[i] = static_cast<double>(data.elevation[i]);
                candidate.data[i] = surface_for_landcover(candidate.landcover[i]);
            }
            // Decode against the unpublished raster, never the previous World.
            if (!overlay.empty() && (!eastern_plain_fixture ||
                                     !install_verified_overlay(candidate, std::move(overlay))))
                return false;
            // A raster-only selection clears its predecessor's companion overlay.
            // No member of the active raster changes on any failed candidate.
            raster_layer_ = std::move(candidate);
            flat_terrain_ = false;
            ++elevation_revision_;
            ++elevation_representation_revision_;
            return true;
        } catch (const std::bad_alloc &) {
            return false;
        } catch (const std::length_error &) {
            return false;
        }
    }

    static void append_u32(std::vector<std::uint8_t> &out, std::uint32_t value) {
        for (unsigned shift = 0; shift < 32; shift += 8)
            out.push_back(static_cast<std::uint8_t>((value >> shift) & 0xffU));
    }

    static void append_u64(std::vector<std::uint8_t> &out, std::uint64_t value) {
        for (unsigned shift = 0; shift < 64; shift += 8)
            out.push_back(static_cast<std::uint8_t>((value >> shift) & 0xffU));
    }

    static void append_f64(std::vector<std::uint8_t> &out, double value) {
        append_u64(out, std::bit_cast<std::uint64_t>(value));
    }

    static void append_string(std::vector<std::uint8_t> &out, const std::string &value) {
        if (value.size() > std::numeric_limits<std::uint32_t>::max())
            throw std::length_error("terrain closure string is too large");
        append_u32(out, static_cast<std::uint32_t>(value.size()));
        out.insert(out.end(), value.begin(), value.end());
    }

    static void append_feature(std::vector<std::uint8_t> &out,
                               const TerrainFeatureGeometry &feature) {
        append_u32(out, static_cast<std::uint32_t>(feature.points.size()));
        append_f64(out, feature.width_m);
        out.push_back(feature.polygon ? 1U : 0U);
        for (const auto &[x, y] : feature.points) {
            append_f64(out, x);
            append_f64(out, y);
        }
    }

    static bool read_u32(const std::vector<std::uint8_t> &bytes, std::size_t &cursor,
                         std::uint32_t &out) {
        if (cursor > bytes.size() || bytes.size() - cursor < 4) return false;
        out = static_cast<std::uint32_t>(bytes[cursor]) |
              (static_cast<std::uint32_t>(bytes[cursor + 1]) << 8U) |
              (static_cast<std::uint32_t>(bytes[cursor + 2]) << 16U) |
              (static_cast<std::uint32_t>(bytes[cursor + 3]) << 24U);
        cursor += 4;
        return true;
    }

    static bool read_u64(const std::vector<std::uint8_t> &bytes, std::size_t &cursor,
                         std::uint64_t &out) {
        if (cursor > bytes.size() || bytes.size() - cursor < 8) return false;
        out = 0;
        for (unsigned shift = 0; shift < 64; shift += 8)
            out |= static_cast<std::uint64_t>(bytes[cursor++]) << shift;
        return true;
    }

    static bool read_f64(const std::vector<std::uint8_t> &bytes, std::size_t &cursor, double &out) {
        std::uint64_t bits = 0;
        if (!read_u64(bytes, cursor, bits)) return false;
        out = std::bit_cast<double>(bits);
        return std::isfinite(out);
    }

    static bool read_string(const std::vector<std::uint8_t> &bytes, std::size_t &cursor,
                            std::string &out) {
        std::uint32_t size = 0;
        if (!read_u32(bytes, cursor, size) || size > bytes.size() - cursor) return false;
        out.assign(reinterpret_cast<const char *>(bytes.data() + cursor), size);
        cursor += size;
        return true;
    }

    static bool read_feature(const std::vector<std::uint8_t> &bytes, std::size_t &cursor,
                             TerrainFeatureGeometry &out) {
        std::uint32_t count = 0;
        if (!read_u32(bytes, cursor, count) || count > 10'000'000U ||
            !read_f64(bytes, cursor, out.width_m) || cursor >= bytes.size()) {
            return false;
        }
        out.polygon = bytes[cursor++] != 0;
        if (count < (out.polygon ? 3U : 2U)) return false;
        out.points.reserve(count);
        for (std::uint32_t index = 0; index < count; ++index) {
            double x = 0.0;
            double y = 0.0;
            if (!read_f64(bytes, cursor, x) || !read_f64(bytes, cursor, y)) return false;
            out.points.emplace_back(x, y);
        }
        return std::isfinite(out.width_m) && out.width_m >= 0.0;
    }

    bool export_terrain_closure(runtime::environment::TerrainResourceClosure *out,
                                TerrainTransferScope scope) const {
        const bool held = raster_layer_.has_field_overlay();
        if (out == nullptr || !raster_layer_.eastern_plain_fixture ||
            (held && scope != TerrainTransferScope::WorldHistory) ||
            !raster_layer_.metric_source_raster || raster_layer_.width <= 0 ||
            raster_layer_.height <= 0) {
            return false;
        }
        std::vector<std::uint8_t> payload;
        const auto magic = held ? kHeldOverlayClosure : kTerrainClosure;
        payload.insert(payload.end(), magic.begin(), magic.end());
        payload.push_back(0);
        append_u32(payload, static_cast<std::uint32_t>(raster_layer_.width));
        append_u32(payload, static_cast<std::uint32_t>(raster_layer_.height));
        append_f64(payload, raster_layer_.origin.x);
        append_f64(payload, raster_layer_.origin.y);
        append_f64(payload, raster_layer_.step_x);
        append_f64(payload, raster_layer_.step_y);
        payload.push_back(raster_layer_.layout == TerrainRasterLayout::ColumnMajor ? 1U : 0U);
        append_string(payload, raster_layer_.horizontal_frame);
        append_string(payload, raster_layer_.vertical_datum);
        append_string(payload, raster_layer_.elevation_source);
        append_string(payload, raster_layer_.surface_source);
        append_string(payload, raster_layer_.tile_id);
        const std::size_t cells = static_cast<std::size_t>(raster_layer_.width) *
                                  static_cast<std::size_t>(raster_layer_.height);
        append_u64(payload, static_cast<std::uint64_t>(cells));
        for (int row = 0; row < raster_layer_.height; ++row) {
            for (int col = 0; col < raster_layer_.width; ++col) {
                const auto index = raster_layer_.storage_index(col, row);
                append_f64(payload, raster_layer_.elevation.at(index));
                payload.push_back(raster_layer_.landcover.at(index));
            }
        }
        append_u32(payload, static_cast<std::uint32_t>(raster_layer_.river_features.size()));
        for (const auto &feature : raster_layer_.river_features)
            append_feature(payload, feature);
        append_u32(payload, static_cast<std::uint32_t>(raster_layer_.bridge_features.size()));
        for (const auto &feature : raster_layer_.bridge_features)
            append_feature(payload, feature);
        if (held) {
            const auto &bytes = raster_layer_.field_overlay_bytes;
            payload.insert(payload.end(), bytes.begin(), bytes.end());
        }
        out->resource_id = "eastern_plain.metric_terrain";
        out->exact_version = "1";
        out->descriptor_pin = {"raw-file-sha256.v1",
                               std::string(frozen::kExpectedBundleJson.sha256)};
        out->horizontal_frame = frozen::kHorizontalFrame;
        out->vertical_datum = frozen::kVerticalDatum;
        out->elevation_unit = "metre";
        out->coverage_id = frozen::kTileId;
        out->payload_sha256 = echelon_forge::kernel::sha256_hex(
            {reinterpret_cast<const char *>(payload.data()), payload.size()});
        out->payload = std::move(payload);
        return true;
    }

    bool restore_terrain_closure(const runtime::environment::TerrainResourceClosure &closure,
                                 TerrainTransferScope scope) {
        if (raster_layer_.has_field_overlay() ||
            closure.resource_id != "eastern_plain.metric_terrain" || closure.exact_version != "1" ||
            closure.descriptor_pin.profile != "raw-file-sha256.v1" ||
            closure.descriptor_pin.digest != frozen::kExpectedBundleJson.sha256 ||
            closure.horizontal_frame != frozen::kHorizontalFrame ||
            closure.vertical_datum != frozen::kVerticalDatum || closure.elevation_unit != "metre" ||
            closure.coverage_id != frozen::kTileId) {
            return false;
        }
        try {
            const auto &bytes = closure.payload;
            if (closure.payload_sha256 !=
                echelon_forge::kernel::sha256_hex(
                    {reinterpret_cast<const char *>(bytes.data()), bytes.size()}))
                return false;
            const bool held =
                bytes.size() > kHeldOverlayClosure.size() &&
                std::equal(kHeldOverlayClosure.begin(), kHeldOverlayClosure.end(), bytes.begin());
            if (held && scope != TerrainTransferScope::WorldHistory) return false;
            const auto magic = held ? kHeldOverlayClosure : kTerrainClosure;
            if (bytes.size() <= magic.size() ||
                !std::equal(magic.begin(), magic.end(), bytes.begin()) || bytes[magic.size()] != 0)
                return false;
            std::size_t cursor = magic.size() + 1;
            std::uint32_t width = 0, height = 0;
            double origin_x = 0.0, origin_y = 0.0, step_x = 0.0, step_y = 0.0;
            if (!read_u32(bytes, cursor, width) || !read_u32(bytes, cursor, height) || width == 0 ||
                height == 0 || width > std::numeric_limits<int>::max() ||
                height > std::numeric_limits<int>::max() || !read_f64(bytes, cursor, origin_x) ||
                !read_f64(bytes, cursor, origin_y) || !read_f64(bytes, cursor, step_x) ||
                !read_f64(bytes, cursor, step_y) || step_x == 0.0 || step_y == 0.0 ||
                cursor >= bytes.size())
                return false;
            if (bytes[cursor] > 1U) return false;
            const bool column_major = bytes[cursor++] == 1U;
            if (width != static_cast<std::uint32_t>(frozen::kShape[1]) ||
                height != static_cast<std::uint32_t>(frozen::kShape[0]) ||
                origin_x != frozen::kOriginXYM[0] || origin_y != frozen::kOriginXYM[1] ||
                step_x != frozen::kStepXYM[0] || step_y != frozen::kStepXYM[1])
                return false;
            std::string horizontal, vertical, elevation_source, surface_source, tile;
            if (!read_string(bytes, cursor, horizontal) || !read_string(bytes, cursor, vertical) ||
                !read_string(bytes, cursor, elevation_source) ||
                !read_string(bytes, cursor, surface_source) || !read_string(bytes, cursor, tile)) {
                return false;
            }
            std::uint64_t cells = 0;
            const std::uint64_t expected_cells = static_cast<std::uint64_t>(width) * height;
            if (!read_u64(bytes, cursor, cells) || cells != expected_cells || cells > 20'000'000ULL)
                return false;
            TerrainRasterData data;
            data.elevation_grid = {static_cast<std::int64_t>(height),
                                   static_cast<std::int64_t>(width),
                                   origin_x,
                                   origin_y,
                                   step_x,
                                   step_y};
            data.landcover_grid = data.elevation_grid;
            data.elevation.resize(static_cast<std::size_t>(cells));
            data.landcover.resize(static_cast<std::size_t>(cells));
            for (std::size_t index = 0; index < data.elevation.size(); ++index) {
                double elevation = 0.0;
                if (!read_f64(bytes, cursor, elevation) || cursor >= bytes.size()) return false;
                data.elevation[index] = static_cast<float>(elevation);
                data.landcover[index] = bytes[cursor++];
            }
            std::uint32_t river_count = 0, bridge_count = 0;
            if (!read_u32(bytes, cursor, river_count) || river_count > 100'000U) return false;
            data.rivers.resize(river_count);
            for (auto &feature : data.rivers)
                if (!read_feature(bytes, cursor, feature)) return false;
            if (!read_u32(bytes, cursor, bridge_count) || bridge_count > 100'000U) return false;
            data.bridges.resize(bridge_count);
            for (auto &feature : data.bridges)
                if (!read_feature(bytes, cursor, feature)) return false;
            // The optional tail is exactly one pinned evidence file. Neither
            // an outer digest nor a caller-supplied length selects its contents.
            std::vector<std::uint8_t> overlay;
            if (held) {
                if (bytes.size() - cursor != frozen::kFieldOverlayJson.byte_length) return false;
                overlay.assign(bytes.begin() + static_cast<std::ptrdiff_t>(cursor), bytes.end());
                if (!matches_fixed_file(overlay, frozen::kFieldOverlayJson)) return false;
                cursor = bytes.size();
            }
            if (cursor != bytes.size() || horizontal != frozen::kHorizontalFrame ||
                vertical != frozen::kVerticalDatum || tile != frozen::kTileId ||
                elevation_source != frozen::kElevationSource ||
                surface_source != frozen::kSurfaceSource)
                return false;
            // A self-consistent digest is not admission of a different raster.
            // Verify original byte pins and the literal setup geometry too.
            std::vector<std::uint8_t> elevation_raw;
            elevation_raw.reserve(data.elevation.size() * sizeof(float));
            for (float value : data.elevation)
                append_u32(elevation_raw, std::bit_cast<std::uint32_t>(value));
            const auto digest = [](const auto &raw) {
                return echelon_forge::kernel::sha256_hex(
                    {reinterpret_cast<const char *>(raw.data()), raw.size()});
            };
            if (digest(elevation_raw) != frozen::kExpectedRastersElevationF32Le.sha256 ||
                digest(data.landcover) != frozen::kExpectedRastersLandcoverU8.sha256 ||
                data.rivers.size() != frozen::kHydrologyFeatures.size())
                return false;
            const auto same_geometry = [](const TerrainFeatureGeometry &actual,
                                          const frozen::Feature &expected) {
                return actual.width_m == expected.width_m && actual.polygon == expected.polygon &&
                       actual.points.size() == expected.points.size() &&
                       std::equal(actual.points.begin(), actual.points.end(),
                                  expected.points.begin());
            };
            for (std::size_t index = 0; index < data.rivers.size(); ++index)
                if (!same_geometry(data.rivers[index], frozen::kHydrologyFeatures[index]))
                    return false;
            std::size_t bridge_index = 0;
            for (const auto &feature : frozen::kRoadFeatures) {
                const bool bridge =
                    std::any_of(feature.attributes.begin(), feature.attributes.end(),
                                [](const auto &attribute) {
                                    const auto *value = std::get_if<bool>(&attribute.value);
                                    return attribute.name == "bridge" && value != nullptr && *value;
                                });
                if (bridge && (bridge_index >= data.bridges.size() ||
                               !same_geometry(data.bridges[bridge_index++], feature)))
                    return false;
            }
            if (bridge_index != data.bridges.size()) return false;
            data.horizontal_frame = std::move(horizontal);
            data.vertical_datum = std::move(vertical);
            data.elevation_source = std::move(elevation_source);
            data.surface_source = std::move(surface_source);
            data.tile_id = std::move(tile);
            // Layout permutation allocates too: prepare both operations before
            // replacing any live raster or changing a source revision.
            DefaultEnvironmentModel candidate;
            if (!candidate.replace_raster(std::move(data), true)) return false;
            if (column_major &&
                !candidate.set_terrain_raster_layout(TerrainRasterLayout::ColumnMajor))
                return false;
            runtime::environment::TerrainResourceClosure canonical;
            if (held && !install_verified_overlay(candidate.raster_layer_, std::move(overlay)))
                return false;
            if (!candidate.export_terrain_closure(&canonical, scope) || canonical.payload != bytes)
                return false;
            static_assert(std::is_nothrow_move_assignable_v<RasterGrid>);
            raster_layer_ = std::move(candidate.raster_layer_);
            flat_terrain_ = false;
            ++elevation_revision_;
            ++elevation_representation_revision_;
            return true;
        } catch (const std::exception &) {
            return false;
        }
    }

  public:
    DefaultEnvironmentModel() {
        // Initialize with default weather
        weather_zones_.push_back({{15000.0, 15000.0, 5000.0}, 3000.0, 0.8, 0.6});

        // Initialize Raster Base Layer (20km x 20km centered at Origin)
        raster_layer_.origin = {-10000.0, -10000.0, 0.0};
        raster_layer_.resolution = 100.0; // 100m per cell
        raster_layer_.step_x = raster_layer_.resolution;
        raster_layer_.step_y = raster_layer_.resolution;
        raster_layer_.width = 200;
        raster_layer_.height = 200;
        raster_layer_.data.resize(raster_layer_.width * raster_layer_.height);

        // Procedural Generation: Checkerboard Pattern (1km patches)
        for (int y = 0; y < raster_layer_.height; ++y) {
            for (int x = 0; x < raster_layer_.width; ++x) {
                // 1km = 10 cells
                bool patch = ((x / 10) + (y / 10)) % 2 == 0;
                raster_layer_.data[y * raster_layer_.width + x] =
                    patch ? IEnvironmentModel::SurfaceType::SoftDirt
                          : IEnvironmentModel::SurfaceType::HardPacked;
            }
        }

        // Initialize Default Zones
        // Zones are now loaded via API (add_zone).

        // Raster initialized above.
    }

    AtmosphericData get_atmosphere_at(double /*x*/, double /*y*/, double z) override {
        AtmosphericData data;
        constexpr double kG = 9.80665, kR = 287.0, kL = 0.0065, kT0 = 288.15, kP0 = 101325.0;
        double h = std::max(0.0, z);
        if (h < 11000.0) {
            data.temperature = kT0 - kL * h;
            data.pressure = kP0 * std::pow(1.0 - kL * h / kT0, kG / (kR * kL));
        } else {
            constexpr double kT11 = 216.65, kP11 = 22632.1;
            data.temperature = kT11;
            data.pressure = kP11 * std::exp(-kG * (h - 11000.0) / (kR * kT11));
        }
        data.air_density = data.pressure / (kR * data.temperature);
        data.speed_of_sound = std::sqrt(1.4 * kR * data.temperature);

        // Wind (world frame). dir_from is NAV: 0=N, CW positive. Convert to a "to" unit vector.
        double dir_to_deg = std::fmod(base_wind_dir_from_deg_ + 180.0, 360.0);
        if (dir_to_deg < 0.0) dir_to_deg += 360.0;
        double dir_to_rad = dir_to_deg * std::numbers::pi_v<double> / 180.0;
        double ux = std::sin(dir_to_rad);
        double uy = std::cos(dir_to_rad);

        double alt_km = h / 1000.0;
        double speed_mps = base_wind_speed_mps_ + wind_shear_mps_per_km_ * alt_km;
        if (speed_mps < 0.0) speed_mps = 0.0;
        data.wind_velocity = {ux * speed_mps, uy * speed_mps, 0.0};
        return data;
    }

    std::optional<runtime::state::StateSourceReference>
    terrain_elevation_source_reference() const override {
        std::string representation = "default_environment.terrain.gaussian.binary64";
        if (flat_terrain_) {
            representation = "default_environment.terrain.flat.binary64";
        } else if (raster_layer_.metric_source_raster) {
            representation = raster_layer_.layout == TerrainRasterLayout::RowMajor
                                 ? "default_environment.terrain.metric_raster.row_major"
                                 : "default_environment.terrain.metric_raster.column_major";
        }
        return runtime::state::StateSourceReference{runtime::state::StateKind::Field,
                                                    "environment.terrain.elevation",
                                                    elevation_revision_,
                                                    std::move(representation),
                                                    elevation_representation_revision_,
                                                    elevation_epoch_};
    }

    std::optional<runtime::state::StateSourceReference>
    wind_field_source_reference() const override {
        return runtime::state::StateSourceReference{
            runtime::state::StateKind::Field,
            "environment.atmosphere.wind",
            wind_revision_,
            "default_environment.wind.nav_from_linear_altitude.binary64",
            0,
            wind_epoch_};
    }

    bool has_external_terrain_resource() const noexcept override {
        return raster_layer_.metric_source_raster;
    }

    std::optional<runtime::environment::TerrainElevationRegion>
    read_terrain_elevation_region(runtime::environment::TerrainCellBounds bounds) const override {
        if (flat_terrain_ || !raster_layer_.metric_source_raster ||
            raster_layer_.horizontal_frame.empty() || raster_layer_.vertical_datum.empty() ||
            !runtime::environment::TerrainCellBounds{0, 0, raster_layer_.width,
                                                     raster_layer_.height}
                 .contains(bounds))
            return std::nullopt;
        const auto extrema = raster_layer_.elevation_range(bounds);
        if (!extrema) return std::nullopt;
        return make_terrain_elevation_region(
            *terrain_elevation_source_reference(), bounds,
            {raster_layer_.horizontal_frame, raster_layer_.vertical_datum, raster_layer_.origin.x,
             raster_layer_.origin.y, raster_layer_.step_x, raster_layer_.step_y,
             raster_layer_.width, raster_layer_.height, raster_layer_.elevation_source,
             raster_layer_.tile_id,
             raster_layer_.eastern_plain_fixture ? std::string(frozen::kExpectedBundleJson.sha256)
                                                 : std::string{}},
            (*extrema)[0], (*extrema)[1]);
    }

    bool set_terrain_raster_layout(TerrainRasterLayout layout) override {
        if ((layout != TerrainRasterLayout::RowMajor &&
             layout != TerrainRasterLayout::ColumnMajor) ||
            !raster_layer_.metric_source_raster || flat_terrain_) {
            return false;
        }
        if (layout == raster_layer_.layout) return true;
        // Allocate and populate all candidate arrays before publishing any of
        // them. Existing geometry, feature overlays and admission pins survive.
        auto candidate = raster_layer_;
        candidate.layout = layout;
        for (int row = 0; row < raster_layer_.height; ++row) {
            for (int col = 0; col < raster_layer_.width; ++col) {
                const auto from = raster_layer_.storage_index(col, row);
                const auto to = candidate.storage_index(col, row);
                candidate.data[to] = raster_layer_.data[from];
                candidate.elevation[to] = raster_layer_.elevation[from];
                candidate.landcover[to] = raster_layer_.landcover[from];
            }
        }
        raster_layer_ = std::move(candidate);
        ++elevation_representation_revision_;
        return true;
    }

    double get_terrain_elevation(double x, double y) override {
        if (flat_terrain_) {
            return 0.0;
        }
        double raster_elevation = 0.0;
        if (raster_layer_.metric_source_raster &&
            raster_layer_.get_elevation(x, y, raster_elevation)) {
            return raster_elevation;
        }
        constexpr double kPeakX = 25000.0, kPeakY = 25000.0, kPeakH = 2000.0, kSigmaSq = 25000000.0;
        double d2 = (x - kPeakX) * (x - kPeakX) + (y - kPeakY) * (y - kPeakY);
        return kPeakH * std::exp(-d2 / (2.0 * kSigmaSq));
    }

    double get_ground_slope_deg(double x, double y) override {
        // The procedural and `flat` surfaces are defined everywhere, so the
        // interface's central difference never leaves them.
        if (!raster_layer_.metric_source_raster || flat_terrain_) {
            return IEnvironmentModel::get_ground_slope_deg(x, y);
        }
        // Over the measured raster, elevation beyond the edge is the
        // procedural fallback, not terrain, so the gradient is taken from
        // raster cells only. The documented 5 m half span is kept and expressed
        // in whole cells; on the 1 m Arnis grid inland this is the same +/-5
        // cell difference as before.
        double east_gradient = 0.0;
        double north_gradient = 0.0;
        if (!raster_layer_.elevation_gradient(x, y, kGroundSlopeSampleHalfSpanM, east_gradient,
                                              north_gradient)) {
            return std::numeric_limits<double>::quiet_NaN();
        }
        return ground_slope_deg_from_gradient(east_gradient, north_gradient);
    }

    bool check_line_of_sight(double x1, double y1, double z1, double x2, double y2,
                             double z2) override {
        const double terrain1 = get_terrain_elevation(x1, y1);
        const double terrain2 = get_terrain_elevation(x2, y2);

        // Sea-surface LOS uses a small tolerance and sparse land sampling so
        // z=0 maritime contacts are not spuriously blocked by near-zero legacy terrain.
        constexpr double kSurfaceEndpointToleranceM = 2.0;
        constexpr double kLowReliefTerrainToleranceM = 1.0;
        constexpr double kLandObstructionThresholdM = 1.5;
        if (maritime_state_.configured && std::abs(z1) <= kSurfaceEndpointToleranceM &&
            std::abs(z2) <= kSurfaceEndpointToleranceM && terrain1 <= kLowReliefTerrainToleranceM &&
            terrain2 <= kLowReliefTerrainToleranceM) {
            constexpr int kLosSamples = 24;
            for (int i = 1; i < kLosSamples; ++i) {
                const double t = static_cast<double>(i) / static_cast<double>(kLosSamples);
                const double sx = x1 + (x2 - x1) * t;
                const double sy = y1 + (y2 - y1) * t;
                if (get_terrain_elevation(sx, sy) > kLandObstructionThresholdM) {
                    return false;
                }
            }
            return true;
        }

        constexpr double kTerrainContactToleranceM = 0.5;
        if (z1 + kTerrainContactToleranceM < terrain1 ||
            z2 + kTerrainContactToleranceM < terrain2) {
            return false;
        }
        return true;
    }

    double get_weather_attenuation(double, double, double, double, double, double, int) override {
        return 0.0; // MVP
    }

    Vec3 get_sun_direction() override {
        // Unit vector pointing toward the sun. NAV azimuth: 0=North (+Y), CW
        // positive toward East (+X); elevation above the horizon.
        const double az_rad = sun_azimuth_deg_ * std::numbers::pi_v<double> / 180.0;
        const double el_rad = sun_elevation_deg_ * std::numbers::pi_v<double> / 180.0;
        const double horizontal = std::cos(el_rad);
        return {std::sin(az_rad) * horizontal, std::cos(az_rad) * horizontal, std::sin(el_rad)};
    }

    void set_sun_direction(double azimuth_deg, double elevation_deg) override {
        sun_azimuth_deg_ = std::fmod(azimuth_deg, 360.0);
        if (sun_azimuth_deg_ < 0.0) sun_azimuth_deg_ += 360.0;
        sun_elevation_deg_ = std::clamp(elevation_deg, -90.0, 90.0);
    }

    TerrainPointObservation get_terrain_point_observation(double x, double y) override {
        TerrainPointObservation observation;
        if (!std::isfinite(x) || !std::isfinite(y)) {
            observation.availability = TerrainPointAvailability::InvalidInput;
            return observation;
        }
        // This candidate implements the loaded raw Arnis raster only. Zones,
        // bridge interpretation and synthetic scalar profiles keep their old API.
        if (!raster_layer_.metric_source_raster || flat_terrain_) return observation;

        observation.source = TerrainPointSource::ArnisMetricRaster;
        observation.horizontal_frame = raster_layer_.horizontal_frame;
        observation.vertical_datum = raster_layer_.vertical_datum;
        observation.elevation_source = raster_layer_.elevation_source;
        observation.surface_source = raster_layer_.surface_source;
        observation.tile_id = raster_layer_.tile_id;
        observation.grid_step_x_m = raster_layer_.step_x;
        observation.grid_step_y_m = raster_layer_.step_y;

        // Bound before llround in index_for, including for huge finite inputs.
        // Point-registered cells use nearest-centre lookup; outer half-cell ties
        // round outside, matching the loader's existing lookup convention.
        const double col = (x - raster_layer_.origin.x) / raster_layer_.step_x;
        const double row = (y - raster_layer_.origin.y) / raster_layer_.step_y;
        std::size_t index = 0;
        if (!std::isfinite(col) || !std::isfinite(row) || col <= -0.5 || row <= -0.5 ||
            col >= static_cast<double>(raster_layer_.width) - 0.5 ||
            row >= static_cast<double>(raster_layer_.height) - 0.5 ||
            !raster_layer_.index_for(x, y, index)) {
            observation.availability = TerrainPointAvailability::OutOfCoverage;
            return observation;
        }
        if (index >= raster_layer_.elevation.size() || index >= raster_layer_.landcover.size() ||
            !std::isfinite(raster_layer_.elevation[index])) {
            observation.availability = TerrainPointAvailability::NoData;
            return observation;
        }
        observation.landcover_code = raster_layer_.landcover[index];
        // A source byte has no surface meaning without its declared scheme.
        if (observation.surface_source != "ESA_WorldCover_2021_v200") {
            observation.availability = TerrainPointAvailability::NoData;
            return observation;
        }
        observation.surface = terrain_surface_class(*observation.landcover_code);
        if (!observation.surface.has_value()) {
            observation.availability = TerrainPointAvailability::NoData;
            return observation;
        }
        observation.elevation_m = raster_layer_.elevation[index];
        observation.availability = TerrainPointAvailability::Available;
        return observation;
    }

    TerrainCell get_terrain_at(double x, double y) override {
        TerrainCell cell;
        cell.elevation = get_terrain_elevation(x, y);

        // Default (Background)
        cell.type = SurfaceType::SoftDirt;
        cell.friction_mult = 0.1;
        cell.roughness = 0.5;
        cell.vegetation_density = 0.5; // Default scrub
        cell.runway_heading = 0.0;

        // Iterate zones (sorted by z_order high->low). First match wins.

        for (const auto &zone : zones_) {
            // Transform point to Zone Local Frame
            // Translate to center.
            double dx = x - zone.center.x;
            double dy = y - zone.center.y;

            bool inside = false;

            if (zone.type == 0) { // Rect (rotated by heading)
                // Convert NAV heading (0=N, CW) to math yaw (0=+X, CCW).
                double yaw =
                    std::fmod(90.0 - zone.heading, 360.0) * std::numbers::pi_v<double> / 180.0;
                double c = std::cos(yaw);
                double s = std::sin(yaw);

                // Local axes: length axis points along heading, width axis is perpendicular.
                double local_len = dx * c + dy * s;
                double local_wid = dx * (-s) + dy * c;

                if (std::abs(local_wid) <= zone.width / 2.0 &&
                    std::abs(local_len) <= zone.length / 2.0) {
                    inside = true;
                }
            } else if (zone.type == 1) {                            // Circle
                if (dx * dx + dy * dy <= zone.width * zone.width) { // width = radius
                    inside = true;
                }
            }

            if (inside) {
                cell.type = zone.surface;
                cell.friction_mult = zone.friction;
                cell.roughness = zone.roughness;
                cell.vegetation_density = zone.vegetation_density;
                cell.runway_heading = zone.runway_heading;
                return cell; // Priority Match
            }
        }

        // 2. Check Raster Base Layer (Grid)
        if (raster_layer_.metric_source_raster) {
            std::uint8_t landcover = 0;
            if (raster_layer_.get_landcover(x, y, landcover)) {
                // Vector semantics take precedence over the source landcover:
                // a declared bridge is traversable, while a declared river
                // corridor remains water even where the raster class is coarse.
                if (raster_layer_.bridge_at(x, y)) {
                    cell.type = SurfaceType::HardPacked;
                } else if (raster_layer_.river_at(x, y)) {
                    cell.type = SurfaceType::Water;
                } else {
                    cell.type = surface_for_landcover(landcover);
                }
                switch (cell.type) {
                case SurfaceType::HardPacked:
                    cell.friction_mult = 0.04;
                    cell.roughness = 0.2;
                    cell.vegetation_density = 0.1;
                    break;
                case SurfaceType::Water:
                    cell.friction_mult = 0.1;
                    cell.roughness = 0.0;
                    cell.vegetation_density = 0.0;
                    break;
                case SurfaceType::Obstacle:
                    cell.friction_mult = 0.0;
                    cell.roughness = 1.0;
                    cell.vegetation_density = 1.0;
                    break;
                default:
                    cell.friction_mult = 0.1;
                    cell.roughness = 0.5;
                    cell.vegetation_density = vegetation_density_for_landcover(landcover);
                    break;
                }
                return cell;
            }
            // Outside the admitted raster, fail closed rather than falling
            // back to the procedural checkerboard.
            cell.type = SurfaceType::Obstacle;
            cell.friction_mult = 0.0;
            cell.roughness = 1.0;
            cell.vegetation_density = 1.0;
            return cell;
        }
        IEnvironmentModel::SurfaceType grid_type;
        if (raster_layer_.get_surface(x, y, grid_type)) {
            cell.type = grid_type;

            // Map Type to Properties (Simple Lookup)
            switch (grid_type) {
            case SurfaceType::HardPacked:
                cell.friction_mult = 0.04;
                cell.roughness = 0.2;
                cell.vegetation_density = 0.1;
                break;
            case SurfaceType::SoftDirt:
                cell.friction_mult = 0.1;
                cell.roughness = 0.5;
                cell.vegetation_density = 0.5;
                break;
            case SurfaceType::Water:
                cell.friction_mult = 0.1;
                cell.roughness = 0.0;
                break;
            default: // Should not happen in this generator
                cell.friction_mult = 0.05;
                cell.roughness = 0.3;
                break;
            }
            return cell;
        }

        return cell; // Fallback to Initial Default (SoftDirt)
    }

    GroundFieldSemanticObservation get_ground_field_semantic_observation(double x,
                                                                         double y) override {
        GroundFieldSemanticObservation observation;
        observation.configured = raster_layer_.has_field_overlay();
        if (!observation.configured) return observation;

        auto inspect = [x, y](const std::vector<TerrainFeatureGeometry> &features, double &distance,
                              double &bearing, bool &inside) {
            double best = std::numeric_limits<double>::infinity();
            double best_x = x;
            double best_y = y;
            inside = false;
            for (const auto &feature : features) {
                bool feature_inside = false;
                double candidate_x = x;
                double candidate_y = y;
                const double candidate = distance_squared_to_field_feature(
                    feature, x, y, feature_inside, candidate_x, candidate_y);
                if (feature_inside) inside = true;
                if (candidate < best) {
                    best = candidate;
                    best_x = candidate_x;
                    best_y = candidate_y;
                }
            }
            if (!std::isfinite(best)) {
                distance = -1.0;
                bearing = 0.0;
                return;
            }
            distance = std::sqrt(std::max(0.0, best));
            if (distance > 0.0) {
                bearing = std::fmod(
                    std::atan2(best_x - x, best_y - y) * 180.0 / std::numbers::pi_v<double> + 360.0,
                    360.0);
            } else {
                bearing = 0.0;
            }
        };

        inspect(raster_layer_.tree_line_features, observation.nearest_tree_line_distance_m,
                observation.nearest_tree_line_bearing_deg, observation.in_tree_line);
        inspect(raster_layer_.settlement_features, observation.nearest_settlement_distance_m,
                observation.nearest_settlement_bearing_deg, observation.in_settlement);
        return observation;
    }

    GroundTransitionObservation get_ground_transition_observation(double from_x, double from_y,
                                                                  double to_x,
                                                                  double to_y) override {
        GroundTransitionObservation observation;
        observation.configured = raster_layer_.metric_source_raster;
        observation.distance_m = std::hypot(to_x - from_x, to_y - from_y);
        const std::size_t sample_count = std::max<std::size_t>(
            1, static_cast<std::size_t>(std::ceil(observation.distance_m / 5.0)));
        SurfaceType endpoint_surface = SurfaceType::Obstacle;
        for (std::size_t index = 0; index <= sample_count; ++index) {
            const double fraction = static_cast<double>(index) / static_cast<double>(sample_count);
            const double x = from_x + (to_x - from_x) * fraction;
            const double y = from_y + (to_y - from_y) * fraction;
            const auto terrain = get_terrain_at(x, y);
            endpoint_surface = terrain.type;
            if (raster_layer_.metric_source_raster && raster_layer_.bridge_at(x, y)) {
                observation.bridge_admitted = true;
            }
            if (terrain.type == SurfaceType::Water) {
                observation.water_blocked = true;
            } else if (terrain.type == SurfaceType::Obstacle) {
                observation.obstacle_blocked = true;
            }
        }
        observation.destination_surface =
            observation.water_blocked
                ? SurfaceType::Water
                : (observation.obstacle_blocked ? SurfaceType::Obstacle : endpoint_surface);
        observation.passable = !observation.water_blocked && !observation.obstacle_blocked;
        return observation;
    }

    TerrainLineOfSightObservation
    get_terrain_line_of_sight_observation(double from_x, double from_y, double from_height_m,
                                          double to_x, double to_y, double to_height_m) override {
        using Status = TerrainLineOfSightStatus;
        using Reason = TerrainLineOfSightUnknownReason;
        TerrainLineOfSightObservation observation;
        // Only the measured raster is an elevation authority. The procedural
        // hill and the `flat` profile are synthetic surfaces, so a sight line
        // over them is unknown rather than visible.
        if (!raster_layer_.metric_source_raster || flat_terrain_) {
            return observation;
        }
        observation.elevation_source = TerrainElevationSource::ArnisMetricRaster;
        // Sample at the raster's own metric cell size: finer sampling cannot
        // see more relief than the grid holds, coarser sampling could skip a
        // one-cell crest.
        observation.sample_spacing_m =
            std::min(std::abs(raster_layer_.step_x), std::abs(raster_layer_.step_y));
        const bool finite_input = std::isfinite(from_x) && std::isfinite(from_y) &&
                                  std::isfinite(to_x) && std::isfinite(to_y) &&
                                  std::isfinite(from_height_m) && std::isfinite(to_height_m);
        if (!finite_input || from_height_m < 0.0 || to_height_m < 0.0 ||
            !std::isfinite(observation.sample_spacing_m) || observation.sample_spacing_m <= 0.0) {
            observation.unknown_reason = Reason::InvalidInput;
            return observation;
        }
        observation.distance_m = std::hypot(to_x - from_x, to_y - from_y);
        double from_terrain = 0.0;
        double to_terrain = 0.0;
        if (!raster_layer_.get_elevation(from_x, from_y, from_terrain) ||
            !raster_layer_.get_elevation(to_x, to_y, to_terrain)) {
            observation.unknown_reason = Reason::EndpointOutsideRaster;
            return observation;
        }
        observation.from_absolute_height_m = from_terrain + from_height_m;
        observation.to_absolute_height_m = to_terrain + to_height_m;

        const std::size_t intervals =
            std::max<std::size_t>(1, static_cast<std::size_t>(std::ceil(
                                         observation.distance_m / observation.sample_spacing_m)));
        if (intervals > 1 && intervals - 1 <= std::numeric_limits<std::uint32_t>::max()) {
            long long from_col = 0, from_row = 0, to_col = 0, to_row = 0;
            const double first_fraction = 1.0 / static_cast<double>(intervals);
            const double last_fraction =
                static_cast<double>(intervals - 1) / static_cast<double>(intervals);
            const auto sample_x = [&](double fraction) {
                return from_x + (to_x - from_x) * fraction;
            };
            const auto sample_y = [&](double fraction) {
                return from_y + (to_y - from_y) * fraction;
            };
            if (raster_layer_.cell_for(sample_x(first_fraction), sample_y(first_fraction), from_col,
                                       from_row) &&
                raster_layer_.cell_for(sample_x(last_fraction), sample_y(last_fraction), to_col,
                                       to_row)) {
                // Actual rounded sample coordinates are monotone between these
                // limits; nearest-cell mapping is monotone on each signed axis.
                // Use interior limits rather than exact-real endpoint geometry.
                const runtime::environment::TerrainCellBounds bounds{
                    static_cast<int>(std::min(from_col, to_col)),
                    static_cast<int>(std::min(from_row, to_row)),
                    static_cast<int>(std::max(from_col, to_col)) + 1,
                    static_cast<int>(std::max(from_row, to_row)) + 1};
                // The same typed owner read/refinement boundary is exercised
                // by the actual LOS consumer, not only detached metadata tests.
                const auto region = read_terrain_elevation_region(bounds);
                // Legacy measured fixtures without declared frame/datum keep
                // their private optimization, but expose no typed region.
                const auto legacy_range =
                    region ? std::nullopt : raster_layer_.elevation_range(bounds);
                const double delta =
                    observation.to_absolute_height_m - observation.from_absolute_height_m;
                const auto ray_at = [&](std::size_t index) {
                    return observation.from_absolute_height_m +
                           delta * (static_cast<double>(index) / static_cast<double>(intervals));
                };
                // Use the actual rounded expression at both interior limits:
                // its finite arithmetic is monotone, unlike an assumed exact
                // real interpolation bound near cancellation/large heights.
                const double first_ray = ray_at(1), last_ray = ray_at(intervals - 1);
                const double lowest_ray = std::min(first_ray, last_ray);
                if (std::isfinite(delta) && std::isfinite(first_ray) && std::isfinite(last_ray) &&
                    (region ? region->proves_no_sample_above(lowest_ray)
                            : legacy_range && (*legacy_range)[1] <= lowest_ray)) {
                    observation.sample_count = static_cast<std::uint32_t>(intervals - 1);
                    observation.status = Status::Visible;
                    observation.unknown_reason = Reason::None;
                    return observation;
                }
            }
        }
        for (std::size_t index = 1; index < intervals; ++index) {
            const double fraction = static_cast<double>(index) / static_cast<double>(intervals);
            const double x = from_x + (to_x - from_x) * fraction;
            const double y = from_y + (to_y - from_y) * fraction;
            double terrain = 0.0;
            if (!raster_layer_.get_elevation(x, y, terrain)) {
                observation.unknown_reason = Reason::SampleOutsideRaster;
                return observation;
            }
            observation.sample_count += 1;
            const double ray =
                observation.from_absolute_height_m +
                (observation.to_absolute_height_m - observation.from_absolute_height_m) * fraction;
            if (terrain > ray) {
                observation.status = Status::Blocked;
                observation.unknown_reason = Reason::None;
                observation.has_blocking_sample = true;
                observation.blocking_x = x;
                observation.blocking_y = y;
                observation.blocking_distance_m = observation.distance_m * fraction;
                observation.blocking_terrain_height_m = terrain;
                observation.blocking_ray_height_m = ray;
                return observation;
            }
        }
        observation.status = Status::Visible;
        observation.unknown_reason = Reason::None;
        return observation;
    }

    void clear_zones() override { zones_.clear(); }

    void add_zone(const std::string &name, double x, double y, double width, double length,
                  double heading, SurfaceType surface) override {
        Zone z;
        z.name = name;
        z.center = {x, y, 0.0};
        z.width = width;
        z.length = length;
        z.heading = heading;
        z.type = 0; // Rect
        z.surface = surface;
        z.runway_heading = heading; // Assume alignment for now

        // Defaults based on type
        if (surface == SurfaceType::Concrete) {
            z.friction = 0.02;
            z.roughness = 0.0;
            z.vegetation_density = 0.0;
            z.z_order = 10;
        } else if (surface == SurfaceType::Asphalt) {
            z.friction = 0.02;
            z.roughness = 0.0;
            z.vegetation_density = 0.0;
            z.z_order = 5;
        } else {
            z.friction = 0.1;
            z.roughness = 0.5;
            z.vegetation_density = 0.5;
            z.z_order = 1;
        }

        zones_.push_back(z);
        // Keep sorted
        std::sort(zones_.begin(), zones_.end(),
                  [](const Zone &a, const Zone &b) { return a.z_order > b.z_order; });
    }

    void set_wind(double speed_mps, double dir_from_deg, double shear_mps_per_km) override {
        if (!runtime::environment::WindFieldParameters{speed_mps, dir_from_deg, shear_mps_per_km}
                 .finite()) {
            throw std::invalid_argument("wind Field requires finite parameters");
        }
        base_wind_speed_mps_ = std::max(0.0, speed_mps);
        base_wind_dir_from_deg_ = std::fmod(dir_from_deg, 360.0);
        if (base_wind_dir_from_deg_ < 0.0) base_wind_dir_from_deg_ += 360.0;
        wind_shear_mps_per_km_ = shear_mps_per_km;
        ++wind_revision_;
    }

    bool load_eastern_plain_terrain_fixture(const std::filesystem::path &fixture_root,
                                            bool with_field_overlay = false) {
        try {
            std::filesystem::path root;
            if (!fixed_fixture_root(fixture_root, root)) return false;
            std::vector<std::uint8_t> evidence;
            for (const auto &pin : frozen::kTerrainEvidenceFiles) {
                if (!read_fixed_file(root, pin, evidence)) return false;
            }
            std::vector<std::uint8_t> elevation_raw;
            TerrainRasterData data;
            if (!read_fixed_file(root, frozen::kExpectedRastersElevationF32Le, elevation_raw) ||
                !read_fixed_file(root, frozen::kExpectedRastersLandcoverU8, data.landcover)) {
                return false;
            }
            data.elevation_grid = {frozen::kShape[0],     frozen::kShape[1],
                                   frozen::kOriginXYM[0], frozen::kOriginXYM[1],
                                   frozen::kStepXYM[0],   frozen::kStepXYM[1]};
            data.landcover_grid = data.elevation_grid;
            data.elevation = decode_elevation_f32le(elevation_raw);
            data.horizontal_frame = frozen::kHorizontalFrame;
            data.vertical_datum = frozen::kVerticalDatum;
            data.elevation_source = frozen::kElevationSource;
            data.surface_source = frozen::kSurfaceSource;
            data.tile_id = frozen::kTileId;
            const auto geometry = [](const frozen::Feature &feature) {
                return TerrainFeatureGeometry{{feature.points.begin(), feature.points.end()},
                                              feature.width_m,
                                              feature.polygon};
            };
            for (const auto &feature : frozen::kHydrologyFeatures) {
                data.rivers.push_back(geometry(feature));
            }
            for (const auto &feature : frozen::kRoadFeatures) {
                const bool bridge =
                    std::any_of(feature.attributes.begin(), feature.attributes.end(),
                                [](const auto &attribute) {
                                    const auto *value = std::get_if<bool>(&attribute.value);
                                    return attribute.name == "bridge" && value != nullptr && *value;
                                });
                if (bridge) data.bridges.push_back(geometry(feature));
            }
            std::vector<std::uint8_t> overlay;
            if (with_field_overlay && !read_fixed_file(root, frozen::kFieldOverlayJson, overlay))
                return false;
            return replace_raster(std::move(data), true, std::move(overlay));
        } catch (const Json::exception &) {
            return false;
        } catch (const std::bad_alloc &) {
            return false;
        } catch (const std::length_error &) {
            return false;
        }
    }

  private:
    static bool install_verified_overlay(RasterGrid &layer, std::vector<std::uint8_t> bytes) {
        std::vector<TerrainFeatureGeometry> tree_lines;
        std::vector<TerrainFeatureGeometry> settlements;
        if (!decode_field_overlay(bytes, layer, tree_lines, settlements)) return false;
        layer.tree_line_features = std::move(tree_lines);
        layer.settlement_features = std::move(settlements);
        layer.field_overlay_bytes = std::move(bytes);
        return true;
    }

  public:
    bool load_eastern_plain_field_overlay(const std::filesystem::path &fixture_root) {
        if (!raster_layer_.eastern_plain_fixture) return false;
        try {
            std::filesystem::path root;
            std::vector<std::uint8_t> bytes;
            return fixed_fixture_root(fixture_root, root) &&
                   read_fixed_file(root, frozen::kFieldOverlayJson, bytes) &&
                   install_verified_overlay(raster_layer_, std::move(bytes));
        } catch (const Json::exception &) {
            return false;
        } catch (const std::bad_alloc &) {
            return false;
        } catch (const std::length_error &) {
            return false;
        }
    }

    void set_terrain_type(const std::string &terrain_type) override {
        std::string key = terrain_type;
        key.erase(key.begin(), std::find_if(key.begin(), key.end(),
                                            [](unsigned char c) { return !std::isspace(c); }));
        key.erase(
            std::find_if(key.rbegin(), key.rend(), [](unsigned char c) { return !std::isspace(c); })
                .base(),
            key.end());
        std::transform(key.begin(), key.end(), key.begin(),
                       [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
        if (key.empty()) {
            key = "flat";
        }
        if (key == "legacy" || key == "hill" || key == "gaussian_hill" || key == "mountain") {
            if (flat_terrain_) {
                ++elevation_revision_;
                ++elevation_representation_revision_;
            }
            flat_terrain_ = false;
            return;
        }
        if (key == "flat") {
            if (!flat_terrain_) {
                ++elevation_revision_;
                ++elevation_representation_revision_;
            }
            flat_terrain_ = true;
            return;
        }
        throw std::invalid_argument(
            "Unknown terrain_type '" + terrain_type +
            "'; expected one of: flat, gaussian_hill, hill, legacy, mountain");
    }

    void set_maritime_state(double sea_state, double wave_heading_deg,
                            double wave_period_s) override {
        maritime_state_.configured = true;
        maritime_state_.sea_state = std::clamp(sea_state, 0.0, 12.0);
        maritime_state_.wave_heading_deg = std::fmod(wave_heading_deg, 360.0);
        if (maritime_state_.wave_heading_deg < 0.0) maritime_state_.wave_heading_deg += 360.0;
        if (maritime_state_.wave_heading_deg >= 360.0) maritime_state_.wave_heading_deg = 0.0;
        maritime_state_.wave_period_s = std::max(2.0, wave_period_s);
    }

    void set_maritime_thermocline(double sonic_layer_depth_m,
                                  double thermocline_loss_db = 0.0) override {
        if (!IEnvironmentModel::is_valid_maritime_thermocline(sonic_layer_depth_m,
                                                              thermocline_loss_db)) {
            throw std::invalid_argument(
                "set_maritime_thermocline requires finite sonic_layer_depth_m > 0 and "
                "thermocline_loss_db >= 0");
        }
        maritime_state_.thermocline_configured = true;
        maritime_state_.sonic_layer_depth_m = sonic_layer_depth_m;
        maritime_state_.thermocline_loss_db = thermocline_loss_db;
    }

    void clear_maritime_thermocline() override {
        maritime_state_.thermocline_configured = false;
        maritime_state_.sonic_layer_depth_m = 0.0;
        maritime_state_.thermocline_loss_db = 0.0;
    }

    void clear_maritime_state() override { maritime_state_ = MaritimeState{}; }

    MaritimeState get_maritime_state() const override { return maritime_state_; }

    void set_geodetic_anchor(const geodesy::GeodeticAnchor &anchor) override {
        if (geodetic_anchor_.latitude_deg != anchor.latitude_deg ||
            geodetic_anchor_.longitude_deg != anchor.longitude_deg ||
            geodetic_anchor_.height_m != anchor.height_m) {
            ++elevation_revision_;
            ++wind_revision_;
        }
        geodetic_anchor_ = anchor;
    }

    geodesy::GeodeticAnchor get_geodetic_anchor() const override { return geodetic_anchor_; }

    bool export_settings(Settings *out) const override {
        // The settings codec does not carry loaded raster/overlay bytes or a
        // content identity with which a fresh child could reload them. Reject
        // a partial export instead of silently changing the child's terrain.
        if (out == nullptr || raster_layer_.metric_source_raster ||
            raster_layer_.has_field_overlay()) {
            return false;
        }
        return export_companion_settings(out, TerrainTransferScope::TerrainOnly);
    }

  private:
    bool export_companion_settings(Settings *out, TerrainTransferScope scope) const {
        if (out == nullptr ||
            (raster_layer_.has_field_overlay() && scope != TerrainTransferScope::WorldHistory) ||
            (raster_layer_.metric_source_raster && !raster_layer_.eastern_plain_fixture))
            return false;
        Settings settings{
            .wind_speed_mps = base_wind_speed_mps_,
            .wind_dir_from_deg = base_wind_dir_from_deg_,
            .wind_shear_mps_per_km = wind_shear_mps_per_km_,
            .sun_azimuth_deg = sun_azimuth_deg_,
            .sun_elevation_deg = sun_elevation_deg_,
            .maritime_state = maritime_state_,
            .geodetic_anchor = geodetic_anchor_,
            .flat_terrain = flat_terrain_,
            .zones = {},
        };
        settings.zones.reserve(zones_.size());
        for (const Zone &zone : zones_) {
            settings.zones.push_back({
                .name = zone.name,
                .center_x = zone.center.x,
                .center_y = zone.center.y,
                .center_z = zone.center.z,
                .width = zone.width,
                .length = zone.length,
                .heading_deg = zone.heading,
                .type = zone.type,
                .surface = zone.surface,
                .friction = zone.friction,
                .roughness = zone.roughness,
                .vegetation_density = zone.vegetation_density,
                .runway_heading_deg = zone.runway_heading,
                .z_order = zone.z_order,
            });
        }
        *out = std::move(settings);
        return true;
    }

    bool restore_environment(const Settings &settings,
                             const runtime::environment::TerrainResourceClosure &closure,
                             TerrainTransferScope scope) {
        if (raster_layer_.has_field_overlay() ||
            (raster_layer_.metric_source_raster && !raster_layer_.eastern_plain_fixture))
            return false;
        try {
            DefaultEnvironmentModel candidate;
            if (!candidate.restore_terrain_closure(closure, scope) ||
                !candidate.restore_settings(settings))
                return false;
            // Scalar assignments and moves are nonthrowing after all allocation,
            // decoding and domain validation. Keep this owner's epoch, never the
            // candidate's epoch or any source writer authority.
            static_assert(std::is_nothrow_move_assignable_v<RasterGrid>);
            static_assert(std::is_nothrow_move_assignable_v<decltype(zones_)>);
            raster_layer_ = std::move(candidate.raster_layer_);
            zones_ = std::move(candidate.zones_);
            base_wind_speed_mps_ = candidate.base_wind_speed_mps_;
            base_wind_dir_from_deg_ = candidate.base_wind_dir_from_deg_;
            wind_shear_mps_per_km_ = candidate.wind_shear_mps_per_km_;
            sun_azimuth_deg_ = candidate.sun_azimuth_deg_;
            sun_elevation_deg_ = candidate.sun_elevation_deg_;
            maritime_state_ = candidate.maritime_state_;
            geodetic_anchor_ = candidate.geodetic_anchor_;
            flat_terrain_ = candidate.flat_terrain_;
            ++elevation_revision_;
            ++elevation_representation_revision_;
            ++wind_revision_;
            return true;
        } catch (const std::exception &) {
            return false;
        }
    }

  public:
    // Restores exported values after validating maritime/thermocline invariants
    // against the shared setter contract before mutating any state.
    bool restore_settings(const Settings &settings) override {
        if (!IEnvironmentModel::is_valid_maritime_state(settings.maritime_state) ||
            !runtime::environment::WindFieldParameters{
                settings.wind_speed_mps, settings.wind_dir_from_deg, settings.wind_shear_mps_per_km}
                 .finite()) {
            return false;
        }
        std::vector<Zone> zones;
        zones.reserve(settings.zones.size());
        for (const ZoneSettings &zone : settings.zones) {
            zones.push_back({
                .name = zone.name,
                .center = {zone.center_x, zone.center_y, zone.center_z},
                .width = zone.width,
                .length = zone.length,
                .heading = zone.heading_deg,
                .type = zone.type,
                .surface = zone.surface,
                .friction = zone.friction,
                .roughness = zone.roughness,
                .vegetation_density = zone.vegetation_density,
                .runway_heading = zone.runway_heading_deg,
                .z_order = zone.z_order,
            });
        }
        const bool wind_changed = base_wind_speed_mps_ != settings.wind_speed_mps ||
                                  base_wind_dir_from_deg_ != settings.wind_dir_from_deg ||
                                  wind_shear_mps_per_km_ != settings.wind_shear_mps_per_km;
        base_wind_speed_mps_ = settings.wind_speed_mps;
        base_wind_dir_from_deg_ = settings.wind_dir_from_deg;
        wind_shear_mps_per_km_ = settings.wind_shear_mps_per_km;
        sun_azimuth_deg_ = settings.sun_azimuth_deg;
        sun_elevation_deg_ = settings.sun_elevation_deg;
        maritime_state_ = settings.maritime_state;
        set_geodetic_anchor(settings.geodetic_anchor);
        if (flat_terrain_ != settings.flat_terrain) {
            ++elevation_revision_;
            ++elevation_representation_revision_;
        }
        flat_terrain_ = settings.flat_terrain;
        zones_ = std::move(zones);
        if (wind_changed) ++wind_revision_;
        return true;
    }

    bool snapshot_to(DefaultEnvironmentSnapshot *out) const {
        if (out == nullptr) {
            return false;
        }
        *out = DefaultEnvironmentSnapshot{};
        out->valid = true;
        out->flat_terrain = flat_terrain_;
        out->maritime_state_configured = maritime_state_.configured;
        out->sea_state = maritime_state_.sea_state;
        out->wave_heading_deg = maritime_state_.wave_heading_deg;
        out->wave_period_s = maritime_state_.wave_period_s;
        out->raster.origin_x = raster_layer_.origin.x;
        out->raster.origin_y = raster_layer_.origin.y;
        out->raster.resolution_m = raster_layer_.resolution;
        out->raster.width = raster_layer_.width;
        out->raster.height = raster_layer_.height;
        out->raster.surface_codes.reserve(raster_layer_.data.size());
        for (int row = 0; row < raster_layer_.height; ++row) {
            for (int col = 0; col < raster_layer_.width; ++col) {
                const auto surface = raster_layer_.data[raster_layer_.storage_index(col, row)];
                out->raster.surface_codes.push_back(static_cast<std::uint8_t>(surface));
            }
        }
        out->zones.reserve(zones_.size());
        for (const auto &zone : zones_) {
            DefaultEnvironmentZoneSnapshot item{};
            item.center_x = zone.center.x;
            item.center_y = zone.center.y;
            item.width = zone.width;
            item.length = zone.length;
            item.heading_deg = zone.heading;
            item.type = zone.type;
            item.surface_code = static_cast<std::uint8_t>(zone.surface);
            out->zones.push_back(item);
        }
        return true;
    }
};

} // namespace

std::unique_ptr<IEnvironmentModel> make_default_environment_model() {
    return std::make_unique<DefaultEnvironmentModel>();
}

bool extract_default_environment_snapshot(IEnvironmentModel *env, DefaultEnvironmentSnapshot *out) {
    auto *model = dynamic_cast<DefaultEnvironmentModel *>(env);
    return model != nullptr && model->snapshot_to(out);
}

bool environment::load_eastern_plain_terrain_fixture(IEnvironmentModel &env,
                                                     const std::filesystem::path &fixture_root) {
    auto *model = dynamic_cast<DefaultEnvironmentModel *>(&env);
    return model != nullptr && model->load_eastern_plain_terrain_fixture(fixture_root);
}

bool environment::load_eastern_plain_field_overlay(IEnvironmentModel &env,
                                                   const std::filesystem::path &fixture_root) {
    auto *model = dynamic_cast<DefaultEnvironmentModel *>(&env);
    return model != nullptr && model->load_eastern_plain_field_overlay(fixture_root);
}

bool environment::export_eastern_plain_terrain_closure(
    IEnvironmentModel &env, runtime::environment::TerrainResourceClosure *out,
    TerrainTransferScope scope) {
    auto *model = dynamic_cast<DefaultEnvironmentModel *>(&env);
    return model != nullptr && model->export_terrain_closure(out, scope);
}

bool environment::restore_eastern_plain_terrain_closure(
    IEnvironmentModel &env, const runtime::environment::TerrainResourceClosure &closure) {
    auto *model = dynamic_cast<DefaultEnvironmentModel *>(&env);
    return model != nullptr &&
           model->restore_terrain_closure(closure, TerrainTransferScope::TerrainOnly);
}

bool environment::export_eastern_plain_companion_settings(IEnvironmentModel &env,
                                                          IEnvironmentModel::Settings *out,
                                                          TerrainTransferScope scope) {
    auto *model = dynamic_cast<DefaultEnvironmentModel *>(&env);
    return model != nullptr && model->raster_layer_.eastern_plain_fixture &&
           model->export_companion_settings(out, scope);
}

bool environment::restore_eastern_plain_environment(
    IEnvironmentModel &env, const IEnvironmentModel::Settings &settings,
    const runtime::environment::TerrainResourceClosure &closure, TerrainTransferScope scope) {
    auto *model = dynamic_cast<DefaultEnvironmentModel *>(&env);
    return model != nullptr && model->restore_environment(settings, closure, scope);
}

runtime::environment::TerrainResourceAdmission
environment::admit_terrain_resource(IEnvironmentModel &env,
                                    const runtime::environment::TerrainResourceRequest &request) {
    using Admission = runtime::environment::TerrainResourceAdmission;
    if (request.resource_id != "eastern_plain.metric_terrain" || request.exact_version != "1" ||
        request.descriptor_pin.profile != "raw-file-sha256.v1" ||
        request.descriptor_pin.digest != frozen::kExpectedBundleJson.sha256 ||
        request.horizontal_frame != frozen::kHorizontalFrame ||
        request.vertical_datum != frozen::kVerticalDatum || request.elevation_unit != "metre" ||
        request.coverage_id != frozen::kTileId || request.resource_root.empty()) {
        return Admission::UnsupportedSelection;
    }
    auto *model = dynamic_cast<DefaultEnvironmentModel *>(&env);
    if (model == nullptr) return Admission::UnsupportedBackend;
    if (request.field_overlay_pin &&
        (request.field_overlay_pin->profile != "raw-file-sha256.v1" ||
         request.field_overlay_pin->digest != frozen::kFieldOverlayJson.sha256)) {
        return Admission::UnsupportedSelection;
    }
    return model->load_eastern_plain_terrain_fixture(request.resource_root,
                                                     request.field_overlay_pin.has_value())
               ? Admission::Admitted
               : Admission::ResourceRejected;
}

#ifdef EF_ENVIRONMENT_TESTING
bool environment::DefaultEnvironmentTestAccess::replace_raster(IEnvironmentModel &env,
                                                               TerrainRasterData data) {
    auto *model = dynamic_cast<DefaultEnvironmentModel *>(&env);
    return model != nullptr && model->replace_raster(std::move(data));
}

std::shared_ptr<const environment::ElevationPartitionIndex>
environment::DefaultEnvironmentTestAccess::cached_elevation_partitions(
    const IEnvironmentModel &env) {
    const auto *model = dynamic_cast<const DefaultEnvironmentModel *>(&env);
    return model ? model->raster_layer_.elevation_partitions : nullptr;
}
#endif
