"""Named original-population assertion inputs; no Arnis admission decoder.

Only authenticated Chicago/Eastern originals can reach the historical math
oracles. Literal paths/grid values below, never descriptor content, select raw
bytes. The documents are retained assertion data, not runtime manifests.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from tests.scenario.frozen_arnis_fixture_evidence import (
    FROZEN_FILE_PINS,
    FROZEN_VECTOR_FILES,
    FrozenPopulationEvidence,
    verify_frozen_population,
)

ARNIS_CONTINUOUS_LINEAGE_CONTRACT = "arnis_continuous_metric.v1"
ARNIS_CONTINUOUS_REPRESENTATION = "continuous_metric_2_5d"
ARNIS_CONTINUOUS_EXPORT_STAGE = "post_semantic_processing_pre_render_quantization"

# Independent numeric expectations from the original qualification, not the
# production native data mirror or Ground materializer.
FROZEN_GRIDS = {
    "chicago_river_phase1": (
        (334, 332),
        (-165.55843772187356, 166.79434816062798),
        (1.000353098017363, -1.0017560961962317),
    ),
    "eastern_plain_infantry_phase1": (
        (1335, 1717),
        (-858.0073894697963, 667.1983592199944),
        (1.00000861243566, -1.0002542170071909),
    ),
}
FROZEN_CLASS_LEGEND = {
    "0": "unknown_nodata", "10": "tree_cover", "20": "shrubland",
    "30": "grassland", "40": "cropland", "50": "built_up",
    "60": "bare_sparse_vegetation", "70": "snow_ice", "80": "permanent_water",
    "90": "herbaceous_wetland", "95": "mangroves", "100": "moss_lichen",
}


class ContinuousBundleVisualizationError(RuntimeError):
    """A controlled mathematical preview failed before output was written."""


def frozen_raster_values(
    evidence: FrozenPopulationEvidence,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Interpret only the two named grids from their owned authenticated bytes."""
    shape, origin, step = FROZEN_GRIDS[evidence.name]
    elevation = np.frombuffer(
        evidence.snapshots["expected/rasters/elevation.f32le"].data, dtype="<f4",
    ).reshape(shape)
    landcover = np.frombuffer(
        evidence.snapshots["expected/rasters/landcover.u8"].data, dtype="u1",
    ).reshape(shape)
    x_axis = origin[0] + np.arange(shape[1], dtype=np.float64) * step[0]
    y_axis = origin[1] + np.arange(shape[0], dtype=np.float64) * step[1]
    return elevation, landcover, x_axis, y_axis


def load_frozen_reference_inputs(
    name: str, *, fixture_root: Path | None = None,
) -> dict[str, Any]:
    """Exact original bytes for independent static/display math assertions.

    Returned dictionaries are offline math arguments only. No catalog,
    EnvironmentManifest, capabilities, or production materializer is involved.
    """
    evidence = verify_frozen_population(name, fixture_root=fixture_root)
    elevation, landcover, x_axis, y_axis = frozen_raster_values(evidence)
    shape, origin, step = FROZEN_GRIDS[name]
    pins = FROZEN_FILE_PINS[name]

    def binding(label: str, relative: str) -> dict[str, Any]:
        digest, size = pins[relative]
        return {"artifact_id": f"artifact:{label}", "sha256": digest, "byte_length": size}

    elevation_artifact = {
        **binding("elevation", "expected/rasters/elevation.f32le"),
        "dtype": "float32_le", "shape": list(shape),
        "metadata": {"origin_xy_m": list(origin), "step_xy_m": list(step), "units": "m"},
    }
    landcover_artifact = {
        **binding("landcover", "expected/rasters/landcover.u8"),
        "dtype": "uint8", "shape": list(shape),
        "metadata": {"class_legend": dict(FROZEN_CLASS_LEGEND)},
    }
    return {
        "bundle": evidence.json("expected/bundle.json"),
        "elevation": elevation, "elevation_x": x_axis, "elevation_y": y_axis,
        "landcover": landcover, "landcover_x": x_axis, "landcover_y": y_axis,
        "elevation_artifact": elevation_artifact,
        "landcover_artifact": landcover_artifact,
        "vectors": {kind: evidence.json(relative) for kind, relative in FROZEN_VECTOR_FILES.items()},
        "vector_artifacts": {
            kind: binding(kind, relative) for kind, relative in FROZEN_VECTOR_FILES.items()
        },
    }


def load_historical_chicago_axes() -> tuple[np.ndarray, np.ndarray]:
    evidence = verify_frozen_population("chicago_river_phase1")
    _, _, x_axis, y_axis = frozen_raster_values(evidence)
    return x_axis, y_axis
