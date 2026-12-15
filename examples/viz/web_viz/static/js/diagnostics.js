// @ts-check
// Optional developer diagnostics attachment (S6).
// Ordinary spectator presentation operates without exposing mutable runtime
// internals on `window.vizDebug`; developers opt in via `?debug=1` or
// `?viz_debug=1` (or explicit `attachVizDiagnostics()`).

/**
 * Check whether developer diagnostics were explicitly opted in via URL query
 * string or global opt-in flag.
 * @param {string} [search]
 * @param {any} [globalObj]
 * @returns {boolean}
 */
export function shouldEnableVizDiagnostics(search, globalObj = undefined) {
    const query = typeof search === 'string'
        ? search
        : (typeof globalThis?.location?.search === 'string' ? globalThis.location.search : '');
    if (query) {
        const params = new URLSearchParams(query.startsWith('?') ? query : `?${query}`);
        const raw = (params.get('viz_debug') ?? params.get('debug') ?? '').trim().toLowerCase();
        if (raw === '1' || raw === 'true' || raw === 'yes' || raw === 'on') {
            return true;
        }
    }
    const target = globalObj ?? (typeof globalThis !== 'undefined' ? globalThis : null);
    return Boolean(target && target.__EF_VIZ_DEBUG__ === true);
}

/**
 * Conditionally attach `vizDebug` to `target` only when developer diagnostics
 * are explicitly requested.
 * @param {any} target
 * @param {Record<string, any>} handles
 * @param {{ search?: string, force?: boolean }} [options]
 * @returns {boolean}
 */
export function attachVizDiagnostics(target, handles, options = {}) {
    if (!target || typeof target !== 'object') return false;
    const enabled = options.force === true || shouldEnableVizDiagnostics(options.search, target);
    if (!enabled) {
        if ('vizDebug' in target) {
            delete target.vizDebug;
        }
        return false;
    }
    target.vizDebug = Object.freeze({ ...handles });
    return true;
}
