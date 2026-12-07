from __future__ import annotations

import base64
import json
import shutil
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_VIZ = REPO_ROOT / "examples/viz/web_viz"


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
    assert "const plottedUnits = showWeaponOverlays" in map_js
    assert map_js.count("if (showWeaponOverlays)") == 2
    assert map_js.count("isTacticalDrawPhaseEnabled('weapons')") == 1


def test_history_preview_and_text_rendering_in_browser() -> None:
    """Exercise the real UI module with synthetic frames and no live server."""
    browser_path = shutil.which("chromium") or shutil.which("chromium-browser") or shutil.which("google-chrome")
    if not browser_path:
        pytest.skip("optional Chromium browser is unavailable")
    playwright = pytest.importorskip("playwright.sync_api")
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

    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=browser_path, headless=True)
        try:
            page = browser.new_page()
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
            browser.close()
