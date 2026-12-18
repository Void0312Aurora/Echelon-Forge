"""Literal mirror of Environment's exact Eastern frozen owner data.

Normative owner: src/models/environment/eastern_plain_fixture_data.h.
The original files and source/patch identities remain unchanged historical evidence.
Descriptor content_digest_sha256 is a historical claim, not a whole-file hash;
FIXED_FILES contains the independently checked whole-file byte pins.
No descriptor/vector parser, producer or arbitrary population selection lives here.
"""

SHAPE = (1335, 1717)

ORIGIN_XY_M = (-858.0073894697963, 667.1983592199944)

STEP_XY_M = (1.00000861243566, -1.0002542170071909)

CLASS_LEGEND = {
    0: "unknown_nodata",
    10: "tree_cover",
    100: "moss_lichen",
    20: "shrubland",
    30: "grassland",
    40: "cropland",
    50: "built_up",
    60: "bare_sparse_vegetation",
    70: "snow_ice",
    80: "permanent_water",
    90: "herbaceous_wetland",
    95: "mangroves",
}

SOURCE_NATIVE_RESOLUTION_M = 10.0

ELEVATION_METADATA = {
    "contributing_sources": {"usgs_3dep": 25},
    "grid_registration": "point",
    "lineage": {
        "minecraft_y_roundtrip": False,
        "minecraft_y_transform_applied": False,
        "representation": "continuous_metric_2_5d",
        "source_stage": "postprocessed_metric_dem",
        "storage": "float32_le",
        "vertical_quantization_step_m": None,
    },
    "minecraft_scaling_applied": False,
    "missing_source_units": 0,
    "origin_xy_m": [-858.0073894697963, 667.1983592199944],
    "processing_stage": "postprocess_meters_pre_minecraft_scale",
    "semantics": "arnis_postprocessed_ground_surface",
    "source_provider": "usgs_3dep",
    "step_xy_m": [1.00000861243566, -1.0002542170071909],
    "uncertainty_status": "not_reported",
    "units": "m",
    "vertical_datum": "source_provider_native_unspecified",
    "world_shape": [1335, 1717],
}

LANDCOVER_METADATA = {
    "class_legend": {
        "0": "unknown_nodata",
        "10": "tree_cover",
        "100": "moss_lichen",
        "20": "shrubland",
        "30": "grassland",
        "40": "cropland",
        "50": "built_up",
        "60": "bare_sparse_vegetation",
        "70": "snow_ice",
        "80": "permanent_water",
        "90": "herbaceous_wetland",
        "95": "mangroves",
    },
    "classification_scheme": "ESA_WorldCover_2021_v200",
    "grid_registration": "point",
    "lineage": {
        "block_palette_roundtrip": False,
        "representation": "continuous_metric_2_5d",
        "source_stage": "source_classification_metric_grid",
        "storage": "uint8",
    },
    "origin_xy_m": [-858.0073894697963, 667.1983592199944],
    "semantics": "esa_worldcover_source_classification_metric_grid",
    "source_native_resolution_m": 10.0,
    "step_xy_m": [1.00000861243566, -1.0002542170071909],
}

HORIZONTAL_FRAME = "local_enu_m"

TILE_ID = "tile:arnis-6e12f07f117f6972:r0000:c0000"

SOURCE_IDENTITY = {
    "bundle_id": "arnis-cmo-bundle:ff526c9d89edfb62ae454e6c",
    "content_digest_sha256": "ff526c9d89edfb62ae454e6c9a70ddef100e4e5eb0d53a7623b4e9e32de72f34",
    "generator": {
        "exporter_patch_id": "0001-cmo-continuous-bundle-export-v1",
        "exporter_patch_sha256": "26536836d46aa7bc3e03da3449b4c52391f096527ab58f365d5dd4b96b9052ee",
        "exporter_version": "cmo.phase1.v1",
        "id": "arnis",
        "upstream_revision": "af521c99124b5e07ecba018ea54f2ac47b6441d5",
        "version": "3.0.0",
    },
    "lineage": {
        "anvil_region_read": False,
        "contract": "arnis_continuous_metric.v1",
        "elevation": {
            "minecraft_y_roundtrip": False,
            "minecraft_y_transform_applied": False,
            "source_stage": "postprocessed_metric_dem",
            "storage": "float32_le",
            "vertical_quantization_step_m": None,
        },
        "export_stage": "post_semantic_processing_pre_render_quantization",
        "geometry": {
            "block_projection_applied": False,
            "quantization_step_m": None,
            "source_stage": "projected_from_wgs84_f64",
            "storage": "json_float64",
        },
        "landcover": {
            "block_palette_roundtrip": False,
            "source_stage": "source_classification_metric_grid",
        },
        "minecraft_world_read": False,
        "representation": "continuous_metric_2_5d",
        "voxelization_applied": False,
    },
    "request": {
        "deterministic_seed": 0,
        "overture": False,
        "projection": "arnis_local_scaled_web_mercator_r6371000_normalized_to_local_enu",
        "request_id": "arnis-import:6e12f07f117f6972e83e6a28",
        "rotation_deg": 0.0,
        "scale": 1.0,
        "source_input_sha256": "d3360d901c5d45bc98ddcefd65b3f2ddf1d00cf13e6d3af252773a17aaaaec60",
    },
    "bbox_wgs84": {"max_lat": 39.506, "max_lon": -98.49, "min_lat": 39.494, "min_lon": -98.51},
    "region_extent": {
        "max_x": 858.0073894697963,
        "max_y": 667.1983592199944,
        "min_x": -858.0073894697963,
        "min_y": -667.1407662675982,
    },
    "tile_scheme": {
        "columns": 1,
        "halo_m": 0.0,
        "rows": 1,
        "tile_id": "tile:arnis-6e12f07f117f6972:r0000:c0000",
        "tile_scheme_id": "arnis-6e12f07f117f6972",
    },
    "no_held_capability_release": True,
}

RASTER_FILES = {
    "elevation": (
        "expected/rasters/elevation.f32le",
        9168780,
        "bdf039fb46ddba2b4df33d859d2bfd4defbcfd550ee60638f3720aee6b93f287",
    ),
    "landcover": (
        "expected/rasters/landcover.u8",
        2292195,
        "5912fe7633681b356840be010484f62bf06a7b9112b49d23bd018ce9ef8f0ef7",
    ),
}

FIXED_FILES = {
    "expected/bundle.json": (
        7668,
        "eea7c8bcb37baa31ede236276b390fb01657c3cb8b1564e30467ac83d51f51e2",
    ),
    "expected/checksums.sha256": (
        612,
        "9c5291a4fa147063ef5ad9d36fb76e51f4831775680bac5383dd0820b38559d2",
    ),
    "expected/provenance.json": (
        2544,
        "9d67f24fbfc7aaf83e319eb60a27f67509bcdaebc65eebeb1978e43c7277bfe2",
    ),
    "expected/rasters/elevation.f32le": (
        9168780,
        "bdf039fb46ddba2b4df33d859d2bfd4defbcfd550ee60638f3720aee6b93f287",
    ),
    "expected/rasters/landcover.u8": (
        2292195,
        "5912fe7633681b356840be010484f62bf06a7b9112b49d23bd018ce9ef8f0ef7",
    ),
    "expected/vectors/buildings.cmo.json": (
        13374,
        "c901c969032a8795ea97b999fd1fc15a2def5eb2b2f220b06f178db31f98d753",
    ),
    "expected/vectors/hydrology.cmo.json": (
        4974,
        "945b5517e2665f6a899aa3bff5131e80be17ff0ea9d1bbd4c7161ede483489e3",
    ),
    "expected/vectors/roads.cmo.json": (
        17906,
        "2d8d525d6d3f778f142b57de96ab817de2589dbf4ef8977236d51592f3731157",
    ),
    "field_acceptance.json": (
        1782,
        "c6439f7b5eb9a9e6cad94a5c7cb521f204cbc19af521e728640d4c259d52e931",
    ),
    "field_overlay.json": (
        18056,
        "f116c7c2c405f17be00fe87686c4ab969e76a71f0569ffa710e4c69a4a1714fd",
    ),
    "input/osm_extract_synthetic.json": (
        7114,
        "d3360d901c5d45bc98ddcefd65b3f2ddf1d00cf13e6d3af252773a17aaaaec60",
    ),
    "preview/continuous_field_metrics.json": (
        4080,
        "13ccba2b424de7b7c261e0305052f52d08285de67e58befe71afd5a75b64cc1e",
    ),
    "preview/continuous_field_overlay.png": (
        3019139,
        "a4d0147ba499311ebed0b61f839f31a4690a521b9bf06a6c7f4af37c2c800982",
    ),
    "preview/README.zh.md": (
        933,
        "ecc10c69336f5b94318fb655f8e30888ec48ad63e8bdd0abf826cea2e0edcf1a",
    ),
    "preview/static_scene_geometry.json": (
        39876,
        "47ff2129d6931425f50296f1644ec8ddb5bd2b4479fa414b92af4cacb291a62e",
    ),
    "preview/static_scene_preview.png": (
        1574383,
        "fb0a2e341df9694586c3b55a7afdc07df33986498ce2b4c898e5133e6f648968",
    ),
    "README.zh.md": (1698, "6fd5379107c8b0b151684ddb522419a25d8d81ebbf0af0100f0bd81e90836641"),
    "request.json": (1433, "36be56782269bbfb9a9f7bc97c56207195a39e7f1b89ebd8c49377509d55c7ec"),
}

VECTOR_FEATURES = {
    "hydrology": (
        (
            "openstreetmap:way:2001:hydrology:part:0000",
            (
                (0.0, -667.1407662675982),
                (0.0, -333.5775811718474),
                (0.0, 0.0),
                (0.0, 333.59197941318024),
                (0.0, 667.1983592199944),
            ),
            28.0,
            False,
            {
                "geometry_role": "centerline",
                "state": "static_source_geometry",
                "vertical_anchor_mode": "water_surface_from_dem",
                "vertical_anchor_source": "continuous_dem_water_surface_sampling",
                "vertical_placement_resolved": True,
                "water_kind": "river",
                "width_m": 28.0,
                "width_source": "osm_width_m",
            },
        ),
        (
            "openstreetmap:way:2002:hydrology:part:0000",
            (
                (-171.6014778934715, -277.9823174288322),
                (171.6014778934715, -277.9823174288322),
                (171.6014778934715, 333.59197941318024),
                (-171.6014778934715, 333.59197941318024),
                (-171.6014778934715, -277.9823174288322),
            ),
            0.0,
            True,
            {
                "geometry_role": "area",
                "state": "static_source_geometry",
                "vertical_anchor_mode": "water_surface_from_dem",
                "vertical_anchor_source": "continuous_dem_water_surface_sampling",
                "vertical_placement_resolved": True,
                "water_kind": "river",
            },
        ),
    ),
    "building": (
        (
            "openstreetmap:way:4101:building",
            (
                (-772.2066505224508, -555.9546373324537),
                (-643.5055421014325, -555.9546373324537),
                (-643.5055421014325, -333.5775811718474),
                (-772.2066505224508, -333.5775811718474),
                (-772.2066505224508, -555.9546373324537),
            ),
            0.0,
            True,
            {
                "base_offset_m": 0.0,
                "base_offset_source": "implicit_terrain_base_zero_m",
                "building_type": "yes",
                "footprint": "polygon",
                "height_m": 3.0,
                "height_semantics": "physical_vertical_extent_m",
                "height_source": "osm_building_levels_times_3m",
                "material": "unspecified",
                "vertical_anchor_mode": "terrain_rigid",
                "vertical_anchor_source": "implicit_terrain_base_zero_m",
                "vertical_placement_resolved": True,
            },
        ),
        (
            "openstreetmap:way:4102:building",
            (
                (-600.6051726289792, -444.7669089954696),
                (-471.9040642079611, -444.7669089954696),
                (-471.9040642079611, -222.38665378613078),
                (-600.6051726289792, -222.38665378613078),
                (-600.6051726289792, -444.7669089954696),
            ),
            0.0,
            True,
            {
                "base_offset_m": 0.0,
                "base_offset_source": "implicit_terrain_base_zero_m",
                "building_type": "house",
                "footprint": "polygon",
                "height_m": 3.0,
                "height_semantics": "physical_vertical_extent_m",
                "height_source": "osm_building_levels_times_3m",
                "material": "unspecified",
                "vertical_anchor_mode": "terrain_rigid",
                "vertical_anchor_source": "implicit_terrain_base_zero_m",
                "vertical_placement_resolved": True,
            },
        ),
        (
            "openstreetmap:way:4103:building",
            (
                (600.6051726289792, 333.59197941318024),
                (729.306281048778, 333.59197941318024),
                (729.306281048778, 555.9946324435942),
                (600.6051726289792, 555.9946324435942),
                (600.6051726289792, 333.59197941318024),
            ),
            0.0,
            True,
            {
                "base_offset_m": 0.0,
                "base_offset_source": "implicit_terrain_base_zero_m",
                "building_type": "yes",
                "footprint": "polygon",
                "height_m": 3.0,
                "height_semantics": "physical_vertical_extent_m",
                "height_source": "osm_building_levels_times_3m",
                "material": "unspecified",
                "vertical_anchor_mode": "terrain_rigid",
                "vertical_anchor_source": "implicit_terrain_base_zero_m",
                "vertical_placement_resolved": True,
            },
        ),
        (
            "openstreetmap:way:4104:building",
            (
                (429.00369473428844, 444.79250586527723),
                (557.7048031553065, 444.79250586527723),
                (557.7048031553065, 667.1983592199944),
                (429.00369473428844, 667.1983592199944),
                (429.00369473428844, 444.79250586527723),
            ),
            0.0,
            True,
            {
                "base_offset_m": 0.0,
                "base_offset_source": "implicit_terrain_base_zero_m",
                "building_type": "farm",
                "footprint": "polygon",
                "height_m": 3.0,
                "height_semantics": "physical_vertical_extent_m",
                "height_source": "osm_building_levels_times_3m",
                "material": "unspecified",
                "vertical_anchor_mode": "terrain_rigid",
                "vertical_anchor_source": "implicit_terrain_base_zero_m",
                "vertical_placement_resolved": True,
            },
        ),
    ),
    "road": (
        (
            "openstreetmap:way:2101:road:part:0000",
            (
                (-772.2066505224508, 0.0),
                (-257.4022168408169, 0.0),
                (257.4022168408169, 0.0),
                (772.2066505224508, 0.0),
            ),
            8.0,
            False,
            {
                "bridge": True,
                "connectivity": "source_geometry",
                "covered": False,
                "highway_type": "primary",
                "layer": 1.0,
                "surface_class": "unspecified",
                "tunnel": False,
                "vertical_anchor_mode": "elevated_profile",
                "vertical_anchor_source": "osm_bridge_or_positive_layer_requires_metric_elevated_profile",
                "vertical_placement_resolved": False,
                "width_m": 8.0,
                "width_source": "osm_width_m",
            },
        ),
        (
            "openstreetmap:way:2102:road:part:0000",
            (
                (-514.8044336816338, -611.5479017214831),
                (-514.8044336816338, -277.9823174288322),
                (-514.8044336816338, 0.0),
                (-514.8044336816338, 333.59197941318024),
                (-514.8044336816338, 611.5962958003865),
            ),
            6.0,
            False,
            {
                "bridge": False,
                "connectivity": "source_geometry",
                "covered": False,
                "highway_type": "secondary",
                "layer": 0.0,
                "surface_class": "unspecified",
                "tunnel": False,
                "vertical_anchor_mode": "terrain_draped",
                "vertical_anchor_source": "continuous_dem_draped_road_geometry",
                "vertical_placement_resolved": True,
                "width_m": 6.0,
                "width_source": "osm_width_m",
            },
        ),
        (
            "openstreetmap:way:2103:road:part:0000",
            ((-772.2066505224508, -444.7669089954696), (-514.8044336816338, -444.7669089954696)),
            2.0,
            False,
            {
                "bridge": False,
                "connectivity": "source_geometry",
                "covered": False,
                "highway_type": "track",
                "layer": 0.0,
                "surface_class": "unpaved",
                "tunnel": False,
                "vertical_anchor_mode": "terrain_draped",
                "vertical_anchor_source": "continuous_dem_draped_road_geometry",
                "vertical_placement_resolved": True,
                "width_m": 2.0,
                "width_source": "cmo_metric_default_by_highway_class",
            },
        ),
        (
            "openstreetmap:way:2104:road:part:0000",
            ((772.2066505224508, 444.79250586527723), (-514.8044336816337, 444.79250586527723)),
            2.0,
            False,
            {
                "bridge": False,
                "connectivity": "source_geometry",
                "covered": False,
                "highway_type": "track",
                "layer": 0.0,
                "surface_class": "unpaved",
                "tunnel": False,
                "vertical_anchor_mode": "terrain_draped",
                "vertical_anchor_source": "continuous_dem_draped_road_geometry",
                "vertical_placement_resolved": True,
                "width_m": 2.0,
                "width_source": "cmo_metric_default_by_highway_class",
            },
        ),
        (
            "openstreetmap:way:2105:road:part:0000",
            ((257.4022168408169, -222.38665378613078), (772.2066505224508, -222.38665378613078)),
            2.0,
            False,
            {
                "bridge": False,
                "connectivity": "source_geometry",
                "covered": False,
                "highway_type": "track",
                "layer": 0.0,
                "surface_class": "unpaved",
                "tunnel": False,
                "vertical_anchor_mode": "terrain_draped",
                "vertical_anchor_source": "continuous_dem_draped_road_geometry",
                "vertical_placement_resolved": True,
                "width_m": 2.0,
                "width_source": "cmo_metric_default_by_highway_class",
            },
        ),
    ),
}
