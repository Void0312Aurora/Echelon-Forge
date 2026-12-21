// @ts-check
// Pure presentation selectors and perspective projections (S1 / S4).
// Zero DOM, WebGL, or renderer dependencies so 2D map, 3D scene, history,
// and UI shell can share classification and projection logic without cycles.

/**
 * Return true when a unit record represents a stowed inventory item rather
 * than an active plotted platform.
 * @param {any} uData
 * @returns {boolean}
 */
export function isStowedInventoryUnit(uData) {
    if (!uData) return false;
    if (Number(uData.id) < 0) return true;
    const name = String(uData.name || '');
    return name.includes('__stowed_') || name.endsWith('_stowed_aircraft');
}

/**
 * Describe observer-facing scope semantics for the active perspective mode.
 * Global spectator is the default presentation mode, not a debugger.
 * @param {string} perspective
 */
export function selectScopeDescriptor(perspective) {
    const mode = String(perspective || 'GOD').toUpperCase();
    if (mode === 'BLUE') {
        return {
            mode: 'BLUE',
            isGlobal: false,
            viewerSide: 'Blue',
            labelEn: 'Blue Observed (Map)',
            labelZh: '蓝方观测视角（地图）',
            scopeNoteEn: 'Map displays Blue own-side facts and Blue-owned contacts; weapons layer hidden.',
            scopeNoteZh: '地图仅展示蓝方己方态势与蓝方探测目标，隐藏武器图层。',
        };
    }
    if (mode === 'RED') {
        return {
            mode: 'RED',
            isGlobal: false,
            viewerSide: 'Red',
            labelEn: 'Red Observed (Map)',
            labelZh: '红方观测视角（地图）',
            scopeNoteEn: 'Map displays Red own-side facts and Red-owned contacts; weapons layer hidden.',
            scopeNoteZh: '地图仅展示红方己方态势与红方探测目标，隐藏武器图层。',
        };
    }
    return {
        mode: 'GOD',
        isGlobal: true,
        viewerSide: null,
        labelEn: 'Global Spectator (All Units)',
        labelZh: '全局观战视角（全部单位）',
        scopeNoteEn: 'Global observer presentation of source-supplied scene state.',
        scopeNoteZh: '全局观战视角展示数据源提供的场景态势。',
    };
}

/**
 * Restrict track display to records with explicit viewer-side ownership.
 * Missing ownership fails closed outside GOD mode.
 * @param {any} track
 * @param {string} perspective
 * @returns {boolean}
 */
export function isTrackVisibleInPerspectiveForMode(track, perspective) {
    const mode = String(perspective || 'GOD').toUpperCase();
    if (mode === 'GOD') return true;
    const viewerSide = mode === 'BLUE' ? 'Blue' : mode === 'RED' ? 'Red' : null;
    return viewerSide !== null && track?.observer_side === viewerSide;
}

/**
 * Determine whether a unit is visible under the given perspective mode.
 * @param {any} unit
 * @param {any} state
 * @param {string} perspective
 * @returns {{ visible: boolean, truth: boolean, track: any }}
 */
export function getUnitPerspectiveVisibilityForMode(unit, state, perspective) {
    const mode = String(perspective || 'GOD').toUpperCase();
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
        isTrackVisibleInPerspectiveForMode(tr, mode)
        && Number(tr?.target_id ?? tr?.entity_id ?? -1) === uid
    ));
    if (matched) {
        return { visible: true, truth: false, track: matched };
    }
    return { visible: false, truth: false, track: null };
}

function finiteOrNull(value) {
    if (value === null || value === undefined || value === '') return null;
    const num = Number(value);
    return Number.isFinite(num) ? num : null;
}

/**
 * Project a unit into a presentation object aligned for fit, draw, pick,
 * label, and detail views. In observed-contact mode (`!truth`), coordinates
 * and details come from the contact report rather than truth fields.
 * @param {any} unit
 * @param {any} state
 * @param {string} perspective
 */
export function projectUnitForPerspective(unit, state, perspective) {
    const vis = getUnitPerspectiveVisibilityForMode(unit, state, perspective);
    if (!vis.visible) {
        return null;
    }
    if (vis.truth) {
        return {
            id: unit.id,
            name: String(unit.name || unit.id),
            side: String(unit.side || 'Unknown'),
            type: String(unit.type || ''),
            platform_type: unit.platform_type ?? null,
            service_profile: unit.service_profile ?? null,
            x: finiteOrNull(unit.x) ?? 0,
            y: finiteOrNull(unit.y) ?? 0,
            z: finiteOrNull(unit.z),
            heading: finiteOrNull(unit.heading),
            pitch: finiteOrNull(unit.pitch),
            roll: finiteOrNull(unit.roll),
            speed: finiteOrNull(unit.speed),
            ias: finiteOrNull(unit.ias),
            hp: finiteOrNull(unit.hp),
            max_hp: finiteOrNull(unit.max_hp),
            ammo: finiteOrNull(unit.ammo),
            chaff: finiteOrNull(unit.chaff),
            jammer_active: typeof unit.jammer_active === 'boolean' ? unit.jammer_active : null,
            rwr_active: typeof unit.rwr_active === 'boolean' ? unit.rwr_active : null,
            visible: true,
            truth: true,
            isObservedContact: false,
            track: null,
        };
    }

    const tr = vis.track || {};
    const contactX = finiteOrNull(tr.x1) ?? finiteOrNull(tr.x) ?? 0;
    const contactY = finiteOrNull(tr.y1) ?? finiteOrNull(tr.y) ?? 0;
    const contactZ = finiteOrNull(tr.z1) ?? finiteOrNull(tr.z);
    const contactLabel = String(
        tr.label
        || tr.track_label
        || `TRK-${tr.track_id ?? tr.target_id ?? tr.entity_id ?? unit.id}`
    );
    return {
        id: unit.id,
        name: contactLabel,
        side: String(tr.side || tr.affiliation || 'Unknown'),
        type: String(tr.type || tr.classification || 'Unknown'),
        platform_type: tr.platform_type ?? null,
        service_profile: tr.service_profile ?? null,
        x: contactX,
        y: contactY,
        z: contactZ,
        heading: finiteOrNull(tr.heading),
        pitch: null,
        roll: null,
        speed: finiteOrNull(tr.speed),
        ias: null,
        hp: null,
        max_hp: null,
        ammo: null,
        chaff: null,
        jammer_active: null,
        rwr_active: null,
        visible: true,
        truth: false,
        isObservedContact: true,
        track: tr,
    };
}

/**
 * Resolve focused unit selection across state updates and resets without
 * silently rebinding to a hidden or unrelated entity (including across
 * source/session replacements with reused numeric IDs).
 * @param {any} currentFocusedId
 * @param {any[]} units
 * @param {{ preferredFocusName?: string, perspective?: string, state?: any, sourceChanged?: boolean }} [options]
 */
export function resolveSelectionAfterUpdate(currentFocusedId, units, options = {}) {
    const list = Array.isArray(units) ? units.filter(Boolean) : [];
    if (list.length === 0) return null;

    const perspective = String(options.perspective || 'GOD').toUpperCase();
    const state = options.state || null;
    const isSelectable = (u) => (
        perspective === 'GOD'
        || !state
        || getUnitPerspectiveVisibilityForMode(u, state, perspective).visible
    );

    if (!options.sourceChanged && currentFocusedId !== null && currentFocusedId !== undefined) {
        const current = list.find((u) => Number(u.id) === Number(currentFocusedId));
        if (current && isSelectable(current)) {
            return current;
        }
    }

    const preferredName = String(options.preferredFocusName || '').trim().toLowerCase();
    if (preferredName) {
        const preferred = list.find(
            (u) => String(u.name || '').trim().toLowerCase() === preferredName && isSelectable(u)
        );
        if (preferred) return preferred;
    }

    const firstActive = list.find((u) => !isStowedInventoryUnit(u) && isSelectable(u));
    if (firstActive) return firstActive;

    return list.find((u) => isSelectable(u)) || null;
}
