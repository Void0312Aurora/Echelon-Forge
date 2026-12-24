"""Neutral actual producer fixture selections for both source and installed tests.

No pytest, checkout bootstrapping or alternative domain implementation.
"""
from __future__ import annotations

import json
from pathlib import Path

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import ContentPin, DeclarationKey
from echelon_forge_sdk.contracts.consumer_authoring import PreboundPrefabScenarioSelection, PrefabSourceSelection
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_evidence import InputLockEvidenceSelection, RecordedTraceSelection
from echelon_forge_sdk.contracts.consumer_resources import PresentationResourceSelection
from python.content.presentation_resource import create_presentation_resource, encode_presentation_resource
from python.experiment.contracts import FIXED_PROTOCOL_PROVENANCE, canonical_bytes
from python.experiment.definition import (
    ConfigComposition, EvaluationProtocol, Experiment, ExperimentRegistry, ScenarioRef, SeedSpec,
)
from python.experiment.input_lock_artifacts import write_resolved_input_lock_artifacts
from python.experiment.reference_session import ReferenceSession
from python.experiment.resolved_input_lock import build_resolved_input_lock


def _pin(data):
    return PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(data)), len(data))


def selected_inline_source():
    return json.dumps({
        "scenario_name": "Neutral empty landscape",
        "environment": {
            "time_step": 0.05,
            "terrain_type": "flat",
            "zones": [
                {"name": "park", "surface": "SoftDirt", "x": 0.0, "y": 0.0, "width": 10.0, "length": 10.0},
            ],
        },
        "entities": [],
    }, indent=2).encode("utf-8")


def selected_presentation_resource():
    # Independently selected exact identity/compatibility and body facts, not
    # assertions extracted from an untrusted descriptor at read time.
    key = DeclarationKey("neutral.assets", "swatch", "1")
    owner, media, version = "neutral.art", "image/x-portable-pixmap", "P3"
    body = b"P3\n1 1\n255\n0 128 0\n"
    descriptor = encode_presentation_resource(create_presentation_resource(
        body, key=key, owner_ref=owner, media_type=media, format_version=version,
        source_ref="owner-selected-swatch", license="CC0-1.0",
    ))
    selected = PresentationResourceSelection(key, owner, media, version, _pin(descriptor), _pin(body))
    return selected, descriptor, body


def _lock_pair(directory: Path, *, seed: int = 12, note: str = "source α", status: str = "static_candidate"):
    directory.mkdir(exist_ok=True)
    # Neutral static input fixture; the real registry, lock builder and writer
    # run, but no native execution or qualified production receipt is claimed.
    scenario = directory / "room.json"
    scenario.write_text('{"name":"room temperature sample"}', encoding="utf-8")
    registry = ExperimentRegistry()
    registry.register_config_base("lab", {"metadata": {"sample_count": 1, "name": "room"}})
    registry.register_evaluation_protocol(EvaluationProtocol("observe", "room sample"))
    experiment = Experiment("room", ScenarioRef("room.json"), ConfigComposition("lab"), SeedSpec((seed,)), "observe")
    lock = build_resolved_input_lock(experiment, registry, repo_root=directory, provenance={"note": note}, status=status)
    projection_path, native_path = directory / "projection.json", directory / "native.json"
    write_resolved_input_lock_artifacts(lock, projection_path=projection_path, native_input_lock_path=native_path)
    selection = InputLockEvidenceSelection("lab/input-lock", raw_sha256(projection_path.read_bytes()), lock.digest)
    return lock, selection, projection_path, native_path


def _trace(directory: Path):
    # Actual existing deterministic ReferenceSession, not synthetic terminal
    # evidence. Its producer explicitly labels the whole manifest "toy".
    session = ReferenceSession.open(
        session_id="reference", seed=12, agent_ids=("observer",), policy_ref="fixed:hold",
    )
    session.step(session.baseline, {"observer": "hold"}, observation_provenance=FIXED_PROTOCOL_PROVENANCE)
    child = session.fork(session.baseline, session.head(session.baseline), intervention={"observer": "hold"}, label="repeat")
    session.step(session.baseline, {"observer": "hold"}, observation_provenance=FIXED_PROTOCOL_PROVENANCE)
    manifest = session.manifest()
    raw = canonical_bytes(manifest.to_payload())
    path = directory / "trace.json"
    path.write_bytes(raw)
    selection = RecordedTraceSelection("reference/trace", raw_sha256(raw), manifest.digest, session.baseline.digest)
    return session, manifest, child, selection, path


_GREEN = "selected/garden.prefab.json"
_BLANK = "selected/empty.prefab.json"


def _json(value):
    return json.dumps(value, indent=2).encode("utf-8")


def _zone(name, x):
    return {"name": name, "surface": "SoftDirt", "x": x, "y": 0.0, "width": 10.0, "length": 10.0}


def selected_prefab_sources():
    source = _json({
        "scenario_name": "Selected public garden",
        "environment": {
            "time_step": 0.05,
            "terrain_type": "flat",
            "zones": [_zone("entry", 0.0)],
        },
        "entities": [],
        "imports": [{"file": _BLANK}, {"file": _GREEN}, {"file": _BLANK}],
    })
    prefabs = {_GREEN: _json({"zones": [_zone("garden", 20.0)]}), _BLANK: b"{}\n"}
    selected = PreboundPrefabScenarioSelection(
        _pin(source), tuple(PrefabSourceSelection(ref, _pin(data)) for ref, data in prefabs.items()),
    )
    return selected, source, prefabs


def selected_environment_projection(*, empty=False):
    from echelon_forge_sdk.composition.identity import encode_ascii_finite_json_bytes
    from echelon_forge_sdk.contracts.consumer_environment import StaticEnvironmentProjectionSelection
    from python.scenario.environment_substrate.manifest import (
        EnvironmentBranchMembership, EnvironmentComponent, EnvironmentGenerationMetadata,
        EnvironmentGeometry, EnvironmentManifest, EnvironmentObject, EnvironmentProjectionProfile, EnvironmentRegionExtent,
    )
    from python.scenario.environment_substrate.projection_setup import build_world_zone_projection_setup_payload
    profile_id = "garden-rectangle-v1"
    # Explicit neutral authored garden rectangle, using real manifest owner
    # types and real projection owner (no generator, compiler or World).
    zone = EnvironmentObject(
        object_id="garden:plot", catalog_ref="garden:soil", geometry=EnvironmentGeometry(
            "rect", {"x": 4.0, "y": 5.0, "width": 2.5, "length": 3.5, "heading": 0.0},
        ), branch_membership=(EnvironmentBranchMembership("terrain", "projectable", projection_profile_refs=(profile_id,)),),
        components=(EnvironmentComponent("garden:surface", "surface_material", {"surface": "SoftDirt"}),),
        layer_membership=("terrain_surface",), projection_profile_ids=(profile_id,),
        provenance={"source": "authored garden Ω", "notes": ["static", {"sample": 1}]},
    )
    profile = EnvironmentProjectionProfile(
        profile_id=profile_id, target="world_zone_definition", branch_id="terrain",
        allowed_geometry_types=("rect",), required_components=("surface_material",),
        surface_code_mapping={"SoftDirt": "SoftDirt"}, geometry_simplification="rectangle_only",
    )
    manifest = EnvironmentManifest(
        manifest_id="garden:manifest", schema_version="1", coordinate_frame="local_enu_m",
        region_extent=EnvironmentRegionExtent(0.0, 0.0, 20.0, 20.0),
        generation=EnvironmentGenerationMetadata("manual_garden", "1", 23, ("authored-static",)),
        objects=() if empty else (zone,), projection_profiles=(profile,), catalogs=("garden:soil",),
    )
    product = build_world_zone_projection_setup_payload(manifest, profile_id=profile_id)
    assert product.valid and product.payload is not None
    # Preserve authored whitespace and Unicode as exact independent raw source
    # facts. Compare the expected product in the adapter's stated finite ASCII
    # JSON representation (not a semantic digest claimed by setup owner).
    raw = json.dumps(manifest.to_metadata(), ensure_ascii=False, indent=2).encode("utf-8")
    product_bytes = encode_ascii_finite_json_bytes(product.payload.to_metadata())
    selection = StaticEnvironmentProjectionSelection(
        "authored:static-garden", manifest.manifest_id, profile_id, manifest.coordinate_frame, _pin(raw), _pin(product_bytes),
    )
    return manifest, product.payload, selection, raw, product_bytes
