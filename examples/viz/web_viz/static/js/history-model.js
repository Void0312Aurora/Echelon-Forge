// @ts-check
// Pure client-side history preview and event derivation model (S5).
// Isolated from DOM and map/3D renderers: manages local ring-buffer retention,
// cursor bounds, eviction invalidation, and provenance-tagged event derivation
// (`reported` backend events vs `inferred` frame-delta hints) without pretending
// to seek or reconstruct the live simulation.

import { isStowedInventoryUnit } from './selectors.js';
import { finiteNumberOrNull } from './presentation.js';

export const MAX_REPLAY_FRAMES = 1800;
export const MAX_COMBAT_EVENTS = 250;

/**
 * Create a fresh mutable history-model state structure.
 */
export function createHistoryModelState() {
    return {
        frames: [],
        events: [],
        scrubbing: false,
        replayIndex: -1,
        logFilter: 'all',
        prevUnitSnapshot: new Map(),
        prevMissileIds: new Set(),
        lastRenderedLogKey: '',
        lastRenderedMarkerKey: '',
    };
}

/**
 * Reset history ring buffer, cursor, and snapshot tracking in place.
 * @param {any} sp
 */
export function resetHistoryModel(sp) {
    sp.frames = [];
    sp.events = [];
    sp.scrubbing = false;
    sp.replayIndex = -1;
    sp.prevUnitSnapshot = new Map();
    sp.prevMissileIds = new Set();
    sp.lastRenderedLogKey = '';
    sp.lastRenderedMarkerKey = '';
}

/**
 * Append an event with bounded retention and cache invalidation.
 * @param {any} sp
 * @param {any} ev
 */
export function pushHistoryEvent(sp, ev) {
    sp.events.push(ev);
    if (sp.events.length > MAX_COMBAT_EVENTS) {
        sp.events.shift();
    }
    sp.lastRenderedLogKey = '';
    sp.lastRenderedMarkerKey = '';
}

/**
 * Derive events from explicit backend `state.events` (`provenance: 'reported'`)
 * and frame-to-frame deltas (`provenance: 'inferred'`).
 * Disappearance from the feed is reported as removal/loss of reporting rather
 * than a confirmed kill (ADR D6).
 * @param {any} sp
 * @param {any} state
 */
export function extractHistoryEvents(sp, state) {
    const t = Number(state?.tick || 0);
    const units = Array.isArray(state?.units) ? state.units : [];
    const currentUnits = new Map();
    const currentMissiles = new Set();
    const byId = new Map();

    for (const u of units) {
        if (!u || isStowedInventoryUnit(u)) continue;
        const id = Number(u.id);
        byId.set(id, u);
        if (String(u.type || '') === 'Missile') {
            currentMissiles.add(id);
            if (sp.frames.length > 0 && !sp.prevMissileIds.has(id)) {
                const shooter = byId.get(Number(u.attacker_id || 0));
                const target = byId.get(Number(u.target_id || 0));
                const shooterName = shooter ? shooter.name : (u.side || 'UNIT');
                const targetName = target ? target.name : (u.target_id ? `#${u.target_id}` : 'target');
                pushHistoryEvent(sp, {
                    t,
                    frameIndex: sp.frames.length,
                    type: 'launch',
                    provenance: 'inferred',
                    side: String(u.side || 'Unknown'),
                    unitId: Number(u.attacker_id || id),
                    zh: `${shooterName} 发射 ${u.name || `导弹#${id}`} → ${targetName}`,
                    en: `${shooterName} launched ${u.name || `MSL #${id}`} -> ${targetName}`,
                });
            }
        } else {
            const hp = finiteNumberOrNull(u.hp);
            const maxHp = Math.max(1, finiteNumberOrNull(u.max_hp) ?? 100);
            currentUnits.set(id, {
                name: String(u.name || id),
                side: String(u.side || 'Unknown'),
                hp,
                maxHp,
            });
            const prev = sp.prevUnitSnapshot.get(id);
            if (prev && prev.hp !== null && hp !== null) {
                if (prev.hp > 0 && hp <= 0) {
                    pushHistoryEvent(sp, {
                        t,
                        frameIndex: sp.frames.length,
                        type: 'hit',
                        provenance: 'inferred',
                        side: String(u.side || 'Unknown'),
                        unitId: id,
                        zh: `${u.name || id} 生命值归零（推断）`,
                        en: `${u.name || id} HP REACHED 0% (inferred)`,
                    });
                } else if (prev.hp - hp >= 1.0) {
                    const pct = Math.round((hp / maxHp) * 100);
                    pushHistoryEvent(sp, {
                        t,
                        frameIndex: sp.frames.length,
                        type: 'hit',
                        provenance: 'inferred',
                        side: String(u.side || 'Unknown'),
                        unitId: id,
                        zh: `${u.name || id} 受损（剩余 HP ${pct}%）`,
                        en: `${u.name || id} DAMAGED (HP ${pct}%)`,
                    });
                }
            }
        }
    }

    // Disappearance alone indicates loss of reporting / removal from the feed,
    // never an authoritative kill adjudication (ADR D6).
    if (sp.frames.length > 0) {
        for (const [prevId, prevInfo] of sp.prevUnitSnapshot.entries()) {
            if (!currentUnits.has(prevId) && (prevInfo.hp === null || prevInfo.hp > 0)) {
                pushHistoryEvent(sp, {
                    t,
                    frameIndex: sp.frames.length,
                    type: 'hit',
                    provenance: 'inferred',
                    side: prevInfo.side,
                    unitId: prevId,
                    zh: `${prevInfo.name} 停止上报 / 移出画面（推断）`,
                    en: `${prevInfo.name} REMOVED FROM FEED (inferred)`,
                });
            }
        }
    }

    // Explicit source-reported engagement events carry `reported` provenance.
    if (Array.isArray(state?.events)) {
        for (const ev of state.events) {
            if (!ev) continue;
            pushHistoryEvent(sp, {
                t: Number(ev.tick ?? t),
                frameIndex: sp.frames.length,
                type: String(ev.type || 'info'),
                provenance: 'reported',
                side: String(ev.side || 'Unknown'),
                unitId: Number(ev.unit_id ?? ev.entity_id ?? 0),
                zh: String(ev.zh || ev.message || ev.summary || '交战事件'),
                en: String(ev.en || ev.message || ev.summary || 'Engagement event'),
            });
        }
    }

    sp.prevUnitSnapshot = currentUnits;
    sp.prevMissileIds = currentMissiles;
}

/**
 * Record an incoming live frame into the ring buffer, handling backward tick
 * resets and eviction of expired frames/events/cursor selections.
 * @param {any} sp
 * @param {any} state
 */
export function recordHistoryFrame(sp, state) {
    if (!state) return;

    if (sp.frames.length > 0) {
        const lastTick = Number(sp.frames[sp.frames.length - 1]?.tick || 0);
        if (Number(state.tick || 0) + 0.05 < lastTick) {
            resetHistoryModel(sp);
        }
    }

    extractHistoryEvents(sp, state);
    sp.frames.push(state);
    if (sp.frames.length > MAX_REPLAY_FRAMES) {
        sp.frames.shift();
        sp.events = sp.events.filter((ev) => ev.frameIndex > 0);
        for (const ev of sp.events) {
            ev.frameIndex -= 1;
        }
        sp.lastRenderedLogKey = '';
        sp.lastRenderedMarkerKey = '';
        if (sp.scrubbing && sp.replayIndex === 0) {
            // A selected frame that was evicted must not silently point elsewhere.
            sp.scrubbing = false;
        } else if (sp.replayIndex > 0) {
            sp.replayIndex -= 1;
        }
    }

    if (!sp.scrubbing) sp.replayIndex = sp.frames.length - 1;
}

/**
 * Move the local preview cursor without mutating live simulation state.
 * @param {any} sp
 * @param {number} index
 * @returns {boolean}
 */
export function selectHistoryIndex(sp, index) {
    if (sp.frames.length === 0) return false;
    const clamped = Math.max(0, Math.min(sp.frames.length - 1, Math.round(index)));
    sp.replayIndex = clamped;
    sp.scrubbing = clamped < sp.frames.length - 1;
    return true;
}

/**
 * Return local preview cursor to the latest live frame.
 * @param {any} sp
 * @returns {boolean}
 */
export function snapHistoryToLive(sp) {
    sp.scrubbing = false;
    if (sp.frames.length === 0) return false;
    return selectHistoryIndex(sp, sp.frames.length - 1);
}

/**
 * Return the active preview frame and current live frame separately so UI
 * chrome keeps source time and preview cursor distinct (ADR D5).
 * @param {any} sp
 * @param {any} [liveFrameOverride]
 */
export function getHistoryPresentationFrames(sp, liveFrameOverride = null) {
    const liveFrame = liveFrameOverride ?? (sp.frames.length > 0 ? sp.frames[sp.frames.length - 1] : null);
    const previewFrame = (sp.scrubbing && sp.replayIndex >= 0 && sp.replayIndex < sp.frames.length)
        ? sp.frames[sp.replayIndex]
        : liveFrame;
    return { liveFrame, previewFrame };
}
