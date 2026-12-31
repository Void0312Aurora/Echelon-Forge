// UI chrome: workspace tabs, layer buttons, presentation / map-only /
// language toggles, telemetry + mission panels, grouped unit list, and session
// selector dropdowns. Display-only: nothing here mutates scenario state.

import { dom, getById } from './dom.js';
import { vizState } from './store.js';
import {
    sidcForUnit,
    tacticalLayerGroups,
    tacticalLayerKeys,
    tacticalLayerSpec,
    tacticalWorkspaceDefinitions,
} from './symbology.js';
import {
    i18n,
    formatSpeedButton,
    localizeCameraMode,
    localizeMissionLabel,
    localizedLayerText,
    localizedWorkspaceText,
    updateStaticI18nText,
} from './i18n.js';
import {
    applyTacticalLayerSnapshot,
    captureActiveWorkspaceLayers,
    tacticalLayerSnapshot,
    workspaceLayerDefaults,
} from './layers.js';
import { resolveAssetEntry } from './asset-registry.js';
import { refreshAutoLayout } from './layout.js';
import { requestTacticalDraw } from './tactical-map.js';
import { renderer, controls, frameFocusedUnitIn3D } from './scene3d.js';
import { saveUiPrefs } from './storage.js';
import { isStowedInventoryUnit, projectUnitForPerspective } from './selectors.js';
import { normalizeUnitSummary, UNAVAILABLE_TEXT } from './presentation.js';

export { isStowedInventoryUnit };

function shortBasename(rawPath) {
    const text = String(rawPath || '').trim();
    if (!text) return '--';
    const base = text.split(/[\\/]/).pop() || text;
    return base.replace(/\.json$/i, '');
}

function unitTypeTagText(uData) {
    const t = String(uData?.type || '').trim();
    if (t === 'Ship') return 'SHIP';
    if (t === 'Submarine') return 'SUB';
    if (t === 'Aircraft') return 'AIR';
    if (t === 'Missile') return 'MSL';
    if (t === 'Ground') return 'GND';
    return t ? t.slice(0, 4).toUpperCase() : 'UNIT';
}

export function persistWorkspacePrefs() {
    const workspaceLayers = {};
    vizState.tacticalWorkspaceLayerState.forEach((snapshot, workspaceId) => {
        workspaceLayers[workspaceId] = { ...snapshot };
    });
    saveUiPrefs({
        activeWorkspace: vizState.activeTacticalWorkspace,
        workspaceLayers,
    });
}

// --- Map-only mode ---
export function updateMapOnlyControls() {
    document.documentElement.dataset.mapOnly = vizState.mapOnlyMode ? 'true' : 'false';
    if (dom.mapOnlyButton) {
        dom.mapOnlyButton.innerText = vizState.mapOnlyMode ? i18n('ui.exitMap') : i18n('ui.mapOnly');
        dom.mapOnlyButton.classList.toggle('active', vizState.mapOnlyMode);
        dom.mapOnlyButton.setAttribute('aria-pressed', vizState.mapOnlyMode ? 'true' : 'false');
    }
    if (dom.mapOnlyExitButton) {
        dom.mapOnlyExitButton.innerText = i18n('ui.exitMap');
        dom.mapOnlyExitButton.hidden = !vizState.mapOnlyMode;
        dom.mapOnlyExitButton.setAttribute('aria-hidden', vizState.mapOnlyMode ? 'false' : 'true');
    }
}

window.toggleMapOnlyMode = function (force) {
    const next = typeof force === 'boolean' ? force : !vizState.mapOnlyMode;
    if (next === vizState.mapOnlyMode) return;
    vizState.mapOnlyMode = next;
    if (vizState.mapOnlyMode && vizState.presentationMode !== 'MAP') {
        window.setTacticalWorkspace(vizState.lastMapTacticalWorkspace || 'cop', { skipCapture: true });
        return;
    }
    updatePresentationModeUI();
};

function updateControlsHelpText() {
    if (!dom.controlsHelpPanel) return;
    const key = vizState.presentationMode === '3D' ? 'ui.controlsHelp3d' : 'ui.controlsHelpMap';
    dom.controlsHelpPanel.innerText = i18n(key, i18n('ui.controlsHelp'));
}

function updateHud3dChipVisibility() {
    if (!dom.hud3dChip) return;
    const show = vizState.presentationMode === '3D' && !vizState.mapOnlyMode && vizState.units.size > 0;
    dom.hud3dChip.hidden = !show;
}

// --- Presentation mode (MAP vs 3D, driven by the workspace tabs) ---
export function updatePresentationModeUI() {
    const mapMode = vizState.presentationMode === 'MAP';
    if (!mapMode && vizState.mapOnlyMode) {
        vizState.mapOnlyMode = false;
    }
    updateMapOnlyControls();
    dom.vizShell?.classList.toggle('viz-shell--3d', !mapMode);
    dom.tacticalPanel.classList.toggle('hidden', !mapMode);
    renderer.domElement.style.opacity = mapMode ? '0.0' : '1.0';
    renderer.domElement.style.pointerEvents = mapMode ? 'none' : 'auto';
    controls.enabled = !mapMode;
    controls.enablePan = (!mapMode && vizState.viewMode !== 'CHASE');
    dom.btnCam.innerText = `${i18n('ui.camera')}: ${localizeCameraMode(vizState.viewMode)}`;
    dom.btnCam.style.display = mapMode ? 'none' : '';
    updateControlsHelpText();
    updateHud3dChipVisibility();
    refreshAutoLayout({ redraw: true });
}

window.toggleCamera = function () {
    vizState.viewMode = vizState.viewMode === 'CHASE' ? 'FREE' : 'CHASE';
    vizState.chaseTargetPrev = null;
    if (vizState.viewMode === 'CHASE') {
        frameFocusedUnitIn3D();
    }
    updatePresentationModeUI();
};

// --- Tactical layer controls ---
export function renderTacticalLayerControls() {
    const container = dom.tacticalLayerControls;
    if (!container) return;
    container.innerHTML = '';
    for (const group of tacticalLayerGroups) {
        const groupEl = document.createElement('div');
        groupEl.className = 'tactical-layer-group';
        groupEl.dataset.layerGroup = group.id;

        const header = document.createElement('div');
        header.className = 'tactical-layer-group-header';
        const title = document.createElement('span');
        title.className = 'tactical-layer-group-title';
        title.innerText = i18n(`layerGroup.${group.id}.label`, group.label);
        const role = document.createElement('span');
        role.className = 'tactical-layer-group-role';
        role.innerText = i18n(`layerGroup.${group.id}.role`, group.role);
        header.append(title, role);

        const buttons = document.createElement('div');
        buttons.className = 'tactical-layer-group-buttons';
        for (const key of group.layerKeys) {
            const spec = tacticalLayerSpec(key);
            const button = document.createElement('button');
            button.id = spec.buttonId;
            button.type = 'button';
            button.className = 'tactical-layer-button';
            button.dataset.layerKey = key;
            button.innerText = localizedLayerText(key, 'short');
            button.setAttribute('aria-label', `${localizedLayerText(key, 'label')} ${i18n('ui.layerSuffix')}`);
            button.onclick = () => window.toggleTacticalLayer(key);
            buttons.appendChild(button);
        }

        groupEl.append(header, buttons);
        container.appendChild(groupEl);
    }
}

export function updateTacticalLayerButtons() {
    for (const key of tacticalLayerKeys) {
        const button = getById(tacticalLayerSpec(key).buttonId);
        if (!button) continue;
        button.classList.toggle('active', !!vizState.tacticalLayers[key]);
        button.setAttribute('aria-pressed', vizState.tacticalLayers[key] ? 'true' : 'false');
    }
}

window.toggleTacticalLayer = function (layerName) {
    if (!Object.prototype.hasOwnProperty.call(vizState.tacticalLayers, layerName)) return;
    vizState.tacticalLayers[layerName] = !vizState.tacticalLayers[layerName];
    captureActiveWorkspaceLayers();
    updateTacticalLayerButtons();
    updateTacticalWorkspaceUI();
    persistWorkspacePrefs();
    requestTacticalDraw();
};

// --- Workspaces ---
export function updateWorkspaceTabLabels() {
    for (const workspaceId of Object.keys(tacticalWorkspaceDefinitions)) {
        const tab = getById(`workspace-tab-${workspaceId}`);
        if (tab) tab.innerText = localizedWorkspaceText(workspaceId, 'label');
    }
}

export function updateTacticalWorkspaceUI() {
    document.documentElement.dataset.tacticalWorkspace = vizState.activeTacticalWorkspace;
    for (const workspaceId of Object.keys(tacticalWorkspaceDefinitions)) {
        const tab = getById(`workspace-tab-${workspaceId}`);
        if (!tab) continue;
        const active = workspaceId === vizState.activeTacticalWorkspace;
        tab.classList.toggle('active', active);
        tab.setAttribute('aria-pressed', active ? 'true' : 'false');
    }

    if (dom.workspaceName) dom.workspaceName.innerText = localizedWorkspaceText(vizState.activeTacticalWorkspace, 'label');
    if (dom.workspaceRole) dom.workspaceRole.innerText = localizedWorkspaceText(vizState.activeTacticalWorkspace, 'role');
    if (!dom.workspaceLayerSummary) return;

    dom.workspaceLayerSummary.innerHTML = '';
    const activeKeys = tacticalLayerKeys.filter((key) => !!vizState.tacticalLayers[key]);
    if (activeKeys.length === 0) {
        const chip = document.createElement('span');
        chip.className = 'workspace-chip';
        chip.innerText = '--';
        dom.workspaceLayerSummary.appendChild(chip);
        return;
    }
    for (const key of activeKeys) {
        const chip = document.createElement('span');
        chip.className = 'workspace-chip active';
        chip.innerText = localizedLayerText(key, 'summary');
        dom.workspaceLayerSummary.appendChild(chip);
    }
}

window.setTacticalWorkspace = function (workspaceId, options = {}) {
    const nextId = String(workspaceId || '').trim();
    const nextWorkspace = tacticalWorkspaceDefinitions[nextId];
    if (!nextWorkspace) return;
    if (!options.skipCapture) captureActiveWorkspaceLayers();

    const was3d = vizState.presentationMode === '3D';
    vizState.activeTacticalWorkspace = nextId;
    if (nextWorkspace.viewMode === 'MAP') {
        vizState.lastMapTacticalWorkspace = nextId;
    }

    const requestedLayers = options.layers
        ? tacticalLayerSnapshot(options.layers)
        : null;
    if (requestedLayers) {
        vizState.tacticalWorkspaceLayerState.set(nextId, requestedLayers);
    }
    const storedLayers = requestedLayers || vizState.tacticalWorkspaceLayerState.get(nextId);
    applyTacticalLayerSnapshot(storedLayers || workspaceLayerDefaults(nextId));
    vizState.presentationMode = nextWorkspace.viewMode === '3D' ? '3D' : 'MAP';

    // When entering 3D Inspect from 2D MAP, ensure a real unit is focused and
    // framed immediately instead of staring at an empty origin grid.
    if (vizState.presentationMode === '3D' && !was3d) {
        if (vizState.focusedId === null || !vizState.units.has(vizState.focusedId)) {
            const firstActive = Array.from(vizState.units.values()).find((u) => !isStowedInventoryUnit(u.data));
            const fallback = firstActive || Array.from(vizState.units.values())[0];
            if (fallback) vizState.focusedId = fallback.id;
        }
        vizState.viewMode = 'CHASE';
        vizState.chaseTargetPrev = null;
        frameFocusedUnitIn3D();
    }

    updateTacticalLayerButtons();
    updateTacticalWorkspaceUI();
    updatePresentationModeUI();
    persistWorkspacePrefs();
    requestTacticalDraw();
};

// --- Language ---
export function updateLanguageUi() {
    updateStaticI18nText();
    updateWorkspaceTabLabels();
    if (dom.languageButton) dom.languageButton.innerText = i18n('ui.languageButton');
    if (dom.btnToggleLeft) dom.btnToggleLeft.innerText = i18n('ui.setup');
    if (dom.btnToggleRight) dom.btnToggleRight.innerText = i18n('ui.data');
    if (dom.btnReload) dom.btnReload.innerText = i18n('ui.reload');
    if (dom.btnStop) dom.btnStop.innerText = i18n('ui.stop');
    if (dom.btnSpeedDown) dom.btnSpeedDown.innerText = i18n('ui.slow');
    if (dom.btnSpeedUp) dom.btnSpeedUp.innerText = i18n('ui.fast');
    dom.btnSpeed.innerText = formatSpeedButton(vizState.simSpeed);
    dom.btnSpeed.title = i18n('ui.speedResetTitle');
    updateSessionLabelText();
    renderTacticalLayerControls();
    updateTacticalLayerButtons();
    updateTacticalWorkspaceUI();
    updatePresentationModeUI();
    syncRunControl();
    renderProfileOptions(vizState.vizProfileList);
    renderScenarioOptions(vizState.vizScenarioList);
    renderAssetRegistryOptions(vizState.vizAssetRegistryList);
    if (vizState.currentScenario && vizState.vizScenarioList.includes(vizState.currentScenario)) {
        dom.scenarioSelect.value = vizState.currentScenario;
    }
    if (vizState.currentProfile) dom.profileSelect.value = vizState.currentProfile;
    if (vizState.currentAssetRegistry?.path) {
        dom.assetRegistrySelect.value = vizState.currentAssetRegistry.path;
    }
    if (!vizState.lastTacticalState) {
        dom.tacticalScale.innerText = i18n('ui.scaleEmpty');
    }
    renderUnitList();
    requestTacticalDraw();
}

window.toggleUiLanguage = function () {
    vizState.uiLanguage = vizState.uiLanguage === 'zh' ? 'en' : 'zh';
    saveUiPrefs({ uiLanguage: vizState.uiLanguage });
    updateLanguageUi();
};

// --- Session label and run control ---
function sessionLedState(control) {
    if (!vizState.socketConnected) return 'offline';
    if (control.error) return 'error';
    if (!control.loaded) return 'unloaded';
    if (control.paused) return 'paused';
    if (control.running) return 'running';
    return control.ready ? 'ready' : 'loading';
}

export function updateSessionLabelText() {
    const label = dom.sessionLabel;
    if (!label) return;
    const control = vizState.sessionControlState;
    if (dom.sessionLed) dom.sessionLed.dataset.state = sessionLedState(control);
    const offlinePrefix = vizState.socketConnected ? '' : `${i18n('ui.offline')} · `;
    if (!control.loaded) {
        const text = offlinePrefix + i18n('ui.unloaded');
        label.innerText = text;
        label.title = text;
        if (dom.sessionMetaPath) {
            dom.sessionMetaPath.innerText = '--';
            dom.sessionMetaPath.title = '';
        }
        return;
    }
    const stateKey = control.paused
        ? 'ui.paused'
        : control.running
            ? 'ui.running'
            : control.ready
                ? 'ui.ready'
                : 'ui.loading';
    const fullPath = vizState.currentScenario || '--';
    const shortName = shortBasename(vizState.currentProfile || fullPath);
    label.innerText = `${offlinePrefix}${i18n(stateKey)} · ${shortName}`;
    const fullTitle = vizState.currentProfile
        ? `${i18n(stateKey)} | ${fullPath} | ${i18n('ui.profileSuffix')}: ${vizState.currentProfile}`
        : `${i18n(stateKey)} | ${fullPath}`;
    label.title = fullTitle;
    if (dom.sessionMetaPath) {
        dom.sessionMetaPath.innerText = shortBasename(fullPath);
        dom.sessionMetaPath.title = fullPath;
    }
}

export function syncRunControl() {
    const btnStart = dom.btnStart;
    const control = vizState.sessionControlState;
    if (!control.loaded) {
        btnStart.disabled = true;
        btnStart.innerText = i18n('ui.start');
        return;
    }
    if (!control.ready) {
        btnStart.disabled = true;
        btnStart.innerText = i18n('ui.loading');
        return;
    }
    btnStart.disabled = false;
    if (control.paused) {
        btnStart.innerText = i18n('ui.resume');
        return;
    }
    btnStart.innerText = control.running ? i18n('ui.pause') : i18n('ui.start');
}

// --- Selector dropdowns ---
export function renderProfileOptions(profiles) {
    const select = dom.profileSelect;
    select.innerHTML = '';
    const items = Array.isArray(profiles) ? profiles : [];
    vizState.vizProfileList = items.slice();
    if (items.length === 0) {
        const option = document.createElement('option');
        option.value = '';
        option.innerText = i18n('ui.noProfiles');
        select.appendChild(option);
        return;
    }
    const scenarioOnlySession = !!vizState.sessionControlState.loaded && !!vizState.currentScenario && !vizState.currentProfile;
    if (scenarioOnlySession) {
        const option = document.createElement('option');
        option.value = '';
        option.innerText = i18n('ui.scenarioOnly');
        option.title = i18n('ui.scenarioOnlyTitle');
        select.appendChild(option);
    }
    items.forEach((profile) => {
        const path = String(profile?.path || '').trim();
        const name = String(profile?.name || path || '--');
        const option = document.createElement('option');
        option.value = path;
        option.innerText = name;
        option.title = String(profile?.description || path || '');
        select.appendChild(option);
    });
    const knownPaths = items.map((item) => String(item?.path || '').trim()).filter(Boolean);
    const desired = vizState.currentProfile && knownPaths.includes(vizState.currentProfile)
        ? vizState.currentProfile
        : scenarioOnlySession ? '' : (knownPaths[0] || '');
    select.value = desired;
}

export function renderScenarioOptions(scenarios) {
    const select = dom.scenarioSelect;
    select.innerHTML = '';
    const items = Array.isArray(scenarios) ? scenarios : [];
    vizState.vizScenarioList = items.slice();
    if (items.length === 0) {
        const option = document.createElement('option');
        option.value = '';
        option.innerText = i18n('ui.noScenarios');
        select.appendChild(option);
        return;
    }
    items.forEach((scenario) => {
        const option = document.createElement('option');
        option.value = scenario;
        option.innerText = scenario;
        option.title = scenario;
        select.appendChild(option);
    });
    const desired = vizState.currentScenario && items.includes(vizState.currentScenario) ? vizState.currentScenario : items[0];
    select.value = desired;
}

export function renderAssetRegistryOptions(registries) {
    const select = dom.assetRegistrySelect;
    select.innerHTML = '';
    const items = Array.isArray(registries) ? registries : [];
    vizState.vizAssetRegistryList = items.slice();
    if (items.length === 0) {
        const option = document.createElement('option');
        option.value = '';
        option.innerText = i18n('ui.noAssetSets');
        select.appendChild(option);
        return;
    }
    items.forEach((registry) => {
        const path = String(registry?.path || '').trim();
        const name = String(registry?.name || path || '--');
        const option = document.createElement('option');
        option.value = path;
        option.innerText = name;
        option.title = String(registry?.description || path || '');
        select.appendChild(option);
    });
    const currentPath = String(vizState.currentAssetRegistry?.path || '').trim();
    const knownPaths = items.map((item) => String(item?.path || '').trim()).filter(Boolean);
    const desired = currentPath && knownPaths.includes(currentPath) ? currentPath : (knownPaths[0] || '');
    select.value = desired;
}

// --- Unit list ---
let lastUnitListSignature = null;

function unitListSignature() {
    const parts = [
        String(vizState.focusedId),
        vizState.uiLanguage,
        String(vizState.currentAssetRegistry?.path || ''),
        String(vizState.currentAssetRegistry?.selectionIdentity || ''),
    ];
    vizState.units.forEach((u) => {
        parts.push([u.data.id, u.data.name, u.data.type, u.data.side, u.assetEntry?.id, u.assetState].join('\u0001'));
    });
    return parts.join('\u0002');
}

function createUnitItemElement(u) {
    const div = document.createElement('div');
    div.className = 'unit-item' + (u.id === vizState.focusedId ? ' active' : '');
    div.dataset.side = String(u.data.side || 'Unknown');
    div.dataset.assetState = u.assetState || 'procedural';
    // Standard symbology identifier (MIL-STD-2525 seed) for inspection.
    const fullName = String(u.data.name || i18n('ui.unitFallback', 'Unit'));
    div.title = `${fullName} · ${sidcForUnit(u.data)}`;
    const assetEntry = resolveAssetEntry(u.data);

    const row = document.createElement('div');
    row.className = 'unit-item-row';

    const title = document.createElement('span');
    title.className = 'unit-item-title';
    const displayName = fullName.replace(/__stowed_aircraft$/, '');
    title.innerText = displayName;

    const tag = document.createElement('span');
    tag.className = 'unit-type-tag';
    tag.innerText = unitTypeTagText(u.data);

    row.append(title, tag);
    div.appendChild(row);

    if (u.assetState === 'error') {
        const note = document.createElement('div');
        note.className = 'unit-meta';
        note.textContent = i18n('ui.modelFallback');
        div.appendChild(note);
    }
    if (assetEntry?.realism?.substitute_for || assetEntry?.realism?.realism_note) {
        const meta = document.createElement('div');
        meta.className = 'unit-meta';
        if (assetEntry.realism.substitute_for) {
            const label = document.createElement('em');
            label.textContent = 'SUB';
            meta.append(label, ` ${assetEntry.realism.substitute_for}`);
        }
        if (assetEntry.realism.realism_note) {
            if (meta.hasChildNodes()) meta.append(' · ');
            meta.append(assetEntry.realism.realism_note);
        }
        div.appendChild(meta);
    }
    div.onclick = () => setFocus(u.id);
    return div;
}

export function renderUnitList() {
    const signature = unitListSignature();
    if (signature === lastUnitListSignature) return;
    lastUnitListSignature = signature;

    const list = dom.unitListContent;
    list.innerHTML = '';

    const activeUnits = [];
    const stowedUnits = [];
    let blueCount = 0;
    let redCount = 0;

    vizState.units.forEach((u) => {
        if (isStowedInventoryUnit(u.data)) {
            stowedUnits.push(u);
        } else {
            activeUnits.push(u);
            if (u.data.side === 'Blue') blueCount += 1;
            else if (u.data.side === 'Red') redCount += 1;
        }
    });

    if (dom.unitCountBadges) {
        dom.unitCountBadges.innerHTML = '';
        if (blueCount > 0) {
            const b = document.createElement('span');
            b.className = 'side-pill side-pill--blue';
            b.innerText = `${i18n('ui.blueShort')} ${blueCount}`;
            dom.unitCountBadges.appendChild(b);
        }
        if (redCount > 0) {
            const r = document.createElement('span');
            r.className = 'side-pill side-pill--red';
            r.innerText = `${i18n('ui.redShort')} ${redCount}`;
            dom.unitCountBadges.appendChild(r);
        }
    }

    if (dom.sessionMetaForces) {
        const totalActive = activeUnits.length;
        if (totalActive === 0 && stowedUnits.length === 0) {
            dom.sessionMetaForces.innerText = '--';
        } else {
            const sideText = `${i18n('ui.blueShort')} ${blueCount} · ${i18n('ui.redShort')} ${redCount}`;
            dom.sessionMetaForces.innerText = stowedUnits.length > 0
                ? `${sideText} (+${stowedUnits.length})`
                : sideText;
        }
    }

    activeUnits.forEach((u) => list.appendChild(createUnitItemElement(u)));

    if (stowedUnits.length > 0) {
        const details = document.createElement('details');
        details.className = 'unit-stowed-group';
        if (stowedUnits.some((u) => u.id === vizState.focusedId)) {
            details.open = true;
        }
        const summary = document.createElement('summary');
        const label = document.createElement('span');
        label.innerText = `${i18n('ui.stowedInventory')} (${stowedUnits.length})`;
        const caret = document.createElement('span');
        caret.innerText = '▾';
        summary.append(label, caret);
        details.appendChild(summary);

        const subList = document.createElement('div');
        subList.className = 'unit-stowed-list';
        stowedUnits.forEach((u) => subList.appendChild(createUnitItemElement(u)));
        details.appendChild(subList);
        list.appendChild(details);
    }

    updateHud3dChipVisibility();
}

export function setFocus(id) {
    vizState.focusedId = id;
    vizState.chaseTargetPrev = null;
    const focused = vizState.units.get(id) || vizState.unitSamples.get(id);
    if (focused?.data) {
        const state = vizState.lastTacticalState;
        const projected = state
            ? projectUnitForPerspective(focused.data, state, vizState.spectator.perspective)
            : null;
        updateFocusedTelemetry(projected || focused.data, {
            capabilities: state?.source_capabilities || null,
        });
    }
    if (vizState.presentationMode === '3D') {
        frameFocusedUnitIn3D();
    }
    renderUnitList();
    requestTacticalDraw();
}
window.setFocus = setFocus;

// --- Error banner ---
export function showErrorBanner(message) {
    const text = String(message || '').trim();
    if (!text || !dom.errorBanner) return;
    dom.errorText.innerText = text;
    dom.errorBanner.hidden = false;
}

export function clearErrorBanner() {
    if (!dom.errorBanner) return;
    dom.errorBanner.hidden = true;
    dom.errorText.innerText = '';
}

window.dismissVizError = clearErrorBanner;

// --- Telemetry and mission panels ---
export function updateSimTimeDisplay(simTime) {
    dom.telemetryTime.innerText = simTime.toFixed(2) + " s";
}

export function updateFocusedTelemetry(uData, options = {}) {
    const summary = normalizeUnitSummary(uData, {
        isObservedContact: Boolean(options.isObservedContact || uData?.isObservedContact),
        capabilities: options.capabilities ?? vizState.lastTacticalState?.source_capabilities ?? null,
    });
    dom.telemetryName.innerText = summary.nameText;
    dom.telemetryName.title = summary.nameText;
    dom.telemetryAlt.innerText = summary.altText;
    dom.telemetrySpd.innerText = summary.spdText;
    dom.telemetryHdg.innerText = summary.hdgText;
    dom.telemetryPitch.innerText = summary.pitchText;
    dom.telemetryRoll.innerText = summary.rollText;
    if (dom.telemetryCombat) {
        dom.telemetryCombat.innerText = summary.combatText;
    }
    if (dom.telemetryEw) {
        dom.telemetryEw.innerText = summary.ewText;
    }
    if (dom.hud3dName && dom.hud3dMetrics) {
        dom.hud3dName.innerText = summary.nameText;
        dom.hud3dMetrics.innerText = summary.hudMetricsText;
    }
    updateHud3dChipVisibility();
}

export function resetTelemetryDisplay() {
    dom.telemetryTime.innerText = '0.00 s';
    dom.telemetryName.innerText = UNAVAILABLE_TEXT;
    dom.telemetryAlt.innerText = UNAVAILABLE_TEXT;
    dom.telemetrySpd.innerText = UNAVAILABLE_TEXT;
    dom.telemetryHdg.innerText = UNAVAILABLE_TEXT;
    dom.telemetryPitch.innerText = UNAVAILABLE_TEXT;
    dom.telemetryRoll.innerText = UNAVAILABLE_TEXT;
    if (dom.telemetryCombat) dom.telemetryCombat.innerText = UNAVAILABLE_TEXT;
    if (dom.telemetryEw) dom.telemetryEw.innerText = UNAVAILABLE_TEXT;
    if (dom.hud3dName) dom.hud3dName.innerText = UNAVAILABLE_TEXT;
    if (dom.hud3dMetrics) dom.hud3dMetrics.innerText = UNAVAILABLE_TEXT;
    updateHud3dChipVisibility();
}

export function renderMissionStatus(status) {
    const taskEl = dom.missionTask;
    const phaseEl = dom.missionPhase;
    const cmdEl = dom.missionCommand;
    const wpEl = dom.missionWaypoint;
    const seqEl = dom.missionSequence;
    const histEl = dom.missionHistory;

    if (!status) {
        dom.missionSection?.classList.add('is-empty');
        taskEl.innerText = '--';
        phaseEl.innerText = '--';
        cmdEl.innerText = '--';
        wpEl.innerText = '--';
        seqEl.innerHTML = '';
        histEl.innerHTML = '';
        return;
    }

    dom.missionSection?.classList.remove('is-empty');
    taskEl.innerText = localizeMissionLabel(status.c2_task_label || status.c2_task || '--');
    phaseEl.innerText = localizeMissionLabel(status.phase_label || status.phase_name || '--');
    const cmdCode = Number.isFinite(status.command_code) ? status.command_code : '--';
    cmdEl.innerText = `${localizeMissionLabel(status.command_name || '--')} (${cmdCode})`;

    if (Number(status.waypoint_total || 0) > 0) {
        const activeWp = Number(status.active_waypoint || 0);
        const totalWp = Number(status.waypoint_total || 0);
        wpEl.innerText = `${activeWp}/${totalWp}`;
    } else {
        wpEl.innerText = '--';
    }

    const sequence = Array.isArray(status.task_sequence) ? status.task_sequence : [];
    const activeIdx = Number.isFinite(status.task_sequence_index) ? status.task_sequence_index : -1;
    seqEl.innerHTML = '';
    sequence.forEach((taskName, idx) => {
        const chip = document.createElement('span');
        chip.className = 'task-chip';
        if (idx < activeIdx) chip.classList.add('done');
        else if (idx === activeIdx) chip.classList.add('active');
        else chip.classList.add('pending');
        chip.innerText = localizeMissionLabel(taskName);
        seqEl.appendChild(chip);
    });

    const history = Array.isArray(status.history) ? status.history : [];
    histEl.innerHTML = '';
    history.slice().reverse().forEach((entry) => {
        const row = document.createElement('div');
        row.className = 'history-item';

        const time = document.createElement('span');
        time.className = 'history-time';
        const t = Number(entry.time_s || 0);
        time.innerText = `${t.toFixed(1)}s`;

        const text = document.createElement('span');
        text.className = 'history-text';
        const taskLabel = localizeMissionLabel(entry.c2_task_label || entry.c2_task || '--');
        const phaseLabel = localizeMissionLabel(entry.phase_label || entry.phase_name || '--');
        const waypointText = entry.waypoint_text && entry.waypoint_text !== '--'
            ? ` | ${i18n('ui.waypointShort')} ${entry.waypoint_text}`
            : '';
        text.innerText = `${taskLabel} / ${phaseLabel}${waypointText}`;

        row.appendChild(time);
        row.appendChild(text);
        histEl.appendChild(row);
    });
}
