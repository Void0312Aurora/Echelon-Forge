// @ts-check
// Spectator UI chrome controller: delegates pure perspective selectors (S1/S4),
// availability-aware force summaries (S2), and ring-buffer / provenance-tagged
// event derivation (S5) to pure modules with zero renderer coupling.

import { dom } from './dom.js';
import { vizState } from './store.js';
import { i18n } from './i18n.js';
import {
    getUnitPerspectiveVisibilityForMode,
    isTrackVisibleInPerspectiveForMode,
    selectScopeDescriptor,
} from './selectors.js';
import { summarizeForceBalance } from './presentation.js';
import {
    getHistoryPresentationFrames,
    recordHistoryFrame,
    resetHistoryModel,
    selectHistoryIndex,
    snapHistoryToLive,
} from './history-model.js';
import { requestTacticalDraw } from './tactical-map.js';

/**
 * Restrict track display to records with explicit viewer-side ownership.
 * Missing ownership must not be treated as shared visibility.
 * @param {any} track
 * @returns {boolean}
 */
export function isTrackVisibleInPerspective(track) {
    return isTrackVisibleInPerspectiveForMode(track, vizState.spectator.perspective);
}

/**
 * Determine whether a unit is visible under the active FoW perspective.
 * @param {any} unit
 * @param {any} state
 * @returns {{ visible: boolean, truth: boolean, track: any }}
 */
export function getUnitPerspectiveVisibility(unit, state) {
    return getUnitPerspectiveVisibilityForMode(unit, state, vizState.spectator.perspective);
}

function formatClock(sec) {
    const safe = Math.max(0, Number(sec) || 0);
    const m = Math.floor(safe / 60);
    const s = (safe % 60).toFixed(1).padStart(4, '0');
    return `${String(m).padStart(2, '0')}:${s}`;
}

export function resetSpectatorState() {
    resetHistoryModel(vizState.spectator);
    renderSpectatorUI(null);
}

/**
 * Record an incoming live `state_update` frame into the local history ring buffer.
 * @param {any} state
 */
export function recordSpectatorFrame(state) {
    if (!state) return;
    recordHistoryFrame(vizState.spectator, state);
    renderSpectatorUI(state);
}

export function jumpToReplayIndex(index) {
    const sp = vizState.spectator;
    if (!selectHistoryIndex(sp, index)) return;
    // History selection is local to the timeline and event list.
    renderSpectatorUI(sp.frames[sp.frames.length - 1]);
}

export function snapToLive() {
    const sp = vizState.spectator;
    if (!snapHistoryToLive(sp)) return;
    renderSpectatorUI(sp.frames[sp.frames.length - 1]);
}

export function renderSpectatorUI(liveFrame) {
    const sp = vizState.spectator;
    const { liveFrame: currentLive, previewFrame } = getHistoryPresentationFrames(sp, liveFrame);
    renderForceBalance(currentLive);
    renderTimelineChrome(previewFrame);
    renderCombatLog(previewFrame);
}

function renderForceBalance(frame) {
    const summary = summarizeForceBalance(frame);
    const blueLabel = i18n('ui.blueShort', 'BLUE');
    const redLabel = i18n('ui.redShort', 'RED');
    const blueSuffix = summary.blueUnknownHp > 0 ? ` (+${summary.blueUnknownHp} HP —)` : '';
    const redSuffix = summary.redUnknownHp > 0 ? ` (+${summary.redUnknownHp} HP —)` : '';
    if (dom.forceBlueCount) dom.forceBlueCount.textContent = `${blueLabel} ${summary.blueAlive}${blueSuffix}`;
    if (dom.forceRedCount) dom.forceRedCount.textContent = `${redLabel} ${summary.redAlive}${redSuffix}`;
    if (dom.forceMslCount) dom.forceMslCount.textContent = `MSL ${summary.mslCount}`;
    if (dom.forceBarBlue) {
        const blueWeight = summary.blueAlive + summary.blueUnknownHp;
        const redWeight = summary.redAlive + summary.redUnknownHp;
        const total = Math.max(1, blueWeight + redWeight);
        dom.forceBarBlue.style.width = `${(blueWeight / total) * 100}%`;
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
            if (ev.provenance) tick.dataset.provenance = String(ev.provenance);
            tick.style.left = `${Math.min(100, Math.max(0, (ev.frameIndex / denom) * 100))}%`;
            const originTag = ev.provenance === 'inferred' ? ' [inferred]' : '';
            tick.title = `T+${ev.t.toFixed(1)}s${originTag} — ${vizState.uiLanguage === 'zh' ? ev.zh : ev.en}`;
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
        if (ev.provenance) row.dataset.provenance = String(ev.provenance);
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

function syncScopeButtonMetadata() {
    document.querySelectorAll('[data-fow-mode]').forEach((btn) => {
        const mode = String(btn.getAttribute('data-fow-mode') || 'GOD');
        const desc = selectScopeDescriptor(mode);
        const isZh = vizState.uiLanguage === 'zh';
        btn.title = `${isZh ? desc.labelZh : desc.labelEn} — ${isZh ? desc.scopeNoteZh : desc.scopeNoteEn}`;
        btn.setAttribute('aria-label', isZh ? desc.labelZh : desc.labelEn);
    });
}

export function initSpectatorControls() {
    const sp = vizState.spectator;
    syncScopeButtonMetadata();

    document.querySelectorAll('[data-fow-mode]').forEach((btn) => {
        btn.addEventListener('click', () => {
            const mode = String(btn.getAttribute('data-fow-mode') || 'GOD');
            sp.perspective = mode;
            document.querySelectorAll('[data-fow-mode]').forEach((el) => {
                el.classList.toggle('active', el === btn);
            });
            syncScopeButtonMetadata();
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
