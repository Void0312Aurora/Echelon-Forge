"""Compare the compiled native table, Python mirror and pinned original facts."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from python.runtime_bootstrap import build_dir
from python.scenario.environment_substrate import _eastern_plain_fixture_data as owner
from tests.scenario.frozen_arnis_fixture_evidence import (
    FROZEN_FILE_PINS, FROZEN_VECTOR_FILES, verify_frozen_population,
)


def test_compiled_eastern_table_preserves_the_python_mirror_and_original_facts() -> None:
    build = Path(build_dir()).resolve(strict=True)
    name = "ef_environment_fixture_data_probe" + (".exe" if sys.platform == "win32" else "")
    candidates = (build / name, build / "Release" / name)
    executable = next((path for path in candidates if path.is_file()), None)
    assert executable is not None, f"build ef_environment_fixture_data_probe in {build}"
    result = subprocess.run([str(executable)], capture_output=True, text=True, check=True)
    assert not result.stderr, result.stderr
    actual = json.loads(result.stdout)
    expected = {key: getattr(owner, key) for key in (
        "SHAPE", "ORIGIN_XY_M", "STEP_XY_M", "CLASS_LEGEND", "SOURCE_NATIVE_RESOLUTION_M",
        "HORIZONTAL_FRAME", "TILE_ID", "FIXED_FILES", "RASTER_FILES", "VECTOR_FEATURES",
        "ELEVATION_METADATA",
    )}
    expected.update({
        "VERTICAL_DATUM": owner.ELEVATION_METADATA["vertical_datum"],
        "ELEVATION_SOURCE": owner.ELEVATION_METADATA["source_provider"],
        "SURFACE_SOURCE": owner.LANDCOVER_METADATA["classification_scheme"],
    })
    assert actual == json.loads(json.dumps(expected))

    # The native and mirror values must also agree with independent source
    # expectations: a coordinated table edit cannot silently change the data.
    name = "eastern_plain_infantry_phase1"
    evidence = verify_frozen_population(name)
    assert actual["FIXED_FILES"] == {
        path: [size, digest] for path, (digest, size) in FROZEN_FILE_PINS[name].items()
    }
    artifacts = {item["artifact_id"]: item for item in evidence.json("expected/bundle.json")["artifacts"]}
    assert actual["ELEVATION_METADATA"] == artifacts["artifact:elevation"]["metadata"]
    assert actual["CLASS_LEGEND"] == artifacts["artifact:landcover"]["metadata"]["class_legend"]
    for kind, path in FROZEN_VECTOR_FILES.items():
        expected_rows = []
        for feature in evidence.json(path)["features"]:
            polygon = feature["geometry"]["type"] == "Polygon"
            points = feature["geometry"]["coordinates"]
            expected_rows.append([
                feature["feature_id"], points[0] if polygon else points,
                feature["attributes"].get("width_m", 0.0), polygon, feature["attributes"],
            ])
        assert actual["VECTOR_FEATURES"][kind] == expected_rows
