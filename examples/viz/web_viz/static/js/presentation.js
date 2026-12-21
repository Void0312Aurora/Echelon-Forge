// @ts-check
// Availability- and provenance-aware presentation normalizers (S2).
// Distinguishes known 0 / false / empty values from unavailable or unsupported
// source fields without fabricating default telemetry.

import { isStowedInventoryUnit } from './selectors.js';

export const UNAVAILABLE_TEXT = '—';

/**
 * Parse a numeric field preserving finite zero and treating null/undefined/NaN
 * as unavailable (`null`).
 * @param {any} value
 * @returns {number | null}
 */
export function finiteNumberOrNull(value) {
    if (value === null || value === undefined || value === '') return null;
    const num = Number(value);
    return Number.isFinite(num) ? num : null;
}

/**
 * Parse a boolean telemetry flag preserving explicit `false` and treating
 * absent/non-boolean values as unavailable (`null`).
 * @param {any} value
 * @returns {boolean | null}
 */
export function explicitBoolOrNull(value) {
    if (typeof value === 'boolean') return value;
    return null;
}

/**
 * Format a numeric value with explicit availability handling.
 * @param {any} value
 * @param {{ decimals?: number, suffix?: string, unavailable?: string }} [options]
 * @returns {string}
 */
export function formatAvailableNumber(value, options = {}) {
    const num = finiteNumberOrNull(value);
    if (num === null) return options.unavailable ?? UNAVAILABLE_TEXT;
    const decimals = Number.isInteger(options.decimals) ? options.decimals : 1;
    const suffix = options.suffix ? String(options.suffix) : '';
    return `${num.toFixed(decimals)}${suffix}`;
}

/**
 * Normalize a selected unit or projected contact for observer telemetry panels
 * without manufacturing speed, altitude, health, or EW clear states when absent.
 * @param {any} uData
 * @param {{ isObservedContact?: boolean, capabilities?: any }} [options]
 */
export function normalizeUnitSummary(uData, options = {}) {
    const isObservedContact = Boolean(options.isObservedContact || uData?.isObservedContact);
    const telemetryCaps = options.capabilities?.telemetry || null;
    const ewSupported = telemetryCaps ? telemetryCaps.ew !== false : true;
    const healthSupported = telemetryCaps ? telemetryCaps.health !== false : true;

    const nameText = String(uData?.name || uData?.id || UNAVAILABLE_TEXT);
    const alt = finiteNumberOrNull(uData?.z);
    const gs = finiteNumberOrNull(uData?.speed);
    const rawIas = finiteNumberOrNull(uData?.ias);
    const ias = rawIas !== null ? rawIas : (isObservedContact ? null : gs);
    const hdg = finiteNumberOrNull(uData?.heading);
    const pitch = isObservedContact ? null : finiteNumberOrNull(uData?.pitch);
    const roll = isObservedContact ? null : finiteNumberOrNull(uData?.roll);
    const hp = (!isObservedContact && healthSupported) ? finiteNumberOrNull(uData?.hp) : null;
    const rawAmmo = isObservedContact ? null : finiteNumberOrNull(uData?.ammo);
    const ammo = rawAmmo !== null && rawAmmo >= 0 ? rawAmmo : null;
    const ecm = (!isObservedContact && ewSupported) ? explicitBoolOrNull(uData?.jammer_active) : null;
    const rwr = (!isObservedContact && ewSupported) ? explicitBoolOrNull(uData?.rwr_active) : null;
    const rawChaff = (!isObservedContact && ewSupported) ? finiteNumberOrNull(uData?.chaff) : null;
    const chaff = rawChaff !== null && rawChaff >= 0 ? rawChaff : null;

    const altText = alt !== null ? `${alt.toFixed(0)} m` : UNAVAILABLE_TEXT;
    let spdText = UNAVAILABLE_TEXT;
    if (ias !== null && gs !== null) {
        spdText = `${ias.toFixed(1)} / ${gs.toFixed(1)} m/s`;
    } else if (gs !== null) {
        spdText = `${gs.toFixed(1)} m/s`;
    } else if (ias !== null) {
        spdText = `${ias.toFixed(1)} m/s`;
    }

    const hdgText = hdg !== null
        ? `${String(Math.round(((hdg % 360) + 360) % 360)).padStart(3, '0')}°`
        : UNAVAILABLE_TEXT;
    const pitchText = pitch !== null ? pitch.toFixed(1) : UNAVAILABLE_TEXT;
    const rollText = roll !== null ? roll.toFixed(1) : UNAVAILABLE_TEXT;

    const hpText = hp !== null ? `${Math.round(hp)}%` : UNAVAILABLE_TEXT;
    const ammoText = ammo !== null ? `${Math.round(ammo)}` : UNAVAILABLE_TEXT;
    const combatText = (hp === null && ammo === null)
        ? UNAVAILABLE_TEXT
        : `${hpText} / ${ammoText}`;

    let ewText = UNAVAILABLE_TEXT;
    if (ecm !== null || rwr !== null || chaff !== null) {
        const ecmText = ecm === null ? UNAVAILABLE_TEXT : (ecm ? 'ECM' : 'OFF');
        const rwrText = rwr === null ? UNAVAILABLE_TEXT : (rwr ? 'WARN' : 'CLR');
        const chfSuffix = chaff !== null ? ` · C${Math.round(chaff)}` : '';
        ewText = `${ecmText} · ${rwrText}${chfSuffix}`;
    }

    const hudSpd = gs !== null ? `${gs.toFixed(1)} m/s` : UNAVAILABLE_TEXT;
    const hudMetricsText = `HDG ${hdgText} · SPD ${hudSpd} · ALT ${altText}`;

    return {
        nameText,
        isObservedContact,
        availability: {
            altitude: alt !== null,
            speed: gs !== null || ias !== null,
            heading: hdg !== null,
            attitude: pitch !== null || roll !== null,
            health: hp !== null,
            ammo: ammo !== null,
            ew: ecm !== null || rwr !== null || chaff !== null,
        },
        values: { alt, ias, gs, hdg, pitch, roll, hp, ammo, ecm, rwr, chaff },
        altText,
        spdText,
        hdgText,
        pitchText,
        rollText,
        combatText,
        ewText,
        hudMetricsText,
    };
}

/**
 * Summarize global force counts while keeping missing health explicit instead
 * of silently treating omitted `hp` as alive (e.g., `hp ?? 100`).
 * @param {any} frame
 */
export function summarizeForceBalance(frame) {
    const units = Array.isArray(frame?.units) ? frame.units : [];
    let blueAlive = 0;
    let redAlive = 0;
    let blueUnknownHp = 0;
    let redUnknownHp = 0;
    let mslCount = 0;

    for (const u of units) {
        if (!u || isStowedInventoryUnit(u)) continue;
        if (String(u.type || '') === 'Missile') {
            mslCount += 1;
            continue;
        }
        const side = String(u.side || '');
        const hp = finiteNumberOrNull(u.hp);
        if (hp === null) {
            if (side === 'Blue') blueUnknownHp += 1;
            else if (side === 'Red') redUnknownHp += 1;
            continue;
        }
        if (hp <= 0) continue;
        if (side === 'Blue') blueAlive += 1;
        else if (side === 'Red') redAlive += 1;
    }

    const healthAvailable = (blueUnknownHp === 0 && redUnknownHp === 0);
    return {
        blueAlive,
        redAlive,
        blueUnknownHp,
        redUnknownHp,
        mslCount,
        healthAvailable,
    };
}
