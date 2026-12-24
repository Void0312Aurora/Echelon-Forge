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
