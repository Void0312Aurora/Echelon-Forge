// @ts-check
// Phase 1 Spectator UX: client-side replay ring buffer, timeline scrubber with
// clickable combat event ticks, live force-balance strip, God/Blue/Red Fog-of-War
// perspective switcher, and clickable combat log. Display-only: never mutates
// backend simulation state.

import { dom } from './dom.js';
import { vizState } from './store.js';
import { i18n } from './i18n.js';
import { isStowedInventoryUnit } from './ui-shell.js';
import { requestTacticalDraw } from './tactical-map.js';

const MAX_REPLAY_FRAMES = 1800;
const MAX_COMBAT_EVENTS = 250;

/**
 * Restrict track display to records with explicit viewer-side ownership.
 * Missing ownership must not be treated as shared visibility.
 * @param {any} track
 * @returns {boolean}
 */
export function isTrackVisibleInPerspective(track) {
    const mode = vizState.spectator.perspective;
    if (mode === 'GOD') return true;
    const viewerSide = mode === 'BLUE' ? 'Blue' : mode === 'RED' ? 'Red' : null;
    return viewerSide !== null && track?.observer_side === viewerSide;
}

/**
 * Determine whether a unit is visible under the active FoW perspective.
 * @param {any} unit
 * @param {any} state
 * @returns {{ visible: boolean, truth: boolean, track: any }}
 */
export function getUnitPerspectiveVisibility(unit, state) {
    const mode = vizState.spectator.perspective;
    if (mode === 'GOD') {
        return { visible: true, truth: true, track: null };
    }
    if (!unit || (mode !== 'BLUE' && mode !== 'RED')) {
        return { visible: false, truth: false, track: null };
    }
    const viewerSide = mode === 'BLUE' ? 'Blue' : 'Red';
    if (String(unit.side || '') === viewerSide) {
        return { visible: true, truth: true, track: null };
    }
    const tracks = Array.isArray(state?.tactical?.tracks) ? state.tactical.tracks : [];
    const uid = Number(unit.id);
    const matched = tracks.find((tr) => (
        isTrackVisibleInPerspective(tr)
        && Number(tr?.target_id ?? tr?.entity_id ?? -1) === uid
    ));
    if (matched) {
        return { visible: true, truth: false, track: matched };
    }
    return { visible: false, truth: false, track: null };
}

function formatClock(sec) {
    const safe = Math.max(0, Number(sec) || 0);
    const m = Math.floor(safe / 60);
    const s = (safe % 60).toFixed(1).padStart(4, '0');
    return `${String(m).padStart(2, '0')}:${s}`;
}

export function resetSpectatorState() {
    const sp = vizState.spectator;
    sp.frames = [];
    sp.events = [];
    sp.scrubbing = false;
    sp.replayIndex = -1;
    sp.prevUnitSnapshot = new Map();
    sp.prevMissileIds = new Set();
    sp.lastRenderedLogKey = '';
    sp.lastRenderedMarkerKey = '';
    renderSpectatorUI(null);
}

/**
 * Derive combat events from frame deltas (launches, damage hits, kills, missile end)
 * plus any explicit `state.events` emitted by the backend.
 * @param {any} state
 */
function extractCombatEvents(state) {
    const sp = vizState.spectator;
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
                pushEvent({
                    t,
                    frameIndex: sp.frames.length,
                    type: 'launch',
                    side: String(u.side || 'Unknown'),
                    unitId: Number(u.attacker_id || id),
                    zh: `${shooterName} 发射 ${u.name || `导弹#${id}`} → ${targetName}`,
                    en: `${shooterName} launched ${u.name || `MSL #${id}`} -> ${targetName}`,
                });
            }
        } else {
            const hp = Number(u.hp ?? 100);
            const maxHp = Math.max(1, Number(u.max_hp ?? 100));
            currentUnits.set(id, { name: String(u.name || id), side: String(u.side || 'Unknown'), hp, maxHp });
            const prev = sp.prevUnitSnapshot.get(id);
            if (prev) {
                if (prev.hp > 0 && hp <= 0) {
                    pushEvent({
                        t,
                        frameIndex: sp.frames.length,
                        type: 'hit',
                        side: String(u.side || 'Unknown'),
                        unitId: id,
                        zh: `${u.name || id} 被击毁（HP 归零）`,
                        en: `${u.name || id} DESTROYED (HP 0%)`,
                    });
                } else if (prev.hp - hp >= 1.0) {
                    const pct = Math.round((hp / maxHp) * 100);
                    pushEvent({
                        t,
                        frameIndex: sp.frames.length,
                        type: 'hit',
                        side: String(u.side || 'Unknown'),
                        unitId: id,
                        zh: `${u.name || id} 受损（剩余 HP ${pct}%）`,
                        en: `${u.name || id} DAMAGED (HP ${pct}%)`,
                    });
                }
            }
        }
    }

    // Detect vanished units (destroyed & removed from active list)
    if (sp.frames.length > 0) {
        for (const [prevId, prevInfo] of sp.prevUnitSnapshot.entries()) {
            if (!currentUnits.has(prevId) && prevInfo.hp > 0) {
                pushEvent({
                    t,
                    frameIndex: sp.frames.length,
                    type: 'hit',
                    side: prevInfo.side,
                    unitId: prevId,
                    zh: `${prevInfo.name} 退出战场 / 被击毁`,
                    en: `${prevInfo.name} LOST / DESTROYED`,
                });
            }
        }
    }

    // Also ingest explicit backend engagement events if provided
    if (Array.isArray(state?.events)) {
        for (const ev of state.events) {
            if (!ev) continue;
            pushEvent({
                t: Number(ev.tick ?? t),
                frameIndex: sp.frames.length,
                type: String(ev.type || 'info'),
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

function pushEvent(ev) {
    const sp = vizState.spectator;
    sp.events.push(ev);
    if (sp.events.length > MAX_COMBAT_EVENTS) {
        sp.events.shift();
    }
    sp.lastRenderedLogKey = '';
    sp.lastRenderedMarkerKey = '';
}

/**
 * Record an incoming live `state_update` frame into the replay ring buffer.
 * @param {any} state
 */
export function recordSpectatorFrame(state) {
    const sp = vizState.spectator;
    if (!state) return;

    // Reset ring buffer automatically if simTime jumped backwards (e.g. reload/reset)
    if (sp.frames.length > 0) {
        const lastTick = Number(sp.frames[sp.frames.length - 1]?.tick || 0);
        if (Number(state.tick || 0) + 0.05 < lastTick) {
            resetSpectatorState();
        }
    }

    extractCombatEvents(state);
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
            // A selected frame that no longer exists must not silently change.
            sp.scrubbing = false;
        } else if (sp.replayIndex > 0) {
            sp.replayIndex -= 1;
        }
    }

    if (!sp.scrubbing) sp.replayIndex = sp.frames.length - 1;
    renderSpectatorUI(state);
}

export function jumpToReplayIndex(index) {
    const sp = vizState.spectator;
    if (sp.frames.length === 0) return;
    const clamped = Math.max(0, Math.min(sp.frames.length - 1, Math.round(index)));
    sp.replayIndex = clamped;
    sp.scrubbing = clamped < sp.frames.length - 1;
    // History selection is local to the timeline and event list.
    renderSpectatorUI(sp.frames[sp.frames.length - 1]);
}

export function snapToLive() {
    const sp = vizState.spectator;
    sp.scrubbing = false;
    if (sp.frames.length > 0) {
        jumpToReplayIndex(sp.frames.length - 1);
    }
}

export function renderSpectatorUI(liveFrame) {
    const sp = vizState.spectator;
    const previewFrame = sp.scrubbing ? sp.frames[sp.replayIndex] : liveFrame;
    renderForceBalance(liveFrame);
    renderTimelineChrome(previewFrame);
    renderCombatLog(previewFrame);
}

function renderForceBalance(frame) {
    const units = Array.isArray(frame?.units) ? frame.units : [];
    let blueAlive = 0;
    let redAlive = 0;
    let mslCount = 0;
    for (const u of units) {
        if (!u || isStowedInventoryUnit(u)) continue;
        if (String(u.type || '') === 'Missile') {
            mslCount += 1;
            continue;
        }
        const hp = Number(u.hp ?? 100);
        if (hp <= 0) continue;
        if (String(u.side || '') === 'Blue') blueAlive += 1;
        else if (String(u.side || '') === 'Red') redAlive += 1;
    }
    const blueLabel = i18n('ui.blueShort', 'BLUE');
    const redLabel = i18n('ui.redShort', 'RED');
    if (dom.forceBlueCount) dom.forceBlueCount.textContent = `${blueLabel} ${blueAlive}`;
    if (dom.forceRedCount) dom.forceRedCount.textContent = `${redLabel} ${redAlive}`;
    if (dom.forceMslCount) dom.forceMslCount.textContent = `MSL ${mslCount}`;
    if (dom.forceBarBlue) {
        const total = Math.max(1, blueAlive + redAlive);
        dom.forceBarBlue.style.width = `${(blueAlive / total) * 100}%`;
    }
}

function renderTimelineChrome(frame) {
    const sp = vizState.spectator;
    const total = sp.frames.length;
    const curIdx = total > 0 ? Math.max(0, Math.min(total - 1, sp.replayIndex)) : 0;
    const curTick = Number(frame?.tick || 0);
    const maxTick = total > 0 ? Number(sp.frames[total - 1]?.tick || 0) : 0;

    if (dom.timelineReadout) {
        const clock = `${formatClock(curTick)} / ${formatClock(maxTick)}`;
        dom.timelineReadout.textContent = sp.scrubbing
            ? `${i18n('ui.historyPreview', 'History log preview; other panels live')} — ${clock}`
            : clock;
    }
    const pct = total > 1 ? (curIdx / (total - 1)) * 100 : 0;
    if (dom.timelineFill) dom.timelineFill.style.width = `${pct}%`;
    if (dom.timelineThumb) dom.timelineThumb.style.left = `${pct}%`;
    if (dom.btnTimelineLive) {
        dom.btnTimelineLive.classList.toggle('is-live', !sp.scrubbing);
        dom.btnTimelineLive.textContent = sp.scrubbing
            ? i18n('ui.goLive', 'GO LIVE')
            : i18n('ui.live', 'LIVE');
    }

    const markerKey = `${total}|${vizState.uiLanguage}`;
    if (dom.timelineMarkers && sp.lastRenderedMarkerKey !== markerKey) {
        sp.lastRenderedMarkerKey = markerKey;
        dom.timelineMarkers.replaceChildren();
        const denom = Math.max(1, total - 1);
        for (const ev of sp.events) {
            const tick = document.createElement('span');
            tick.className = `timeline-ev-tick type-${ev.type}`;
            tick.style.left = `${Math.min(100, Math.max(0, (ev.frameIndex / denom) * 100))}%`;
            tick.title = `T+${ev.t.toFixed(1)}s — ${vizState.uiLanguage === 'zh' ? ev.zh : ev.en}`;
            tick.addEventListener('click', (e) => {
                e.stopPropagation();
                if (sp.events.includes(ev)) jumpToReplayIndex(ev.frameIndex);
            });
            dom.timelineMarkers.appendChild(tick);
        }
    }
}

function renderCombatLog(frame) {
    const container = dom.combatLogList;
    if (!container) return;
    const sp = vizState.spectator;
    const curTick = Number(frame?.tick ?? Infinity);
    const visible = sp.events.filter((ev) => (
        ev.t <= curTick + 0.05
        && (sp.logFilter === 'all' || ev.type === sp.logFilter)
    ));
    const key = `${visible.length}|${sp.logFilter}|${vizState.uiLanguage}|${sp.events.length}`;
    if (key === sp.lastRenderedLogKey) return;
    sp.lastRenderedLogKey = key;

    container.replaceChildren();
    if (visible.length === 0) {
        const empty = document.createElement('div');
        empty.className = 'combat-log-empty';
        empty.textContent = i18n('ui.noCombatEvents', 'No engagement events yet');
        container.appendChild(empty);
        return;
    }

    for (let i = visible.length - 1; i >= Math.max(0, visible.length - 40); i -= 1) {
        const ev = visible[i];
        const row = document.createElement('button');
        row.type = 'button';
        row.className = `combat-log-item type-${ev.type}`;
        const meta = document.createElement('span');
        meta.className = 'combat-log-meta';
        const tag = document.createElement('span');
        tag.className = 'combat-log-tag';
        tag.textContent = ev.type.toUpperCase();
        const time = document.createElement('span');
        time.textContent = `T+${ev.t.toFixed(1)}s`;
        meta.append(tag, time);
        const textEl = document.createElement('span');
        textEl.className = 'combat-log-text';
        textEl.textContent = vizState.uiLanguage === 'zh' ? ev.zh : ev.en;
        row.append(meta, textEl);
        row.addEventListener('click', () => {
            if (sp.events.includes(ev)) jumpToReplayIndex(ev.frameIndex);
        });
        container.appendChild(row);
    }
}

export function initSpectatorControls() {
    const sp = vizState.spectator;

    document.querySelectorAll('[data-fow-mode]').forEach((btn) => {
        btn.addEventListener('click', () => {
            const mode = String(btn.getAttribute('data-fow-mode') || 'GOD');
            sp.perspective = mode;
            document.querySelectorAll('[data-fow-mode]').forEach((el) => {
                el.classList.toggle('active', el === btn);
            });
            requestTacticalDraw();
        });
    });

    document.querySelectorAll('[data-combat-filter]').forEach((btn) => {
        btn.addEventListener('click', () => {
            sp.logFilter = String(btn.getAttribute('data-combat-filter') || 'all');
            document.querySelectorAll('[data-combat-filter]').forEach((el) => {
                el.classList.toggle('active', el === btn);
            });
            sp.lastRenderedLogKey = '';
            renderSpectatorUI(sp.frames[sp.frames.length - 1]);
        });
    });

    if (dom.btnTimelineBack) {
        dom.btnTimelineBack.addEventListener('click', () => {
            if (sp.frames.length > 0) jumpToReplayIndex((sp.replayIndex < 0 ? sp.frames.length - 1 : sp.replayIndex) - 5);
        });
    }
    if (dom.btnTimelineFwd) {
        dom.btnTimelineFwd.addEventListener('click', () => {
            if (sp.frames.length > 0) jumpToReplayIndex((sp.replayIndex < 0 ? sp.frames.length - 1 : sp.replayIndex) + 5);
        });
    }
    if (dom.btnTimelineLive) {
        dom.btnTimelineLive.addEventListener('click', () => snapToLive());
    }

    if (dom.timelineScrubber) {
        let dragging = false;
        const scrubTo = (clientX) => {
            if (sp.frames.length === 0) return;
            const rect = dom.timelineScrubber.getBoundingClientRect();
            const frac = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(1, rect.width)));
            jumpToReplayIndex(frac * (sp.frames.length - 1));
        };
        dom.timelineScrubber.addEventListener('pointerdown', (e) => {
            dragging = true;
            scrubTo(e.clientX);
        });
        window.addEventListener('pointermove', (e) => {
            if (dragging) scrubTo(e.clientX);
        });
        window.addEventListener('pointerup', () => {
            dragging = false;
        });
    }
}
