# View the Spectator Visualization Remotely

Viz is an **observer/spectator presentation product** for following a scenario,
not primarily a debugger. Global spectator viewing is a normal presentation
mode; platform state, the tactical map, and 3D inspection are not inherently
debug-only features.

The [spectator presentation boundary ADR](../../architecture/standards/spectator_presentation_boundary_adr.md)
([中文](../../architecture/standards/spectator_presentation_boundary_adr.zh.md))
is **Proposed, doc-only** under #492. It describes intended responsibility
boundaries, not an already implemented presentation/diagnostics separation.
The limits below describe the current UI.

## 1. Establish an SSH Tunnel

For a headless server at `server_ip`, run on **your local computer**:

```bash
ssh -L 5000:127.0.0.1:5000 void0312@server_ip
```

Replace the login and host as appropriate. With VSCode Remote, forward port
`5000` through its Ports view instead. If choosing another service port,
change both the tunnel and browser URL accordingly.

## 2. Prepare the Server Environment

Run commands from the **repository root** on the server, using an environment
with the viz Python dependencies and a compatible local `ef_py` build available.
The native profile below steps the simulation without constructing a training
environment; shared imports still carry dependencies, so it is not a promise
of a dependency-free spectator installation.

```bash
# If this checkout uses a virtual environment and it is not active:
source .venv/bin/activate

# Viewer packages, not covered by requirements/test.txt:
python -m pip install flask flask-socketio

# Optional: select an existing local build containing ef_py explicitly.
# export CMO_BUILD_DIR=/absolute/path/to/your/build-output

# Only if your import setup needs it: use the actual ef_py output directory.
# export PYTHONPATH="/absolute/path/to/ef_py-output${PYTHONPATH:+:$PYTHONPATH}"

# Only for a diagnosed Conda/system libstdc++ mismatch; verify this host's path.
# export LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libstdc++.so.6
```

The repository bootstrap discovers supported local build layouts; `build/`
is not the universal extension location. `PYTHONPATH` and `LD_PRELOAD` are
environment-specific options, not required setup for every Linux host.

## 3. Start a Source

Use the maintained [unified entrypoint](../../../examples/viz/run_viz.py), which
supports `--profile` and `--scenario`. These examples are **statically checked**
against the current parser, profile loader, and checked-in profile/artifact
paths; they are not a server-start or build validation.

**Native spectator source** — agent-free Ford versus Fujian CSG-S0:

```bash
python3 examples/viz/run_viz.py \
  --profile examples/viz/profiles/naval_csg_s0_ford_vs_fujian_spectator.json
```

This profile selects `session.mode: spectator` and seed `20260930`; it advances
native scenario state rather than requiring a learned-model checkpoint.

**Recorded source** — the checked-in state frames for the same scenario:

```bash
python3 examples/viz/run_viz.py \
  --profile examples/viz/profiles/naval_csg_s0_ford_vs_fujian_replay.json
```

This profile selects `session.mode: replay` and its recorded artifact. The CSG
loader validates the scenario hash; keep the matching scenario and artifact.
Both example profiles have `auto_start: false`; press **START** after loading.

For an existing scenario workflow, retain the usual command:

```bash
python3 examples/viz/run_viz.py --scenario <path-to-scenario.json>
```

The [legacy single-session runner](../../../examples/viz/viz_runner.py) remains
available for scenario-based sessions (its parser requires `--scenario`, and
does not accept `--profile`):

```bash
python3 examples/viz/viz_runner.py --scenario <path-to-scenario.json>
```

Both entrypoints default to port `5000`; use `--port` to change it. Open
**http://localhost:5000** in your local browser through the tunnel.

## 4. Interpret the Current Display Boundaries

| Surface/control | Current meaning |
| --- | --- |
| Global spectator (`GOD`) | Normal global presentation of source-provided state, not a debug privilege. |
| `BLUE` / `RED` | Local **2D map** visibility gates for units, viewer-owned tracks, and truth trails; not a unified observer perspective across the app. |
| Weapons in `BLUE` / `RED` | The 2D map conservatively hides **all weapons, including friendly weapons**, missile markers and weapon overlays/trails; this is not a new side-specific weapon-visibility design. |
| 3D, unit list, focus telemetry, force balance, combat log | Not uniformly filtered by the 2D perspective selector; do not treat them as a side-restricted picture. |
| History selection | A **timeline/combat-log preview** only. Map, 3D, list, focus, force balance, mission state and the main clock stay at the **current source time**. |

These are client presentation controls, not backend authorization or a change
to simulation visibility rules. #492's proposed boundaries add no runtime
guarantee in this documentation PR.

Existing CSG and Air **recorded-source playback** feeds frames through the viz
source path. It is distinct from selecting UI history: neither that preview
nor the presence of a playback source promises arbitrary UI seek or a
whole-scene rewind. For a recording, “current” means its current playback frame,
not wall-clock live simulation.

## 5. Read Data According to Source Capability

Overlays and telemetry depend on what the selected source actually publishes;
loading a scene does not guarantee sensor, track, EW, weapon or datalink data.
The CSG-S0 native/recorded paths above currently supply unit state and empty
tactical-overlay arrays, not complete sensor/datalink telemetry.

Missing telemetry or an empty layer is **not evidence of no activity**. Older
projections and current legacy display paths can substitute `0`, `OFF` or `CLR`
for unavailable fields; do not infer a measured zero, inactive jammer, or clear
warning receiver from those fallbacks. Check source capability and provenance
before interpreting values, inferred events, or derived/preset overlays as
simulation evidence. The proposed ADR calls for clearer availability semantics;
this guide does not claim that migration has shipped.

## 6. Reproducible Visual Asset Selection

The unified app uses the checked-in default asset registry's `resource_mode:
strict`. Its six shipped GLBs have independently selected metadata pins and body
identities. The backend resolves strict locators relative to that registry,
validates the embedded-only GLB-2 profile, and serves retained immutable bytes
to the existing `GLTFLoader` through `/api/viz/presentation/<digest>.glb`.
Changing source files after loading does not change the active bytes. Reloading
a registry revalidates it; missing metadata/body, pin mismatch or an unsupported
external buffer/image/extension rejects the load without replacing the previous
selection. No asset download or automatic substitute model is attempted.

After the server accepts a changed selection, the browser removes the previous
mesh, checks the new response with Fetch integrity and decodes that same buffer.
An active unit shows a procedural marker while loading, even when paused. If the
browser reports a model or embedded image failure, the marker remains and the
unit list shows the error. Reload the asset set to retry. This preserves models
already decoded for the same strict selection. Clearing the profile restores
the default registry; models no longer selected are detached.

The picker resolves shipped registry names from the repository, independent of
the working directory. Custom registries outside the shipped roots use absolute
paths, so a colliding name still selects the file advertised by the picker.
An explicit empty list of search roots disables discovery.

For the established custom-locator development workflow, select a registry with
`resource_mode: developer_preview` (old registries without a mode retain this
compatibility behavior). Reload the asset set after editing a preview file in
place. That preview mode does not claim a pinned resource
selection; do not use its path resolution as reproducibility evidence. A null
asset path still means the existing procedural visual. The raw `/static` files
remain legacy developer resources, not proof that their bytes passed strict
selection. See the [Content contract](../../../python/content/presentation_resource.md)
for identity, renderer, provenance and rights boundaries. Neither strict nor
preview visual geometry changes simulation state or observation/action rights.
