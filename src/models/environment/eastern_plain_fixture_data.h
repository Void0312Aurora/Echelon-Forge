#pragma once

// Normative, immutable owner data for the single frozen Eastern population.
// Literal Python view: python/scenario/environment_substrate/_eastern_plain_fixture_data.py.
// The originals remain historical evidence; no descriptor/vector decoding or new format.
// FilePin hashes cover the exact whole file, not the historical content_digest claim.
#include <array>
#include <cstddef>
#include <optional>
#include <span>
#include <string_view>
#include <utility>
#include <variant>

namespace environment::eastern_plain {

struct FilePin {
    std::string_view relative_path;
    std::size_t byte_length;
    std::string_view sha256;
};

inline constexpr FilePin kExpectedBundleJson{
    "expected/bundle.json", 7668,
    "eea7c8bcb37baa31ede236276b390fb01657c3cb8b1564e30467ac83d51f51e2"};
inline constexpr FilePin kExpectedChecksumsSha256{
    "expected/checksums.sha256", 612,
    "9c5291a4fa147063ef5ad9d36fb76e51f4831775680bac5383dd0820b38559d2"};
inline constexpr FilePin kExpectedProvenanceJson{
    "expected/provenance.json", 2544,
    "9d67f24fbfc7aaf83e319eb60a27f67509bcdaebc65eebeb1978e43c7277bfe2"};
inline constexpr FilePin kExpectedRastersElevationF32Le{
    "expected/rasters/elevation.f32le", 9168780,
    "bdf039fb46ddba2b4df33d859d2bfd4defbcfd550ee60638f3720aee6b93f287"};
inline constexpr FilePin kExpectedRastersLandcoverU8{
    "expected/rasters/landcover.u8", 2292195,
    "5912fe7633681b356840be010484f62bf06a7b9112b49d23bd018ce9ef8f0ef7"};
inline constexpr FilePin kExpectedVectorsBuildingsCmoJson{
    "expected/vectors/buildings.cmo.json", 13374,
    "c901c969032a8795ea97b999fd1fc15a2def5eb2b2f220b06f178db31f98d753"};
inline constexpr FilePin kExpectedVectorsHydrologyCmoJson{
    "expected/vectors/hydrology.cmo.json", 4974,
    "945b5517e2665f6a899aa3bff5131e80be17ff0ea9d1bbd4c7161ede483489e3"};
inline constexpr FilePin kExpectedVectorsRoadsCmoJson{
    "expected/vectors/roads.cmo.json", 17906,
    "2d8d525d6d3f778f142b57de96ab817de2589dbf4ef8977236d51592f3731157"};
inline constexpr FilePin kFieldAcceptanceJson{
    "field_acceptance.json", 1782,
    "c6439f7b5eb9a9e6cad94a5c7cb521f204cbc19af521e728640d4c259d52e931"};
inline constexpr FilePin kFieldOverlayJson{
    "field_overlay.json", 18056,
    "f116c7c2c405f17be00fe87686c4ab969e76a71f0569ffa710e4c69a4a1714fd"};
inline constexpr FilePin kInputOsmExtractSyntheticJson{
    "input/osm_extract_synthetic.json", 7114,
    "d3360d901c5d45bc98ddcefd65b3f2ddf1d00cf13e6d3af252773a17aaaaec60"};
inline constexpr FilePin kPreviewContinuousFieldMetricsJson{
    "preview/continuous_field_metrics.json", 4080,
    "13ccba2b424de7b7c261e0305052f52d08285de67e58befe71afd5a75b64cc1e"};
inline constexpr FilePin kPreviewContinuousFieldOverlayPng{
    "preview/continuous_field_overlay.png", 3019139,
    "a4d0147ba499311ebed0b61f839f31a4690a521b9bf06a6c7f4af37c2c800982"};
inline constexpr FilePin kPreviewReadmeZhMd{
    "preview/README.zh.md", 933,
    "ecc10c69336f5b94318fb655f8e30888ec48ad63e8bdd0abf826cea2e0edcf1a"};
inline constexpr FilePin kPreviewStaticSceneGeometryJson{
    "preview/static_scene_geometry.json", 39876,
    "47ff2129d6931425f50296f1644ec8ddb5bd2b4479fa414b92af4cacb291a62e"};
inline constexpr FilePin kPreviewStaticScenePreviewPng{
    "preview/static_scene_preview.png", 1574383,
    "fb0a2e341df9694586c3b55a7afdc07df33986498ce2b4c898e5133e6f648968"};
inline constexpr FilePin kReadmeZhMd{
    "README.zh.md", 1698, "6fd5379107c8b0b151684ddb522419a25d8d81ebbf0af0100f0bd81e90836641"};
inline constexpr FilePin kRequestJson{
    "request.json", 1433, "36be56782269bbfb9a9f7bc97c56207195a39e7f1b89ebd8c49377509d55c7ec"};

// Terrain identity excludes the independently committed companion overlay and reports.
inline constexpr std::array kTerrainEvidenceFiles{
    kRequestJson,
    kInputOsmExtractSyntheticJson,
    kExpectedBundleJson,
    kExpectedChecksumsSha256,
    kExpectedProvenanceJson,
    kExpectedVectorsHydrologyCmoJson,
    kExpectedVectorsRoadsCmoJson,
    kExpectedVectorsBuildingsCmoJson,
};

inline constexpr std::array<int, 2> kShape{1335, 1717};
inline constexpr std::array<double, 2> kOriginXYM{-858.0073894697963, 667.1983592199944};
inline constexpr std::array<double, 2> kStepXYM{1.00000861243566, -1.0002542170071909};
inline constexpr double kSourceNativeResolutionM = 10.0;
inline constexpr std::string_view kHorizontalFrame = "local_enu_m";
inline constexpr std::string_view kTileId = "tile:arnis-6e12f07f117f6972:r0000:c0000";
inline constexpr std::string_view kVerticalDatum = "source_provider_native_unspecified";
inline constexpr std::string_view kElevationSource = "usgs_3dep";
inline constexpr std::string_view kSurfaceSource = "ESA_WorldCover_2021_v200";
inline constexpr std::array<std::pair<int, std::string_view>, 12> kClassLegend{{
    {0, "unknown_nodata"},
    {10, "tree_cover"},
    {100, "moss_lichen"},
    {20, "shrubland"},
    {30, "grassland"},
    {40, "cropland"},
    {50, "built_up"},
    {60, "bare_sparse_vegetation"},
    {70, "snow_ice"},
    {80, "permanent_water"},
    {90, "herbaceous_wetland"},
    {95, "mangroves"},
}};

// Complete elevation metadata, including the unchanged continuous-metric lineage.
struct ElevationMetadata {
    std::string_view contributing_provider;
    int contributing_source_count;
    std::string_view grid_registration;
    bool minecraft_y_roundtrip;
    bool minecraft_y_transform_applied;
    std::string_view representation;
    std::string_view source_stage;
    std::string_view storage;
    std::optional<double> vertical_quantization_step_m;
    bool minecraft_scaling_applied;
    int missing_source_units;
    std::array<double, 2> origin_xy_m;
    std::string_view processing_stage;
    std::string_view semantics;
    std::string_view source_provider;
    std::array<double, 2> step_xy_m;
    std::string_view uncertainty_status;
    std::string_view units;
    std::string_view vertical_datum;
    std::array<int, 2> world_shape;
};
inline constexpr ElevationMetadata kElevationMetadata{
    "usgs_3dep",
    25,
    "point",
    false,
    false,
    "continuous_metric_2_5d",
    "postprocessed_metric_dem",
    "float32_le",
    std::nullopt,
    false,
    0,
    kOriginXYM,
    "postprocess_meters_pre_minecraft_scale",
    "arnis_postprocessed_ground_surface",
    kElevationSource,
    kStepXYM,
    "not_reported",
    "m",
    kVerticalDatum,
    kShape,
};

// Historical identity claims stay separate from the independently verified file pins.

inline constexpr std::string_view kExporterPatchId = "0001-cmo-continuous-bundle-export-v1";
inline constexpr std::string_view kExporterPatchSha256 =
    "26536836d46aa7bc3e03da3449b4c52391f096527ab58f365d5dd4b96b9052ee";
inline constexpr std::string_view kExporterVersion = "cmo.phase1.v1";
inline constexpr std::string_view kId = "arnis";
inline constexpr std::string_view kUpstreamRevision = "af521c99124b5e07ecba018ea54f2ac47b6441d5";
inline constexpr std::string_view kVersion = "3.0.0";
inline constexpr std::string_view kBundleId = "arnis-cmo-bundle:ff526c9d89edfb62ae454e6c";
inline constexpr std::string_view kContentDigestSha256 =
    "ff526c9d89edfb62ae454e6c9a70ddef100e4e5eb0d53a7623b4e9e32de72f34";
inline constexpr std::string_view kRequestId = "arnis-import:6e12f07f117f6972e83e6a28";
inline constexpr std::string_view kSourceInputSha256 =
    "d3360d901c5d45bc98ddcefd65b3f2ddf1d00cf13e6d3af252773a17aaaaec60";

struct FeatureAttribute {
    std::string_view name;
    std::variant<bool, double, std::string_view> value;
};
struct Feature {
    std::string_view feature_id;
    std::span<const std::pair<double, double>> points;
    double width_m;
    bool polygon;
    std::span<const FeatureAttribute> attributes;
};

inline constexpr std::array<std::pair<double, double>, 5> kHydrology0Points{{
    {0.0, -667.1407662675982},
    {0.0, -333.5775811718474},
    {0.0, 0.0},
    {0.0, 333.59197941318024},
    {0.0, 667.1983592199944},
}};
inline constexpr std::array<FeatureAttribute, 8> kHydrology0Attributes{{
    {"geometry_role", std::string_view{"centerline"}},
    {"state", std::string_view{"static_source_geometry"}},
    {"vertical_anchor_mode", std::string_view{"water_surface_from_dem"}},
    {"vertical_anchor_source", std::string_view{"continuous_dem_water_surface_sampling"}},
    {"vertical_placement_resolved", true},
    {"water_kind", std::string_view{"river"}},
    {"width_m", 28.0},
    {"width_source", std::string_view{"osm_width_m"}},
}};
inline constexpr std::array<std::pair<double, double>, 5> kHydrology1Points{{
    {-171.6014778934715, -277.9823174288322},
    {171.6014778934715, -277.9823174288322},
    {171.6014778934715, 333.59197941318024},
    {-171.6014778934715, 333.59197941318024},
    {-171.6014778934715, -277.9823174288322},
}};
inline constexpr std::array<FeatureAttribute, 6> kHydrology1Attributes{{
    {"geometry_role", std::string_view{"area"}},
    {"state", std::string_view{"static_source_geometry"}},
    {"vertical_anchor_mode", std::string_view{"water_surface_from_dem"}},
    {"vertical_anchor_source", std::string_view{"continuous_dem_water_surface_sampling"}},
    {"vertical_placement_resolved", true},
    {"water_kind", std::string_view{"river"}},
}};
inline constexpr std::array<Feature, 2> kHydrologyFeatures{{
    {"openstreetmap:way:2001:hydrology:part:0000", kHydrology0Points, 28.0, false,
     kHydrology0Attributes},
    {"openstreetmap:way:2002:hydrology:part:0000", kHydrology1Points, 0.0, true,
     kHydrology1Attributes},
}};

inline constexpr std::array<std::pair<double, double>, 5> kBuilding0Points{{
    {-772.2066505224508, -555.9546373324537},
    {-643.5055421014325, -555.9546373324537},
    {-643.5055421014325, -333.5775811718474},
    {-772.2066505224508, -333.5775811718474},
    {-772.2066505224508, -555.9546373324537},
}};
inline constexpr std::array<FeatureAttribute, 11> kBuilding0Attributes{{
    {"base_offset_m", 0.0},
    {"base_offset_source", std::string_view{"implicit_terrain_base_zero_m"}},
    {"building_type", std::string_view{"yes"}},
    {"footprint", std::string_view{"polygon"}},
    {"height_m", 3.0},
    {"height_semantics", std::string_view{"physical_vertical_extent_m"}},
    {"height_source", std::string_view{"osm_building_levels_times_3m"}},
    {"material", std::string_view{"unspecified"}},
    {"vertical_anchor_mode", std::string_view{"terrain_rigid"}},
    {"vertical_anchor_source", std::string_view{"implicit_terrain_base_zero_m"}},
    {"vertical_placement_resolved", true},
}};
inline constexpr std::array<std::pair<double, double>, 5> kBuilding1Points{{
    {-600.6051726289792, -444.7669089954696},
    {-471.9040642079611, -444.7669089954696},
    {-471.9040642079611, -222.38665378613078},
    {-600.6051726289792, -222.38665378613078},
    {-600.6051726289792, -444.7669089954696},
}};
inline constexpr std::array<FeatureAttribute, 11> kBuilding1Attributes{{
    {"base_offset_m", 0.0},
    {"base_offset_source", std::string_view{"implicit_terrain_base_zero_m"}},
    {"building_type", std::string_view{"house"}},
    {"footprint", std::string_view{"polygon"}},
    {"height_m", 3.0},
    {"height_semantics", std::string_view{"physical_vertical_extent_m"}},
    {"height_source", std::string_view{"osm_building_levels_times_3m"}},
    {"material", std::string_view{"unspecified"}},
    {"vertical_anchor_mode", std::string_view{"terrain_rigid"}},
    {"vertical_anchor_source", std::string_view{"implicit_terrain_base_zero_m"}},
    {"vertical_placement_resolved", true},
}};
inline constexpr std::array<std::pair<double, double>, 5> kBuilding2Points{{
    {600.6051726289792, 333.59197941318024},
    {729.306281048778, 333.59197941318024},
    {729.306281048778, 555.9946324435942},
    {600.6051726289792, 555.9946324435942},
    {600.6051726289792, 333.59197941318024},
}};
inline constexpr std::array<FeatureAttribute, 11> kBuilding2Attributes{{
    {"base_offset_m", 0.0},
    {"base_offset_source", std::string_view{"implicit_terrain_base_zero_m"}},
    {"building_type", std::string_view{"yes"}},
    {"footprint", std::string_view{"polygon"}},
    {"height_m", 3.0},
    {"height_semantics", std::string_view{"physical_vertical_extent_m"}},
    {"height_source", std::string_view{"osm_building_levels_times_3m"}},
    {"material", std::string_view{"unspecified"}},
    {"vertical_anchor_mode", std::string_view{"terrain_rigid"}},
    {"vertical_anchor_source", std::string_view{"implicit_terrain_base_zero_m"}},
    {"vertical_placement_resolved", true},
}};
inline constexpr std::array<std::pair<double, double>, 5> kBuilding3Points{{
    {429.00369473428844, 444.79250586527723},
    {557.7048031553065, 444.79250586527723},
    {557.7048031553065, 667.1983592199944},
    {429.00369473428844, 667.1983592199944},
    {429.00369473428844, 444.79250586527723},
}};
inline constexpr std::array<FeatureAttribute, 11> kBuilding3Attributes{{
    {"base_offset_m", 0.0},
    {"base_offset_source", std::string_view{"implicit_terrain_base_zero_m"}},
    {"building_type", std::string_view{"farm"}},
    {"footprint", std::string_view{"polygon"}},
    {"height_m", 3.0},
    {"height_semantics", std::string_view{"physical_vertical_extent_m"}},
    {"height_source", std::string_view{"osm_building_levels_times_3m"}},
    {"material", std::string_view{"unspecified"}},
    {"vertical_anchor_mode", std::string_view{"terrain_rigid"}},
    {"vertical_anchor_source", std::string_view{"implicit_terrain_base_zero_m"}},
    {"vertical_placement_resolved", true},
}};
inline constexpr std::array<Feature, 4> kBuildingFeatures{{
    {"openstreetmap:way:4101:building", kBuilding0Points, 0.0, true, kBuilding0Attributes},
    {"openstreetmap:way:4102:building", kBuilding1Points, 0.0, true, kBuilding1Attributes},
    {"openstreetmap:way:4103:building", kBuilding2Points, 0.0, true, kBuilding2Attributes},
    {"openstreetmap:way:4104:building", kBuilding3Points, 0.0, true, kBuilding3Attributes},
}};

inline constexpr std::array<std::pair<double, double>, 4> kRoad0Points{{
    {-772.2066505224508, 0.0},
    {-257.4022168408169, 0.0},
    {257.4022168408169, 0.0},
    {772.2066505224508, 0.0},
}};
inline constexpr std::array<FeatureAttribute, 12> kRoad0Attributes{{
    {"bridge", true},
    {"connectivity", std::string_view{"source_geometry"}},
    {"covered", false},
    {"highway_type", std::string_view{"primary"}},
    {"layer", 1.0},
    {"surface_class", std::string_view{"unspecified"}},
    {"tunnel", false},
    {"vertical_anchor_mode", std::string_view{"elevated_profile"}},
    {"vertical_anchor_source",
     std::string_view{"osm_bridge_or_positive_layer_requires_metric_elevated_profile"}},
    {"vertical_placement_resolved", false},
    {"width_m", 8.0},
    {"width_source", std::string_view{"osm_width_m"}},
}};
inline constexpr std::array<std::pair<double, double>, 5> kRoad1Points{{
    {-514.8044336816338, -611.5479017214831},
    {-514.8044336816338, -277.9823174288322},
    {-514.8044336816338, 0.0},
    {-514.8044336816338, 333.59197941318024},
    {-514.8044336816338, 611.5962958003865},
}};
inline constexpr std::array<FeatureAttribute, 12> kRoad1Attributes{{
    {"bridge", false},
    {"connectivity", std::string_view{"source_geometry"}},
    {"covered", false},
    {"highway_type", std::string_view{"secondary"}},
    {"layer", 0.0},
    {"surface_class", std::string_view{"unspecified"}},
    {"tunnel", false},
    {"vertical_anchor_mode", std::string_view{"terrain_draped"}},
    {"vertical_anchor_source", std::string_view{"continuous_dem_draped_road_geometry"}},
    {"vertical_placement_resolved", true},
    {"width_m", 6.0},
    {"width_source", std::string_view{"osm_width_m"}},
}};
inline constexpr std::array<std::pair<double, double>, 2> kRoad2Points{{
    {-772.2066505224508, -444.7669089954696},
    {-514.8044336816338, -444.7669089954696},
}};
inline constexpr std::array<FeatureAttribute, 12> kRoad2Attributes{{
    {"bridge", false},
    {"connectivity", std::string_view{"source_geometry"}},
    {"covered", false},
    {"highway_type", std::string_view{"track"}},
    {"layer", 0.0},
    {"surface_class", std::string_view{"unpaved"}},
    {"tunnel", false},
    {"vertical_anchor_mode", std::string_view{"terrain_draped"}},
    {"vertical_anchor_source", std::string_view{"continuous_dem_draped_road_geometry"}},
    {"vertical_placement_resolved", true},
    {"width_m", 2.0},
    {"width_source", std::string_view{"cmo_metric_default_by_highway_class"}},
}};
inline constexpr std::array<std::pair<double, double>, 2> kRoad3Points{{
    {772.2066505224508, 444.79250586527723},
    {-514.8044336816337, 444.79250586527723},
}};
inline constexpr std::array<FeatureAttribute, 12> kRoad3Attributes{{
    {"bridge", false},
    {"connectivity", std::string_view{"source_geometry"}},
    {"covered", false},
    {"highway_type", std::string_view{"track"}},
    {"layer", 0.0},
    {"surface_class", std::string_view{"unpaved"}},
    {"tunnel", false},
    {"vertical_anchor_mode", std::string_view{"terrain_draped"}},
    {"vertical_anchor_source", std::string_view{"continuous_dem_draped_road_geometry"}},
    {"vertical_placement_resolved", true},
    {"width_m", 2.0},
    {"width_source", std::string_view{"cmo_metric_default_by_highway_class"}},
}};
inline constexpr std::array<std::pair<double, double>, 2> kRoad4Points{{
    {257.4022168408169, -222.38665378613078},
    {772.2066505224508, -222.38665378613078},
}};
inline constexpr std::array<FeatureAttribute, 12> kRoad4Attributes{{
    {"bridge", false},
    {"connectivity", std::string_view{"source_geometry"}},
    {"covered", false},
    {"highway_type", std::string_view{"track"}},
    {"layer", 0.0},
    {"surface_class", std::string_view{"unpaved"}},
    {"tunnel", false},
    {"vertical_anchor_mode", std::string_view{"terrain_draped"}},
    {"vertical_anchor_source", std::string_view{"continuous_dem_draped_road_geometry"}},
    {"vertical_placement_resolved", true},
    {"width_m", 2.0},
    {"width_source", std::string_view{"cmo_metric_default_by_highway_class"}},
}};
inline constexpr std::array<Feature, 5> kRoadFeatures{{
    {"openstreetmap:way:2101:road:part:0000", kRoad0Points, 8.0, false, kRoad0Attributes},
    {"openstreetmap:way:2102:road:part:0000", kRoad1Points, 6.0, false, kRoad1Attributes},
    {"openstreetmap:way:2103:road:part:0000", kRoad2Points, 2.0, false, kRoad2Attributes},
    {"openstreetmap:way:2104:road:part:0000", kRoad3Points, 2.0, false, kRoad3Attributes},
    {"openstreetmap:way:2105:road:part:0000", kRoad4Points, 2.0, false, kRoad4Attributes},
}};

} // namespace environment::eastern_plain
