// Test-only compiled owner-data view. This is not a resource producer or format
// reader; the Python qualification compares these values with its literal mirror
// and the independently pinned historical originals.
#include "models/environment/eastern_plain_fixture_data.h"

#include <nlohmann/json.hpp>

#include <iostream>

namespace {
namespace frozen = environment::eastern_plain;
using Json = nlohmann::json;

Json feature_rows(std::span<const frozen::Feature> features) {
    auto rows = Json::array();
    for (const auto &feature : features) {
        auto points = Json::array();
        for (const auto &[x, y] : feature.points)
            points.push_back({x, y});
        auto attributes = Json::object();
        for (const auto &attribute : feature.attributes) {
            std::visit([&](const auto &value) { attributes[attribute.name] = value; },
                       attribute.value);
        }
        rows.push_back({feature.feature_id, points, feature.width_m, feature.polygon, attributes});
    }
    return rows;
}

} // namespace

int main() {
    Json output{
        {"SHAPE", frozen::kShape},
        {"ORIGIN_XY_M", frozen::kOriginXYM},
        {"STEP_XY_M", frozen::kStepXYM},
        {"SOURCE_NATIVE_RESOLUTION_M", frozen::kSourceNativeResolutionM},
        {"HORIZONTAL_FRAME", frozen::kHorizontalFrame},
        {"VERTICAL_DATUM", frozen::kVerticalDatum},
        {"ELEVATION_SOURCE", frozen::kElevationSource},
        {"SURFACE_SOURCE", frozen::kSurfaceSource},
        {"TILE_ID", frozen::kTileId},
    };
    output["CLASS_LEGEND"] = Json::object();
    for (const auto &[code, label] : frozen::kClassLegend) {
        output["CLASS_LEGEND"][std::to_string(code)] = label;
    }
    // Explicit bounded inventory, not filesystem discovery or a production registry.
    constexpr std::array files{
        frozen::kExpectedBundleJson,
        frozen::kExpectedChecksumsSha256,
        frozen::kExpectedProvenanceJson,
        frozen::kExpectedRastersElevationF32Le,
        frozen::kExpectedRastersLandcoverU8,
        frozen::kExpectedVectorsBuildingsCmoJson,
        frozen::kExpectedVectorsHydrologyCmoJson,
        frozen::kExpectedVectorsRoadsCmoJson,
        frozen::kFieldAcceptanceJson,
        frozen::kFieldOverlayJson,
        frozen::kInputOsmExtractSyntheticJson,
        frozen::kPreviewContinuousFieldMetricsJson,
        frozen::kPreviewContinuousFieldOverlayPng,
        frozen::kPreviewReadmeZhMd,
        frozen::kPreviewStaticSceneGeometryJson,
        frozen::kPreviewStaticScenePreviewPng,
        frozen::kReadmeZhMd,
        frozen::kRequestJson,
    };
    output["FIXED_FILES"] = Json::object();
    for (const auto &pin : files) {
        output["FIXED_FILES"][pin.relative_path] = {pin.byte_length, pin.sha256};
    }
    const auto &elevation_pin = frozen::kExpectedRastersElevationF32Le;
    const auto &landcover_pin = frozen::kExpectedRastersLandcoverU8;
    output["RASTER_FILES"] = {
        {"elevation",
         {elevation_pin.relative_path, elevation_pin.byte_length, elevation_pin.sha256}},
        {"landcover",
         {landcover_pin.relative_path, landcover_pin.byte_length, landcover_pin.sha256}},
    };
    const auto &elevation = frozen::kElevationMetadata;
    output["ELEVATION_METADATA"] = {
        {"contributing_sources",
         {{elevation.contributing_provider, elevation.contributing_source_count}}},
        {"grid_registration", elevation.grid_registration},
        {"lineage",
         {{"minecraft_y_roundtrip", elevation.minecraft_y_roundtrip},
          {"minecraft_y_transform_applied", elevation.minecraft_y_transform_applied},
          {"representation", elevation.representation},
          {"source_stage", elevation.source_stage},
          {"storage", elevation.storage},
          {"vertical_quantization_step_m", elevation.vertical_quantization_step_m
                                               ? Json(*elevation.vertical_quantization_step_m)
                                               : Json(nullptr)}}},
        {"minecraft_scaling_applied", elevation.minecraft_scaling_applied},
        {"missing_source_units", elevation.missing_source_units},
        {"origin_xy_m", elevation.origin_xy_m},
        {"processing_stage", elevation.processing_stage},
        {"semantics", elevation.semantics},
        {"source_provider", elevation.source_provider},
        {"step_xy_m", elevation.step_xy_m},
        {"uncertainty_status", elevation.uncertainty_status},
        {"units", elevation.units},
        {"vertical_datum", elevation.vertical_datum},
        {"world_shape", elevation.world_shape},
    };
    output["VECTOR_FEATURES"] = {
        {"hydrology", feature_rows(frozen::kHydrologyFeatures)},
        {"building", feature_rows(frozen::kBuildingFeatures)},
        {"road", feature_rows(frozen::kRoadFeatures)},
    };
    std::cout << output.dump() << '\n';
    return 0;
}
