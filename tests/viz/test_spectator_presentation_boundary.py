from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from examples.viz.runtime.viz_session import (  # noqa: E402
    VizSession,
    _air_facade_replay_units,
    _source_capabilities_descriptor,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
JS_DIR = REPO_ROOT / "examples/viz/web_viz/static/js"


def _imported_specifiers(js_file: Path) -> set[str]:
    text = js_file.read_text(encoding="utf-8")
    return set(re.findall(r"""from\s+['"]([^'"]+)['"]""", text))


def test_viz_session_import_does_not_pull_training_or_rl_packages() -> None:
    """S6: Importing the spectator/replay session module stays decoupled from RL/env stacks."""
    probe = (
        "import json, sys; "
        "import examples.viz.runtime.viz_session; "
        "loaded = sorted(m for m in sys.modules if "
        "m == 'gym_envs' or m.startswith('gym_envs.') "
        "or m == 'python.rl' or m.startswith('python.rl.') "
        "or m == 'python.simulation' or m.startswith('python.simulation.') "
        "or m == 'torch' or m == 'stable_baselines3'); "
        "print(json.dumps(loaded))"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    loaded = json.loads(proc.stdout.strip())
    assert loaded == [], f"viz_session import pulled training/env modules: {loaded}"


def test_air_facade_replay_reports_missing_telemetry_as_none() -> None:
    """S2: Air replay projection must not fabricate 0 speed or 100 HP when unavailable."""
    frame = SimpleNamespace(
        positions_m=[(100.0, 200.0, 3000.0), (5000.0, -300.0, 3100.0)],
        phases=["cruise", "intercept"],
        action_norms=[(0.1, 0.2), (0.3, 0.4)],
    )
    scenario_data = {
        "entities": [
            {"name": "Blue_1", "side": "Blue", "type": "F-16C_Block50", "heading": 90.0},
            {"name": "Red_1", "side": "Red", "type": "F-16C_Block50", "heading": 270.0},
        ]
    }
    units = _air_facade_replay_units(frame, scenario_data)
    assert len(units) == 2
    for u in units:
        assert isinstance(u["x"], float)
        assert isinstance(u["y"], float)
        assert isinstance(u["z"], float)
        assert u["speed"] is None
        assert u["ias"] is None
        assert u["hp"] is None
        assert u["max_hp"] is None
        assert u["pitch"] is None
        assert u["roll"] is None


def test_source_capabilities_descriptor_classifies_sources_and_overlays() -> None:
    """S2/S4: Sources declare telemetry and overlay provenance/support explicitly."""
    native_caps = _source_capabilities_descriptor(
        "native_spectator",
        kinematics=True,
        health=True,
        ew=False,
        weapons=False,
        sensor_rings="unsupported",
        datalinks="unsupported",
        tracks="unsupported",
        weapons_overlay="unsupported",
    )
    assert native_caps["source_kind"] == "native_spectator"
    assert native_caps["telemetry"]["ew"] is False
    assert native_caps["overlays"]["sensor_rings"] == "unsupported"

    live_caps = _source_capabilities_descriptor(
        "live_env",
        kinematics=True,
        health=True,
        ew=True,
        weapons=True,
        sensor_rings="configured_cue",
        datalinks="configured_cue",
        tracks="observed",
        weapons_overlay="truth",
    )
    assert live_caps["overlays"]["sensor_rings"] == "configured_cue"
    assert live_caps["overlays"]["tracks"] == "observed"


def test_diagnostics_disabled_by_default_and_opt_in(monkeypatch) -> None:
    """S6: Detailed controller/reward diagnostics are opt-in, not default spectator behavior."""

    class _DummySocket:
        def emit(self, *_args, **_kwargs) -> None:
            pass

    monkeypatch.delenv("EF_VIZ_DIAGNOSTICS", raising=False)
    base_args = Namespace(scenario="dummy.json", fixed_action=None)
    session_default = VizSession(base_args, _DummySocket())
    assert session_default.diagnostics_enabled is False

    opt_in_args = Namespace(scenario="dummy.json", fixed_action=None, diagnostics=True)
    session_arg = VizSession(opt_in_args, _DummySocket())
    assert session_arg.diagnostics_enabled is True

    monkeypatch.setenv("EF_VIZ_DIAGNOSTICS", "1")
    session_env = VizSession(base_args, _DummySocket())
    assert session_env.diagnostics_enabled is True


def test_js_module_dependency_boundaries_have_no_renderer_or_ui_cycles() -> None:
    """S1/S3/S5/S6: Pure presentation modules have zero DOM, UI, or WebGL imports."""
    forbidden_for_pure = {"three", "./scene3d.js", "./tactical-map.js", "./ui-shell.js", "./dom.js", "./store.js"}
    for name in ("selectors.js", "presentation.js", "frame-sampling.js", "history-model.js", "diagnostics.js"):
        imports = _imported_specifiers(JS_DIR / name)
        leaked = sorted(imports & forbidden_for_pure)
        assert not leaked, f"{name} unexpectedly imports UI/renderer modules: {leaked}"

    map_imports = _imported_specifiers(JS_DIR / "tactical-map.js")
    assert "./scene3d.js" not in map_imports
    assert "./spectator.js" not in map_imports

    spectator_imports = _imported_specifiers(JS_DIR / "spectator.js")
    assert "./ui-shell.js" not in spectator_imports
    assert "./scene3d.js" not in spectator_imports

    main_source = (JS_DIR / "main.js").read_text(encoding="utf-8")
    assert "window.vizDebug =" not in main_source
    assert "attachVizDiagnostics(" in main_source

    selectors_source = (JS_DIR / "selectors.js").read_text(encoding="utf-8")
    tactical_map_source = (JS_DIR / "tactical-map.js").read_text(encoding="utf-8")
    assert "sourceUnit" not in selectors_source
    assert "sourceUnit" not in tactical_map_source


def test_pure_js_presentation_slices_execute_in_node() -> None:
    """S1-S6: Execute pure ES modules directly in Node.js without WebGL or DOM."""
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("optional Node.js runtime is unavailable")

    script = f"""
import assert from 'node:assert/strict';
import {{ pathToFileURL }} from 'node:url';
import path from 'node:path';

const jsDir = {json.dumps(str(JS_DIR))};
const load = (name) => import(pathToFileURL(path.join(jsDir, name)).href);

const selectors = await load('selectors.js');
const presentation = await load('presentation.js');
const sampling = await load('frame-sampling.js');
const history = await load('history-model.js');
const diagnostics = await load('diagnostics.js');

// S1: pure stowed classification, scope labels, and selection resolution
assert.equal(selectors.isStowedInventoryUnit({{ id: -1, name: 'F18' }}), true);
assert.equal(selectors.isStowedInventoryUnit({{ id: 1, name: 'CVN__stowed_aircraft' }}), true);
assert.equal(selectors.isStowedInventoryUnit({{ id: 2, name: 'Viper-1' }}), false);
assert.equal(selectors.selectScopeDescriptor('GOD').isGlobal, true);
assert.equal(selectors.selectScopeDescriptor('BLUE').isGlobal, false);

// S2: availability-aware formatting distinguishes known 0/false from unavailable
const knownZero = presentation.normalizeUnitSummary({{
  id: 1, name: 'StoppedShip', z: 0, speed: 0, ias: 0, heading: 0, pitch: 0, roll: 0,
  hp: 0, ammo: 0, jammer_active: false, rwr_active: false, chaff: 0
}});
assert.equal(knownZero.altText, '0 m');
assert.equal(knownZero.spdText, '0.0 / 0.0 m/s');
assert.equal(knownZero.combatText, '0% / 0');
assert.equal(knownZero.ewText, 'OFF · CLR · C0');

const incomplete = presentation.normalizeUnitSummary({{
  id: 2, name: 'RecordedAir', x: 100, y: 200, z: 3000, heading: 90,
  speed: null, ias: null, hp: null, ammo: null, jammer_active: null, rwr_active: null
}});
assert.equal(incomplete.altText, '3000 m');
assert.equal(incomplete.spdText, '—');
assert.equal(incomplete.combatText, '—');
assert.equal(incomplete.ewText, '—');
assert.equal(incomplete.availability.speed, false);
assert.equal(incomplete.availability.health, false);
assert.equal(incomplete.availability.ew, false);

const balance = presentation.summarizeForceBalance({{
  units: [
    {{ id: 1, side: 'Blue', type: 'Aircraft', hp: 100 }},
    {{ id: 2, side: 'Blue', type: 'Aircraft', hp: null }},
    {{ id: 3, side: 'Red', type: 'Aircraft', hp: 0 }},
    {{ id: 4, side: 'Red', type: 'Missile', hp: 100 }},
  ],
}});
assert.equal(balance.blueAlive, 1);
assert.equal(balance.blueUnknownHp, 1);
assert.equal(balance.redAlive, 0);
assert.equal(balance.mslCount, 1);
assert.equal(balance.healthAvailable, false);

// S3: shared pure 2D/3D sampling works without WebGL and clears removed units
const samples = new Map();
const ctrl = {{ running: true, paused: false }};
sampling.ingestFrameSamples(samples, [{{ id: 7, x: 0, y: 0, z: 1000, heading: 90, speed: 100 }}], 1000, ctrl);
sampling.ingestFrameSamples(samples, [{{ id: 7, x: 100, y: 0, z: 1000, heading: 90, speed: 100 }}], 1100, ctrl);
sampling.sampleAllUnitMotions(samples, 1100, ctrl, 50);
const rendered = samples.get(7).renderData;
assert.ok(rendered.x > 0 && rendered.x < 100, `expected interpolated x, got ${{rendered.x}}`);
sampling.ingestFrameSamples(samples, [], 1200, ctrl);
assert.equal(samples.size, 0);

// S4: observed contact uses reported coordinates and hides unknown target truth
const enemyTruth = {{
  id: 99, name: 'SecretRed', side: 'Red', type: 'Aircraft',
  x: 1000000, y: 500000, z: 9000, speed: 320, hp: 75, jammer_active: true, rwr_active: true,
}};
const divergentState = {{
  units: [enemyTruth],
  tactical: {{
    tracks: [{{ target_id: 99, observer_side: 'Blue', x0: 0, y0: 0, x1: 1200, y1: -400 }}],
  }},
}};
const proj = selectors.projectUnitForPerspective(enemyTruth, divergentState, 'BLUE');
assert.ok(proj && proj.visible && !proj.truth && proj.isObservedContact);
assert.equal(proj.x, 1200);
assert.equal(proj.y, -400);
assert.equal(proj.name, 'TRK-99');
assert.equal(proj.side, 'Unknown');
assert.equal(proj.type, 'Unknown');
assert.equal('sourceUnit' in proj, false);
assert.equal(proj.sourceUnit, undefined);
assert.equal(proj.hp, null);
assert.equal(proj.jammer_active, null);
const projSummary = presentation.normalizeUnitSummary(proj);
assert.equal(projSummary.combatText, '—');
assert.equal(projSummary.ewText, '—');

// When the report supplies an explicit affiliation, projection surfaces that report value
// without ever leaking raw truth object fields.
const reportedAffiliationState = {{
  units: [enemyTruth],
  tactical: {{
    tracks: [{{ target_id: 99, observer_side: 'Blue', affiliation: 'Hostile', classification: 'Air', x1: 1250, y1: -350 }}],
  }},
}};
const reportedProj = selectors.projectUnitForPerspective(enemyTruth, reportedAffiliationState, 'BLUE');
assert.ok(reportedProj && reportedProj.visible && !reportedProj.truth && reportedProj.isObservedContact);
assert.equal(reportedProj.side, 'Hostile');
assert.equal(reportedProj.type, 'Air');
assert.equal('sourceUnit' in reportedProj, false);

// S5: isolated history model tags provenance and does not claim confirmed kills on disappearance
const sp = history.createHistoryModelState();
history.recordHistoryFrame(sp, {{ tick: 1.0, units: [{{ id: 1, name: 'Blue-1', side: 'Blue', type: 'Aircraft', hp: 100 }}] }});
history.recordHistoryFrame(sp, {{ tick: 2.0, units: [], events: [{{ type: 'hit', message: 'Backend report' }}] }});
const inferredRemoval = sp.events.find((e) => e.provenance === 'inferred');
const reported = sp.events.find((e) => e.provenance === 'reported');
assert.ok(inferredRemoval, 'expected inferred disappearance event');
assert.ok(inferredRemoval.en.includes('REMOVED FROM FEED'), `unexpected wording: ${{inferredRemoval.en}}`);
assert.ok(!inferredRemoval.en.includes('DESTROYED'), 'disappearance must not claim confirmed kill');
assert.ok(reported && reported.en === 'Backend report');
history.recordHistoryFrame(sp, {{ tick: 0.0, units: [] }});
assert.equal(sp.frames.length, 1);
assert.equal(sp.events.length, 0);

// S6: opt-in DevTools diagnostics attachment
const win = {{}};
assert.equal(diagnostics.attachVizDiagnostics(win, {{ ok: 1 }}, {{ search: '' }}), false);
assert.equal('vizDebug' in win, false);
assert.equal(diagnostics.attachVizDiagnostics(win, {{ ok: 1 }}, {{ search: '?debug=1' }}), true);
assert.equal(win.vizDebug.ok, 1);
assert.equal(Object.isFrozen(win.vizDebug), true);

// R5-06: wire contract version v2 + legacy v1 compatibility
assert.equal(sampling.STATE_FRAME_CONTRACT_VERSION, 'examples.viz.state_frame.v2');
assert.equal(sampling.isSupportedStateFrameVersion('examples.viz.state_frame.v2'), true);
assert.equal(sampling.isSupportedStateFrameVersion('examples.viz.state_frame.v1'), true);
assert.equal(sampling.isSupportedStateFrameVersion(undefined), true);
assert.equal(sampling.isSupportedStateFrameVersion('examples.viz.state_frame.v99'), false);

// R5-07: source/session replacement isolates cached samples and selection on reused numeric IDs
assert.deepEqual(sampling.reconcileSourceSession(null, 1), {{ sessionChanged: false, nextSessionId: '1' }});
assert.deepEqual(sampling.reconcileSourceSession('1', 1), {{ sessionChanged: false, nextSessionId: '1' }});
assert.deepEqual(sampling.reconcileSourceSession('1', 2), {{ sessionChanged: true, nextSessionId: '2' }});
assert.deepEqual(sampling.reconcileSourceSession('2', undefined), {{ sessionChanged: false, nextSessionId: '2' }});

const isoSamples = new Map();
sampling.ingestFrameSamples(
  isoSamples,
  [{{ id: 101, name: 'SourceA-Alpha', x: 100, y: 0, z: 1000, heading: 90, speed: 200 }}],
  1000,
  {{ running: true, paused: false }},
  {{ sourceKey: 1 }}
);
assert.equal(isoSamples.get(101).visualSamples.length, 1);
// Same-source frame accumulates samples and keeps selection
sampling.ingestFrameSamples(
  isoSamples,
  [{{ id: 101, name: 'SourceA-Alpha', x: 200, y: 0, z: 1000, heading: 90, speed: 200 }}],
  1050,
  {{ running: true, paused: false }},
  {{ sourceKey: 1 }}
);
assert.equal(isoSamples.get(101).visualSamples.length, 2);
// Replacement source reuses numeric id 101: old samples MUST NOT coexist
const sourceBUnits = [
  {{ id: 202, name: 'SourceB-Leader', x: 5000, y: 0, z: 2000, heading: 180, speed: 150 }},
  {{ id: 101, name: 'SourceB-Reused', x: 9000, y: 0, z: 2000, heading: 270, speed: 150 }},
];
sampling.ingestFrameSamples(
  isoSamples,
  sourceBUnits,
  1100,
  {{ running: true, paused: false }},
  {{ sourceKey: 2 }}
);
assert.equal(isoSamples.get(101).visualSamples.length, 1);
assert.equal(isoSamples.get(101).visualSamples[0].x, 9000);
assert.equal(isoSamples.get(101).visualSamples[0].name, 'SourceB-Reused');
// Old focusedId=101 must not silently bind to reused id 101 on source replacement
const reselected = selectors.resolveSelectionAfterUpdate(101, sourceBUnits, {{
  preferredFocusName: 'SourceB-Leader',
  perspective: 'GOD',
  sourceChanged: true,
}});
assert.equal(reselected.id, 202);
// Same-source update keeps current selection even when preferredFocusName differs
const kept = selectors.resolveSelectionAfterUpdate(101, sourceBUnits, {{
  preferredFocusName: 'SourceB-Leader',
  perspective: 'GOD',
  sourceChanged: false,
}});
assert.equal(kept.id, 101);
"""
    proc = subprocess.run(
        [node_bin, "--input-type=module", "-e", script],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"Node S1-S6 checks failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"


def test_session_manager_host_integration_native_spectator_and_recorded_profiles(tmp_path) -> None:
    """ADR Section 6 source/host integration: real SessionManager + live ef_py on native spectator and recorded profiles."""
    from examples.viz.app.session_manager import SessionManager
    from python.simulation import create_scenario_backend
    from python.simulation.air import AirFacadeScenarioRuntime

    class _SyncSocket:
        def __init__(self, stop_after_states: int = 3) -> None:
            self.events: list[tuple[str, object]] = []
            self.stop_after_states = stop_after_states
            self.state_count = 0
            self.manager: SessionManager | None = None

        def emit(self, event: str, payload=None, **_kwargs) -> None:
            self.events.append((event, payload))
            if event == "state_update":
                self.state_count += 1
                if self.state_count >= self.stop_after_states and self.manager and self.manager.session:
                    self.manager.session.stop()

        def sleep(self, _seconds: float) -> None:
            return None

        def start_background_task(self, fn):
            # Execute deterministically inline until the session stops.
            class _InlineTask:
                def __init__(self, target):
                    self._target = target
                    self._done = False

                def run(self):
                    self._target()
                    self._done = True

                def is_alive(self) -> bool:
                    return not self._done

                def join(self, timeout=None) -> None:
                    return None

            task = _InlineTask(fn)
            # Defer execution until load_profile starts the session or caller pumps it.
            self._pending_task = task
            return task

    # 1. Native spectator profile through real SessionManager boundary.
    native_socket = _SyncSocket(stop_after_states=3)
    native_mgr = SessionManager(native_socket)
    native_socket.manager = native_mgr
    native_session = native_mgr.load_profile(
        "examples/viz/profiles/naval_csg_s0_ford_vs_fujian_spectator.json"
    )
    assert native_session.diagnostics_enabled is False
    native_session.start()
    native_socket._pending_task.run()
    native_setups = [p for ev, p in native_socket.events if ev == "map_setup"]
    native_states = [p for ev, p in native_socket.events if ev == "state_update"]
    assert len(native_setups) == 1
    assert len(native_states) >= 3
    assert native_states[0]["spectator"]["native"] is True
    assert native_states[0]["source_capabilities"]["source_kind"] == "native_spectator"
    assert native_states[0]["source_capabilities"]["telemetry"]["kinematics"] is True
    assert native_states[0]["source_capabilities"]["telemetry"]["health"] is True
    assert native_states[0]["source_capabilities"]["telemetry"]["ew"] is False
    assert native_session.last_error == ""
    native_mgr.stop_current()

    # 2. Recorded CSG replay profile through real SessionManager boundary.
    csg_socket = _SyncSocket(stop_after_states=3)
    csg_mgr = SessionManager(csg_socket)
    csg_socket.manager = csg_mgr
    csg_session = csg_mgr.load_profile(
        "examples/viz/profiles/naval_csg_s0_ford_vs_fujian_replay.json"
    )
    csg_session.start()
    csg_socket._pending_task.run()
    csg_states = [p for ev, p in csg_socket.events if ev == "state_update"]
    assert len(csg_states) >= 3
    assert csg_states[0]["source_capabilities"]["source_kind"] == "recorded_csg"
    assert csg_session.last_error == ""
    csg_mgr.stop_current()

    # 3. Recorded Air facade replay through real SessionManager + live ef_py boundary
    #    preserving null (unavailable) speed and HP instead of fabricating 0 / 100.
    air_scenario = str(REPO_ROOT / "scenarios/air_combat/air_combat_1v1_headon_sensor_smoke_v1.json")
    air_db = str(REPO_ROOT / "examples/config/database")
    receipt_path = tmp_path / "air_host_integration_replay.json"
    backend = create_scenario_backend(
        backend_id="facade_batch",
        database_path=air_db,
        scenario_path=air_scenario,
    )
    runtime = AirFacadeScenarioRuntime(backend)
    try:
        runtime.run(seed=41, steps=3).replay_receipt().write_json(receipt_path)
    finally:
        runtime.close()

    air_socket = _SyncSocket(stop_after_states=3)
    air_mgr = SessionManager(air_socket)
    air_socket.manager = air_mgr
    air_session = air_mgr.load_session(
        air_scenario,
        overrides={"mode": "replay", "replay": str(receipt_path)},
    )
    air_session.start()
    air_socket._pending_task.run()
    air_states = [p for ev, p in air_socket.events if ev == "state_update"]
    assert len(air_states) == 3
    assert air_states[0]["contract_version"] == "examples.viz.state_frame.v2"
    assert isinstance(air_states[0]["session_id"], int) and air_states[0]["session_id"] >= 1
    assert air_states[0]["source_capabilities"]["source_kind"] == "recorded_air_facade"
    assert air_states[0]["source_capabilities"]["telemetry"]["health"] is False
    for unit in air_states[0]["units"]:
        assert unit["speed"] is None
        assert unit["hp"] is None
    assert air_session.last_error == ""

    # 4. Active-session replacement (without stop_current / unload) increments session_id
    #    monotonically across status_payload, map_setup, and state_update (R5-07).
    air_socket.state_count = 0
    air_socket.events.clear()
    first_session_id = air_session.session_id
    replaced_session = air_mgr.load_profile(
        "examples/viz/profiles/naval_csg_s0_ford_vs_fujian_replay.json"
    )
    assert replaced_session.session_id > first_session_id
    assert air_mgr.status_payload()["session"]["session_id"] == replaced_session.session_id
    replaced_session.start()
    air_socket._pending_task.run()
    rep_setups = [p for ev, p in air_socket.events if ev == "map_setup"]
    rep_states = [p for ev, p in air_socket.events if ev == "state_update"]
    assert len(rep_setups) == 1
    assert rep_setups[0]["session_id"] == replaced_session.session_id
    assert len(rep_states) >= 1
    assert rep_states[0]["contract_version"] == "examples.viz.state_frame.v2"
    assert rep_states[0]["session_id"] == replaced_session.session_id
    air_mgr.stop_current()


def test_diagnostics_cli_flag_accepted_by_maintained_parsers_and_plumbed_to_session(monkeypatch) -> None:
    """R5-05: Documented --diagnostics CLI flag is accepted by both server.py and viz_runner.py."""
    from examples.viz.app.server import build_arg_parser as build_server_parser
    from examples.viz.app.session_manager import SessionManager
    from examples.viz.runtime.viz_session import VizSession
    from examples.viz.viz_runner import build_arg_parser as build_runner_parser

    monkeypatch.delenv("EF_VIZ_DIAGNOSTICS", raising=False)

    class _DummySocket:
        def emit(self, *_args, **_kwargs):
            return None

        def sleep(self, *_args, **_kwargs):
            return None

        def start_background_task(self, _fn):
            class _DoneTask:
                def is_alive(self) -> bool:
                    return False

            return _DoneTask()

    server_default = build_server_parser().parse_args([])
    assert server_default.diagnostics is False
    server_diag = build_server_parser().parse_args(["--diagnostics"])
    assert server_diag.diagnostics is True

    mgr_default = SessionManager(_DummySocket(), default_args=server_default)
    sess_default = mgr_default.load_session("dummy.json")
    assert sess_default.diagnostics_enabled is False
    mgr_default.stop_current()

    mgr_diag = SessionManager(_DummySocket(), default_args=server_diag)
    sess_diag = mgr_diag.load_session("dummy.json")
    assert sess_diag.diagnostics_enabled is True
    mgr_diag.stop_current()

    runner_default = build_runner_parser().parse_args(["--scenario", "dummy.json"])
    assert runner_default.diagnostics is False
    assert VizSession(runner_default, _DummySocket()).diagnostics_enabled is False

    runner_diag = build_runner_parser().parse_args(["--scenario", "dummy.json", "--diagnostics"])
    assert runner_diag.diagnostics is True
    assert VizSession(runner_diag, _DummySocket()).diagnostics_enabled is True


def test_state_frame_v2_wire_contract_and_types_js_are_aligned() -> None:
    """R5-06: Producer wire version, types.js JSDoc declarations, and nullable fields stay reconciled."""
    from examples.viz.runtime.viz_session import VIZ_STATE_FRAME_CONTRACT_VERSION

    assert VIZ_STATE_FRAME_CONTRACT_VERSION == "examples.viz.state_frame.v2"
    types_src = (REPO_ROOT / "examples" / "viz" / "web_viz" / "static" / "js" / "types.js").read_text(
        encoding="utf-8"
    )
    assert "examples.viz.state_frame.v2" in types_src
    assert "examples.viz.state_frame.v1" in types_src
    assert "@typedef {Object} SourceCapabilities" in types_src
    assert "@property {number} [session_id]" in types_src
    assert "@property {SourceCapabilities} [source_capabilities]" in types_src
    for field in ("pitch", "roll", "speed", "hp", "max_hp", "ias"):
        assert f"@property {{number|null}} [{field}]" in types_src, (
            f"types.js must declare nullable unavailable telemetry field {field}"
        )


def test_session_js_same_session_setup_preserves_history_and_replacement_resets(tmp_path) -> None:
    """R5-07: Real session.js preserves history/preview cursor on same-session map_setup
    re-emission (e.g. connect -> emit_cached_setup), while clearing samples, history/cursor,
    and selection on real source replacement (via viz_app_status or map_setup) and on stop/unload."""
    node_bin = shutil.which("node")
    assert node_bin is not None, "node runtime is required to verify session.js lifecycle semantics"

    js_dir = REPO_ROOT / "examples" / "viz" / "web_viz" / "static" / "js"
    (tmp_path / "package.json").write_text('{"type":"module"}\n', encoding="utf-8")
    for name in (
        "session.js",
        "frame-sampling.js",
        "selectors.js",
        "spectator.js",
        "history-model.js",
        "presentation.js",
        "store.js",
        "config.js",
        "utils.js",
    ):
        (tmp_path / name).write_text((js_dir / name).read_text(encoding="utf-8"), encoding="utf-8")

    stubs = {
        "dom.js": """
const noopEl = () => ({
  value: '', innerText: '', textContent: '', innerHTML: '', disabled: false,
  style: {}, dataset: {}, title: '',
  classList: { toggle() {}, add() {}, remove() {} },
  addEventListener() {}, replaceChildren() {}, appendChild() {}, append() {},
  setAttribute() {}, querySelectorAll: () => [],
});
export const dom = new Proxy({}, { get: (t, p) => (t[p] ||= noopEl()) });
""",
        "i18n.js": "export const i18n = (k, f) => f || k; export const formatSpeedButton = v => `${v}x`;\n",
        "layers.js": (
            "export const applyTacticalLayerSnapshot = () => {};\n"
            "export const captureActiveWorkspaceLayers = () => {};\n"
            "export const mergeTacticalLayerSnapshot = (a, b) => ({ ...a, ...b });\n"
            "export const workspaceLayerDefaults = () => ({});\n"
        ),
        "symbology.js": "export const tacticalWorkspaceDefinitions = {};\n",
        "layout.js": "export const refreshAutoLayout = () => {};\n",
        "tactical-map.js": (
            "import { vizState } from './store.js';\n"
            "export const requestTacticalDraw = () => {};\n"
            "export const resetTacticalMapState = () => { vizState.tacticalTrailHistory.clear(); };\n"
            "export const updateTacticalTrailHistory = () => {};\n"
        ),
        "scene3d.js": (
            "import { vizState } from './store.js';\n"
            "export const applyAssetRegistry = () => {};\n"
            "export const applyMapSetup = () => {};\n"
            "export const applyNavSetup = () => {};\n"
            "export const clearMapGroup = () => {};\n"
            "export const clearNavGroup = () => {};\n"
            "export const clearUnitVisuals = () => { vizState.units.clear(); };\n"
            "export const frameFocusedUnitIn3D = () => {};\n"
            "export const getOrSpawnUnit = (u) => {\n"
            "  if (!vizState.units.has(u.id)) vizState.units.set(u.id, { id: u.id, data: u });\n"
            "  return vizState.units.get(u.id);\n"
            "};\n"
            "export const removeUnitVisual = (id) => { vizState.units.delete(id); };\n"
            "export const updateUnit = (obj, u) => { obj.data = u; };\n"
        ),
        "scene-geometry.js": "export const ensureSceneGeometry = () => {};\n",
        "illumination.js": "export const applyIllumination = () => {};\n",
        "ui-shell.js": (
            "export const clearErrorBanner = () => {};\n"
            "export const renderAssetRegistryOptions = () => {};\n"
            "export const renderMissionStatus = () => {};\n"
            "export const renderProfileOptions = () => {};\n"
            "export const renderScenarioOptions = () => {};\n"
            "export const renderUnitList = () => {};\n"
            "export const resetTelemetryDisplay = () => {};\n"
            "export const showErrorBanner = () => {};\n"
            "export const syncRunControl = () => {};\n"
            "export const updateFocusedTelemetry = () => {};\n"
            "export const updatePresentationModeUI = () => {};\n"
            "export const updateSessionLabelText = () => {};\n"
            "export const updateSimTimeDisplay = () => {};\n"
            "export const updateTacticalLayerButtons = () => {};\n"
            "export const updateTacticalWorkspaceUI = () => {};\n"
        ),
    }
    for name, src in stubs.items():
        (tmp_path / name).write_text(src, encoding="utf-8")

    runner = tmp_path / "run_session_lifecycle_check.mjs"
    runner.write_text(
        """
import assert from 'node:assert/strict';

const noopEl = () => ({
  value: '', innerText: '', textContent: '', innerHTML: '', disabled: false,
  style: {}, dataset: {}, title: '',
  classList: { toggle() {}, add() {}, remove() {} },
  addEventListener() {}, replaceChildren() {}, appendChild() {}, append() {},
  setAttribute() {}, querySelectorAll: () => [],
});
globalThis.window = globalThis;
globalThis.document = { createElement: () => noopEl(), querySelectorAll: () => [] };
const handlers = new Map();
globalThis.io = () => ({ on(ev, fn) { handlers.set(ev, fn); }, emit() {} });
const warnings = [];
console.warn = (...args) => warnings.push(args.join(' '));

const { vizState } = await import('./store.js');
const { initSession } = await import('./session.js');
const { jumpToReplayIndex } = await import('./spectator.js');

initSession();

// 1. Source A (session_id=1): accumulate 2 frames + 1 event, focus unit 101, scrub to frame 0.
handlers.get('viz_app_status')({
  loaded: true,
  session: { session_id: 1, scenario: 'source_a.json', ready: true, running: true, paused: false, error: '' },
});
handlers.get('state_update')({
  contract_version: 'examples.viz.state_frame.v2',
  session_id: 1,
  tick: 10.0,
  units: [{ id: 101, name: 'SourceA-Alpha', side: 'Blue', type: 'Aircraft', x: 100, y: 0, z: 1000, heading: 90, speed: 200, hp: 100, max_hp: 100 }],
});
handlers.get('state_update')({
  contract_version: 'examples.viz.state_frame.v2',
  session_id: 1,
  tick: 20.0,
  units: [{ id: 101, name: 'SourceA-Alpha', side: 'Blue', type: 'Aircraft', x: 200, y: 0, z: 1000, heading: 90, speed: 200, hp: 80, max_hp: 100 }],
});
vizState.focusedId = 101;
jumpToReplayIndex(0);
assert.equal(vizState.unitSamples.get(101).visualSamples.length, 2);
assert.equal(vizState.spectator.frames.length, 2);
assert.equal(vizState.spectator.events.length, 1);
assert.equal(vizState.spectator.replayIndex, 0);
assert.equal(vizState.spectator.scrubbing, true);

// 2. Same-session map_setup re-emission (connect -> emit_cached_setup) MUST preserve
//    samples, focus, history frames/events, preview cursor, and scrubbing state.
handlers.get('map_setup')({ contract_version: 'examples.viz.map_setup.v1', session_id: 1, zones: [] });
assert.equal(vizState.unitSamples.get(101).visualSamples.length, 2);
assert.equal(vizState.focusedId, 101);
assert.equal(vizState.spectator.frames.length, 2);
assert.equal(vizState.spectator.events.length, 1);
assert.equal(vizState.spectator.replayIndex, 0);
assert.equal(vizState.spectator.scrubbing, true);

// 3. Real active-session replacement via viz_app_status (session_id=2, NO unload) clears
//    samples, selection, history frames/events, and preview cursor.
handlers.get('viz_app_status')({
  loaded: true,
  session: { session_id: 2, scenario: 'source_b.json', ready: true, running: true, paused: false, error: '' },
  profile: { path: 'profile_b', ui_defaults: { focus_unit: 'SourceB-Leader' } },
});
assert.equal(vizState.activeSessionId, '2');
assert.equal(vizState.unitSamples.size, 0);
assert.equal(vizState.focusedId, null);
assert.equal(vizState.spectator.frames.length, 0);
assert.equal(vizState.spectator.events.length, 0);
assert.equal(vizState.spectator.replayIndex, -1);
assert.equal(vizState.spectator.scrubbing, false);

// 4. Source B (session_id=2) with reused unit id 101 + legacy v1 frame compatibility:
handlers.get('state_update')({
  contract_version: 'examples.viz.state_frame.v2',
  session_id: 2,
  tick: 1.0,
  units: [
    { id: 202, name: 'SourceB-Leader', side: 'Red', type: 'Ship', x: 5000, y: 0, z: 0, heading: 180, speed: null, hp: null, max_hp: null },
    { id: 101, name: 'SourceB-Reused', side: 'Red', type: 'Ship', x: 9000, y: 0, z: 0, heading: 270, speed: null, hp: null, max_hp: null },
  ],
});
handlers.get('state_update')({
  contract_version: 'examples.viz.state_frame.v1',
  session_id: 2,
  tick: 2.0,
  units: [
    { id: 202, name: 'SourceB-Leader', side: 'Red', type: 'Ship', x: 5020, y: 0, z: 0, heading: 180, speed: 10, hp: 100, max_hp: 100 },
    { id: 101, name: 'SourceB-Reused', side: 'Red', type: 'Ship', x: 9020, y: 0, z: 0, heading: 270, speed: 10, hp: 100, max_hp: 100 },
  ],
});
assert.equal(vizState.focusedId, 202);
assert.equal(vizState.unitSamples.get(101).visualSamples.length, 2);
assert.equal(vizState.unitSamples.get(101).visualSamples[0].x, 9000);
jumpToReplayIndex(0);
assert.equal(vizState.spectator.frames.length, 2);
assert.equal(vizState.spectator.replayIndex, 0);
assert.equal(vizState.spectator.scrubbing, true);

// Same-session map_setup on session 2 also preserves history/cursor/samples/selection.
handlers.get('map_setup')({ contract_version: 'examples.viz.map_setup.v1', session_id: 2, zones: [] });
assert.equal(vizState.spectator.frames.length, 2);
assert.equal(vizState.spectator.replayIndex, 0);
assert.equal(vizState.spectator.scrubbing, true);
assert.equal(vizState.focusedId, 202);
assert.equal(vizState.unitSamples.get(101).visualSamples.length, 2);

// 5. Real active-session replacement arriving FIRST via map_setup (session_id=3, NO unload)
//    also clears old samples, history/events/cursor, and selection cleanly.
handlers.get('map_setup')({ contract_version: 'examples.viz.map_setup.v1', session_id: 3, zones: [] });
assert.equal(vizState.activeSessionId, '3');
assert.equal(vizState.unitSamples.size, 0);
assert.equal(vizState.focusedId, null);
assert.equal(vizState.spectator.frames.length, 0);
assert.equal(vizState.spectator.events.length, 0);
assert.equal(vizState.spectator.replayIndex, -1);
assert.equal(vizState.spectator.scrubbing, false);

// 6. Valid existing stop/unload lifecycle (loaded=false) and legacy unkeyed v1 compatibility.
handlers.get('state_update')({
  contract_version: 'examples.viz.state_frame.v2',
  session_id: 3,
  tick: 5.0,
  units: [{ id: 303, name: 'SourceC-1', side: 'Blue', type: 'Ship', x: 100, y: 0, z: 0, heading: 0, speed: 5, hp: 100, max_hp: 100 }],
});
assert.equal(vizState.spectator.frames.length, 1);
handlers.get('viz_app_status')({ loaded: false, session: null });
assert.equal(vizState.activeSessionId, null);
assert.equal(vizState.unitSamples.size, 0);
assert.equal(vizState.focusedId, null);
assert.equal(vizState.spectator.frames.length, 0);
assert.equal(vizState.spectator.replayIndex, -1);
assert.equal(vizState.spectator.scrubbing, false);

// Legacy unkeyed v1 stream: same-source map_setup preserves history/preview, unload clears it.
handlers.get('state_update')({
  contract_version: 'examples.viz.state_frame.v1',
  tick: 1.0,
  units: [{ id: 404, name: 'Legacy-1', side: 'Blue', type: 'Ship', x: 0, y: 0, z: 0, heading: 0, speed: 5, hp: 100, max_hp: 100 }],
});
handlers.get('state_update')({
  contract_version: 'examples.viz.state_frame.v1',
  tick: 2.0,
  units: [{ id: 404, name: 'Legacy-1', side: 'Blue', type: 'Ship', x: 10, y: 0, z: 0, heading: 0, speed: 5, hp: 90, max_hp: 100 }],
});
jumpToReplayIndex(0);
handlers.get('map_setup')({ contract_version: 'examples.viz.map_setup.v1', zones: [] });
assert.equal(vizState.spectator.frames.length, 2);
assert.equal(vizState.spectator.replayIndex, 0);
assert.equal(vizState.spectator.scrubbing, true);
assert.equal(vizState.focusedId, 404);
handlers.get('viz_app_status')({ loaded: false, session: null });
assert.equal(vizState.spectator.frames.length, 0);
assert.equal(vizState.spectator.replayIndex, -1);
assert.equal(vizState.spectator.scrubbing, false);
assert.equal(warnings.length, 0);
""",
        encoding="utf-8",
    )

    proc = subprocess.run(
        [node_bin, str(runner)],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"Node session.js lifecycle check failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
