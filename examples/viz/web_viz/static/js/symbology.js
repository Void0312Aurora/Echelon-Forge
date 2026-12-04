// @ts-check
// Static tactical-map registries: layer catalog, layer groups, draw phases,
// symbology palette, and workspace definitions. Pure data plus lookups; the
// live toggle state lives in the store and is managed by layers.js.

export const tacticalLayerCatalog = Object.freeze({
    terrain: {
        label: 'Terrain heightfield',
        shortLabel: 'TERRAIN',
        summaryLabel: 'TERRAIN',
        group: 'environment',
        // Drawn beneath the reference grid.
        drawOrder: -4,
        buttonId: 'btn-layer-terrain',
        defaultEnabled: true,
    },
    water: {
        label: 'Hydrology surfaces',
        shortLabel: 'WATER',
        summaryLabel: 'WATER',
        group: 'environment',
        drawOrder: 6,
        buttonId: 'btn-layer-water',
        defaultEnabled: true,
    },
    roads: {
        label: 'Road network',
        shortLabel: 'ROADS',
        summaryLabel: 'ROADS',
        group: 'environment',
        drawOrder: 7,
        buttonId: 'btn-layer-roads',
        defaultEnabled: true,
    },
    buildings: {
        label: 'Building footprints',
        shortLabel: 'BLDG',
        summaryLabel: 'BLDG',
        group: 'environment',
        drawOrder: 8,
        buttonId: 'btn-layer-buildings',
        defaultEnabled: true,
    },
    environment: {
        label: 'Environment overlays',
        shortLabel: 'ENV',
        summaryLabel: 'ENV',
        group: 'environment',
        drawOrder: 10,
        buttonId: 'btn-layer-environment',
        defaultEnabled: true,
    },
    route: {
        label: 'Routes and waypoints',
        shortLabel: 'ROUTE',
        summaryLabel: 'ROUTE',
        group: 'maneuver',
        drawOrder: 20,
        buttonId: 'btn-layer-route',
        defaultEnabled: true,
    },
    trails: {
        label: 'Movement trails',
        shortLabel: 'TRAIL',
        summaryLabel: 'TRAILS',
        group: 'maneuver',
        drawOrder: 30,
        buttonId: 'btn-layer-trails',
        defaultEnabled: true,
    },
    datalinks: {
        label: 'Datalinks',
        shortLabel: 'LINK',
        summaryLabel: 'LINKS',
        group: 'sensors',
        drawOrder: 40,
        buttonId: 'btn-layer-datalinks',
        defaultEnabled: false,
    },
    sensorRings: {
        label: 'Sensor rings',
        shortLabel: 'RING',
        summaryLabel: 'RINGS',
        group: 'sensors',
        drawOrder: 50,
        buttonId: 'btn-layer-sensor-rings',
        defaultEnabled: false,
    },
    tracks: {
        label: 'Sensor tracks',
        shortLabel: 'TRACK',
        summaryLabel: 'TRACKS',
        group: 'sensors',
        drawOrder: 60,
        buttonId: 'btn-layer-tracks',
        defaultEnabled: false,
    },
    weapons: {
        label: 'Weapons and effects',
        shortLabel: 'WEPN',
        summaryLabel: 'WEAPONS',
        group: 'effects',
        drawOrder: 70,
        buttonId: 'btn-layer-weapons',
        defaultEnabled: true,
    },
});

export const tacticalLayerKeys = Object.keys(tacticalLayerCatalog);

export const tacticalLayerGroups = Object.freeze([
    { id: 'environment', label: 'ENVIRONMENT', role: 'terrain / areas', layerKeys: ['terrain', 'water', 'roads', 'buildings', 'environment'] },
    { id: 'maneuver', label: 'MANEUVER', role: 'routes / trails', layerKeys: ['route', 'trails'] },
    { id: 'sensors', label: 'SENSORS', role: 'tracks / rings / links', layerKeys: ['tracks', 'sensorRings', 'datalinks'] },
    { id: 'effects', label: 'EFFECTS', role: 'weapons / fires', layerKeys: ['weapons'] },
]);

export const tacticalDrawPhases = Object.freeze([
    { id: 'terrain', layer: 'terrain', order: tacticalLayerCatalog.terrain.drawOrder },
    { id: 'grid', layer: null, order: 0 },
    { id: 'water', layer: 'water', order: tacticalLayerCatalog.water.drawOrder },
    { id: 'roads', layer: 'roads', order: tacticalLayerCatalog.roads.drawOrder },
    { id: 'buildings', layer: 'buildings', order: tacticalLayerCatalog.buildings.drawOrder },
    { id: 'environment', layer: 'environment', order: tacticalLayerCatalog.environment.drawOrder },
    { id: 'route', layer: 'route', order: tacticalLayerCatalog.route.drawOrder },
    { id: 'trails', layer: 'trails', order: tacticalLayerCatalog.trails.drawOrder },
    { id: 'datalinks', layer: 'datalinks', order: tacticalLayerCatalog.datalinks.drawOrder },
    { id: 'sensorRings', layer: 'sensorRings', order: tacticalLayerCatalog.sensorRings.drawOrder },
    { id: 'tracks', layer: 'tracks', order: tacticalLayerCatalog.tracks.drawOrder },
    { id: 'weapons', layer: 'weapons', order: tacticalLayerCatalog.weapons.drawOrder },
    { id: 'units', layer: null, order: 80 },
    { id: 'missileUnits', layer: 'weapons', order: 90 },
    { id: 'labels', layer: null, order: 100 },
]);

export const tacticalDrawPhaseById = Object.freeze(Object.fromEntries(
    tacticalDrawPhases.map((phase) => [phase.id, phase])
));

export const tacticalSymbology = Object.freeze({
    canvas: {
        background: '#07111d',
        emptyText: '#7c93aa',
        plotStroke: 'rgba(148, 184, 214, 0.24)',
        gridStroke: 'rgba(96, 150, 194, 0.22)',
    },
    affiliation: {
        Blue: {
            unitFill: '#60a5fa',
            trailStroke: 'rgba(96, 165, 250, 0.42)',
            sensorStroke: 'rgba(56, 189, 248, 0.24)',
            weaponColor: '#fde047',
            weaponTrail: 'rgba(253, 224, 71, 0.88)',
            weaponTarget: 'rgba(253, 224, 71, 0.42)',
            labelStroke: 'rgba(96, 165, 250, 0.52)',
        },
        Red: {
            unitFill: '#f87171',
            trailStroke: 'rgba(248, 113, 113, 0.42)',
            sensorStroke: 'rgba(248, 113, 113, 0.24)',
            weaponColor: '#fb7185',
            weaponTrail: 'rgba(251, 113, 133, 0.86)',
            weaponTarget: 'rgba(251, 113, 133, 0.38)',
            labelStroke: 'rgba(248, 113, 113, 0.52)',
        },
        Unknown: {
            unitFill: '#cbd5e1',
            trailStroke: 'rgba(203, 213, 225, 0.28)',
            sensorStroke: 'rgba(203, 213, 225, 0.22)',
            weaponColor: '#fcd34d',
            weaponTrail: 'rgba(252, 211, 77, 0.72)',
            weaponTarget: 'rgba(252, 211, 77, 0.35)',
            labelStroke: 'rgba(148, 184, 214, 0.38)',
        },
    },
    route: {
        path: 'rgba(235, 218, 106, 0.62)',
        defaultStroke: '#e8db7d',
        flyoverStroke: '#ffb16a',
        activeStroke: '#89ff8b',
        defaultFill: 'rgba(232, 219, 125, 0.12)',
        activeFill: 'rgba(137, 255, 139, 0.18)',
        activeLabel: '#c8ffd0',
        sequenceGate: 'rgba(80, 220, 255, 0.45)',
    },
    datalink: {
        stroke: 'rgba(80, 170, 255, 0.28)',
    },
    track: {
        fusedStroke: 'rgba(0, 255, 200, 0.75)',
        rawStroke: 'rgba(255, 200, 0, 0.78)',
        fusedDot: '#00ffd0',
        rawDot: '#ffd04d',
    },
    label: {
        leader: 'rgba(185, 210, 224, 0.35)',
        background: 'rgba(5, 11, 17, 0.88)',
        text: '#d7e7ee',
    },
    environment: {
        occlusionCandidate: {
            vegetation: {
                fill: 'rgba(61, 126, 80, 0.16)',
                stroke: 'rgba(128, 216, 154, 0.72)',
                label: '#a7e7b8',
                dash: [5, 5],
            },
            structure: {
                fill: 'rgba(158, 143, 104, 0.15)',
                stroke: 'rgba(232, 210, 143, 0.74)',
                label: '#ead599',
                dash: [7, 4],
            },
        },
        surfaces: {
            asphalt: {
                fill: 'rgba(101, 117, 124, 0.22)',
                stroke: 'rgba(168, 187, 194, 0.64)',
                label: '#c2d1d8',
                dash: [],
            },
            concrete: {
                fill: 'rgba(126, 133, 138, 0.22)',
                stroke: 'rgba(204, 214, 218, 0.66)',
                label: '#d5e0e4',
                dash: [],
            },
            softdirt: {
                fill: 'rgba(137, 106, 65, 0.23)',
                stroke: 'rgba(211, 173, 112, 0.68)',
                label: '#e1c18b',
                dash: [],
            },
            water: {
                fill: 'rgba(54, 119, 146, 0.22)',
                stroke: 'rgba(118, 204, 226, 0.64)',
                label: '#9ed9e9',
                dash: [],
            },
            default: {
                fill: 'rgba(105, 126, 116, 0.21)',
                stroke: 'rgba(173, 207, 183, 0.62)',
                label: '#bdddc5',
                dash: [],
            },
        },
        marker: {
            halo: 'rgba(3, 8, 12, 0.88)',
            textBackground: 'rgba(4, 10, 14, 0.82)',
            sourceText: '#92dcff',
            leader: 'rgba(154, 205, 214, 0.58)',
            anchorFill: '#071116',
        },
    },
});

export const tacticalWorkspaceDefinitions = {
    cop: {
        label: 'COP',
        role: 'COMMON PICTURE',
        viewMode: 'MAP',
        layerDefaults: {
            terrain: true,
            water: true,
            roads: true,
            buildings: true,
            environment: true,
            route: true,
            trails: true,
            weapons: true,
            tracks: false,
            sensorRings: false,
            datalinks: false,
        },
    },
    environment: {
        label: 'ENVIRONMENT',
        role: 'ENV / AREAS',
        viewMode: 'MAP',
        layerDefaults: {
            terrain: true,
            water: true,
            roads: true,
            buildings: true,
            environment: true,
            route: false,
            trails: false,
            weapons: false,
            tracks: false,
            sensorRings: false,
            datalinks: false,
        },
    },
    tracks: {
        label: 'TRACKS',
        role: 'SENSORS / LINKS',
        viewMode: 'MAP',
        layerDefaults: {
            terrain: false,
            water: false,
            roads: false,
            buildings: false,
            environment: false,
            route: false,
            trails: true,
            weapons: false,
            tracks: true,
            sensorRings: true,
            datalinks: true,
        },
    },
    inspect3d: {
        label: '3D INSPECT',
        role: 'MODEL INSPECT',
        viewMode: '3D',
        layerDefaults: {
            terrain: true,
            water: true,
            roads: true,
            buildings: true,
            environment: true,
            route: true,
            trails: true,
            weapons: true,
            tracks: false,
            sensorRings: false,
            datalinks: false,
        },
    },
};

export function tacticalLayerSpec(layerName) {
    return tacticalLayerCatalog[layerName] || {
        label: String(layerName || 'Layer'),
        shortLabel: String(layerName || 'LAYER').toUpperCase(),
        summaryLabel: String(layerName || 'LAYER').toUpperCase(),
        buttonId: '',
    };
}

export function tacticalAffiliationStyle(side) {
    return tacticalSymbology.affiliation[String(side || 'Unknown')]
        || tacticalSymbology.affiliation.Unknown;
}

// --- MIL-STD-2525 alignment seed ---
// Operational/strategic views speak standard symbology (SIDC), not ad-hoc
// shapes. Rendering stays custom for now; every unit gets a 2525C-shaped
// semantic identifier so the vocabulary is already standard when aggregate
// views arrive. 15 chars: scheme, affiliation, battle dimension, status,
// function ID (5-10), symbol modifiers (11-12: HQ flag + echelon), '-' fill.
export const sidcAffiliation = Object.freeze({
    Blue: 'F', // friend
    Red: 'H', // hostile
    Neutral: 'N',
    Unknown: 'U',
});

// Battle dimension + generic function ID per viz unit type (2525C subset).
export const sidcUnitTypeSkeleton = Object.freeze({
    Aircraft: { dimension: 'A', functionId: 'MF----' }, // military fixed wing
    Ship: { dimension: 'S', functionId: 'C-----' }, // surface combatant
    Ground: { dimension: 'G', functionId: 'U-----' }, // ground unit
    Missile: { dimension: 'A', functionId: 'W-----' }, // weapon in flight
    Facility: { dimension: 'G', functionId: 'I-----' }, // installation
});

// 2525C echelon codes (position 12).
export const sidcEchelonCode = Object.freeze({
    fire_team: 'A',
    squad: 'B',
    section: 'C',
    platoon: 'D',
    company: 'E',
    battalion: 'F',
    regiment: 'G',
    brigade: 'H',
    division: 'I',
    corps: 'J',
});

/**
 * @param {Pick<import('./types.js').UnitData, 'side'|'type'|'echelon'>|null|undefined} unit
 * @returns {string} 15-character 2525C-shaped SIDC.
 */
export function sidcForUnit(unit) {
    const affiliation = sidcAffiliation[String(unit?.side || 'Unknown')] || 'U';
    const skeleton = sidcUnitTypeSkeleton[String(unit?.type || '')] || sidcUnitTypeSkeleton.Facility;
    const echelon = sidcEchelonCode[String(unit?.echelon || '')] || '-';
    return `S${affiliation}${skeleton.dimension}P${skeleton.functionId}-${echelon}---`;
}
