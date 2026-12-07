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


def test_spectator_module_exists_and_is_display_only() -> None:
    spectator_js = (WEB_VIZ / "static/js/spectator.js").read_text(encoding="utf-8")
    assert spectator_js.startswith("// @ts-check")
    assert "export function getUnitPerspectiveVisibility" in spectator_js
    assert "export function recordSpectatorFrame" in spectator_js
    assert "export function initSpectatorControls" in spectator_js
    assert "socket.emit(" not in spectator_js


def test_spectator_html_and_dom_wiring() -> None:
    html = (WEB_VIZ / "templates/index.html").read_text(encoding="utf-8")
    dom_js = (WEB_VIZ / "static/js/dom.js").read_text(encoding="utf-8")
    for element_id in (
        "force-blue-count",
        "force-red-count",
        "force-bar-blue",
        "force-msl-count",
        "spectator-timeline",
        "timeline-scrubber",
        "timeline-markers",
        "btn-timeline-live",
        "combat-log-list",
        "v-combat",
        "v-ew",
    ):
        assert f'id="{element_id}"' in html
    for key in (
        "forceBlueCount",
        "combatLogList",
        "timelineScrubber",
        "btnTimelineLive",
        "telemetryCombat",
        "telemetryEw",
    ):
        assert f"{key}:" in dom_js


def test_spectator_bilingual_keys_present() -> None:
    i18n_js = (WEB_VIZ / "static/js/i18n.js").read_text(encoding="utf-8")
    for key in ("ui.combatLog", "ui.noCombatEvents", "ui.live", "ui.goLive", "ui.historyPreview", "ui.hpAmmo", "ui.ewRwr"):
        assert i18n_js.count(f"'{key}'") >= 2, f"Expected EN + ZH entries for {key}"


def test_restricted_perspective_uses_explicit_track_ownership() -> None:
    spectator_js = (WEB_VIZ / "static/js/spectator.js").read_text(encoding="utf-8")
    map_js = (WEB_VIZ / "static/js/tactical-map.js").read_text(encoding="utf-8")
    assert "track?.observer_side === viewerSide" in spectator_js
    assert "isTrackVisibleInPerspective(tr)" in spectator_js
    assert "tactical.tracks.filter(isTrackVisibleInPerspective)" in map_js


def test_global_weapon_overlays_are_disabled_in_restricted_views() -> None:
    map_js = (WEB_VIZ / "static/js/tactical-map.js").read_text(encoding="utf-8")
    assert "const showWeaponOverlays = vizState.spectator.perspective === 'GOD'" in map_js
    assert "visibleUnits.filter((u) => isUnitPlottedInPerspective(u, renderState))" in map_js
    assert map_js.count("if (showWeaponOverlays)") == 2
    assert "vizState.spectator.perspective !== 'GOD' || !isTacticalDrawPhaseEnabled('weapons')" in map_js


def test_history_preview_and_text_rendering_in_browser(spectator_browser) -> None:
    """Exercise the real UI module with synthetic frames and no live server."""
    js_dir = WEB_VIZ / "static/js"
    # Use the real store and DOM owner. Isolate unrelated scene dependencies.
    modules = {
        name: (js_dir / name).read_text(encoding="utf-8")
        for name in ("spectator.js", "store.js", "dom.js")
    }
    modules.update({
        "i18n.js": "export const i18n = (key, fallback) => fallback || key;",
        "ui-shell.js": "export const isStowedInventoryUnit = () => false;",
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
            "spectator.js", "tactical-map.js", "store.js", "dom.js", "config.js",
            "symbology.js", "layers.js", "asset-registry.js",
        )
    }
    modules.update({
        "i18n.js": "export const i18n = (key, fallback) => fallback || key; export const formatTacticalScaleText = x => String(x);",
        "ui-shell.js": """
            import { vizState } from 'store.js';
            export const isStowedInventoryUnit = u => !!u.stowed;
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
