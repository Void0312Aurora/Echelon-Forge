from __future__ import annotations

import base64
import json
import os
import shutil
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_VIZ = REPO_ROOT / "examples/viz/web_viz"


@pytest.fixture
def spectator_browser():
    """Reuse an installed browser; never download a test dependency implicitly."""
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        candidates = [
            shutil.which("chromium"),
            shutil.which("chromium-browser"),
            shutil.which("google-chrome"),
            pw.chromium.executable_path,
            str(Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe"),
        ]
        browser_path = next((p for p in candidates if p and Path(p).is_file()), None)
        if not browser_path:
            pytest.skip("optional Chromium browser is unavailable")
        browser = pw.chromium.launch(executable_path=browser_path, headless=True)
        try:
            yield browser
        finally:
            browser.close()


def test_history_preview_and_text_rendering_in_browser(spectator_browser) -> None:
    """Exercise the real UI module with synthetic frames and no live server."""
    js_dir = WEB_VIZ / "static/js"
    # Use the real store and DOM owner. Isolate unrelated scene dependencies.
    modules = {
        name: (js_dir / name).read_text(encoding="utf-8")
        for name in (
            "spectator.js", "selectors.js", "presentation.js",
            "history-model.js", "store.js", "dom.js",
        )
    }
    modules.update({
        "i18n.js": "export const i18n = (key, fallback) => fallback || key;",
        "tactical-map.js": "export const requestTacticalDraw = () => {};",
    })
    html = """
      <div id="timeline-readout"></div>
      <div id="timeline-markers"></div>
      <div id="timeline-fill"></div>
      <div id="timeline-thumb"></div>
      <button id="btn-timeline-live"></button>
      <div id="combat-log-list"></div>
      <div id="v-time">live time</div>
    """

    # Import maps keep the fixture entirely offline. Only import specifiers
    # are rewritten; module bodies execute unchanged in Chromium.
    import_map = {"imports": {
        name: "data:text/javascript;base64," + base64.b64encode(
            source.replace("from './", "from '").encode("utf-8")
        ).decode("ascii")
        for name, source in modules.items()
    }}

    with spectator_browser.new_context() as context:
        try:
            page = context.new_page()
            page.set_content('<script type="importmap">' + json.dumps(import_map) + "</script>" + html)
            page.evaluate("""async () => {
                const { vizState } = await import('store.js');
                const { recordSpectatorFrame, resetSpectatorState,
                        jumpToReplayIndex, snapToLive, renderSpectatorUI } =
                    await import('spectator.js');
                const sp = vizState.spectator;
                const check = (ok, message) => {
                    if (!ok) throw new Error(message);
                };
                const frame = tick => ({ tick, units: [] });
                const event = i => ({
                    t: i, frameIndex: i, type: 'info', en: 'event-' + i,
                    zh: 'event-' + i, unitId: 0
                });
                const markers = document.getElementById('timeline-markers');
                const log = document.getElementById('combat-log-list');
                const readout = document.getElementById('timeline-readout');
                const receive = state => {
                    vizState.simTime = state.tick;
                    vizState.lastTacticalState = state;
                    recordSpectatorFrame(state);
                };

                sp.frames = Array.from({length: 250}, (_, i) => frame(i));
                sp.events = Array.from({length: 250}, (_, i) => event(i));
                sp.replayIndex = 249;
                renderSpectatorUI(sp.frames[249]);
                const stale = markers.firstElementChild;
                const priorPosition = markers.lastElementChild.style.left;
                receive(frame(250));
                check(markers.lastElementChild.style.left !== priorPosition,
                      'marker must move when frame count changes');

                const type = '<img src=x onerror=alert(1)>';
                receive({...frame(251), events: [{type, message: '<b>literal</b>'}]});
                check(markers.children.length === 250, 'bounded marker count');
                check(!markers.firstElementChild.title.endsWith('event-0'),
                      'evicted marker still rendered');
                check(log.firstElementChild.querySelector('.combat-log-tag').textContent
                      === type.toUpperCase(), 'event type must be rendered as text');
                check(log.firstElementChild.querySelector('.combat-log-text').textContent
                      === '<b>literal</b>', 'message must be rendered as text');
                check(!log.querySelector('img, b'), 'payload created HTML elements');
                stale.click();
                check(!sp.scrubbing, 'evicted event still changes selection');

                jumpToReplayIndex(10);
                check(sp.scrubbing && readout.textContent.includes('History log preview'),
                      'history scope is not labeled');
                check(vizState.simTime === 251 && vizState.lastTacticalState.tick === 251,
                      'preview overwrites shared live state');
                receive(frame(252));
                check(sp.scrubbing && sp.replayIndex === 10 && vizState.simTime === 252
                      && vizState.lastTacticalState.tick === 252,
                      'live update changes history selection or live state');
                check(document.getElementById('v-time').textContent === 'live time',
                      'preview overwrites live time display');
                snapToLive();
                check(!sp.scrubbing && sp.replayIndex === sp.frames.length - 1,
                      'return to live did not clear preview');

                resetSpectatorState();
                sp.frames = Array.from({length: 1800}, (_, i) => frame(i));
                sp.events = [event(0), event(1)];
                sp.replayIndex = 1799;
                renderSpectatorUI(sp.frames[1799]);
                const expired = markers.firstElementChild;
                jumpToReplayIndex(0);
                receive(frame(1800));
                check(!sp.scrubbing && sp.replayIndex === 1799,
                      'expired selection silently points to another frame');
                check(sp.events.length === 1 && sp.events[0].frameIndex === 0
                      && markers.children.length === 1,
                      'expired event link not removed');
                expired.click();
                check(!sp.scrubbing, 'expired link can select a different frame');
            }""")
        finally:
            page.close()


@pytest.mark.parametrize("case", ["ownership", "bounds", "trails", "picking", "weapons"])
def test_perspective_map_in_browser(spectator_browser, case: str) -> None:
    """Execute the real map and perspective gates against offline synthetic data."""
    js_dir = WEB_VIZ / "static/js"
    modules = {
        name: (js_dir / name).read_text(encoding="utf-8")
        for name in (
            "spectator.js", "selectors.js", "presentation.js", "history-model.js",
            "tactical-map.js", "store.js", "dom.js", "config.js",
            "symbology.js", "layers.js", "asset-registry.js",
        )
    }
    modules.update({
        "i18n.js": "export const i18n = (key, fallback) => fallback || key; export const formatTacticalScaleText = x => String(x);",
        "ui-shell.js": """
            import { vizState } from 'store.js';
            export const setFocus = id => { vizState.focusedId = id; };
        """,
        "layout.js": "export const refreshAutoLayout = () => {};",
        "environment-overlays.js": """
            export const drawEnvironmentOverlays = () => {};
            export const environmentOverlayBounds = () => null;
            export const getEnvironmentOverlayEntries = () => [];
        """,
        "scene-geometry.js": """
            export const drawSceneTerrain = () => {};
            export const drawSceneVectors = () => {};
            export const sceneGeometryAvailable = () => false;
            export const sceneGeometryBounds = () => null;
        """,
    })
    import_map = {"imports": {
        name: "data:text/javascript;base64," + base64.b64encode(
            source.replace("from './", "from '").encode("utf-8")
        ).decode("ascii")
        for name, source in modules.items()
    }}
    html = """
        <style>body{margin:0}canvas{width:1000px;height:700px}</style>
        <canvas id="tactical-canvas" width="1000" height="700"></canvas>
        <span id="tactical-scale"></span><button id="btn-map-recenter"></button>
    """
    with spectator_browser.new_context(viewport={"width": 1000, "height": 700}) as context:
        page = context.new_page()
        page.set_content('<script type="importmap">' + json.dumps(import_map) + "</script>" + html)
        page.evaluate("""async caseName => {
            const { vizState: state } = await import('store.js');
            const { getUnitPerspectiveVisibility: visibility,
                    isTrackVisibleInPerspective: trackVisible } = await import('spectator.js');
            const { drawTacticalView: draw, initTacticalMapInteractions,
                    updateTacticalTrailHistory } = await import('tactical-map.js');
            const { initTacticalLayers } = await import('layers.js');
            const check = (ok, message) => { if (!ok) throw new Error(message); };
            initTacticalLayers();
            state.tacticalLayers.trails = true;
            const unit = (id, side, x, type = 'Aircraft') => ({
                id, side, x, y: 0, z: 3000, type, name: `unit-${id}`,
                heading: 0, speed: 300, hp: 100, max_hp: 100
            });
            const friendly = unit(1, 'Blue', 0);
            const enemy = unit(2, 'Red', 1000000);
            const missile = { ...unit(3, 'Red', 2000000, 'Missile'), target_id: 1 };
            const frame = (units, tactical = {}) => ({ tick: 1, units, tactical });
            const canvas = document.getElementById('tactical-canvas');
            const ctx = canvas.getContext('2d');
            const calls = [];
            for (const method of ['fillText', 'moveTo', 'lineTo']) {
                const original = ctx[method].bind(ctx);
                ctx[method] = (...args) => { calls.push([method, ...args]); return original(...args); };
            }
            const render = value => {
                calls.length = 0;
                state.lastTacticalState = value;
                state.tacticalInteraction.mode = 'auto';
                draw(value);
                return { ...state.tacticalViewport };
            };
            initTacticalMapInteractions();
            for (const mode of ['BLUE', 'RED']) {
                state.spectator.perspective = mode;
                const side = mode === 'BLUE' ? 'Blue' : 'Red';
                const own = { ...friendly, side };
                const other = { ...enemy, side: side === 'Blue' ? 'Red' : 'Blue' };
                const value = frame([own, other, missile]);
                if (caseName === 'ownership') {
                    const unscoped = { target_id: 2, x0: 0, y0: 0, x1: 1000000, y1: 0 };
                    const opponent = { ...unscoped, observer_side: other.side };
                    const owned = { ...unscoped, x1: 1000, observer_side: side };
                    check(!trackVisible(unscoped) && !trackVisible(opponent) && trackVisible(owned), 'track ownership is not fail closed');
                    check(!trackVisible({ ...unscoped, observer_side: 'Unknown' }), 'unknown observer is visible');
                    check(visibility(own, value).truth, 'own truth hidden');
                    check(!visibility(other, frame(value.units, { tracks: [opponent, unscoped] })).visible, 'opponent/unscoped contact reveals target');
                    const observed = visibility(other, frame(value.units, { tracks: [opponent, owned] }));
                    check(observed.visible && !observed.truth && observed.track === owned, 'viewer-owned contact not selected');
                    state.tacticalLayers.tracks = true;
                    const baseline = render(frame([own], { tracks: [owned] }));
                    const ownedCalls = JSON.stringify(calls);
                    const mixed = render(frame([own], { tracks: [opponent, unscoped, owned] }));
                    check(mixed.cx === baseline.cx && mixed.scale === baseline.scale, 'opponent track changes map bounds');
                    check(JSON.stringify(calls) === ownedCalls, 'opponent or unscoped track is drawn');
                } else if (caseName === 'bounds') {
                    const baseline = render(frame([own]));
                    const hidden = render(value);
                    check(hidden.cx === baseline.cx && hidden.cy === baseline.cy && hidden.scale === baseline.scale, 'hidden truth changes auto framing');
                } else if (caseName === 'trails') {
                    state.tacticalTrailHistory.clear();
                    const baseline = render(frame([own]));
                    // Pre-existing truth history survives a GOD -> restricted switch.
                    updateTacticalTrailHistory([other, missile]);
                    updateTacticalTrailHistory([{ ...other, x: other.x + 1000 }, { ...missile, x: missile.x + 1000 }]);
                    const hidden = render(value);
                    check(hidden.cx === baseline.cx && hidden.scale === baseline.scale, 'hidden truth trail changes bounds');
                    check(!calls.some(c => ['moveTo', 'lineTo'].includes(c[0]) && Math.abs(c[1]) > 100000), 'hidden truth trail is drawn');
                    // Own truth history remains available, unlike an adversary's
                    // path recorded while it was outside the viewer's contacts.
                    updateTacticalTrailHistory([own]);
                    updateTacticalTrailHistory([{ ...own, x: -1000 }]);
                    const ownHistory = render(value);
                    check(ownHistory.cx === -500, 'own truth history is suppressed');
                } else if (caseName === 'picking') {
                    state.tacticalInteraction.mode = 'manual';
                    state.tacticalInteraction.anchorX = 0;
                    state.tacticalInteraction.anchorY = 0;
                    state.tacticalInteraction.scale = 0.0001;
                    state.lastTacticalState = value;
                    draw(value);
                    const vp = state.tacticalViewport;
                    for (const hidden of [other, missile, { ...missile, side }]) {
                        value.units = [own, other, hidden];
                        state.focusedId = null;
                        const x = vp.plotLeft + vp.plotWidth / 2 + (hidden.x - vp.cx) * vp.scale;
                        const y = vp.plotTop + vp.plotHeight / 2;
                        for (const type of ['pointerdown', 'pointerup']) {
                            canvas.dispatchEvent(new PointerEvent(type, { clientX: x, clientY: y, button: 0, pointerId: 7 }));
                        }
                        check(state.focusedId === null, 'hidden unit remains click-selectable');
                    }
                    const x = vp.plotLeft + vp.plotWidth / 2 + (own.x - vp.cx) * vp.scale;
                    const y = vp.plotTop + vp.plotHeight / 2;
                    for (const type of ['pointerdown', 'pointerup']) {
                        canvas.dispatchEvent(new PointerEvent(type, { clientX: x, clientY: y, button: 0, pointerId: 7 }));
                    }
                    check(state.focusedId === own.id, 'own plotted unit is no longer selectable');
                } else if (caseName === 'weapons') {
                    const overlay = { entity_id: 3, name: 'truth-missile', type: 'Missile', side: other.side, x: 2000000, y: 0, target_id: 1, speed_mps: 600 };
                    const baseline = render(frame([own]));
                    const hidden = render(frame([own, missile], { weapons: [overlay] }));
                    check(hidden.cx === baseline.cx && hidden.scale === baseline.scale, 'global weapon overlay changes restricted bounds');
                    check(!calls.some(c => c[0] === 'fillText' && String(c[1]).includes('TTI')), 'restricted view shows target connector/TTI');
                }
            }
            state.spectator.perspective = 'GOD';
            check(trackVisible({}) && visibility(enemy, frame([enemy])).truth, 'GOD visibility changed');
            state.tacticalTrailHistory.clear();
            const god = render(frame([friendly, enemy, missile]));
            check(god.cx > 500000, 'GOD truth bounds no longer include all units');
            if (caseName === 'trails') {
                updateTacticalTrailHistory([enemy]);
                updateTacticalTrailHistory([{ ...enemy, x: 1001000 }]);
                const godHistory = render(frame([friendly]));
                check(godHistory.cx === 500500, 'GOD truth history no longer participates in bounds');
            }
            state.tacticalTrailHistory.clear();
            const weapon = { entity_id: 3, name: 'truth-missile', type: 'Missile', side: 'Red', x: 2000000, y: 0, target_id: 1, speed_mps: 600 };
            if (caseName === 'weapons') {
                render(frame([friendly, missile], { weapons: [weapon] }));
                check(calls.some(c => c[0] === 'fillText' && String(c[1]).includes('TTI')), 'GOD weapon connector/TTI was removed');
            }
            state.tacticalLayers.weapons = false;
            const noWeapons = render(frame([friendly, missile], { weapons: [weapon] }));
            check(noWeapons.cx === friendly.x, 'disabled weapon layer still affects bounds');
            check(!calls.some(c => c[0] === 'fillText' && String(c[1]).includes('TTI')), 'disabled weapon layer still draws connector/TTI');
        }""", case)


def test_observed_contact_and_unavailable_telemetry_rendering_in_browser(spectator_browser) -> None:
    """S2/S4: Verify divergent observed-contact rendering and null vs zero telemetry in Chromium."""
    js_dir = WEB_VIZ / "static/js"
    modules = {
        name: (js_dir / name).read_text(encoding="utf-8")
        for name in (
            "spectator.js", "selectors.js", "presentation.js", "history-model.js",
            "tactical-map.js", "store.js", "dom.js", "config.js",
            "symbology.js", "layers.js", "asset-registry.js",
        )
    }
    modules.update({
        "i18n.js": "export const i18n = (key, fallback) => fallback || key; export const formatTacticalScaleText = x => String(x);",
        "ui-shell.js": """
            import { vizState } from 'store.js';
            export const setFocus = id => { vizState.focusedId = id; };
        """,
        "layout.js": "export const refreshAutoLayout = () => {};",
        "environment-overlays.js": """
            export const drawEnvironmentOverlays = () => {};
            export const environmentOverlayBounds = () => null;
            export const getEnvironmentOverlayEntries = () => [];
        """,
        "scene-geometry.js": """
            export const drawSceneTerrain = () => {};
            export const drawSceneVectors = () => {};
            export const sceneGeometryAvailable = () => false;
            export const sceneGeometryBounds = () => null;
        """,
    })
    import_map = {"imports": {
        name: "data:text/javascript;base64," + base64.b64encode(
            source.replace("from './", "from '").encode("utf-8")
        ).decode("ascii")
        for name, source in modules.items()
    }}
    html = """
        <style>body{margin:0}canvas{width:1000px;height:700px}</style>
        <canvas id="tactical-canvas" width="1000" height="700"></canvas>
        <span id="tactical-scale"></span><button id="btn-map-recenter"></button>
    """
    with spectator_browser.new_context(viewport={"width": 1000, "height": 700}) as context:
        page = context.new_page()
        try:
            page.set_content('<script type="importmap">' + json.dumps(import_map) + "</script>" + html)
            page.evaluate("""async () => {
                const { vizState: state } = await import('store.js');
                const { drawTacticalView: draw } = await import('tactical-map.js');
                const { initTacticalLayers } = await import('layers.js');
                const { normalizeUnitSummary } = await import('presentation.js');
                const check = (ok, message) => { if (!ok) throw new Error(message); };
                initTacticalLayers();

                const canvas = document.getElementById('tactical-canvas');
                const ctx = canvas.getContext('2d');
                const textCalls = [];
                const origFillText = ctx.fillText.bind(ctx);
                ctx.fillText = (...args) => { textCalls.push(String(args[0])); return origFillText(...args); };

                // 1. BLUE perspective with divergent observed contact must render TRK-99
                // at track coordinates without leaking secret truth name or bounds.
                state.spectator.perspective = 'BLUE';
                state.tacticalInteraction.mode = 'auto';
                const blueOwn = {
                    id: 1, name: 'BlueLead', side: 'Blue', type: 'Aircraft',
                    x: 0, y: 0, z: 3000, heading: 90, speed: null, ias: null, hp: null, max_hp: null,
                };
                const secretRed = {
                    id: 99, name: 'SecretRed', side: 'Red', type: 'Aircraft',
                    x: 1000000, y: 500000, z: 9000, heading: 270, speed: 320, hp: 75, max_hp: 100,
                    jammer_active: true, rwr_active: true,
                };
                const frameState = {
                    tick: 1,
                    units: [blueOwn, secretRed],
                    tactical: {
                        tracks: [{ target_id: 99, observer_side: 'Blue', x0: 0, y0: 0, x1: 1200, y1: -400 }],
                    },
                };
                state.lastTacticalState = frameState;
                draw(frameState);
                check(state.tacticalViewport.cx < 5000, 'observed contact leaked truth coordinates into viewport bounds');
                check(textCalls.some(t => t.includes('TRK-99')), 'observed contact label TRK-99 not drawn');
                check(!textCalls.some(t => t.includes('SecretRed')), 'truth unit name leaked into observed map label');
                check(!textCalls.some(t => t.includes('ECM') || t.includes('RWR')), 'truth EW status leaked on observed contact');
                // Unavailable speed on BlueLead renders em-dash rather than fabricating M0.00.
                check(textCalls.some(t => t.includes('3.0km · —')), `expected unavailable speed marker, saw: ${JSON.stringify(textCalls)}`);

                // 2. Known zero vs unavailable summary in real Chromium module evaluation.
                const zeroSummary = normalizeUnitSummary({ id: 2, name: 'ZeroShip', z: 0, speed: 0, ias: 0, hp: 0, ammo: 0, jammer_active: false, rwr_active: false });
                const nullSummary = normalizeUnitSummary({ id: 3, name: 'NullAir', z: 3000, speed: null, ias: null, hp: null, ammo: null, jammer_active: null, rwr_active: null });
                check(zeroSummary.spdText === '0.0 / 0.0 m/s' && zeroSummary.combatText === '0% / 0', 'known zero summary broken');
                check(nullSummary.spdText === '—' && nullSummary.combatText === '—' && nullSummary.ewText === '—', 'unavailable summary fabricated values');
            }""")
        finally:
            page.close()


def test_source_replacement_clears_cached_samples_history_and_selection_in_browser(spectator_browser) -> None:
    """R5-06/R5-07: Active-session replacement clears samples, cursor, and reused-ID selection in Chromium."""
    js_dir = WEB_VIZ / "static/js"
    modules = {
        name: (js_dir / name).read_text(encoding="utf-8")
        for name in (
            "session.js", "frame-sampling.js", "selectors.js", "spectator.js",
            "history-model.js", "presentation.js", "store.js", "config.js", "utils.js",
        )
    }
    modules.update({
        "dom.js": """
            const noopEl = () => ({ value: '', innerText: '', textContent: '', innerHTML: '', disabled: false, style: {}, classList: { toggle() {}, add() {}, remove() {} }, addEventListener() {}, replaceChildren() {}, appendChild() {}, setAttribute() {}, querySelectorAll: () => [] });
            export const dom = new Proxy({}, { get: (t, p) => (t[p] ||= noopEl()) });
        """,
        "i18n.js": "export const i18n = (k, f) => f || k; export const formatSpeedButton = v => `${v}x`;",
        "layers.js": "export const applyTacticalLayerSnapshot = () => {}; export const captureActiveWorkspaceLayers = () => {}; export const mergeTacticalLayerSnapshot = (a, b) => ({ ...a, ...b }); export const workspaceLayerDefaults = () => ({});",
        "symbology.js": "export const tacticalWorkspaceDefinitions = {};",
        "layout.js": "export const refreshAutoLayout = () => {};",
        "tactical-map.js": """
            import { vizState } from 'store.js';
            export const requestTacticalDraw = () => {};
            export const resetTacticalMapState = () => { vizState.tacticalTrailHistory.clear(); };
            export const updateTacticalTrailHistory = () => {};
        """,
        "scene3d.js": """
            import { vizState } from 'store.js';
            export const applyAssetRegistry = () => {};
            export const applyMapSetup = () => {};
            export const applyNavSetup = () => {};
            export const clearMapGroup = () => {};
            export const clearNavGroup = () => {};
            export const clearUnitVisuals = () => { vizState.units.clear(); };
            export const frameFocusedUnitIn3D = () => {};
            export const getOrSpawnUnit = (u) => {
                if (!vizState.units.has(u.id)) vizState.units.set(u.id, { id: u.id, data: u });
                return vizState.units.get(u.id);
            };
            export const removeUnitVisual = (id) => { vizState.units.delete(id); };
            export const updateUnit = (obj, u) => { obj.data = u; };
        """,
        "scene-geometry.js": "export const ensureSceneGeometry = () => {};",
        "illumination.js": "export const applyIllumination = () => {};",
        "ui-shell.js": """
            export const clearErrorBanner = () => {};
            export const renderAssetRegistryOptions = () => {};
            export const renderMissionStatus = () => {};
            export const renderProfileOptions = () => {};
            export const renderScenarioOptions = () => {};
            export const renderUnitList = () => {};
            export const resetTelemetryDisplay = () => {};
            export const showErrorBanner = () => {};
            export const syncRunControl = () => {};
            export const updateFocusedTelemetry = () => {};
            export const updatePresentationModeUI = () => {};
            export const updateSessionLabelText = () => {};
            export const updateSimTimeDisplay = () => {};
            export const updateTacticalLayerButtons = () => {};
            export const updateTacticalWorkspaceUI = () => {};
        """,
    })
    import_map = {"imports": {
        name: "data:text/javascript;base64," + base64.b64encode(
            source.replace("from './", "from '").encode("utf-8")
        ).decode("ascii")
        for name, source in modules.items()
    }}
    with spectator_browser.new_context(viewport={"width": 1000, "height": 700}) as context:
        page = context.new_page()
        try:
            page.set_content('<script type="importmap">' + json.dumps(import_map) + "</script>")
            page.evaluate("""async () => {
                const handlers = new Map();
                window.io = () => ({
                    on(event, fn) { handlers.set(event, fn); },
                    emit() {},
                });
                const warnings = [];
                const origWarn = console.warn.bind(console);
                console.warn = (...args) => { warnings.push(args.join(' ')); return origWarn(...args); };

                const { vizState: state } = await import('store.js');
                const { initSession } = await import('session.js');
                const { jumpToReplayIndex } = await import('spectator.js');
                const check = (ok, msg) => { if (!ok) throw new Error(msg); };
                initSession();

                // 1. Source A (session_id=1) with 2 frames + HP-drop event; focus 101 and scrub to frame 0.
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
                state.focusedId = 101;
                jumpToReplayIndex(0);
                check(state.unitSamples.get(101).visualSamples.length === 2, 'Source A samples missing');
                check(state.spectator.frames.length === 2, 'Source A history frames missing');
                check(state.spectator.events.length === 1, 'Source A history event missing');
                check(state.spectator.replayIndex === 0 && state.spectator.scrubbing === true, 'Source A preview cursor not active');

                // Same-session map_setup re-emission (connect -> emit_cached_setup) must preserve
                // cached samples, focus, AND active history frames/events/preview cursor.
                handlers.get('map_setup')({ contract_version: 'examples.viz.map_setup.v1', session_id: 1, zones: [] });
                check(state.unitSamples.get(101).visualSamples.length === 2, 'same-session map_setup cleared samples');
                check(state.focusedId === 101, 'same-session map_setup cleared focus');
                check(state.spectator.frames.length === 2, 'same-session map_setup cleared history frames');
                check(state.spectator.events.length === 1, 'same-session map_setup cleared history events');
                check(state.spectator.replayIndex === 0 && state.spectator.scrubbing === true, 'same-session map_setup reset preview cursor');

                // 2. Active-session replacement to Source B (session_id=2) WITHOUT loaded=false unload.
                handlers.get('viz_app_status')({
                    loaded: true,
                    session: { session_id: 2, scenario: 'source_b.json', ready: true, running: true, paused: false, error: '' },
                    profile: { path: 'profile_b', ui_defaults: { focus_unit: 'SourceB-Leader' } },
                });
                check(state.unitSamples.size === 0, 'active-session replacement did not clear old sample cache');
                check(state.focusedId === null, 'active-session replacement did not clear old selection');
                check(
                    state.spectator.frames.length === 0
                    && state.spectator.events.length === 0
                    && state.spectator.replayIndex === -1
                    && !state.spectator.scrubbing,
                    'active-session replacement did not reset history frames, events, and cursor',
                );

                handlers.get('state_update')({
                    contract_version: 'examples.viz.state_frame.v2',
                    session_id: 2,
                    tick: 1.0,
                    units: [
                        { id: 202, name: 'SourceB-Leader', side: 'Red', type: 'Ship', x: 5000, y: 0, z: 0, heading: 180, speed: null, hp: null, max_hp: null },
                        { id: 101, name: 'SourceB-Reused', side: 'Red', type: 'Ship', x: 9000, y: 0, z: 0, heading: 270, speed: null, hp: null, max_hp: null },
                    ],
                });
                check(state.unitSamples.get(101).visualSamples.length === 1, 'reused id 101 retained Source A samples');
                check(state.unitSamples.get(101).visualSamples[0].x === 9000, 'reused id 101 sample coordinates wrong');
                check(state.focusedId === 202, `expected selection to bind to SourceB-Leader (202), got ${state.focusedId}`);
                check(state.spectator.frames.length === 1 && state.spectator.frames[0].tick === 1.0, 'history retained Source A frames');

                // 3. Same-session frame 2 preserves selection and accumulates samples (including legacy v1 read compatibility).
                handlers.get('state_update')({
                    contract_version: 'examples.viz.state_frame.v1',
                    session_id: 2,
                    tick: 2.0,
                    units: [
                        { id: 202, name: 'SourceB-Leader', side: 'Red', type: 'Ship', x: 5020, y: 0, z: 0, heading: 180, speed: 10, hp: 100, max_hp: 100 },
                        { id: 101, name: 'SourceB-Reused', side: 'Red', type: 'Ship', x: 9020, y: 0, z: 0, heading: 270, speed: 10, hp: 100, max_hp: 100 },
                    ],
                });
                check(state.unitSamples.get(101).visualSamples.length === 2, 'same-session update did not accumulate samples');
                check(state.focusedId === 202, 'same-session update dropped selection');
                jumpToReplayIndex(0);
                check(state.spectator.frames.length === 2 && state.spectator.replayIndex === 0 && state.spectator.scrubbing === true, 'Source B preview state invalid');

                // Same-session map_setup preserves Source B history/cursor too.
                handlers.get('map_setup')({ contract_version: 'examples.viz.map_setup.v1', session_id: 2, zones: [] });
                check(state.spectator.frames.length === 2 && state.spectator.replayIndex === 0 && state.spectator.scrubbing === true, 'same-session map_setup cleared Source B history');

                // 4. Source replacement arriving FIRST via map_setup (session_id=3, no prior status/unload) clears everything.
                handlers.get('map_setup')({ contract_version: 'examples.viz.map_setup.v1', session_id: 3, zones: [] });
                check(state.activeSessionId === '3', 'map_setup replacement did not adopt session 3');
                check(state.unitSamples.size === 0, 'map_setup replacement did not clear sample cache');
                check(state.focusedId === null, 'map_setup replacement did not clear selection');
                check(
                    state.spectator.frames.length === 0
                    && state.spectator.events.length === 0
                    && state.spectator.replayIndex === -1
                    && !state.spectator.scrubbing,
                    'map_setup replacement did not reset history/cursor',
                );
                check(warnings.length === 0, `unexpected version warnings for v2/v1: ${JSON.stringify(warnings)}`);

                // 5. Explicit stop/unload lifecycle (loaded=false) clears active state cleanly.
                handlers.get('state_update')({
                    contract_version: 'examples.viz.state_frame.v2',
                    session_id: 3,
                    tick: 3.0,
                    units: [{ id: 303, name: 'SourceC-1', side: 'Blue', type: 'Ship', x: 50, y: 0, z: 0, heading: 0, speed: 5, hp: 100, max_hp: 100 }],
                });
                check(state.spectator.frames.length === 1 && state.focusedId === 303, 'Source C frame did not register');
                handlers.get('viz_app_status')({ loaded: false, session: null });
                check(state.activeSessionId === null && state.unitSamples.size === 0 && state.focusedId === null, 'unload did not clear session/samples/selection');
                check(state.spectator.frames.length === 0 && state.spectator.replayIndex === -1 && !state.spectator.scrubbing, 'unload did not clear history/cursor');

                // Unknown wire version warns once.
                handlers.get('state_update')({
                    contract_version: 'examples.viz.state_frame.v99',
                    session_id: 3,
                    tick: 4.0,
                    units: [],
                });
                check(warnings.length === 1 && warnings[0].includes('v99'), 'unknown wire version did not warn');
            }""")
        finally:
            page.close()


def test_real_gltf_loader_imports_exact_registry_http_snapshots(spectator_browser):
    """Exercise the shipped decoder with the real pinned serving route, offline."""
    from flask import Flask

    from examples.viz.app.asset_registry import load_asset_registry
    from examples.viz.app.presentation_assets import register_presentation_route

    registry = load_asset_registry()
    app = Flask(__name__, static_folder=str(WEB_VIZ / "static"), static_url_path="/static")
    register_presentation_route(app, registry.verified_assets.get)
    client = app.test_client()
    served = []
    html = """<!doctype html><script type="importmap">{"imports":{
        "three":"/static/vendor/three/three.module.js",
        "three/addons/":"/static/vendor/three/addons/"
    }}</script>"""

    def serve(route):
        path = route.request.url.split("http://viz.test", 1)[1]
        if path == "/":
            route.fulfill(status=200, content_type="text/html", body=html)
            return
        response = client.get(path)
        if path.startswith("/api/viz/presentation/"):
            assert response.status_code == 200
            digest = path.rsplit("/", 1)[-1][:-4]
            assert response.data == registry.verified_assets[digest].data
            served.append(digest)
        route.fulfill(
            status=response.status_code, body=response.data,
            headers={"Content-Type": response.content_type},
        )

    with spectator_browser.new_context() as context:
        context.route("http://viz.test/**", serve)
        page = context.new_page()
        try:
            page.goto("http://viz.test/")
            reports = page.evaluate("""async entries => {
                const { GLTFLoader } = await import('three/addons/loaders/GLTFLoader.js');
                const { Box3, LoadingManager } = await import('three');
                const reports = [];
                for (const entry of entries) {
                    if (!entry.visual.asset_path) continue;
                    const manager = new LoadingManager();
                    const dependencies = [];
                    manager.setURLModifier(url => { dependencies.push(url); return url; });
                    const gltf = await new GLTFLoader(manager).loadAsync(entry.visual.asset_path);
                    let meshes = 0, vertices = 0;
                    gltf.scene.traverse(node => {
                        if (node.isMesh) {
                            meshes++;
                            vertices += node.geometry.attributes.position.count;
                        }
                    });
                    const bounds = new Box3().setFromObject(gltf.scene);
                    if (!meshes || !vertices || bounds.isEmpty()) throw new Error(entry.id + ': no imported geometry');
                    if (dependencies.some(url => url !== entry.visual.asset_path && !url.startsWith('blob:'))) {
                        throw new Error(entry.id + ': unpinned transitive locator ' + JSON.stringify(dependencies));
                    }
                    reports.push({id: entry.id, meshes, vertices});
                }
                return reports;
            }""", registry["entries"])
            assert len(reports) == len(registry.verified_assets) == 6
            assert set(served) == set(registry.verified_assets)
        finally:
            page.close()


def test_actual_scene_adopts_replacement_snapshot_same_path_name_count(spectator_browser, tmp_path):
    """Real manager/HTTP/scene3d/GLTFLoader; no replacement selection logic."""
    from examples.viz.app.server import build_arg_parser, create_app
    from tests.viz.test_presentation_asset_consumption import _glb, _selection

    app, _, manager = create_app(build_arg_parser().parse_args([]))
    client = app.test_client()
    path, _, first_bytes = _selection(tmp_path)
    manager.load_asset_registry_only(str(path))
    first = json.loads(json.dumps(manager.status_payload()["asset_registry"]))
    first_url = first["entries"][0]["visual"]["asset_path"]
    html = """<!doctype html><script type="importmap">{"imports":{
        "three":"/static/vendor/three/three.module.js",
        "three/addons/":"/static/vendor/three/addons/"
    }}</script>"""
    served = []

    def serve(route):
        request_path = route.request.url.split("http://viz.test", 1)[1]
        if request_path == "/":
            route.fulfill(status=200, content_type="text/html", body=html)
            return
        # Only unrelated UI/map drawing is isolated; scene3d, store, matching,
        # three.js and GLTFLoader all execute their actual shipped modules.
        if request_path == "/static/js/tactical-map.js":
            route.fulfill(status=200, content_type="text/javascript", body="export const requestTacticalDraw=()=>{};")
            return
        if request_path == "/static/js/ui-shell.js":
            route.fulfill(status=200, content_type="text/javascript", body="export const renderUnitList=()=>{};")
            return
        response = client.get(request_path)
        if request_path.startswith("/api/viz/presentation/"):
            served.append((request_path, response.data))
        route.fulfill(status=response.status_code, body=response.data,
                      headers={"Content-Type": response.content_type})

    with spectator_browser.new_context() as context:
        context.route("http://viz.test/**", serve)
        page = context.new_page()
        try:
            page.goto("http://viz.test/")
            page.evaluate("""async registry => {
                const scene = await import('/static/js/scene3d.js');
                const {vizState} = await import('/static/js/store.js');
                window.actualScene = scene;
                window.actualState = vizState;
                scene.applyAssetRegistry(registry);
                scene.getOrSpawnUnit({id:1,name:'first',type:'Aircraft',side:'Blue',x:0,y:0,z:1000});
            }""", first)
            page.wait_for_function("window.actualState.currentAssetRegistry.snapshot_id === " + json.dumps(first["snapshot_id"]))
            page.wait_for_function("url => performance.getEntriesByName(location.origin + url).length > 0", arg=first_url)
            _, _, second_bytes = _selection(tmp_path, data=_glb(generator="replacement"))
            manager.load_asset_registry_only(str(path))
            second = json.loads(json.dumps(manager.status_payload()["asset_registry"]))
            second_url = second["entries"][0]["visual"]["asset_path"]
            page.evaluate("""registry => {
                window.actualScene.applyAssetRegistry(registry);
                window.actualScene.getOrSpawnUnit({id:2,name:'next',type:'Aircraft',side:'Blue',x:0,y:0,z:1000});
                if (window.actualState.units.get(2).assetEntry.visual.asset_path !== registry.entries[0].visual.asset_path)
                    throw new Error('new unit retained old selection');
            }""", second)
            page.wait_for_function("window.actualState.currentAssetRegistry.snapshot_id === " + json.dumps(second["snapshot_id"]))
            page.wait_for_function("url => performance.getEntriesByName(location.origin + url).length > 0", arg=second_url)
            assert first["snapshot_id"] != second["snapshot_id"]
            assert (first_url, first_bytes) in served
            assert (second_url, second_bytes) in served
        finally:
            page.close()
