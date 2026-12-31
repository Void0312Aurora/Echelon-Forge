// One decoded presentation body owns the GPU resources shared by its clones.
// Unit transforms and scene membership belong to scene3d, never to this body.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

function strictRequest(path) {
    const digest = /^\/api\/viz\/presentation\/([0-9a-f]{64})\.glb$/.exec(path)?.[1];
    if (!digest) throw new Error('Expected a selected presentation body');
    const bytes = digest.match(/../g).map(pair => parseInt(pair, 16));
    const integrity = 'sha256-' + btoa(String.fromCharCode(...bytes));
    const request = new Request(path, { integrity, mode: 'same-origin', redirect: 'error' });
    if (request.integrity !== integrity) throw new Error('Fetch integrity unavailable');
    return request;
}

export async function decodeRegistryModel(path, strict) {
    // Check and parse the same response. In particular, do not verify a URL
    // and then have FileLoader make (or coalesce) a second mutable read.
    const response = await fetch(strict ? strictRequest(path) : new Request(path, { cache: 'no-cache' }));
    if (!response.ok) throw new Error(`Model HTTP ${response.status}`);
    const manager = new THREE.LoadingManager();
    let failedImage = false;
    if (strict) {
        // The server admitted only self-contained GLBs. GLTFLoader creates
        // local blobs for embedded images and can swallow texture failures.
        manager.setURLModifier(url => {
            if (!url.startsWith('blob:')) throw new Error('Unexpected GLB dependency');
            return url;
        });
        manager.onError = url => {
            failedImage = true;
            if (url.startsWith('blob:')) URL.revokeObjectURL(url);
        };
    }
    const data = await response.arrayBuffer();
    const gltf = await new GLTFLoader(manager).parseAsync(data, THREE.LoaderUtils.extractUrlBase(path));
    let hasMesh = false;
    gltf.scene?.traverse(node => {
        if (node.isMesh && node.geometry.attributes.position?.count) hasMesh = true;
    });
    if (!gltf.scene || (strict && (failedImage || !hasMesh))) {
        disposeRegistryModel(gltf);
        throw new Error('Missing model geometry or embedded texture');
    }
    return gltf;
}

export function disposeRegistryModel(gltf) {
    if (!gltf) return;
    const resources = new Set();
    const images = new Set();
    for (const scene of gltf.scenes) {
        scene.traverse(node => {
            if (node.geometry) resources.add(node.geometry);
            if (node.skeleton) resources.add(node.skeleton);
            if (!node.material) return;
            for (const material of [node.material].flat()) {
                if (resources.has(material)) continue;
                resources.add(material);
                for (const value of Object.values(material)) {
                    if (!value?.isTexture) continue;
                    resources.add(value);
                    images.add(value.image);
                }
            }
        });
    }
    resources.forEach(resource => resource.dispose());
    images.forEach(image => image?.close?.());
}

export function cloneRegistryModel(gltf, entry) {
    const root = gltf.scene.clone(true);
    root.rotation.y = THREE.MathUtils.degToRad(entry.visual.yaw_correction_deg);
    const wrapper = new THREE.Group();
    wrapper.add(root);
    // Ships keep the authored origin for waterline alignment. Other models
    // are centered on the unit (trail end, chase target) after yaw correction.
    if (entry.match.unit_type !== 'Ship') {
        const bounds = new THREE.Box3().setFromObject(wrapper);
        if (!bounds.isEmpty()) root.position.sub(bounds.getCenter(new THREE.Vector3()));
    }
    wrapper.position.y = entry.visual.waterline_offset_m;
    wrapper.scale.setScalar(entry.visual.scale);
    return wrapper;
}
