// 2D tactical map: canvas sizing, pan/zoom interaction, trail history,
// frame smoothing, nautical/tactical chart styling, smart non-clipping labels,
// and the full layer-ordered draw pass.

import { TACTICAL_RENDER_INTERVAL_MS, MAX_TACTICAL_TRAIL_POINTS_PER_UNIT } from './config.js';
import { dom } from './dom.js';
import { vizState } from './store.js';
import { tacticalSymbology, tacticalAffiliationStyle } from './symbology.js';
import { i18n, formatTacticalScaleText } from './i18n.js';
import { setFocus } from './ui-shell.js';
import { isTacticalDrawPhaseEnabled } from './layers.js';
import { unitSymbolSpec, shouldShowSensorRingForUnit } from './asset-registry.js';
import {
    drawEnvironmentOverlays,
    environmentOverlayBounds,
    getEnvironmentOverlayEntries,
} from './environment-overlays.js';
import {
    drawSceneTerrain,
    drawSceneVectors,
    sceneGeometryAvailable,
    sceneGeometryBounds,
} from './scene-geometry.js';
import { refreshAutoLayout } from './layout.js';
import {
    getUnitPerspectiveVisibilityForMode,
    isStowedInventoryUnit,
    isTrackVisibleInPerspectiveForMode,
    projectUnitForPerspective,
} from './selectors.js';

const tacticalCanvas = dom.tacticalCanvas;
const tacticalCtx = tacticalCanvas.getContext('2d');

export function requestTacticalDraw() {
    vizState.tacticalNeedsDraw = true;
}

export function resizeTacticalCanvas() {
    refreshAutoLayout();
    const dpr = Math.max(1, window.devicePixelRatio || 1);
    const width = window.innerWidth;
    const height = window.innerHeight;
    tacticalCanvas.style.width = `${width}px`;
    tacticalCanvas.style.height = `${height}px`;
    tacticalCanvas.width = Math.round(width * dpr);
    tacticalCanvas.height = Math.round(height * dpr);
    tacticalCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
    requestTacticalDraw();
}

function viewportToWorld(vp, px, py) {
    const centerX = vp.plotLeft + vp.plotWidth * 0.5;
    const centerY = vp.plotTop + vp.plotHeight * 0.5;
    return {
        x: vp.cx + (px - centerX) / vp.scale,
        y: vp.cy - (py - centerY) / vp.scale,
    };
}

function worldToViewport(vp, wx, wy) {
    const centerX = vp.plotLeft + vp.plotWidth * 0.5;
    const centerY = vp.plotTop + vp.plotHeight * 0.5;
    return {
        x: centerX + (wx - vp.cx) * vp.scale,
        y: centerY - (wy - vp.cy) * vp.scale,
    };
}

// Fit, draw and hit-test the same display-eligible units. Raw state remains
// global spectator data; these filters are not a server permission gate.
function isUnitPlottedInPerspective(unit, state) {
    if (String(unit?.type || '') === 'Missile'
        && (vizState.spectator.perspective !== 'GOD' || !isTacticalDrawPhaseEnabled('weapons'))) {
        return false;
    }
    return getUnitPerspectiveVisibilityForMode(unit, state, vizState.spectator.perspective).visible;
}

function projectPlottedUnit(unit, state) {
    if (!isUnitPlottedInPerspective(unit, state)) return null;
    return projectUnitForPerspective(unit, state, vizState.spectator.perspective);
}

function isTruthTrailVisibleInPerspective(points) {
    if (!Array.isArray(points) || points.length < 2 || String(points[0]?.type || '') === 'Missile') {
        return false;
    }
    const mode = vizState.spectator.perspective;
    if (mode === 'GOD') return true;
    const side = mode === 'BLUE' ? 'Blue' : mode === 'RED' ? 'Red' : null;
    // A current contact does not admit its previously unobserved truth path.
    return side !== null && points.every((point) => point?.side === side);
}

function updateRecenterButton() {
    const button = dom.btnMapRecenter;
    if (!button) return;
    button.classList.toggle('active', vizState.tacticalInteraction.mode === 'manual');
}

window.recenterTacticalMap = function () {
    const interaction = vizState.tacticalInteraction;
    interaction.mode = 'auto';
    interaction.zoom = 1.0;
    updateRecenterButton();
    requestTacticalDraw();
};

function pickUnitAt(px, py) {
    const vp = vizState.tacticalViewport;
    const state = vizState.lastTacticalState;
    if (!vp || !(vp.scale > 0) || !state) return;
    const unitsList = Array.isArray(state.units) ? state.units : [];
    // Prefer active operational units over stowed aircraft sharing a ship position.
    const ordered = [
        ...unitsList.filter((u) => !isStowedInventoryUnit(u)),
        ...unitsList.filter((u) => isStowedInventoryUnit(u)),
    ];
    let bestId = null;
    let bestDist = 20.0;
    for (const u of ordered) {
        const proj = projectPlottedUnit(u, state);
        if (!proj) continue;
        const p = worldToViewport(vp, Number(proj.x || 0), Number(proj.y || 0));
        const dist = Math.hypot(p.x - px, p.y - py);
        if (dist < bestDist) {
            bestDist = dist;
            bestId = proj.id;
            if (!isStowedInventoryUnit(u) && dist < 12.0) break;
        }
    }
    if (bestId !== null) {
        setFocus(bestId);
        requestTacticalDraw();
    }
}

export function initTacticalMapInteractions() {
    const interaction = vizState.tacticalInteraction;

    tacticalCanvas.addEventListener('contextmenu', (event) => event.preventDefault());

    tacticalCanvas.addEventListener('wheel', (event) => {
        if (vizState.presentationMode !== 'MAP') return;
        event.preventDefault();
        const vp = vizState.tacticalViewport;
        if (!vp || !(vp.scale > 0)) return;
        const view = interaction.mode === 'manual' && interaction.scale > 0
            ? { ...vp, cx: interaction.anchorX, cy: interaction.anchorY, scale: interaction.scale }
            : vp;
        const factor = event.deltaY < 0 ? 1.14 : 1 / 1.14;
        const cursorWorld = viewportToWorld(view, event.clientX, event.clientY);
        const minScale = vp.baseScale * 0.35;
        const maxScale = vp.baseScale * 16.0;
        const newScale = Math.max(minScale, Math.min(maxScale, view.scale * factor));
        const centerX = view.plotLeft + view.plotWidth * 0.5;
        const centerY = view.plotTop + view.plotHeight * 0.5;
        interaction.mode = 'manual';
        interaction.scale = newScale;
        interaction.anchorX = cursorWorld.x - (event.clientX - centerX) / newScale;
        interaction.anchorY = cursorWorld.y + (event.clientY - centerY) / newScale;
        updateRecenterButton();
        requestTacticalDraw();
    }, { passive: false });

    tacticalCanvas.addEventListener('pointerdown', (event) => {
        if (vizState.presentationMode !== 'MAP') return;
        const vp = vizState.tacticalViewport;
        if (event.button === 2) {
            if (!vp || !(vp.scale > 0)) return;
            const w = viewportToWorld(vp, event.clientX, event.clientY);
            interaction.measuring = true;
            interaction.measureMoved = false;
            interaction.pointerId = event.pointerId;
            interaction.dragStartX = event.clientX;
            interaction.dragStartY = event.clientY;
            vizState.mapMeasure = { x0: w.x, y0: w.y, x1: w.x, y1: w.y };
            try {
                tacticalCanvas.setPointerCapture(event.pointerId);
            } catch (err) {
                // Synthetic pointers cannot be captured; drag still works.
            }
            requestTacticalDraw();
            return;
        }
        if (event.button !== 0) return;
        const manualView = interaction.mode === 'manual' && interaction.scale > 0;
        interaction.dragging = true;
        interaction.dragMoved = false;
        interaction.pointerId = event.pointerId;
        interaction.dragStartX = event.clientX;
        interaction.dragStartY = event.clientY;
        interaction.anchorStartX = manualView ? interaction.anchorX : (vp ? vp.cx : interaction.anchorX);
        interaction.anchorStartY = manualView ? interaction.anchorY : (vp ? vp.cy : interaction.anchorY);
        interaction.scaleAtDragStart = manualView ? interaction.scale : (vp && vp.scale > 0 ? vp.scale : interaction.scale);
        try {
            tacticalCanvas.setPointerCapture(event.pointerId);
        } catch (err) {
            // Synthetic pointers cannot be captured; drag still works.
        }
    });

    tacticalCanvas.addEventListener('pointermove', (event) => {
        if (vizState.presentationMode !== 'MAP') return;
        if (interaction.pointerId !== event.pointerId) return;
        if (interaction.measuring) {
            const vp = vizState.tacticalViewport;
            if (!vp || !(vp.scale > 0) || !vizState.mapMeasure) return;
            if (Math.hypot(event.clientX - interaction.dragStartX, event.clientY - interaction.dragStartY) >= 4) {
                interaction.measureMoved = true;
            }
            const w = viewportToWorld(vp, event.clientX, event.clientY);
            vizState.mapMeasure.x1 = w.x;
            vizState.mapMeasure.y1 = w.y;
            requestTacticalDraw();
            return;
        }
        if (!interaction.dragging) return;
        const dx = event.clientX - interaction.dragStartX;
        const dy = event.clientY - interaction.dragStartY;
        if (!interaction.dragMoved && Math.hypot(dx, dy) < 4) return;
        const scale = interaction.scaleAtDragStart;
        if (!(scale > 0)) return;
        interaction.dragMoved = true;
        interaction.mode = 'manual';
        interaction.scale = scale;
        interaction.anchorX = interaction.anchorStartX - dx / scale;
        interaction.anchorY = interaction.anchorStartY + dy / scale;
        updateRecenterButton();
        requestTacticalDraw();
    });

    function endTacticalPointer(event) {
        if (interaction.pointerId !== null && event && interaction.pointerId === event.pointerId) {
            try {
                tacticalCanvas.releasePointerCapture(event.pointerId);
            } catch (err) {
                // Ignore pointer release races when capture was already cleared.
            }
        }
        interaction.dragging = false;
        interaction.measuring = false;
        interaction.pointerId = null;
    }

    tacticalCanvas.addEventListener('pointerup', (event) => {
        if (interaction.pointerId !== event.pointerId) return;
        if (interaction.measuring) {
            const clearMeasure = !interaction.measureMoved;
            endTacticalPointer(event);
            if (clearMeasure) {
                vizState.mapMeasure = null;
            }
            requestTacticalDraw();
            return;
        }
        const wasClick = interaction.dragging && !interaction.dragMoved && event.button === 0;
        endTacticalPointer(event);
        if (wasClick) pickUnitAt(event.clientX, event.clientY);
    });
    tacticalCanvas.addEventListener('pointercancel', endTacticalPointer);
    tacticalCanvas.addEventListener('pointerleave', (event) => {
        if ((interaction.dragging || interaction.measuring) && interaction.pointerId === event.pointerId) {
            endTacticalPointer(event);
        }
    });
}

export function updateTacticalTrailHistory(unitsData) {
    const tacticalTrailHistory = vizState.tacticalTrailHistory;
    const activeIds = new Set();
    const items = Array.isArray(unitsData) ? unitsData : [];
    for (const uData of items) {
        const id = Number(uData?.id);
        if (!Number.isFinite(id)) continue;
        activeIds.add(id);
        if (isStowedInventoryUnit(uData)) continue;
        const x = Number(uData?.x);
        const y = Number(uData?.y);
        if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
        const type = String(uData?.type || '');
        const minSpacingSq = type === 'Missile' ? 16.0 : 400.0;
        let points = tacticalTrailHistory.get(id);
        if (!points) {
            points = [];
            tacticalTrailHistory.set(id, points);
        }
        const prev = points.length > 0 ? points[points.length - 1] : null;
        const dx = prev ? x - prev.x : Infinity;
        const dy = prev ? y - prev.y : Infinity;
        if (!prev || (dx * dx + dy * dy) >= minSpacingSq) {
            points.push({
                x,
                y,
                side: String(uData?.side || 'Unknown'),
                type,
                name: String(uData?.name || id),
            });
            if (points.length > MAX_TACTICAL_TRAIL_POINTS_PER_UNIT) {
                points.splice(0, points.length - MAX_TACTICAL_TRAIL_POINTS_PER_UNIT);
            }
        }
    }
    Array.from(tacticalTrailHistory.keys()).forEach((id) => {
        if (!activeIds.has(id) && !vizState.units.has(id)) {
            tacticalTrailHistory.delete(id);
        }
    });
}

export function resetTacticalMapState() {
    vizState.lastTacticalState = null;
    vizState.tacticalViewport = null;
    vizState.lastStateFrameAt = null;
    vizState.smoothedStateFrameIntervalMs = 1000.0 / 30.0;
    vizState.lastTacticalRenderAt = 0.0;
    vizState.tacticalNeedsDraw = true;
    vizState.mapMeasure = null;
    vizState.tacticalInteraction.mode = 'auto';
    vizState.tacticalInteraction.zoom = 1.0;
    updateRecenterButton();
    const w = tacticalCanvas.clientWidth || window.innerWidth;
    const h = tacticalCanvas.clientHeight || window.innerHeight;
    tacticalCtx.clearRect(0, 0, w, h);
    tacticalCtx.fillStyle = tacticalSymbology.canvas.background;
    tacticalCtx.fillRect(0, 0, w, h);
    dom.tacticalScale.innerText = i18n('ui.scaleEmpty');
}

function getSmoothedUnitsForTacticalState(state) {
    const unitsList = Array.isArray(state?.units) ? state.units : [];
    return unitsList.map((uData) => {
        const id = Number(uData?.id);
        const sampleRecord = vizState.unitSamples?.get(id);
        if (sampleRecord?.renderData) {
            return { ...uData, ...sampleRecord.renderData };
        }
        const uObj = vizState.units.get(id);
        if (!uObj?.renderData) return uData;
        return { ...uData, ...uObj.renderData };
    });
}

export function buildSmoothedTacticalState(state) {
    if (!state) return state;
    const smoothedUnits = getSmoothedUnitsForTacticalState(state);
    const smoothedById = new Map(smoothedUnits.map((u) => [Number(u.id), u]));
    const tactical = state.tactical || {};
    const sensorRings = Array.isArray(tactical.sensor_rings)
        ? tactical.sensor_rings.map((ring) => {
            const u = smoothedById.get(Number(ring?.entity_id));
            return u ? { ...ring, x: u.x, y: u.y } : ring;
        })
        : tactical.sensor_rings;
    const datalinks = Array.isArray(tactical.datalinks)
        ? tactical.datalinks.map((link) => {
            const from = smoothedById.get(Number(link?.from_id));
            const to = smoothedById.get(Number(link?.to_id));
            return {
                ...link,
                from_x: from ? from.x : link.from_x,
                from_y: from ? from.y : link.from_y,
                to_x: to ? to.x : link.to_x,
                to_y: to ? to.y : link.to_y,
            };
        })
        : tactical.datalinks;
    const tracks = Array.isArray(tactical.tracks)
        ? tactical.tracks.map((track) => {
            const observer = smoothedById.get(Number(track?.observer_id));
            if (!observer) return track;
            const dx = Number(track.x1 || 0) - Number(track.x0 || 0);
            const dy = Number(track.y1 || 0) - Number(track.y0 || 0);
            return {
                ...track,
                x0: observer.x,
                y0: observer.y,
                x1: Number(observer.x || 0) + dx,
                y1: Number(observer.y || 0) + dy,
            };
        })
        : tactical.tracks;
    const weapons = Array.isArray(tactical.weapons)
        ? tactical.weapons.map((weapon) => {
            const id = Number(weapon?.entity_id);
            const u = smoothedById.get(id);
            if (!u) return weapon;
            return {
                ...weapon,
                x: u.x,
                y: u.y,
                z: u.z,
                heading: u.heading,
                speed_mps: Number.isFinite(Number(u.speed)) ? u.speed : weapon.speed_mps,
            };
        })
        : tactical.weapons;
    return {
        ...state,
        units: smoothedUnits,
        tactical: {
            ...tactical,
            sensor_rings: sensorRings,
            datalinks,
            tracks,
            weapons,
        },
    };
}

function drawRoundedRect(ctx, x, y, w, h, r) {
    const radius = Math.min(r, w * 0.5, h * 0.5);
    ctx.beginPath();
    ctx.moveTo(x + radius, y);
    ctx.lineTo(x + w - radius, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + radius);
    ctx.lineTo(x + w, y + h - radius);
    ctx.quadraticCurveTo(x + w, y + h, x + w - radius, y + h);
    ctx.lineTo(x + radius, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - radius);
    ctx.lineTo(x, y + radius);
    ctx.quadraticCurveTo(x, y, x + radius, y);
    ctx.closePath();
}

function formatAxisKm(meters) {
    const km = meters / 1000.0;
    if (Math.abs(km) >= 10 || Math.abs(km - Math.round(km)) < 0.05) {
        return `${Math.round(km)} km`;
    }
    return `${km.toFixed(1)} km`;
}

function drawCompassRose(ctx, cx, cy) {
    ctx.save();
    ctx.fillStyle = 'rgba(9, 16, 26, 0.78)';
    ctx.strokeStyle = 'rgba(148, 184, 214, 0.28)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.arc(cx, cy, 18, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    // North arrow
    ctx.fillStyle = '#38bdf8';
    ctx.beginPath();
    ctx.moveTo(cx, cy - 12);
    ctx.lineTo(cx - 4, cy + 2);
    ctx.lineTo(cx, cy - 1);
    ctx.lineTo(cx + 4, cy + 2);
    ctx.closePath();
    ctx.fill();

    // South tail
    ctx.fillStyle = 'rgba(148, 184, 214, 0.45)';
    ctx.beginPath();
    ctx.moveTo(cx, cy + 12);
    ctx.lineTo(cx - 3, cy + 1);
    ctx.lineTo(cx + 3, cy + 1);
    ctx.closePath();
    ctx.fill();

    ctx.fillStyle = '#e2e8f0';
    ctx.font = '700 9px "Inter", "Segoe UI", sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('N', cx, cy - 21);
    ctx.restore();
}

function drawGraphicalScaleBar(ctx, x, y, scalePxPerM) {
    if (!(scalePxPerM > 0)) return;
    const targetM = 110.0 / scalePxPerM;
    const exp = 10 ** Math.floor(Math.log10(Math.max(10.0, targetM)));
    let barM = exp;
    for (const mult of [1, 2, 5, 10]) {
        if (mult * exp >= targetM * 0.65) {
            barM = mult * exp;
            break;
        }
    }
    const barPx = Math.max(44, Math.min(160, barM * scalePxPerM));
    const label = barM >= 1000 ? `${barM / 1000} km` : `${Math.round(barM)} m`;

    ctx.save();
    drawRoundedRect(ctx, x - 8, y - 22, barPx + 16, 30, 5);
    ctx.fillStyle = 'rgba(9, 16, 26, 0.8)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(148, 184, 214, 0.22)';
    ctx.lineWidth = 1;
    ctx.stroke();

    ctx.strokeStyle = '#cbd5e1';
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ctx.moveTo(x, y - 5);
    ctx.lineTo(x, y);
    ctx.lineTo(x + barPx, y);
    ctx.lineTo(x + barPx, y - 5);
    ctx.stroke();

    ctx.fillStyle = '#e2e8f0';
    ctx.font = '600 10px "JetBrains Mono", Consolas, monospace';
    ctx.textAlign = 'center';
    ctx.fillText(label, x + barPx * 0.5, y - 8);
    ctx.restore();
}

const EMPTY_TACTICAL_STATE = Object.freeze({ units: [], tactical: {} });

export function drawTacticalView(state) {
    if (vizState.presentationMode !== 'MAP' || !tacticalCtx) return;
    if (!state) {
        if (!sceneGeometryAvailable()) return;
        state = EMPTY_TACTICAL_STATE;
    }
    const tacticalTrailHistory = vizState.tacticalTrailHistory;
    const tacticalInteraction = vizState.tacticalInteraction;
    const renderState = buildSmoothedTacticalState(state);
    const unitsList = Array.isArray(renderState.units) ? renderState.units : [];
    const tactical = renderState.tactical || {};
    const rings = Array.isArray(tactical.sensor_rings) ? tactical.sensor_rings : [];
    const tracks = Array.isArray(tactical.tracks)
        ? tactical.tracks.filter((tr) => isTrackVisibleInPerspectiveForMode(tr, vizState.spectator.perspective))
        : [];
    const links = Array.isArray(tactical.datalinks) ? tactical.datalinks : [];
    const navMarkers = Array.isArray(tactical.nav?.markers) ? tactical.nav.markers : [];
    const weapons = Array.isArray(tactical.weapons) ? tactical.weapons : [];

    // Separate operational units from stowed inventory so stacked embarked
    // records don't create colliding duplicate icons/labels on top of ships.
    const stowedParents = new Map();
    for (const u of unitsList) {
        if (isStowedInventoryUnit(u)) {
            const parentName = String(u.name || '').replace(/__stowed_aircraft$/, '');
            stowedParents.set(parentName, (stowedParents.get(parentName) || 0) + 1);
        }
    }
    const visibleUnits = unitsList.filter(
        (u) => !isStowedInventoryUnit(u) || Number(u.id) === Number(vizState.focusedId)
    );
    // Global truth overlays lack a restricted-view authorization contract.
    // Suppress the whole layer (including bounds and history) outside GOD.
    const showWeaponOverlays = vizState.spectator.perspective === 'GOD'
        && isTacticalDrawPhaseEnabled('weapons');
    const projectedUnits = visibleUnits
        .map((u) => projectPlottedUnit(u, renderState))
        .filter(Boolean);
    const environmentEntries = getEnvironmentOverlayEntries();

    const width = tacticalCanvas.clientWidth || window.innerWidth;
    const height = tacticalCanvas.clientHeight || window.innerHeight;
    tacticalCtx.clearRect(0, 0, width, height);
    tacticalCtx.fillStyle = tacticalSymbology.canvas.background;
    tacticalCtx.fillRect(0, 0, width, height);

    if (
        projectedUnits.length === 0
        && navMarkers.length === 0
        && environmentEntries.length === 0
        && !sceneGeometryAvailable()
    ) {
        tacticalCtx.fillStyle = tacticalSymbology.canvas.emptyText;
        tacticalCtx.font = '12px "JetBrains Mono", Consolas, monospace';
        tacticalCtx.fillText(i18n('ui.noUnits'), 24, 96);
        return;
    }

    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (const proj of projectedUnits) {
        minX = Math.min(minX, Number(proj.x || 0));
        maxX = Math.max(maxX, Number(proj.x || 0));
        minY = Math.min(minY, Number(proj.y || 0));
        maxY = Math.max(maxY, Number(proj.y || 0));
    }
    if (isTacticalDrawPhaseEnabled('route')) {
        for (const marker of navMarkers) {
            minX = Math.min(minX, Number(marker.x || 0));
            maxX = Math.max(maxX, Number(marker.x || 0));
            minY = Math.min(minY, Number(marker.y || 0));
            maxY = Math.max(maxY, Number(marker.y || 0));
        }
    }
    if (isTacticalDrawPhaseEnabled('trails')) {
        tacticalTrailHistory.forEach((points) => {
            if (!isTruthTrailVisibleInPerspective(points)) return;
            const step = Math.max(1, Math.floor(Math.max(1, points.length) / 180));
            for (let i = 0; i < points.length; i += step) {
                minX = Math.min(minX, Number(points[i].x || 0));
                maxX = Math.max(maxX, Number(points[i].x || 0));
                minY = Math.min(minY, Number(points[i].y || 0));
                maxY = Math.max(maxY, Number(points[i].y || 0));
            }
        });
    }
    if (showWeaponOverlays) {
        for (const weapon of weapons) {
            minX = Math.min(minX, Number(weapon.x || 0));
            maxX = Math.max(maxX, Number(weapon.x || 0));
            minY = Math.min(minY, Number(weapon.y || 0));
            maxY = Math.max(maxY, Number(weapon.y || 0));
        }
        tacticalTrailHistory.forEach((points) => {
            const isMissileTrail = String(points?.[0]?.type || '') === 'Missile';
            if (!isMissileTrail) return;
            const step = Math.max(1, Math.floor(Math.max(1, points.length) / 180));
            for (let i = 0; i < points.length; i += step) {
                minX = Math.min(minX, Number(points[i].x || 0));
                maxX = Math.max(maxX, Number(points[i].x || 0));
                minY = Math.min(minY, Number(points[i].y || 0));
                maxY = Math.max(maxY, Number(points[i].y || 0));
            }
        });
    }
    if (isTacticalDrawPhaseEnabled('sensorRings')) {
        for (const r of rings) {
            if (!shouldShowSensorRingForUnit(r)) continue;
            const range = Number(r.range_m || 0);
            minX = Math.min(minX, Number(r.x || 0) - range);
            maxX = Math.max(maxX, Number(r.x || 0) + range);
            minY = Math.min(minY, Number(r.y || 0) - range);
            maxY = Math.max(maxY, Number(r.y || 0) + range);
        }
    }
    if (isTacticalDrawPhaseEnabled('datalinks')) {
        for (const link of links) {
            minX = Math.min(minX, Number(link.from_x || 0), Number(link.to_x || 0));
            maxX = Math.max(maxX, Number(link.from_x || 0), Number(link.to_x || 0));
            minY = Math.min(minY, Number(link.from_y || 0), Number(link.to_y || 0));
            maxY = Math.max(maxY, Number(link.from_y || 0), Number(link.to_y || 0));
        }
    }
    if (isTacticalDrawPhaseEnabled('tracks')) {
        for (const track of tracks) {
            minX = Math.min(minX, Number(track.x0 || 0), Number(track.x1 || 0));
            maxX = Math.max(maxX, Number(track.x0 || 0), Number(track.x1 || 0));
            minY = Math.min(minY, Number(track.y0 || 0), Number(track.y1 || 0));
            maxY = Math.max(maxY, Number(track.y0 || 0), Number(track.y1 || 0));
        }
    }
    if (environmentEntries.length > 0) {
        for (const entry of environmentEntries) {
            const bounds = environmentOverlayBounds(entry);
            if (!bounds) continue;
            minX = Math.min(minX, bounds.minX);
            maxX = Math.max(maxX, bounds.maxX);
            minY = Math.min(minY, bounds.minY);
            maxY = Math.max(maxY, bounds.maxY);
        }
    }
    if (sceneGeometryAvailable() && isTacticalDrawPhaseEnabled('terrain')) {
        const sceneBounds = sceneGeometryBounds();
        if (sceneBounds) {
            minX = Math.min(minX, sceneBounds.minX);
            maxX = Math.max(maxX, sceneBounds.maxX);
            minY = Math.min(minY, sceneBounds.minY);
            maxY = Math.max(maxY, sceneBounds.maxY);
        }
    }
    if (!Number.isFinite(minX) || !Number.isFinite(maxX) || !Number.isFinite(minY) || !Number.isFinite(maxY)) {
        minX = -500.0;
        maxX = 500.0;
        minY = -500.0;
        maxY = 500.0;
    }

    const viewportPadding = vizState.layoutState.tacticalPadding || {
        left: 16,
        right: 344,
        top: 96,
        bottom: 44,
    };
    const plotWidth = Math.max(280, width - viewportPadding.left - viewportPadding.right);
    const plotHeight = Math.max(220, height - viewportPadding.top - viewportPadding.bottom);
    const plotLeft = viewportPadding.left;
    const plotTop = viewportPadding.top;
    const spanX = Math.max(1000, maxX - minX);
    const spanY = Math.max(1000, maxY - minY);
    // Use aspect-aware framing with comfortable margins so wide horizontal
    // battlefields (e.g. two opposing CSGs) fill the viewport instead of
    // shrinking into a tiny middle band.
    const baseScale = Math.min(plotWidth / (spanX * 1.36), plotHeight / (spanY * 1.30));
    let cx;
    let cy;
    let scale;
    if (tacticalInteraction.mode === 'manual') {
        cx = tacticalInteraction.anchorX;
        cy = tacticalInteraction.anchorY;
        scale = tacticalInteraction.scale;
        tacticalInteraction.zoom = baseScale > 0 ? scale / baseScale : 1.0;
    } else {
        cx = (minX + maxX) * 0.5;
        cy = (minY + maxY) * 0.5;
        scale = baseScale * tacticalInteraction.zoom;
        tacticalInteraction.anchorX = cx;
        tacticalInteraction.anchorY = cy;
        tacticalInteraction.scale = scale;
    }
    const screenCenterX = plotLeft + plotWidth * 0.5;
    const screenCenterY = plotTop + plotHeight * 0.5;
    const toCanvas = (x, y) => ({
        x: screenCenterX + (x - cx) * scale,
        y: screenCenterY - (y - cy) * scale,
    });
    const toWorld = (sx, sy) => ({
        x: cx + (sx - screenCenterX) / scale,
        y: cy - (sy - screenCenterY) / scale,
    });
    const niceGridStepM = (targetMeters) => {
        const bounded = Math.max(100.0, targetMeters);
        const exp = 10 ** Math.floor(Math.log10(bounded));
        for (const multiplier of [1, 2, 5, 10]) {
            const step = multiplier * exp;
            if (step >= bounded) return step;
        }
        return 10 * exp;
    };

    const plotRight = plotLeft + plotWidth;
    const plotBottom = plotTop + plotHeight;

    // Clipped plot interior with subtle nautical/tactical radial depth gradient
    tacticalCtx.save();
    drawRoundedRect(tacticalCtx, plotLeft, plotTop, plotWidth, plotHeight, 8);
    tacticalCtx.clip();

    const hasMaritimeUnits = projectedUnits.some((u) => u.type === 'Ship' || u.type === 'Submarine');
    const bgGrad = tacticalCtx.createRadialGradient(
        screenCenterX,
        screenCenterY,
        Math.min(plotWidth, plotHeight) * 0.08,
        screenCenterX,
        screenCenterY,
        Math.max(plotWidth, plotHeight) * 0.78
    );
    if (hasMaritimeUnits && !sceneGeometryAvailable()) {
        bgGrad.addColorStop(0, '#0c2036');
        bgGrad.addColorStop(0.65, '#081626');
        bgGrad.addColorStop(1, '#06101c');
    } else {
        bgGrad.addColorStop(0, '#0d1928');
        bgGrad.addColorStop(1, '#07111d');
    }
    tacticalCtx.fillStyle = bgGrad;
    tacticalCtx.fillRect(plotLeft, plotTop, plotWidth, plotHeight);

    drawSceneTerrain(tacticalCtx, toCanvas);

    const worldA = toWorld(plotLeft, plotBottom);
    const worldB = toWorld(plotRight, plotTop);
    const worldMinX = Math.min(worldA.x, worldB.x);
    const worldMaxX = Math.max(worldA.x, worldB.x);
    const worldMinY = Math.min(worldA.y, worldB.y);
    const worldMaxY = Math.max(worldA.y, worldB.y);
    const gridStepM = niceGridStepM(115.0 / scale);

    // Subtle major grid lines + edge coordinate ticks
    tacticalCtx.strokeStyle = tacticalSymbology.canvas.gridStroke;
    tacticalCtx.lineWidth = 1;
    const xTicks = [];
    for (
        let gx = Math.floor(worldMinX / gridStepM) * gridStepM;
        gx <= worldMaxX + gridStepM * 0.5;
        gx += gridStepM
    ) {
        const p0 = toCanvas(gx, worldMinY);
        const p1 = toCanvas(gx, worldMaxY);
        tacticalCtx.beginPath();
        tacticalCtx.moveTo(p0.x, p0.y);
        tacticalCtx.lineTo(p1.x, p1.y);
        tacticalCtx.stroke();
        if (p0.x > plotLeft + 52 && p0.x < plotRight - 52) {
            xTicks.push({ x: p0.x, label: formatAxisKm(gx) });
        }
    }
    const yTicks = [];
    for (
        let gy = Math.floor(worldMinY / gridStepM) * gridStepM;
        gy <= worldMaxY + gridStepM * 0.5;
        gy += gridStepM
    ) {
        const p0 = toCanvas(worldMinX, gy);
        const p1 = toCanvas(worldMaxX, gy);
        tacticalCtx.beginPath();
        tacticalCtx.moveTo(p0.x, p0.y);
        tacticalCtx.lineTo(p1.x, p1.y);
        tacticalCtx.stroke();
        if (p0.y > plotTop + 26 && p0.y < plotBottom - 44) {
            yTicks.push({ y: p0.y, label: formatAxisKm(gy) });
        }
    }

    // Subtle coordinate axis labels along left & bottom interior edges
    tacticalCtx.save();
    tacticalCtx.fillStyle = 'rgba(148, 184, 214, 0.48)';
    tacticalCtx.font = '10px "JetBrains Mono", Consolas, monospace';
    tacticalCtx.textAlign = 'center';
    for (const tick of xTicks) {
        tacticalCtx.fillText(tick.label, tick.x, plotBottom - 7);
    }
    tacticalCtx.textAlign = 'left';
    for (const tick of yTicks) {
        tacticalCtx.fillText(tick.label, plotLeft + 8, tick.y - 4);
    }
    tacticalCtx.restore();

    drawSceneVectors(tacticalCtx, toCanvas, scale);

    if (isTacticalDrawPhaseEnabled('environment') && environmentEntries.length > 0) {
        drawEnvironmentOverlays(tacticalCtx, environmentEntries, toCanvas, scale);
    }

    if (isTacticalDrawPhaseEnabled('route') && navMarkers.length > 0) {
        if (navMarkers.length >= 2) {
            tacticalCtx.strokeStyle = tacticalSymbology.route.path;
            tacticalCtx.lineWidth = 1.4;
            tacticalCtx.setLineDash([7, 6]);
            tacticalCtx.beginPath();
            for (const [idx, marker] of navMarkers.entries()) {
                const p = toCanvas(Number(marker.x || 0), Number(marker.y || 0));
                if (idx === 0) tacticalCtx.moveTo(p.x, p.y);
                else tacticalCtx.lineTo(p.x, p.y);
            }
            tacticalCtx.stroke();
            tacticalCtx.setLineDash([]);
        }
        for (const [idx, marker] of navMarkers.entries()) {
            const p = toCanvas(Number(marker.x || 0), Number(marker.y || 0));
            const radiusM = Number(marker.arrival_radius_m || marker.radius_m || 0);
            const rr = Math.max(5, Math.min(28, radiusM * scale));
            const active = !!marker.is_active;
            const mode = String(marker.waypoint_mode || 'flyby').toLowerCase();
            tacticalCtx.strokeStyle = active
                ? tacticalSymbology.route.activeStroke
                : mode === 'flyover'
                    ? tacticalSymbology.route.flyoverStroke
                    : tacticalSymbology.route.defaultStroke;
            tacticalCtx.fillStyle = active
                ? tacticalSymbology.route.activeFill
                : tacticalSymbology.route.defaultFill;
            tacticalCtx.lineWidth = active ? 1.8 : 1.1;
            tacticalCtx.beginPath();
            tacticalCtx.arc(p.x, p.y, rr, 0, Math.PI * 2);
            tacticalCtx.fill();
            tacticalCtx.stroke();
            tacticalCtx.fillStyle = active ? tacticalSymbology.route.activeLabel : tacticalSymbology.route.defaultStroke;
            tacticalCtx.font = '10px "JetBrains Mono", Consolas, monospace';
            tacticalCtx.fillText(String(marker.name || `WP_${idx + 1}`), p.x + rr + 5, p.y - rr - 3);
            const sequenceGate = Number(marker.sequence_gate_m || 0);
            if (active && sequenceGate > radiusM + 1.0) {
                tacticalCtx.strokeStyle = tacticalSymbology.route.sequenceGate;
                tacticalCtx.lineWidth = 1;
                tacticalCtx.beginPath();
                tacticalCtx.arc(p.x, p.y, Math.max(rr + 3, sequenceGate * scale), 0, Math.PI * 2);
                tacticalCtx.stroke();
            }
        }
    }

    if (isTacticalDrawPhaseEnabled('trails')) {
        tacticalTrailHistory.forEach((points) => {
            if (!isTruthTrailVisibleInPerspective(points)) return;
            const step = Math.max(1, Math.floor(points.length / 260));
            tacticalCtx.strokeStyle = tacticalAffiliationStyle(points[0]?.side).trailStroke;
            tacticalCtx.lineWidth = 1.5;
            tacticalCtx.beginPath();
            let first = true;
            for (let i = 0; i < points.length; i += step) {
                const p = toCanvas(Number(points[i].x || 0), Number(points[i].y || 0));
                if (first) {
                    tacticalCtx.moveTo(p.x, p.y);
                    first = false;
                } else {
                    tacticalCtx.lineTo(p.x, p.y);
                }
            }
            tacticalCtx.stroke();
        });
    }

    if (isTacticalDrawPhaseEnabled('datalinks')) {
        for (const link of links) {
            const a = toCanvas(Number(link.from_x || 0), Number(link.from_y || 0));
            const b = toCanvas(Number(link.to_x || 0), Number(link.to_y || 0));
            tacticalCtx.strokeStyle = tacticalSymbology.datalink.stroke;
            tacticalCtx.lineWidth = 1;
            tacticalCtx.beginPath();
            tacticalCtx.moveTo(a.x, a.y);
            tacticalCtx.lineTo(b.x, b.y);
            tacticalCtx.stroke();
        }
    }

    if (isTacticalDrawPhaseEnabled('sensorRings')) {
        for (const ring of rings) {
            if (!shouldShowSensorRingForUnit(ring)) continue;
            const p = toCanvas(Number(ring.x || 0), Number(ring.y || 0));
            const rr = Math.max(2, Number(ring.range_m || 0) * scale);
            tacticalCtx.strokeStyle = tacticalAffiliationStyle(ring.side).sensorStroke;
            tacticalCtx.lineWidth = 1;
            tacticalCtx.beginPath();
            tacticalCtx.arc(p.x, p.y, rr, 0, Math.PI * 2);
            tacticalCtx.stroke();
        }
    }

    if (isTacticalDrawPhaseEnabled('tracks')) {
        for (const track of tracks) {
            const a = toCanvas(Number(track.x0 || 0), Number(track.y0 || 0));
            const b = toCanvas(Number(track.x1 || 0), Number(track.y1 || 0));
            tacticalCtx.strokeStyle = Number(track.source) === 3
                ? tacticalSymbology.track.fusedStroke
                : tacticalSymbology.track.rawStroke;
            tacticalCtx.lineWidth = 1.4;
            tacticalCtx.beginPath();
            tacticalCtx.moveTo(a.x, a.y);
            tacticalCtx.lineTo(b.x, b.y);
            tacticalCtx.stroke();
            tacticalCtx.fillStyle = Number(track.source) === 3
                ? tacticalSymbology.track.fusedDot
                : tacticalSymbology.track.rawDot;
            tacticalCtx.beginPath();
            tacticalCtx.arc(b.x, b.y, 2.6, 0, Math.PI * 2);
            tacticalCtx.fill();
        }
    }

    if (showWeaponOverlays) {
        const unitById = new Map(unitsList.map((u) => [Number(u.id), u]));
        tacticalTrailHistory.forEach((points) => {
            if (!Array.isArray(points) || points.length < 2 || String(points[0]?.type || '') !== 'Missile') return;
            const step = Math.max(1, Math.floor(points.length / 240));
            tacticalCtx.strokeStyle = tacticalAffiliationStyle(points[0]?.side).weaponTrail;
            tacticalCtx.lineWidth = 2.2;
            tacticalCtx.beginPath();
            let first = true;
            for (let i = 0; i < points.length; i += step) {
                const p = toCanvas(Number(points[i].x || 0), Number(points[i].y || 0));
                if (first) {
                    tacticalCtx.moveTo(p.x, p.y);
                    first = false;
                } else {
                    tacticalCtx.lineTo(p.x, p.y);
                }
            }
            tacticalCtx.stroke();
        });

        for (const weapon of weapons) {
            const p = toCanvas(Number(weapon.x || 0), Number(weapon.y || 0));
            const hdg = Number(weapon.heading || 0);
            const rad = (90.0 - hdg) * Math.PI / 180.0;
            const dirX = Math.cos(rad);
            const dirY = -Math.sin(rad);
            const sideStyle = tacticalAffiliationStyle(weapon.side);
            const color = sideStyle.weaponColor;
            const target = unitById.get(Number(weapon.target_id || 0));

            if (target) {
                const t = toCanvas(Number(target.x || 0), Number(target.y || 0));
                const distM = Math.hypot(
                    Number(target.x || 0) - Number(weapon.x || 0),
                    Number(target.y || 0) - Number(weapon.y || 0),
                    Number(target.z || 0) - Number(weapon.z || 0)
                );
                const wSpd = Math.max(120, Number(weapon.speed || 850));
                const ttiTxt = `TTI ${(distM / wSpd).toFixed(1)}s`;
                tacticalCtx.save();
                tacticalCtx.setLineDash([4, 5]);
                tacticalCtx.strokeStyle = sideStyle.weaponTarget;
                tacticalCtx.lineWidth = 1.1;
                tacticalCtx.beginPath();
                tacticalCtx.moveTo(p.x, p.y);
                tacticalCtx.lineTo(t.x, t.y);
                tacticalCtx.stroke();
                tacticalCtx.setLineDash([]);
                const midX = (p.x + t.x) * 0.5;
                const midY = (p.y + t.y) * 0.5;
                tacticalCtx.font = '700 9.5px "JetBrains Mono", Consolas, monospace';
                const tw = tacticalCtx.measureText(ttiTxt).width;
                drawRoundedRect(tacticalCtx, midX - tw * 0.5 - 4, midY - 8, tw + 8, 15, 3);
                tacticalCtx.fillStyle = 'rgba(7, 14, 24, 0.9)';
                tacticalCtx.fill();
                tacticalCtx.strokeStyle = sideStyle.weaponColor;
                tacticalCtx.lineWidth = 0.8;
                tacticalCtx.stroke();
                tacticalCtx.fillStyle = sideStyle.weaponColor;
                tacticalCtx.textBaseline = 'middle';
                tacticalCtx.fillText(ttiTxt, midX - tw * 0.5, midY);
                tacticalCtx.restore();
            }

            tacticalCtx.save();
            tacticalCtx.shadowBlur = 10;
            tacticalCtx.shadowColor = color;
            tacticalCtx.strokeStyle = color;
            tacticalCtx.fillStyle = color;
            tacticalCtx.lineWidth = 2;
            tacticalCtx.beginPath();
            tacticalCtx.moveTo(p.x - dirX * 26, p.y - dirY * 26);
            tacticalCtx.lineTo(p.x - dirX * 7, p.y - dirY * 7);
            tacticalCtx.stroke();
            tacticalCtx.beginPath();
            tacticalCtx.moveTo(p.x + dirX * 14, p.y + dirY * 14);
            tacticalCtx.lineTo(p.x - dirX * 9 + dirY * 5, p.y - dirY * 9 - dirX * 5);
            tacticalCtx.lineTo(p.x - dirX * 4, p.y - dirY * 4);
            tacticalCtx.lineTo(p.x - dirX * 9 - dirY * 5, p.y - dirY * 9 + dirX * 5);
            tacticalCtx.closePath();
            tacticalCtx.fill();
            tacticalCtx.shadowBlur = 0;
            tacticalCtx.font = '10px "JetBrains Mono", Consolas, monospace';
            tacticalCtx.fillText(`MSL ${Number(weapon.entity_id || 0)}`, p.x + 12, p.y - 10);
            tacticalCtx.restore();
        }
    }

    // Operational unit markers with crisp contrast halos (FoW perspective aware)
    for (const proj of projectedUnits) {
        const p = toCanvas(Number(proj.x || 0), Number(proj.y || 0));
        if (!proj.truth) {
            tacticalCtx.save();
            tacticalCtx.beginPath();
            tacticalCtx.arc(p.x, p.y, 12, 0, Math.PI * 2);
            tacticalCtx.strokeStyle = 'rgba(251, 191, 36, 0.55)';
            tacticalCtx.setLineDash([3, 3]);
            tacticalCtx.lineWidth = 1.2;
            tacticalCtx.stroke();
            tacticalCtx.restore();
        }
        const hdg = Number(proj.heading || 0);
        const rad = (90.0 - hdg) * Math.PI / 180.0;
        const dirX = Math.cos(rad);
        const dirY = -Math.sin(rad);
        const symbol = unitSymbolSpec(proj);
        const len = symbol.len;
        const wing = symbol.wing;
        const style = tacticalAffiliationStyle(proj.side);
        if (Number(proj.id) === Number(vizState.focusedId)) {
            drawFocusBrackets(p, Math.max(len, wing) + 8, style.unitFill);
        }

        // Subtle dark contrast halo so symbols stand out cleanly against terrain/grid
        tacticalCtx.save();
        tacticalCtx.fillStyle = style.unitFill;
        tacticalCtx.strokeStyle = 'rgba(4, 9, 16, 0.9)';
        tacticalCtx.lineWidth = 1.6;
        tacticalCtx.beginPath();
        if (String(proj.type || '') === 'Submarine') {
            // Distinct submarine diamond / chevron marker
            tacticalCtx.moveTo(p.x, p.y - 7);
            tacticalCtx.lineTo(p.x + 7, p.y);
            tacticalCtx.lineTo(p.x, p.y + 7);
            tacticalCtx.lineTo(p.x - 7, p.y);
        } else if (symbol.kind === 'ship') {
            tacticalCtx.moveTo(p.x + dirX * len, p.y + dirY * len);
            tacticalCtx.lineTo(p.x - dirX * len * 0.75 + dirY * wing, p.y - dirY * len * 0.75 - dirX * wing);
            tacticalCtx.lineTo(p.x - dirX * len * 0.45, p.y - dirY * len * 0.45);
            tacticalCtx.lineTo(p.x - dirX * len * 0.75 - dirY * wing, p.y - dirY * len * 0.75 + dirX * wing);
        } else if (symbol.kind === 'aircraft') {
            tacticalCtx.moveTo(p.x + dirX * len, p.y + dirY * len);
            tacticalCtx.lineTo(p.x - dirX * len * 0.65 + dirY * wing, p.y - dirY * len * 0.65 - dirX * wing);
            tacticalCtx.lineTo(p.x - dirX * len * 0.45, p.y - dirY * len * 0.45);
            tacticalCtx.lineTo(p.x - dirX * len * 0.65 - dirY * wing, p.y - dirY * len * 0.65 + dirX * wing);
        } else if (symbol.kind === 'missile') {
            tacticalCtx.moveTo(p.x + dirX * len, p.y + dirY * len);
            tacticalCtx.lineTo(p.x - dirX * len * 0.6 + dirY * wing, p.y - dirY * len * 0.6 - dirX * wing);
            tacticalCtx.lineTo(p.x - dirX * len * 0.35, p.y - dirY * len * 0.35);
            tacticalCtx.lineTo(p.x - dirX * len * 0.6 - dirY * wing, p.y - dirY * len * 0.6 + dirX * wing);
        } else {
            tacticalCtx.arc(p.x, p.y, 5.5, 0, Math.PI * 2);
        }
        tacticalCtx.closePath();
        tacticalCtx.fill();
        tacticalCtx.stroke();
        tacticalCtx.restore();
    }

    if (isTacticalDrawPhaseEnabled('missileUnits')) {
        const missileUnits = projectedUnits.filter((u) => String(u.type || '') === 'Missile');
        for (const u of missileUnits) {
            const p = toCanvas(Number(u.x || 0), Number(u.y || 0));
            const hdg = Number(u.heading || 0);
            const rad = (90.0 - hdg) * Math.PI / 180.0;
            const dirX = Math.cos(rad);
            const dirY = -Math.sin(rad);
            const color = tacticalAffiliationStyle(u.side).weaponColor;
            tacticalCtx.save();
            tacticalCtx.shadowBlur = 10;
            tacticalCtx.shadowColor = color;
            tacticalCtx.strokeStyle = color;
            tacticalCtx.fillStyle = color;
            tacticalCtx.lineWidth = 1.8;
            tacticalCtx.beginPath();
            tacticalCtx.moveTo(p.x + dirX * 14, p.y + dirY * 14);
            tacticalCtx.lineTo(p.x - dirX * 9 + dirY * 5, p.y - dirY * 9 - dirX * 5);
            tacticalCtx.lineTo(p.x - dirX * 4, p.y - dirY * 4);
            tacticalCtx.lineTo(p.x - dirX * 9 - dirY * 5, p.y - dirY * 9 + dirX * 5);
            tacticalCtx.closePath();
            tacticalCtx.fill();
            tacticalCtx.beginPath();
            tacticalCtx.arc(p.x, p.y, 7, 0, Math.PI * 2);
            tacticalCtx.stroke();
            tacticalCtx.restore();
        }
    }

    // Smart non-clipping military Data Blocks placed strictly inside plot boundaries
    const placedLabels = [];
    const padX = 7;
    const showDetailedBlock = projectedUnits.length <= 28;
    const boxH = showDetailedBlock ? 31 : 18;
    const margin = 8;
    for (const proj of projectedUnits) {
        if (String(proj.type || '') === 'Missile') continue;
        const p = toCanvas(Number(proj.x || 0), Number(proj.y || 0));
        if (p.x < plotLeft - 40 || p.x > plotRight + 40 || p.y < plotTop - 40 || p.y > plotBottom + 40) {
            continue;
        }
        const rawName = String(proj.name || proj.id);
        const stowedCount = proj.truth ? (stowedParents.get(rawName) || 0) : 0;
        const statusTags = [];
        if (proj.truth && proj.rwr_active === true) statusTags.push('RWR');
        if (proj.truth && proj.jammer_active === true) statusTags.push('ECM');
        const tagSuffix = statusTags.length ? ` · ${statusTags.join(' ')}` : '';
        const label = (stowedCount > 0 ? `${rawName} [+${stowedCount}]` : rawName) + tagSuffix;
        const uType = String(proj.type || '');
        const altM = proj.z;
        const spdMps = proj.speed !== null ? proj.speed : proj.ias;
        let subLine;
        if (!proj.truth) {
            subLine = altM !== null ? `TRK · ${(altM / 1000).toFixed(1)}km` : 'TRK';
        } else if (uType === 'Ship') {
            subLine = spdMps !== null ? `SURF · ${Math.round(spdMps * 1.94384)}kt` : 'SURF · —';
        } else if (uType === 'Submarine') {
            subLine = altM !== null ? `SUB · ${Math.round(altM)}m` : 'SUB · —';
        } else {
            const altPart = altM !== null ? `${(altM / 1000).toFixed(1)}km` : '—';
            const spdPart = spdMps !== null ? `M${(spdMps / 305.0).toFixed(2)}` : '—';
            subLine = `${altPart} · ${spdPart}`;
        }
        tacticalCtx.font = '600 10.5px "JetBrains Mono", Consolas, monospace';
        const textWidth = tacticalCtx.measureText(label).width;
        tacticalCtx.font = '500 9px "JetBrains Mono", Consolas, monospace';
        const subWidth = showDetailedBlock ? tacticalCtx.measureText(subLine).width : 0;
        const boxW = Math.max(textWidth, subWidth) + padX * 2 + 5;
        const preferLeft = p.x > (plotLeft + plotWidth * 0.56);

        // Candidate positions: prefer inward side (left for right-side Red units,
        // right for left-side Blue units), cascading vertically on collision.
        const candidates = [];
        const xRight = p.x + 12;
        const xLeft = p.x - 12 - boxW;
        const primaryXs = preferLeft ? [xLeft, xRight] : [xRight, xLeft];
        for (let ring = 0; ring < 7; ring++) {
            const dy = ring === 0 ? -boxH * 0.5 : (ring % 2 === 1 ? -1 : 1) * Math.ceil(ring / 2) * (boxH + 4) - boxH * 0.5;
            for (const candX of primaryXs) {
                const clampedX = Math.max(plotLeft + margin, Math.min(plotRight - margin - boxW, candX));
                const clampedY = Math.max(plotTop + margin, Math.min(plotBottom - margin - boxH - 20, p.y + dy));
                candidates.push({ x: clampedX, y: clampedY });
            }
        }

        let chosen = candidates[0];
        for (const cand of candidates) {
            const box = {
                left: cand.x - 2,
                top: cand.y - 2,
                right: cand.x + boxW + 2,
                bottom: cand.y + boxH + 2,
            };
            const overlaps = placedLabels.some((other) => !(
                box.right < other.left
                || box.left > other.right
                || box.bottom < other.top
                || box.top > other.bottom
            ));
            if (!overlaps) {
                chosen = cand;
                placedLabels.push(box);
                break;
            }
        }
        if (placedLabels.length === 0 || chosen === candidates[0]) {
            const box = {
                left: chosen.x - 2,
                top: chosen.y - 2,
                right: chosen.x + boxW + 2,
                bottom: chosen.y + boxH + 2,
            };
            if (!placedLabels.includes(box)) placedLabels.push(box);
        }

        const isFocused = Number(proj.id) === Number(vizState.focusedId);
        const sideStyle = tacticalAffiliationStyle(proj.side);
        const anchorEdgeX = (chosen.x + boxW * 0.5) < p.x ? (chosen.x + boxW) : chosen.x;
        const anchorEdgeY = chosen.y + boxH * 0.5;

        // Clean short leader line from unit to label edge
        tacticalCtx.save();
        tacticalCtx.strokeStyle = isFocused ? sideStyle.unitFill : tacticalSymbology.label.leader;
        tacticalCtx.lineWidth = isFocused ? 1.3 : 1;
        tacticalCtx.beginPath();
        tacticalCtx.moveTo(p.x, p.y);
        tacticalCtx.lineTo(anchorEdgeX, anchorEdgeY);
        tacticalCtx.stroke();

        // Rounded dark label pill with side accent strip
        drawRoundedRect(tacticalCtx, chosen.x, chosen.y, boxW, boxH, 4);
        tacticalCtx.fillStyle = isFocused ? 'rgba(15, 31, 49, 0.94)' : 'rgba(7, 14, 24, 0.88)';
        tacticalCtx.fill();
        tacticalCtx.strokeStyle = isFocused ? sideStyle.unitFill : sideStyle.labelStroke;
        tacticalCtx.lineWidth = isFocused ? 1.3 : 1;
        tacticalCtx.stroke();

        // Left affiliation accent bar
        tacticalCtx.fillStyle = sideStyle.unitFill;
        tacticalCtx.fillRect(chosen.x + 1, chosen.y + 3, 2.5, boxH - 6);

        tacticalCtx.fillStyle = isFocused ? '#f8fafc' : tacticalSymbology.label.text;
        tacticalCtx.font = '600 10.5px "JetBrains Mono", Consolas, monospace';
        tacticalCtx.textBaseline = 'middle';
        if (showDetailedBlock) {
            tacticalCtx.fillText(label, chosen.x + padX + 2, chosen.y + 9.5);
            tacticalCtx.fillStyle = '#94a3b8';
            tacticalCtx.font = '500 8.8px "JetBrains Mono", Consolas, monospace';
            tacticalCtx.fillText(subLine, chosen.x + padX + 2, chosen.y + 20.5);
            if (proj.hp !== null && proj.hp !== undefined && Number.isFinite(Number(proj.hp))) {
                const hp = Number(proj.hp);
                const maxHp = (proj.max_hp !== null && proj.max_hp !== undefined && Number.isFinite(Number(proj.max_hp)))
                    ? Math.max(1, Number(proj.max_hp))
                    : 100;
                const hpFrac = Math.max(0, Math.min(1, hp / maxHp));
                tacticalCtx.fillStyle = 'rgba(148, 184, 214, 0.16)';
                tacticalCtx.fillRect(chosen.x + padX + 2, chosen.y + boxH - 4.5, boxW - padX * 2 - 4, 2.2);
                tacticalCtx.fillStyle = hpFrac > 0.6 ? '#34d399' : (hpFrac > 0.3 ? '#fbbf24' : '#f87171');
                tacticalCtx.fillRect(chosen.x + padX + 2, chosen.y + boxH - 4.5, (boxW - padX * 2 - 4) * hpFrac, 2.2);
            }
        } else {
            tacticalCtx.fillText(label, chosen.x + padX + 2, chosen.y + boxH * 0.5 + 0.5);
        }
        tacticalCtx.restore();
    }

    // Graphical scale bar (bottom-left) & North compass rose (top-right)
    drawGraphicalScaleBar(tacticalCtx, plotLeft + 18, plotBottom - 26, scale);
    drawCompassRose(tacticalCtx, plotRight - 30, plotTop + 34);

    if (vizState.mapMeasure) {
        drawMeasurement(vizState.mapMeasure, toCanvas);
    }

    tacticalCtx.restore();

    // Crisp outer plot border
    tacticalCtx.save();
    drawRoundedRect(tacticalCtx, plotLeft, plotTop, plotWidth, plotHeight, 8);
    tacticalCtx.strokeStyle = tacticalSymbology.canvas.plotStroke;
    tacticalCtx.lineWidth = 1;
    tacticalCtx.stroke();
    tacticalCtx.restore();

    vizState.tacticalViewport = {
        cx,
        cy,
        scale,
        baseScale,
        gridStepM,
        plotLeft,
        plotTop,
        plotWidth,
        plotHeight,
    };
    const kmPer100px = (100.0 / scale) / 1000.0;
    const zoomPct = Math.round(tacticalInteraction.zoom * 100);
    dom.tacticalScale.innerText = formatTacticalScaleText(kmPer100px, gridStepM, zoomPct);
}

function drawFocusBrackets(p, radius, color) {
    const arm = Math.max(5, radius * 0.45);
    tacticalCtx.save();
    tacticalCtx.strokeStyle = color;
    tacticalCtx.lineWidth = 1.6;
    tacticalCtx.globalAlpha = 0.92;
    for (const [sx, sy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
        const cornerX = p.x + sx * radius;
        const cornerY = p.y + sy * radius;
        tacticalCtx.beginPath();
        tacticalCtx.moveTo(cornerX - sx * arm, cornerY);
        tacticalCtx.lineTo(cornerX, cornerY);
        tacticalCtx.lineTo(cornerX, cornerY - sy * arm);
        tacticalCtx.stroke();
    }
    tacticalCtx.restore();
}

function formatMeasureDistance(meters) {
    if (meters >= 10000) return `${(meters / 1000).toFixed(1)} km`;
    if (meters >= 1000) return `${(meters / 1000).toFixed(2)} km`;
    return `${Math.round(meters)} m`;
}

function drawMeasurement(measure, toCanvas) {
    const a = toCanvas(measure.x0, measure.y0);
    const b = toCanvas(measure.x1, measure.y1);
    const dx = measure.x1 - measure.x0;
    const dy = measure.y1 - measure.y0;
    const distM = Math.hypot(dx, dy);
    const bearing = (Math.atan2(dx, dy) * 180.0 / Math.PI + 360.0) % 360.0;

    tacticalCtx.save();
    tacticalCtx.strokeStyle = 'rgba(251, 191, 36, 0.92)';
    tacticalCtx.fillStyle = 'rgba(251, 191, 36, 0.92)';
    tacticalCtx.lineWidth = 1.5;
    tacticalCtx.setLineDash([7, 5]);
    tacticalCtx.beginPath();
    tacticalCtx.moveTo(a.x, a.y);
    tacticalCtx.lineTo(b.x, b.y);
    tacticalCtx.stroke();
    tacticalCtx.setLineDash([]);
    for (const point of [a, b]) {
        tacticalCtx.beginPath();
        tacticalCtx.arc(point.x, point.y, 3.2, 0, Math.PI * 2);
        tacticalCtx.fill();
    }

    const label = `${formatMeasureDistance(distM)} · ${String(Math.round(bearing)).padStart(3, '0')}°`;
    tacticalCtx.font = '600 10.5px "JetBrains Mono", Consolas, monospace';
    const textWidth = tacticalCtx.measureText(label).width;
    const midX = (a.x + b.x) * 0.5;
    const midY = (a.y + b.y) * 0.5;
    drawRoundedRect(tacticalCtx, midX + 8, midY - 20, textWidth + 12, 19, 4);
    tacticalCtx.fillStyle = 'rgba(9, 16, 26, 0.92)';
    tacticalCtx.fill();
    tacticalCtx.strokeStyle = 'rgba(251, 191, 36, 0.6)';
    tacticalCtx.lineWidth = 1;
    tacticalCtx.stroke();
    tacticalCtx.fillStyle = '#fde68a';
    tacticalCtx.textBaseline = 'middle';
    tacticalCtx.fillText(label, midX + 14, midY - 10);
    tacticalCtx.restore();
}

export function maybeDrawTacticalView(nowMs) {
    if (vizState.presentationMode !== 'MAP' || !vizState.tacticalNeedsDraw) return;
    if (!vizState.lastTacticalState && !sceneGeometryAvailable()) return;
    if ((nowMs - vizState.lastTacticalRenderAt) < TACTICAL_RENDER_INTERVAL_MS) return;
    drawTacticalView(vizState.lastTacticalState);
    vizState.lastTacticalRenderAt = nowMs;
    vizState.tacticalNeedsDraw = false;
}
