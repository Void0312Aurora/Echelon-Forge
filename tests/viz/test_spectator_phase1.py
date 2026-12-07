from __future__ import annotations

from pathlib import Path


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
    for key in ("ui.combatLog", "ui.noCombatEvents", "ui.live", "ui.goLive", "ui.hpAmmo", "ui.ewRwr"):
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
