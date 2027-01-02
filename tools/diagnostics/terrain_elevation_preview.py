"""Render measured elevation ranges from a verified World selection, never the scalar fallback."""
from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path

from python.runtime_bootstrap import ensure_repo_imports
from python.scenario.environment_substrate import _eastern_plain_fixture_data as frozen
from python.scenario.environment_substrate.terrain_resource import SelectedTerrainResource
from python.scenario.world_resources import read_world_publication


# Static diagnostic, not a Policy observation, interpolation or surface model.
_PALETTE = ("#12334b", "#1d5369", "#22737b", "#318f84", "#5daa88", "#93bf88", "#c8d68a", "#f0dd89", "#ffe6b0")


def render_elevation_preview(facade, world_index: int, terrain: SelectedTerrainResource, *,
                             columns: int, rows: int) -> str:
    """Use one World publication. Reject a changed source instead of mixing views."""
    import ef_py

    if type(terrain) is not SelectedTerrainResource or type(facade) is not ef_py.RuntimeFacade:
        raise TypeError("terrain_preview.selected_native_owner_required")
    height, width = frozen.SHAPE
    if (type(columns) is not int or type(rows) is not int or not 1 <= columns <= width
            or not 1 <= rows <= height or rows * columns > 32768):
        raise ValueError("terrain_preview.invalid_display_grid")
    if type(world_index) is not int or world_index < 0:
        raise ValueError("terrain_preview.invalid_world")
    bounds = ef_py.TerrainCellBounds
    whole = facade.read_terrain_elevation_region(world_index, bounds(0, 0, width, height))
    if whole is None:
        raise ValueError("terrain_preview.measured_coverage_required")
    grid = whole.semantics
    profile = frozen.ELEVATION_METADATA
    if (whole.world_index != world_index or grid.descriptor_sha256 != terrain.descriptor.sha256
            or grid.tile_id != frozen.TILE_ID or grid.horizontal_frame != frozen.HORIZONTAL_FRAME
            or grid.vertical_datum != profile["vertical_datum"] or grid.elevation_source != profile["source_provider"]
            or (grid.rows, grid.columns) != frozen.SHAPE or (grid.origin_x_m, grid.origin_y_m) != frozen.ORIGIN_XY_M
            or (grid.step_x_m, grid.step_y_m) != frozen.STEP_XY_M):
        raise ValueError("terrain_preview.incompatible_publication")
    # Source precision is not the stored grid spacing. In particular, the
    # landcover source's 10 m resolution says nothing about DEM accuracy.
    facts = {
        "schema": "ef.terrain-elevation-preview.v1", "projection": "block_maximum_m",
        "state_id": whole.source.state_id, "logical_revision": whole.source.logical_revision,
        "representation": whole.source.representation_id,
        "representation_revision": whole.source.representation_revision,
        "world_index": world_index, "descriptor_sha256": grid.descriptor_sha256, "tile_id": grid.tile_id,
        "horizontal_frame": grid.horizontal_frame, "vertical_datum": grid.vertical_datum,
        "source": grid.elevation_source, "source_resolution_m": None, "uncertainty": profile["uncertainty_status"],
        "storage": profile["lineage"]["storage"], "registration": profile["grid_registration"],
        "origin_xy_m": frozen.ORIGIN_XY_M, "step_xy_m": frozen.STEP_XY_M, "grid_shape": frozen.SHAPE,
        "display_shape": [rows, columns], "minimum_m": whole.minimum_m, "maximum_m": whole.maximum_m,
    }
    low, high = whole.minimum_m, whole.maximum_m
    span = high - low
    rects = []
    for row in range(rows):
        top, bottom = row * height // rows, (row + 1) * height // rows
        for col in range(columns):
            left, right = col * width // columns, (col + 1) * width // columns
            cell = whole if rows == columns == 1 else facade.refine_terrain_elevation_region(
                whole, bounds(left, top, right, bottom),
            )
            if cell is None:
                raise ValueError("terrain_preview.source_changed")
            fraction = (cell.maximum_m - low) / span if span else 0
            color = _PALETTE[round(fraction * (len(_PALETTE) - 1))]
            rects.append(f'<rect x="{left}" y="{top}" width="{right-left}" height="{bottom-top}" fill="{color}">'
                         f'<title>{cell.minimum_m:.3f} to {cell.maximum_m:.3f} m</title></rect>')
    if not facade.terrain_elevation_region_is_current(whole):
        raise ValueError("terrain_preview.source_changed")
    legend = "".join(f'<rect x="{i*32}" width="32" height="14" fill="{color}"/>'
                     for i, color in enumerate(_PALETTE))
    metadata = escape(json.dumps(facts, sort_keys=True, allow_nan=False))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 1024" role="img">
<title>Eastern plain · measured elevation</title>
<desc>Each block shows its highest source cell. Hover for its range. Not a reconstructed surface.</desc>
<metadata>{metadata}</metadata>
<rect width="1100" height="1024" fill="#f5f5f0"/>
<g font-family="system-ui, sans-serif" fill="#162d39">
<text x="40" y="55" font-size="33" font-weight="650">Eastern plain</text>
<text x="40" y="86" font-size="17">Elevation · maximum per block · {columns} × {rows} display</text>
<g transform="translate(770,36)">{legend}</g>
<text x="770" y="78" font-size="16">{low:.2f} m</text>
<text x="1058" y="78" font-size="16" text-anchor="end">{high:.2f} m</text>
<svg x="40" y="114" width="1020" height="793" viewBox="0 0 {width} {height}" shape-rendering="crispEdges">
{"".join(rects)}</svg>
<text x="40" y="949" font-size="17">{width} × {height} source grid · {escape(grid.elevation_source)} · N ↑</text>
<text x="40" y="980" font-size="16">Source-native datum unspecified · uncertainty not reported · diagnostic only</text>
</g></svg>
'''


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--file", required=True, help="World selection file relative to root")
    parser.add_argument("--sha256", required=True, help="Independent selection-file digest")
    parser.add_argument("--output", required=True, type=Path, help="New SVG path")
    parser.add_argument("--columns", type=int, default=128)
    parser.add_argument("--rows", type=int, default=100)
    args = parser.parse_args(argv)
    try:
        if args.output.suffix.lower() != ".svg" or args.output.exists() or args.output.is_symlink():
            raise ValueError("terrain_preview.new_svg_required")
        bundle, _ = read_world_publication(args.root, args.file, args.sha256)
        terrain = bundle.terrain
        if terrain is None:
            raise ValueError("terrain_preview.selected_terrain_required")
        ensure_repo_imports()
        import ef_py
        from python.scenario.runtime.world_setup import admit_compiled_terrain

        # No Scenario spawn, stepping, database discovery, or promotion of the
        # other bundle products. This World admits just the selected terrain.
        owner = ef_py.RuntimeFacade(1)
        admit_compiled_terrain(owner, terrain, (0,))
        image = render_elevation_preview(owner, 0, terrain, columns=args.columns, rows=args.rows)
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(image)
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
