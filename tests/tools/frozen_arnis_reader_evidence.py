"""Independent source-test-only reader assertions for retained fixtures and synthetic negatives."""

from __future__ import annotations

import io
import json
import math
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from python.composition.byte_facts import RawFileSnapshot, read_raw_file_snapshot
from python.scenario.resource_paths import (
    UnsafeResourcePath,
    confine_resolved_resource_path,
    portable_resource_path,
)

ARNIS_CONTINUOUS_LINEAGE_CONTRACT = "arnis_continuous_metric.v1"
ARNIS_CONTINUOUS_REPRESENTATION = "continuous_metric_2_5d"
ARNIS_CONTINUOUS_EXPORT_STAGE = "post_semantic_processing_pre_render_quantization"
_ELEVATION_STAGE = "postprocess_meters_pre_minecraft_scale"


class ContinuousBundleVisualizationError(RuntimeError):
    pass


def _load_json(source: Path | RawFileSnapshot) -> dict[str, Any]:
    path = source.path if isinstance(source, RawFileSnapshot) else source
    try:
        if isinstance(source, RawFileSnapshot):
            with io.TextIOWrapper(io.BytesIO(source.data), encoding="utf-8") as stream:
                value = json.loads(stream.read())
        else:
            value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ContinuousBundleVisualizationError(f"failed to read {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ContinuousBundleVisualizationError(f"{path} must contain a JSON object")
    return value


def _safe_artifact_path(root: Path, relative_path: Any) -> Path:
    if not isinstance(relative_path, str) or not relative_path.strip():
        raise ContinuousBundleVisualizationError("artifact path must be a non-empty string")
    try:
        pure = portable_resource_path(relative_path)
    except UnsafeResourcePath:
        raise ContinuousBundleVisualizationError(f"unsafe artifact path: {relative_path!r}") from None
    try:
        resolved = root.joinpath(*pure.parts).resolve(strict=True)
        resolved = confine_resolved_resource_path(root, resolved)
    except OSError as exc:
        raise ContinuousBundleVisualizationError(
            f"failed to resolve artifact {relative_path!r}: {exc}"
        ) from exc
    except UnsafeResourcePath:
        raise ContinuousBundleVisualizationError(f"artifact path escapes bundle: {relative_path!r}") from None
    if not resolved.is_file():
        raise ContinuousBundleVisualizationError(f"artifact is not a file: {relative_path!r}")
    return resolved


def _artifact_list(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    artifacts = bundle.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise ContinuousBundleVisualizationError("bundle.artifacts must be a non-empty list")
    if not all(isinstance(item, dict) for item in artifacts):
        raise ContinuousBundleVisualizationError("bundle.artifacts entries must be objects")
    return artifacts


def _one_artifact(
    artifacts: Iterable[dict[str, Any]],
    *,
    kind: str,
    feature_class: str | None = None,
) -> dict[str, Any]:
    matches = [
        item
        for item in artifacts
        if item.get("kind") == kind
        and (feature_class is None or item.get("feature_class") == feature_class)
    ]
    label = kind if feature_class is None else f"{kind}/{feature_class}"
    if len(matches) != 1:
        raise ContinuousBundleVisualizationError(
            f"bundle requires exactly one {label} artifact, found {len(matches)}"
        )
    return matches[0]


def _verify_artifact(root: Path, artifact: dict[str, Any]) -> RawFileSnapshot:
    path = _safe_artifact_path(root, artifact.get("path"))
    try:
        snapshot = read_raw_file_snapshot(path)
    except OSError as exc:
        raise ContinuousBundleVisualizationError(f"failed to hash {path}: {exc}") from exc
    expected_sha = artifact.get("sha256")
    expected_size = artifact.get("byte_length")
    if snapshot.sha256 != expected_sha:
        raise ContinuousBundleVisualizationError(
            f"artifact SHA-256 mismatch: {artifact.get('path')}"
        )
    if not isinstance(expected_size, int) or snapshot.size != expected_size:
        raise ContinuousBundleVisualizationError(
            f"artifact byte length mismatch: {artifact.get('path')}"
        )
    return snapshot


def _shape(artifact: dict[str, Any]) -> tuple[int, int]:
    value = artifact.get("shape")
    if (
        not isinstance(value, list)
        or len(value) != 2
        or not all(isinstance(item, int) and item > 1 for item in value)
    ):
        raise ContinuousBundleVisualizationError("raster artifact requires shape [rows, columns]")
    return int(value[0]), int(value[1])


def _finite_pair(value: Any, label: str, *, nonzero: bool = False) -> tuple[float, float]:
    if not isinstance(value, list) or len(value) != 2:
        raise ContinuousBundleVisualizationError(f"{label} must contain two numbers")
    try:
        pair = float(value[0]), float(value[1])
    except (TypeError, ValueError) as exc:
        raise ContinuousBundleVisualizationError(f"{label} must contain two numbers") from exc
    if not all(math.isfinite(item) for item in pair):
        raise ContinuousBundleVisualizationError(f"{label} must be finite")
    if nonzero and (pair[0] == 0.0 or pair[1] == 0.0):
        raise ContinuousBundleVisualizationError(f"{label} values must be non-zero")
    return pair


def _raster_axes(
    artifact: dict[str, Any],
    shape: tuple[int, int],
) -> tuple[np.ndarray, np.ndarray]:
    metadata = artifact.get("metadata")
    if not isinstance(metadata, dict):
        raise ContinuousBundleVisualizationError("raster artifact metadata must be an object")
    origin_x, origin_y = _finite_pair(metadata.get("origin_xy_m"), "origin_xy_m")
    step_x, step_y = _finite_pair(metadata.get("step_xy_m"), "step_xy_m", nonzero=True)
    height, width = shape
    x = origin_x + np.arange(width, dtype=np.float64) * step_x
    y = origin_y + np.arange(height, dtype=np.float64) * step_y
    return x, y


def _read_elevation(
    root: Path,
    artifact: dict[str, Any],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if artifact.get("dtype") != "float32_le":
        raise ContinuousBundleVisualizationError("elevation dtype must be float32_le")
    metadata = artifact.get("metadata")
    if not isinstance(metadata, dict):
        raise ContinuousBundleVisualizationError("elevation metadata must be an object")
    if metadata.get("processing_stage") != _ELEVATION_STAGE:
        raise ContinuousBundleVisualizationError(
            f"elevation processing_stage must be {_ELEVATION_STAGE!r}"
        )
    if metadata.get("minecraft_scaling_applied") is not False:
        raise ContinuousBundleVisualizationError(
            "elevation metadata must state minecraft_scaling_applied=false"
        )
    shape = _shape(artifact)
    snapshot = _verify_artifact(root, artifact)
    expected_size = shape[0] * shape[1] * np.dtype("<f4").itemsize
    if snapshot.size != expected_size:
        raise ContinuousBundleVisualizationError(
            "elevation byte length does not match dtype and shape"
        )
    values = np.frombuffer(snapshot.data, dtype="<f4").copy().reshape(shape)
    x, y = _raster_axes(artifact, shape)
    if not np.isfinite(values).any():
        raise ContinuousBundleVisualizationError("elevation contains no finite samples")
    return values, x, y


def _read_landcover(
    root: Path,
    artifact: dict[str, Any],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if artifact.get("dtype") != "uint8":
        raise ContinuousBundleVisualizationError("land-cover dtype must be uint8")
    shape = _shape(artifact)
    snapshot = _verify_artifact(root, artifact)
    expected_size = shape[0] * shape[1]
    if snapshot.size != expected_size:
        raise ContinuousBundleVisualizationError(
            "land-cover byte length does not match dtype and shape"
        )
    values = np.frombuffer(snapshot.data, dtype=np.uint8).copy().reshape(shape)
    x, y = _raster_axes(artifact, shape)
    return values, x, y


def _read_vector_file(
    root: Path,
    artifact: dict[str, Any],
    feature_class: str,
) -> dict[str, Any]:
    snapshot = _verify_artifact(root, artifact)
    value = _load_json(snapshot)
    if value.get("coordinate_frame") != "local_enu_m":
        raise ContinuousBundleVisualizationError(
            f"{feature_class} vector coordinate_frame must be local_enu_m"
        )
    if value.get("feature_class") != feature_class:
        raise ContinuousBundleVisualizationError(f"{feature_class} vector class mismatch")
    features = value.get("features")
    if not isinstance(features, list):
        raise ContinuousBundleVisualizationError(f"{feature_class}.features must be a list")
    if artifact.get("feature_count") != len(features):
        raise ContinuousBundleVisualizationError(f"{feature_class} feature count mismatch")
    return value


def _require_lineage_value(
    payload: dict[str, Any],
    key: str,
    expected: Any,
    label: str,
) -> None:
    if key not in payload or payload[key] != expected:
        actual = payload.get(key, "<missing>")
        raise ContinuousBundleVisualizationError(
            f"{label} lineage field {key!r} must be {expected!r}, got {actual!r}"
        )


def _lineage_object(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ContinuousBundleVisualizationError(
            f"bundle root requires fail-closed lineage: {label} must be an object"
        )
    return value


def _validate_lineage(bundle: dict[str, Any]) -> dict[str, Any]:
    if bundle.get("coordinate_frame") != "local_enu_m":
        raise ContinuousBundleVisualizationError("bundle coordinate_frame must be local_enu_m")
    lineage = _lineage_object(bundle.get("lineage"), "lineage")
    for key, expected in (
        ("contract", ARNIS_CONTINUOUS_LINEAGE_CONTRACT),
        ("representation", ARNIS_CONTINUOUS_REPRESENTATION),
        ("export_stage", ARNIS_CONTINUOUS_EXPORT_STAGE),
        ("minecraft_world_read", False),
        ("anvil_region_read", False),
        ("voxelization_applied", False),
    ):
        _require_lineage_value(lineage, key, expected, "bundle")

    geometry = _lineage_object(lineage.get("geometry"), "lineage.geometry")
    for key, expected in (
        ("source_stage", "projected_from_wgs84_f64"),
        ("storage", "json_float64"),
        ("quantization_step_m", None),
        ("block_projection_applied", False),
    ):
        _require_lineage_value(geometry, key, expected, "bundle geometry")

    elevation = _lineage_object(lineage.get("elevation"), "lineage.elevation")
    for key, expected in (
        ("source_stage", "postprocessed_metric_dem"),
        ("storage", "float32_le"),
        ("vertical_quantization_step_m", None),
        ("minecraft_y_transform_applied", False),
        ("minecraft_y_roundtrip", False),
    ):
        _require_lineage_value(elevation, key, expected, "bundle elevation")

    landcover = _lineage_object(lineage.get("landcover"), "lineage.landcover")
    for key, expected in (
        ("source_stage", "source_classification_metric_grid"),
        ("block_palette_roundtrip", False),
    ):
        _require_lineage_value(landcover, key, expected, "bundle landcover")

    return {**lineage, "accepted": True}
