# Third-Party Notices

This repository is licensed under the Apache License, Version 2.0, except for
the third-party material below, which keeps its own license.

## Bundled JavaScript

| Component | Files | Copyright | License |
| --- | --- | --- | --- |
| [Socket.IO client](https://github.com/socketio/socket.io) 4.7.2, unmodified npm build | `examples/viz/web_viz/static/socket.io.min.js` | 2014-2023 Guillermo Rauch; bundled packages listed in the license file | MIT, [full texts](examples/viz/web_viz/static/vendor/socketio/LICENSES.txt) |
| [three.js](https://github.com/mrdoob/three.js) 0.160.0 (npm `three@0.160.0`) | `examples/viz/web_viz/static/vendor/three/` (`three.module.js` and three addons) | 2010-2023 Three.js Authors | MIT, [full text](examples/viz/web_viz/static/vendor/three/LICENSE) |

## 3D Models

The six active GLBs under `examples/viz/web_viz/static/assets/` are for
visualization only. Their embedded credits and the attribution records below
identify [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/). The registry
applies display transforms without editing the files. These credits do not
establish every original download date or conversion step; see the individual
records, particularly the DDG-51 history.

| File | Title | Author | Source | Details |
| --- | --- | --- | --- | --- |
| `missiles/aim120_amraam_rickslash.glb` | AIM-120 AMRAAM missile | [RickSlash](https://sketchfab.com/RickSlash) | [Sketchfab](https://sketchfab.com/3d-models/aim-120-amraam-missile-e52d37a110004e1480465bc6b0943ebc) | [missiles](examples/viz/web_viz/static/assets/missiles/ATTRIBUTION.md) |
| `missiles/r77_mustafa_garip.glb` | Game Ready Low Poly R-77 | [Mustafa.Garip](https://sketchfab.com/Mustafa.Garip) | [Sketchfab](https://sketchfab.com/3d-models/game-ready-low-poly-r-77-0da27c5b53f24542843a4a423c59b96a) | [missiles](examples/viz/web_viz/static/assets/missiles/ATTRIBUTION.md) |
| `uav/mq9_reaper_game_ready_aesthetic_modeler.glb` | MQ-9 Reaper Drone – Game Ready Military Asset | [The Aesthetic Modeler](https://sketchfab.com/racingrevved) | [Sketchfab](https://sketchfab.com/3d-models/mq-9-reaper-drone-game-ready-military-asset-a02057e7401a4f4ea130cb75cc73d8cb) | [uav](examples/viz/web_viz/static/assets/uav/ATTRIBUTION.md) |
| `uav/shahed_136_faintastic18.glb` | Shahed 136 | [faintastic](https://sketchfab.com/faintastic) | [Sketchfab](https://sketchfab.com/3d-models/shahed-136-bc8754128c9d48c48baadeff1db8f0c7) | [uav](examples/viz/web_viz/static/assets/uav/ATTRIBUTION.md) |
| `air/f16_c_falcon_carlos_maciel/f16_c_falcon_carlos_maciel.glb` and the extracted glTF under `air/audit/f16_c_falcon_carlos_maciel/` | F16-C Falcon | [Carlos.Maciel](https://sketchfab.com/Carlos.Maciel) | [Sketchfab](https://sketchfab.com/3d-models/f16-c-falcon-4bc2ff75dc584af2afd0aa6bd8b79015) | [air](examples/viz/web_viz/static/assets/air/f16_c_falcon_carlos_maciel/ATTRIBUTION.md) |
| `naval/ddg51.glb` | 1:1 Low poly US NAVY DDG-51 USS Arleigh Burke. | [Yi Tsung Lee / WTigerTw](https://sketchfab.com/WTigerTw) | [Sketchfab](https://sketchfab.com/3d-models/11-low-poly-us-navy-ddg-51-uss-arleigh-burke-17be09c31c6047e4a5969b68c29eba03) | [naval](examples/viz/web_viz/static/assets/naval/ATTRIBUTION.md) |

Source packages and models removed from the tree, including a likely GPLv2
FlightGear F-16 derivative and a non-commercial Patuxent model that must not be
reused here, are recorded in the
[asset audit ledger](examples/viz/web_viz/static/assets/audit_ledger.md).

## Build Dependencies

CMake downloads these at the revisions pinned in `CMakeLists.txt`; their source
is not stored here. A binary built from this repository contains code from them,
so anyone distributing one must ship [licenses/native/](licenses/native/) with it.

| Component | License |
| --- | --- |
| [Flecs](https://github.com/SanderMertens/flecs) 4.0.0 | MIT, [text](licenses/native/flecs.txt) |
| [spdlog](https://github.com/gabime/spdlog) 1.13.0 | MIT, [text](licenses/native/spdlog.txt) |
| [{fmt}](https://github.com/fmtlib/fmt) 9.1.0, bundled in spdlog | MIT with binary exception, [text](licenses/native/fmt.txt) |
| [nanobind](https://github.com/wjakob/nanobind) 1.9.2 | BSD-3-Clause, [text](licenses/native/nanobind.txt) |
| [robin-map](https://github.com/Tessil/robin-map), bundled in nanobind | MIT, [text](licenses/native/robin-map.txt) |
| [nlohmann/json](https://github.com/nlohmann/json) 3.11.3 | MIT, [text](licenses/native/nlohmann-json.txt) |
| Code embedded inside the above by other authors | [Notices](licenses/native/embedded.txt) |

[doctest](https://github.com/doctest/doctest) (MIT) is used only to build tests.
Python packages declared in `pyproject.toml` are installed separately under
their own licenses.

## Geospatial Fixtures

### Arnis

The retired adapter historically used Arnis `v3.0.0`
at commit `af521c99124b5e07ecba018ea54f2ac47b6441d5` and applied the repository's
continuous CMO bundle-export patch, SHA-256
`26536836d46aa7bc3e03da3449b4c52391f096527ab58f365d5dd4b96b9052ee`.
Arnis is licensed under the Apache License, Version 2.0. The full upstream
source tree is not stored in this repository.

- Upstream: https://github.com/louis-e/arnis
- License: https://github.com/louis-e/arnis/blob/v3.0.0/LICENSE

### Chicago River Arnis phase-1 fixture

The files under
`tests/scenario/fixtures/environment_substrate/arnis_bundle_v1/chicago_river_phase1/`
contain retained or derived third-party geospatial data with per-artifact
rights. They are not relicensed by the repository-level Apache-2.0 license.
Detailed attribution and file scope are recorded in the fixture-local
`ATTRIBUTION.md` and `source_manifest.json`.

- OpenStreetMap input and OSM-derived vectors:
  ODbL-1.0, `© OpenStreetMap contributors`.
- ESA WorldCover 2021 v200 land-cover data and derived processing effects:
  CC-BY-4.0 with the acknowledgement recorded in the fixture.
- USGS 3DEP elevation source: United States government public-domain data;
  the retained raster is an Arnis-processed derivative, not an original USGS
  product.

### Eastern Plain Arnis phase-1 fixture

`tests/scenario/fixtures/environment_substrate/arnis_bundle_v1/eastern_plain_infantry_phase1/`
was produced the same way from a synthetic OSM-style input, so it contains no
OpenStreetMap data. Its rasters derive from USGS 3DEP elevation (public domain)
and ESA WorldCover 2021 v200 (CC-BY-4.0, modified):

> © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data
> (2021) processed by ESA WorldCover consortium

### Chicago River display snapshot

`examples/viz/assets/scene_geometry/chicago_river_snapshot.json` is derived from
the Chicago River fixture and carries the same attributions.
