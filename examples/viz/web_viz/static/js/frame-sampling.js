// @ts-check
// Shared data-only frame ingestion and visual motion sampling (S3).
// Decouples 2D/3D interpolation and extrapolation from Three.js / WebGL so
// map-only presentation works without creating a WebGL context and both 2D
// and 3D consumers read identical sampled unit positions.

import {
    MAX_UNIT_VISUAL_SAMPLES,
    VISUAL_EXTRAPOLATION_LIMIT_MS,
    VISUAL_INTERPOLATION_DELAY_MULT,
    VISUAL_INTERPOLATION_MAX_DELAY_MS,
    VISUAL_INTERPOLATION_MIN_DELAY_MS,
} from './config.js';
import { lerpAngleDeg } from './utils.js';

const BLENDABLE_NUMERIC_FIELDS = [
    'x', 'y', 'z', 'pitch', 'roll', 'speed', 'ias', 'throttle', 'hp', 'max_hp',
];

export const STATE_FRAME_CONTRACT_VERSION = 'examples.viz.state_frame.v2';
export const SUPPORTED_STATE_FRAME_VERSIONS = Object.freeze([
    'examples.viz.state_frame.v2',
    'examples.viz.state_frame.v1',
]);

/**
 * Check whether an incoming state_update contract_version is supported
 * (v2 nullable telemetry + legacy v1 compatibility).
 * @param {any} version
 */
export function isSupportedStateFrameVersion(version) {
    return version === undefined || SUPPORTED_STATE_FRAME_VERSIONS.includes(String(version));
}

/**
 * Normalize a source/session identity token and detect session replacement
 * without triggering spurious resets on legacy unkeyed frames or same-session updates.
 * @param {string|number|null|undefined} currentSessionId
 * @param {string|number|null|undefined} incomingSessionId
 * @returns {{ sessionChanged: boolean, nextSessionId: string|null }}
 */
export function reconcileSourceSession(currentSessionId, incomingSessionId) {
    const current = (currentSessionId === null || currentSessionId === undefined || currentSessionId === '')
        ? null : String(currentSessionId);
    const incoming = (incomingSessionId === null || incomingSessionId === undefined || incomingSessionId === '')
        ? null : String(incomingSessionId);
    if (incoming === null) {
        return { sessionChanged: false, nextSessionId: current };
    }
    if (current !== null && incoming !== current) {
        return { sessionChanged: true, nextSessionId: incoming };
    }
    return { sessionChanged: false, nextSessionId: incoming };
}

/**
 * Linearly blend two sequential unit state samples while respecting missing
 * numeric fields (missing values stay absent rather than coercing to 0).
 * @param {any} aData
 * @param {any} bData
 * @param {number} alpha
 */
export function blendUnitData(aData, bData, alpha) {
    const t = Math.max(0.0, Math.min(1.0, Number(alpha) || 0.0));
    const out = { ...bData };
    for (const key of BLENDABLE_NUMERIC_FIELDS) {
        const rawA = aData?.[key];
        const rawB = bData?.[key];
        if (rawA === null || rawA === undefined || rawB === null || rawB === undefined) {
            continue;
        }
        const av = Number(rawA);
        const bv = Number(rawB);
        if (Number.isFinite(av) && Number.isFinite(bv)) {
            out[key] = av + (bv - av) * t;
        }
    }
    if (aData?.heading !== null && aData?.heading !== undefined
        && bData?.heading !== null && bData?.heading !== undefined) {
        const ah = Number(aData.heading);
        const bh = Number(bData.heading);
        if (Number.isFinite(ah) && Number.isFinite(bh)) {
            out.heading = lerpAngleDeg(ah, bh, t);
        }
    }
    return out;
}

/**
 * Bounded dead-reckoning extrapolation between frame arrivals.
 * @param {any} prevData
 * @param {any} latestData
 * @param {number} dtSeconds
 */
export function extrapolateUnitData(prevData, latestData, dtSeconds) {
    const dt = Math.max(0.0, Number(dtSeconds) || 0.0);
    const out = { ...latestData };
    const speed = latestData?.speed === null || latestData?.speed === undefined
        ? NaN : Number(latestData.speed);
    const heading = latestData?.heading === null || latestData?.heading === undefined
        ? NaN : Number(latestData.heading);
    if (Number.isFinite(speed) && Number.isFinite(heading) && speed > 0.0) {
        const rad = (90.0 - heading) * Math.PI / 180.0;
        out.x = Number(latestData.x || 0) + Math.cos(rad) * speed * dt;
        out.y = Number(latestData.y || 0) + Math.sin(rad) * speed * dt;
    } else if (prevData && Number.isFinite(Number(prevData.x)) && Number.isFinite(Number(prevData.y))) {
        const latestAt = Number(latestData?.sampleAt);
        const prevAt = Number(prevData?.sampleAt);
        const sampleDt = latestAt - prevAt;
        if (Number.isFinite(sampleDt) && sampleDt > 1.0) {
            const gain = (dt * 1000.0) / sampleDt;
            out.x = Number(latestData.x || 0) + (Number(latestData.x || 0) - Number(prevData.x || 0)) * gain;
            out.y = Number(latestData.y || 0) + (Number(latestData.y || 0) - Number(prevData.y || 0)) * gain;
            if (latestData?.z !== null && latestData?.z !== undefined
                && prevData?.z !== null && prevData?.z !== undefined) {
                out.z = Number(latestData.z) + (Number(latestData.z) - Number(prevData.z)) * gain;
            }
        }
    }
    return out;
}

/**
 * Append a timed unit sample to a pure data-only sample record.
 * @param {any} record
 * @param {any} uData
 * @param {number} sampleAtMs
 * @param {{ running?: boolean, paused?: boolean }} [controlState]
 */
export function pushUnitVisualSample(record, uData, sampleAtMs, controlState = {}) {
    const sample = {
        ...uData,
        sampleAt: Number(sampleAtMs),
    };
    record.data = uData;
    if (!Array.isArray(record.visualSamples)) record.visualSamples = [];
    const samples = record.visualSamples;
    const last = samples.length > 0 ? samples[samples.length - 1] : null;
    if (!last || sample.sampleAt >= last.sampleAt) {
        samples.push(sample);
    } else {
        samples.splice(0, samples.length, sample);
    }
    if (samples.length > MAX_UNIT_VISUAL_SAMPLES) {
        samples.splice(0, samples.length - MAX_UNIT_VISUAL_SAMPLES);
    }
    if (record.isNew || !controlState?.running || controlState?.paused) {
        record.renderData = { ...sample };
    } else if (!record.renderData) {
        record.renderData = { ...sample };
    }
    return sample;
}

/**
 * Sample a pure unit motion record at `nowMs`.
 * @param {any} record
 * @param {number} nowMs
 * @param {{ running?: boolean, paused?: boolean }} controlState
 * @param {number} smoothedFrameIntervalMs
 */
export function sampleUnitMotion(record, nowMs, controlState, smoothedFrameIntervalMs) {
    const samples = Array.isArray(record?.visualSamples) ? record.visualSamples : [];
    if (samples.length === 0) return record?.data || null;
    if (!controlState?.running || controlState?.paused || samples.length === 1) {
        return { ...samples[samples.length - 1] };
    }

    const intervalMs = Number.isFinite(Number(smoothedFrameIntervalMs))
        ? Number(smoothedFrameIntervalMs) : (1000.0 / 30.0);
    const delayMs = Math.max(
        VISUAL_INTERPOLATION_MIN_DELAY_MS,
        Math.min(VISUAL_INTERPOLATION_MAX_DELAY_MS, intervalMs * VISUAL_INTERPOLATION_DELAY_MULT)
    );
    const renderAt = Number(nowMs) - delayMs;
    let before = samples[0];
    let after = samples[samples.length - 1];
    for (let i = 1; i < samples.length; i++) {
        if (samples[i].sampleAt >= renderAt) {
            before = samples[i - 1];
            after = samples[i];
            break;
        }
    }

    if (renderAt <= samples[0].sampleAt) return { ...samples[0] };
    if (renderAt <= after.sampleAt && after.sampleAt > before.sampleAt) {
        return blendUnitData(before, after, (renderAt - before.sampleAt) / (after.sampleAt - before.sampleAt));
    }

    const latest = samples[samples.length - 1];
    const prev = samples.length >= 2 ? samples[samples.length - 2] : null;
    const extraMs = Math.min(VISUAL_EXTRAPOLATION_LIMIT_MS, Math.max(0.0, renderAt - latest.sampleAt));
    return extrapolateUnitData(prev, latest, extraMs / 1000.0);
}

/**
 * Ingest a full state frame into a pure data-only Map<number, record>,
 * removing units absent from the frame and isolating cached samples across
 * source/session replacements even when numeric unit IDs are reused (ADR D4).
 * Works without Three.js or WebGL.
 * @param {Map<number, any>} sampleMap
 * @param {any[]} units
 * @param {number} sampleAtMs
 * @param {{ running?: boolean, paused?: boolean, sessionId?: string|number|null }} [controlState]
 * @param {{ sourceKey?: string|number|null, reset?: boolean }} [options]
 */
export function ingestFrameSamples(sampleMap, units, sampleAtMs, controlState = {}, options = {}) {
    const rawSourceKey = options?.sourceKey !== undefined ? options.sourceKey : controlState?.sessionId;
    const sourceKey = (rawSourceKey === null || rawSourceKey === undefined || rawSourceKey === '')
        ? null : String(rawSourceKey);
    if (options?.reset) {
        sampleMap.clear();
    } else if (sourceKey !== null) {
        for (const existing of sampleMap.values()) {
            if (existing?.sourceKey !== null && existing?.sourceKey !== undefined && existing.sourceKey !== sourceKey) {
                sampleMap.clear();
                break;
            }
        }
    }

    const activeIds = new Set();
    const list = Array.isArray(units) ? units : [];
    for (const uData of list) {
        if (!uData) continue;
        const id = Number(uData.id);
        activeIds.add(id);
        let record = sampleMap.get(id);
        if (!record) {
            record = {
                id,
                sourceKey,
                isNew: true,
                data: uData,
                visualSamples: [],
                renderData: { ...uData },
            };
            sampleMap.set(id, record);
        } else if (sourceKey !== null && (record.sourceKey === null || record.sourceKey === undefined)) {
            record.sourceKey = sourceKey;
        }
        pushUnitVisualSample(record, uData, sampleAtMs, controlState);
        record.isNew = false;
    }
    for (const id of Array.from(sampleMap.keys())) {
        if (!activeIds.has(id)) {
            sampleMap.delete(id);
        }
    }
    return activeIds;
}

/**
 * Advance `renderData` for every unit in the shared pure sample store.
 * Both 2D map smoothing and 3D scene rendering consume the resulting samples.
 * @param {Map<number, any>} sampleMap
 * @param {number} nowMs
 * @param {{ running?: boolean, paused?: boolean }} controlState
 * @param {number} smoothedFrameIntervalMs
 */
export function sampleAllUnitMotions(sampleMap, nowMs, controlState, smoothedFrameIntervalMs) {
    let updated = 0;
    sampleMap.forEach((record) => {
        const next = sampleUnitMotion(record, nowMs, controlState, smoothedFrameIntervalMs);
        if (next) {
            record.renderData = next;
            updated += 1;
        }
    });
    return updated;
}
