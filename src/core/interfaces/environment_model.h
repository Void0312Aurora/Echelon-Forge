#pragma once

#include "components/basic/environment_data.h"
#include "components/physics/geodesy.h"
#include "runtime/contracts/state_source_reference.h"
#include "runtime/contracts/environment/terrain_raster_layout.h"
#include "runtime/contracts/environment/terrain_elevation_region.h"
#include "runtime/contracts/environment/wind_field_parameters.h"
#include <cmath>
#include <cstdint>
#include <limits>
#include <numbers>
#include <optional>
#include <string>
#include <vector>

class IEnvironmentModel {
  public:
    // Merge/fallback rule:
    // - configured=false: environment contributes no sea-state/wave override and platform defaults
    //   remain active for sea_state / wave_heading_deg / wave_period_s.
    // - configured=true: environment fully overrides platform sea_state / wave_heading_deg /
    //   wave_period_s, including the explicit "calm sea" case where sea_state == 0.
    // - thermocline_configured=false: acoustic propagation retains the legacy |dz| > 45 m
    //   layer_break_penalty_db proxy for backward compatibility.
    // - thermocline_configured=true: acoustic propagation applies explicit sonic_layer_depth_m (>
    // 0)
    //   and thermocline_loss_db (>= 0; 0 falls back to Sonar::layer_break_penalty_db). This flag is
    //   orthogonal to `configured`: configuring a thermocline does not force a sea-state override,
    //   and set_maritime_state() preserves an already configured thermocline until cleared via
    //   clear_maritime_thermocline() or clear_maritime_state().
    struct MaritimeState {
        bool configured = false;
        double sea_state = 0.0;
        double wave_heading_deg = 0.0;
        double wave_period_s = 8.0;
        bool thermocline_configured = false;
        double sonic_layer_depth_m = 0.0;
        double thermocline_loss_db = 0.0;
    };

    // Shared semantic validation boundary reused by setters, settings codecs,
    // and provider restore_settings() so deserialized state cannot bypass
    // public configuration invariants.
    [[nodiscard]] static bool is_valid_maritime_thermocline(double sonic_layer_depth_m,
                                                            double thermocline_loss_db) noexcept {
        return std::isfinite(sonic_layer_depth_m) && sonic_layer_depth_m > 0.0 &&
               std::isfinite(thermocline_loss_db) && thermocline_loss_db >= 0.0;
    }

    [[nodiscard]] static bool is_valid_maritime_state(const MaritimeState &state) noexcept {
        if (!std::isfinite(state.sea_state) || !std::isfinite(state.wave_heading_deg) ||
            !std::isfinite(state.wave_period_s) || !std::isfinite(state.sonic_layer_depth_m) ||
            !std::isfinite(state.thermocline_loss_db)) {
            return false;
        }
        if (state.configured) {
            if (state.sea_state < 0.0 || state.sea_state > 12.0 || state.wave_heading_deg < 0.0 ||
                state.wave_heading_deg >= 360.0 || state.wave_period_s < 2.0) {
                return false;
            }
        }
        if (state.thermocline_configured) {
            if (!is_valid_maritime_thermocline(state.sonic_layer_depth_m,
                                               state.thermocline_loss_db)) {
                return false;
            }
        } else if (state.sonic_layer_depth_m < 0.0 || state.thermocline_loss_db < 0.0) {
            return false;
        }
        return true;
    }

    // Bathymetry is an environment observation, not a naval movement or
    // grounding decision.  A valid segment observation reports the shallowest
    // water column along the proposed horizontal step in one declared vertical
    // datum.  Providers must report coverage and datum provenance explicitly;
    // consumers must not treat an unavailable result as deep water.
    enum class BathymetryAvailability : uint8_t {
        Unavailable = 0,
        Valid = 1,
        OutOfCoverage = 2,
        Dry = 3,
        InvalidDatum = 4,
    };

    struct BathymetrySegmentObservation {
        BathymetryAvailability availability = BathymetryAvailability::Unavailable;
        double minimum_water_depth_m = std::numeric_limits<double>::quiet_NaN();
        // The frame in which the horizontal segment coordinates are expressed.
        // Consumers must reject observations with no declared frame.
        std::string horizontal_frame{};
        std::string vertical_datum{};
        std::string source{};
        // This slice requires the water surface to coincide with Transform.z
        // zero. A nonzero tide/elevation must not be silently discarded.
        double water_surface_elevation_m = std::numeric_limits<double>::quiet_NaN();
        // The first admitted slice is static over a simulation step. Providers
        // must say so explicitly; time-varying tide data needs a later contract
        // that carries query time and validity bounds.
        bool time_invariant_for_step = false;
    };

    virtual ~IEnvironmentModel() = default;

    // Core lookup: Get atmospheric conditions at specific position
    virtual AtmosphericData get_atmosphere_at(double x, double y, double z) = 0;

    // Terrain Query
    virtual double get_terrain_elevation(double x, double y) = 0;

    // Optional actual elevation-owner identity, independent of provider/tile
    // labels and surface overlays. Unsupported providers issue no reference.
    virtual std::optional<runtime::state::StateSourceReference>
    terrain_elevation_source_reference() const {
        return std::nullopt;
    }

    // Optional source of the existing get_atmosphere_at wind vector only.
    // Independent from terrain/ISA atmosphere, not a rich weather-query claim.
    virtual std::optional<runtime::state::StateSourceReference>
    wind_field_source_reference() const {
        return std::nullopt;
    }

    // True when the provider has a selected external/metric terrain resource
    // beyond its analytic default. State transfer must either export that
    // resource through its owner closure or reject; it must not silently treat
    // the live resource as equivalent to settings-only state.
    virtual bool has_external_terrain_resource() const noexcept { return false; }

    using TerrainRasterLayout = runtime::environment::TerrainRasterLayout;
    // Exact storage permutation of an already admitted metric raster only.
    // This neither imports new content nor changes resolution/source semantics.
    virtual bool set_terrain_raster_layout(TerrainRasterLayout) { return false; }

    // Half span of the bounded local slope window: the documented 5 m
    // terrain-gradient sample of Ground movement.
    static constexpr double kGroundSlopeSampleHalfSpanM = 5.0;

    // Bounded local slope observation shared by Ground movement and training
    // adapters. This is a terrain gradient, not a climbability or physics
    // decision. The default is a central difference over a surface that is
    // defined everywhere. A provider whose elevation authority is a bounded
    // measured raster must never difference across its edge: it takes the
    // window in whole cells, clamps it to the raster (one-sided at an edge),
    // and returns NaN, meaning slope unavailable, off the raster or where an
    // axis holds a single cell. Consumers treat NaN as no admitted movement.
    virtual double get_ground_slope_deg(double x, double y) {
        constexpr double kHalfSpanM = kGroundSlopeSampleHalfSpanM;
        const double east_gradient =
            (get_terrain_elevation(x + kHalfSpanM, y) - get_terrain_elevation(x - kHalfSpanM, y)) /
            (2.0 * kHalfSpanM);
        const double north_gradient =
            (get_terrain_elevation(x, y + kHalfSpanM) - get_terrain_elevation(x, y - kHalfSpanM)) /
            (2.0 * kHalfSpanM);
        return ground_slope_deg_from_gradient(east_gradient, north_gradient);
    }

    // Slope angle of an elevation gradient; NaN when either component is not
    // finite.
    static double ground_slope_deg_from_gradient(double east_gradient, double north_gradient) {
        if (!std::isfinite(east_gradient) || !std::isfinite(north_gradient)) {
            return std::numeric_limits<double>::quiet_NaN();
        }
        return std::atan(std::hypot(east_gradient, north_gradient)) * 180.0 /
               std::numbers::pi_v<double>;
    }

    // Line of Sight Check (true if clear, false if blocked)
    virtual bool check_line_of_sight(double x1, double y1, double z1, double x2, double y2,
                                     double z2) = 0;

    // Weather Query: Returns attenuation factor (0.0=clear, 1.0=blocked) for specific sensor type
    // type: 0=Visual, 1=IR, 2=Radar
    virtual double get_weather_attenuation(double x1, double y1, double z1, double x2, double y2,
                                           double z2, int sensor_type) = 0;

    virtual Vec3 get_sun_direction() = 0;

    enum class SurfaceType : uint8_t {
        Concrete = 0, // Paved Runway
        Asphalt,      // Road / Taxiway
        HardPacked,   // Dirt Strip / Austere
        SoftDirt,     // General Off-road
        Water,        // Ocean / Lake
        Obstacle      // Rock / Tree
    };

    struct TerrainCell {
        double elevation;
        SurfaceType type;
        double friction_mult;      // 1.0 = Concrete
        double roughness;          // 0.0 - 1.0
        double vegetation_density; // 0.0 = Clear, 1.0 = Dense Forest
        double runway_heading;     // Degrees (NAV), only valid if type == Concrete
    };

    // Candidate shared point-query contract. Availability describes the paired
    // elevation/surface sample, not passability or vertical-datum compatibility.
    enum class TerrainPointAvailability : uint8_t {
        Unavailable = 0,
        Available = 1,
        OutOfCoverage = 2,
        InvalidInput = 3,
        NoData = 4,
    };

    enum class TerrainPointSource : uint8_t { None = 0, ArnisMetricRaster = 1 };

    // Source surface classes, without the legacy SurfaceType's movement policy.
    enum class TerrainSurfaceClass : uint8_t {
        TreeCover,
        Shrubland,
        Grassland,
        Cropland,
        BuiltUp,
        BareGround,
        SnowIce,
        Water,
        Wetland,
        Mangroves,
        MossLichen,
    };

    struct TerrainPointObservation {
        TerrainPointAvailability availability = TerrainPointAvailability::Unavailable;
        TerrainPointSource source = TerrainPointSource::None;
        double elevation_m = std::numeric_limits<double>::quiet_NaN();
        std::optional<TerrainSurfaceClass> surface{};
        std::optional<uint8_t> landcover_code{};
        std::string horizontal_frame{};
        // Empty means undeclared; source-native-unspecified stays unspecified.
        // Available does not establish compatibility with another height datum.
        std::string vertical_datum{};
        std::string elevation_source{};
        std::string surface_source{};
        std::string tile_id{};
        // Signed metric grid steps; their magnitudes are the per-axis resolution.
        double grid_step_x_m = std::numeric_limits<double>::quiet_NaN();
        double grid_step_y_m = std::numeric_limits<double>::quiet_NaN();
    };

    // Additive raw raster observation: legacy elevation/surface queries keep
    // their existing overlays and fallbacks. Unsupported providers return no
    // sample rather than fabricating one from those compatibility methods.
    virtual TerrainPointObservation get_terrain_point_observation(double /*x*/, double /*y*/) {
        return {};
    }

    struct GroundFieldSemanticObservation {
        bool configured = false;
        double nearest_tree_line_distance_m = -1.0;
        double nearest_tree_line_bearing_deg = 0.0;
        double nearest_settlement_distance_m = -1.0;
        double nearest_settlement_bearing_deg = 0.0;
        bool in_tree_line = false;
        bool in_settlement = false;
    };

    struct GroundTransitionObservation {
        bool configured = false;
        bool passable = false;
        SurfaceType destination_surface = SurfaceType::Obstacle;
        bool water_blocked = false;
        bool obstacle_blocked = false;
        bool bridge_admitted = false;
        double distance_m = 0.0;
    };

    // Domain-neutral terrain line of sight over the measured elevation surface.
    // `Unknown` is never a visibility claim: consumers must fail closed on it.
    enum class TerrainLineOfSightStatus : std::uint8_t {
        Unknown = 0,
        Visible = 1,
        Blocked = 2,
    };

    enum class TerrainLineOfSightUnknownReason : std::uint8_t {
        None = 0,
        NoMeasuredElevation = 1,   // no metric raster loaded, or a synthetic profile active
        InvalidInput = 2,          // non-finite coordinate or negative/non-finite height
        EndpointOutsideRaster = 3, // an endpoint has no raster elevation sample
        SampleOutsideRaster = 4,   // an interior sample has no raster elevation sample
    };

    enum class TerrainElevationSource : std::uint8_t {
        None = 0,
        ArnisMetricRaster = 1,
    };

    struct TerrainLineOfSightObservation {
        TerrainLineOfSightStatus status = TerrainLineOfSightStatus::Unknown;
        TerrainLineOfSightUnknownReason unknown_reason =
            TerrainLineOfSightUnknownReason::NoMeasuredElevation;
        TerrainElevationSource elevation_source = TerrainElevationSource::None;
        // Provenance: the raster's metric cell size and the interior samples evaluated.
        double sample_spacing_m = 0.0;
        std::uint32_t sample_count = 0;
        double distance_m = 0.0;
        // Absolute ray endpoints: terrain elevation plus the caller's height.
        double from_absolute_height_m = std::numeric_limits<double>::quiet_NaN();
        double to_absolute_height_m = std::numeric_limits<double>::quiet_NaN();
        // First sample whose terrain is strictly above the ray (Blocked only).
        bool has_blocking_sample = false;
        double blocking_x = 0.0;
        double blocking_y = 0.0;
        double blocking_distance_m = 0.0;
        double blocking_terrain_height_m = 0.0;
        double blocking_ray_height_m = 0.0;
    };

    // Heights are above the local terrain surface at each endpoint. Providers
    // without a measured elevation surface keep this fail-closed default.
    virtual TerrainLineOfSightObservation
    get_terrain_line_of_sight_observation(double /*from_x*/, double /*from_y*/,
                                          double /*from_height_above_terrain_m*/, double /*to_x*/,
                                          double /*to_y*/, double /*to_height_above_terrain_m*/) {
        return {};
    }

    // Owner-issued measured-cell range views. The optional default never
    // promotes analytic fallback, unknown metadata or a scalar read to coverage.
    virtual std::optional<runtime::environment::TerrainElevationRegion>
    read_terrain_elevation_region(runtime::environment::TerrainCellBounds) const {
        return std::nullopt;
    }
    [[nodiscard]] bool terrain_elevation_region_is_current(
        const runtime::environment::TerrainElevationRegion &region) const {
        const auto now = read_terrain_elevation_region(region.bounds());
        return now && now->same_logical_region(region) &&
               now->source().same_current_source(region.source());
    }
    [[nodiscard]] std::optional<runtime::environment::TerrainElevationRegion>
    refine_terrain_elevation_region(const runtime::environment::TerrainElevationRegion &parent,
                                    runtime::environment::TerrainCellBounds child) const {
        if (child == parent.bounds() || !parent.bounds().contains(child) ||
            !terrain_elevation_region_is_current(parent))
            return std::nullopt;
        return read_terrain_elevation_region(child);
    }
    // Only an exact logical-cell correspondence (e.g. storage permutation) is
    // admitted. A new publication, frame/datum, provider or scope never matches.
    [[nodiscard]] std::optional<runtime::environment::TerrainElevationRegion>
    correspond_terrain_elevation_region(
        const runtime::environment::TerrainElevationRegion &prior) const {
        const auto now = read_terrain_elevation_region(prior.bounds());
        if (!now || !now->same_logical_region(prior)) return std::nullopt;
        return now;
    }

    virtual TerrainCell get_terrain_at(double x, double y) = 0;

    // P2-A additive contract; legacy methods above keep their existing behavior.
    // See environment_runtime_p2a_contract_20261124.md. No default below infers
    // coverage, datum, time, or a clear line of sight from legacy scalar queries.
    enum class QueryStatus : uint8_t {
        Unavailable = 0,
        Valid,
        OutOfCoverage,
        NoData,
        InvalidDatum,
        InvalidFrame,
        InvalidTime,
        Unsupported
    };

    enum class EnvironmentLayer : uint8_t {
        TerrainElevation,
        TerrainSurface,
        Bathymetry,
        WaterBody,
        Coastline,
        Atmosphere,
        Wind,
        SeaState,
        Illumination,
        OceanAcoustics
    };

    struct QueryContext {
        std::string horizontal_frame{};
        std::string vertical_datum{};
        double simulation_time_s = std::numeric_limits<double>::quiet_NaN();
        // Optional absolute clock value, tied to the same scenario clock.
        std::optional<double> utc_unix_time_s{};
    };

    struct QueryPoint {
        double x_m = std::numeric_limits<double>::quiet_NaN();
        double y_m = std::numeric_limits<double>::quiet_NaN();
        double z_m = std::numeric_limits<double>::quiet_NaN();
    };

    struct QueryMetadata {
        QueryStatus status = QueryStatus::Unavailable;
        std::string horizontal_frame{};
        std::string vertical_datum{};
        std::string source{};
        std::string snapshot_id{};
        std::vector<std::string> tile_ids{};
        std::optional<double> resolution_x_m{};
        std::optional<double> resolution_y_m{};
        std::optional<double> valid_from_simulation_s{};
        std::optional<double> valid_until_simulation_s{};
    };

    struct EnvironmentLayerDescriptor {
        EnvironmentLayer layer = EnvironmentLayer::TerrainElevation;
        QueryMetadata metadata{};
        std::string layer_id{};
        int32_t priority = 0;
        // Half-open horizontal bounds in metadata.horizontal_frame.
        double min_x_m = std::numeric_limits<double>::quiet_NaN();
        double min_y_m = std::numeric_limits<double>::quiet_NaN();
        double max_x_m = std::numeric_limits<double>::quiet_NaN();
        double max_y_m = std::numeric_limits<double>::quiet_NaN();
    };

    struct TerrainObservation {
        QueryMetadata metadata{};
        // Valid requires BOTH elevation and surface from one coherent snapshot.
        std::optional<double> elevation_m{};
        std::optional<SurfaceType> surface{};
        std::optional<uint32_t> landcover_code{};
        std::optional<double> slope_deg{};
    };

    enum class WaterBodyKind : uint8_t { Unknown = 0, Sea, River, Lake, Reservoir };

    struct WaterBodyObservation {
        QueryMetadata metadata{};
        std::string water_body_id{};
        WaterBodyKind kind = WaterBodyKind::Unknown;
        std::optional<double> surface_elevation_m{};
        std::optional<double> bottom_elevation_m{};
        std::optional<double> depth_m{};
        std::optional<Vec3> flow_to_mps{};
        std::optional<double> salinity_psu{};
        std::optional<double> temperature_c{};
    };

    struct CoastlineObservation {
        QueryMetadata metadata{};
        std::string water_body_id{};
        WaterBodyKind kind = WaterBodyKind::Unknown;
        // Nonnegative horizontal distance; wet_side is independent of distance.
        std::optional<double> distance_m{};
        std::optional<QueryPoint> nearest_point{};
        std::optional<bool> wet_side{};
    };

    enum class VariationMode : uint8_t { Unspecified = 0, Constant, SeededField };

    struct VariationDescriptor {
        VariationMode mode = VariationMode::Unspecified;
        uint64_t seed = 0;
        std::string algorithm_version{};
        std::string parameters_id{};
        std::optional<double> spatial_scale_m{};
        std::optional<double> temporal_scale_s{};
    };

    struct WeatherObservation {
        QueryMetadata metadata{};
        VariationDescriptor variation{};
        std::optional<AtmosphericData> atmosphere{};
        std::optional<Vec3> wind_to_mps{};
        std::optional<double> visibility_m{};
        std::optional<double> precipitation_mm_per_hour{};
    };

    struct WaveComponent {
        double significant_height_m = std::numeric_limits<double>::quiet_NaN();
        double period_s = std::numeric_limits<double>::quiet_NaN();
        double heading_to_deg = std::numeric_limits<double>::quiet_NaN();
    };

    struct SeaStateObservation {
        QueryMetadata metadata{};
        VariationDescriptor variation{};
        std::optional<double> sea_state{};
        std::optional<WaveComponent> wind_sea{};
        std::optional<WaveComponent> swell{};
    };

    enum class IlluminationSource : uint8_t { Unspecified = 0, ScenarioFixed, ScenarioClock };

    struct IlluminationObservation {
        QueryMetadata metadata{};
        IlluminationSource source = IlluminationSource::Unspecified;
        std::optional<Vec3> sun_direction_to{};
        std::optional<double> solar_elevation_deg{};
    };

    enum class OceanBottomClass : uint8_t { Unknown = 0, Mud, Sand, Gravel, Rock };

    struct OceanAcousticSample {
        double depth_below_surface_m = std::numeric_limits<double>::quiet_NaN();
        std::optional<double> sound_speed_mps{};
        std::optional<double> temperature_c{};
        std::optional<double> salinity_psu{};
    };

    struct AmbientNoiseSample {
        double frequency_hz = std::numeric_limits<double>::quiet_NaN();
        double spectral_level_db_re_1_upa2_per_hz = std::numeric_limits<double>::quiet_NaN();
    };

    struct OceanAcousticObservation {
        QueryMetadata metadata{};
        std::optional<double> water_surface_elevation_m{};
        std::vector<OceanAcousticSample> profile{};
        std::optional<double> mixed_layer_depth_m{};
        OceanBottomClass bottom_class = OceanBottomClass::Unknown;
        std::vector<AmbientNoiseSample> ambient_noise{};
    };

    enum class HeightReference : uint8_t { Unspecified = 0, AbsoluteDatum, AboveTerrain };
    enum class CurvatureMode : uint8_t { Unspecified = 0, LocalFlat, GeodeticEarth };
    enum class TerrainVisibility : uint8_t { Unknown = 0, Clear, Occluded };

    struct TerrainSightQuery {
        QueryContext context{};
        QueryPoint from{};
        QueryPoint to{};
        HeightReference from_height = HeightReference::Unspecified;
        HeightReference to_height = HeightReference::Unspecified;
        CurvatureMode curvature = CurvatureMode::Unspecified;
    };

    struct TerrainSightObservation {
        QueryMetadata metadata{};
        TerrainVisibility visibility = TerrainVisibility::Unknown;
        CurvatureMode curvature = CurvatureMode::Unspecified;
    };

    struct TimedBathymetrySegmentObservation {
        QueryMetadata metadata{};
        // Minimum over the WHOLE horizontal segment at context.simulation_time_s.
        std::optional<double> minimum_water_depth_m{};
    };

    // All seams are optional overrides. Empty means unavailable, never clear,
    // dry land, calm water, zero altitude, or permission to move.
    virtual std::vector<EnvironmentLayerDescriptor> get_environment_layers() const { return {}; }
    virtual TerrainObservation query_terrain(const QueryContext &, const QueryPoint &) {
        return {};
    }
    virtual WaterBodyObservation query_water_body(const QueryContext &, const QueryPoint &) {
        return {};
    }
    virtual CoastlineObservation query_coastline(const QueryContext &, const QueryPoint &) {
        return {};
    }
    virtual WeatherObservation query_weather(const QueryContext &, const QueryPoint &) {
        return {};
    }
    virtual SeaStateObservation query_sea_state(const QueryContext &, const QueryPoint &) {
        return {};
    }
    virtual IlluminationObservation query_illumination(const QueryContext &, const QueryPoint &) {
        return {};
    }
    virtual OceanAcousticObservation query_ocean_acoustics(const QueryContext &,
                                                           const QueryPoint &) {
        return {};
    }
    virtual TerrainSightObservation query_terrain_visibility(const TerrainSightQuery &) {
        return {};
    }
    virtual TimedBathymetrySegmentObservation
    query_bathymetry_segment(const QueryContext &, const QueryPoint &, const QueryPoint &) {
        return {};
    }

    // Dynamic Configuration
    virtual void clear_zones() = 0;
    virtual void add_zone(const std::string &name, double x, double y, double width, double height,
                          double heading, SurfaceType surface) = 0;

    // Wind configuration
    // dir_from_deg uses NAV convention: 0=North, CW positive.
    // shear_mps_per_km is applied in the "to" direction (same as the base wind).
    virtual void set_wind(double /*speed_mps*/, double /*dir_from_deg*/,
                          double /*shear_mps_per_km*/) {}

    // Sun configuration (drives get_sun_direction and the optical glare
    // penalty in sensor models). azimuth_deg uses NAV convention: 0=North,
    // CW positive; elevation_deg is above the horizon. Defaults preserve the
    // historical fixed vector (azimuth 0, elevation 45).
    virtual void set_sun_direction(double /*azimuth_deg*/, double /*elevation_deg*/) {}

    // Terrain profile configuration.
    // "flat" means zero-elevation terrain outside explicit zones.
    // "legacy"/"hill"/"gaussian_hill"/"mountain" preserve the historical procedural mountain.
    // Unknown terrain profiles must fail closed instead of falling back to that profile.
    virtual void set_terrain_type(const std::string & /*terrain_type*/) {}

    virtual GroundFieldSemanticObservation get_ground_field_semantic_observation(double /*x*/,
                                                                                 double /*y*/) {
        return {};
    }

    virtual GroundTransitionObservation get_ground_transition_observation(double /*from_x*/,
                                                                          double /*from_y*/,
                                                                          double /*to_x*/,
                                                                          double /*to_y*/) {
        return {};
    }

    // Maritime-state configuration used by surface-ship and acoustic runtime proxies.
    // set_maritime_state() activates the sea-state/wave override while preserving any active
    // thermocline override. set_maritime_thermocline() activates the explicit acoustic thermocline
    // override (sonic_layer_depth_m > 0, thermocline_loss_db >= 0) independently of sea-state.
    // clear_maritime_thermocline() clears only the thermocline; clear_maritime_state() resets both
    // sea-state and thermocline overrides back to defaults.
    virtual void set_maritime_state(double /*sea_state*/, double /*wave_heading_deg*/,
                                    double /*wave_period_s*/) {}
    virtual void set_maritime_thermocline(double /*sonic_layer_depth_m*/,
                                          double /*thermocline_loss_db*/ = 0.0) {}
    virtual void clear_maritime_thermocline() {}
    virtual void clear_maritime_state() {}
    virtual MaritimeState get_maritime_state() const { return {}; }

    // Shared environment owner seam for the first bathymetry-aware naval
    // slice.  The default provider has no admitted bathymetry and therefore
    // returns Unavailable.  The segment result is conservative by contract:
    // minimum_water_depth_m covers the complete proposed horizontal step.
    virtual BathymetrySegmentObservation get_bathymetry_along_segment(double /*from_x*/,
                                                                      double /*from_y*/,
                                                                      double /*to_x*/,
                                                                      double /*to_y*/) {
        return {};
    }

    // Geodetic frame of this world (Geodetic Frame P3-B): the scenario anchor of
    // the local frame and the reference earth. A world whose scenario declares no
    // anchor keeps `geodesy::kDefaultGeodeticAnchor`. Like the other environment
    // settings, the anchor survives kernel reset.
    virtual void set_geodetic_anchor(const geodesy::GeodeticAnchor & /*anchor*/) {}
    virtual geodesy::GeodeticAnchor get_geodetic_anchor() const {
        return geodesy::kDefaultGeodeticAnchor;
    }
    virtual geodesy::EarthModel get_earth_model() const { return {}; }

    // Scenario settings applied through the setters above, for state
    // transfer. Loaded terrain content (raster and Arnis bundles) is not part
    // of it. Zones keep their stored order: replaying add_zone could reorder
    // zones of equal z_order.
    struct ZoneSettings {
        std::string name;
        double center_x = 0.0;
        double center_y = 0.0;
        double center_z = 0.0;
        double width = 0.0;
        double length = 0.0;
        double heading_deg = 0.0;
        int type = 0;
        SurfaceType surface = SurfaceType::Concrete;
        double friction = 0.0;
        double roughness = 0.0;
        double vegetation_density = 0.0;
        double runway_heading_deg = 0.0;
        int z_order = 0;
    };
    struct Settings {
        double wind_speed_mps = 0.0;
        double wind_dir_from_deg = 0.0;
        double wind_shear_mps_per_km = 0.0;
        double sun_azimuth_deg = 0.0;
        double sun_elevation_deg = 0.0;
        MaritimeState maritime_state{};
        geodesy::GeodeticAnchor geodetic_anchor{};
        bool flat_terrain = false;
        std::vector<ZoneSettings> zones;
    };
    // Providers that cannot reproduce their settings exactly return false;
    // state transfer then fails closed instead of copying a partial state.
    virtual bool export_settings(Settings * /*out*/) const { return false; }
    // Resource-aware transfer may use this only together with the provider's
    // independently exported resource closure. It is deliberately separate
    // from export_settings(): a settings object alone never claims to contain
    // loaded raster, bundle, or overlay bytes.
    virtual bool restore_settings(const Settings & /*settings*/) { return false; }

  protected:
    static runtime::environment::TerrainElevationRegion
    make_terrain_elevation_region(runtime::state::StateSourceReference source,
                                  runtime::environment::TerrainCellBounds bounds,
                                  runtime::environment::TerrainRegionSemantics semantics,
                                  double minimum_m, double maximum_m) {
        return {std::move(source), bounds, std::move(semantics), minimum_m, maximum_m};
    }
};

// Geodetic position of a local-frame point in the world that owns `env`; falls
// back to the documented default anchor when no environment is bound.
inline geodesy::GeodeticPosition environment_local_to_geodetic(const IEnvironmentModel *env,
                                                               double x_m, double y_m, double z_m) {
    const geodesy::GeodeticAnchor anchor =
        env ? env->get_geodetic_anchor() : geodesy::kDefaultGeodeticAnchor;
    const geodesy::EarthModel earth = env ? env->get_earth_model() : geodesy::EarthModel{};
    return geodesy::local_to_geodetic(earth, anchor, {x_m, y_m, z_m});
}

struct EnvironmentModelRef {
    IEnvironmentModel *model;
};

#include <memory>
std::unique_ptr<IEnvironmentModel> make_default_environment_model();
