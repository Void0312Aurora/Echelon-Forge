from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from python.experiment.definition import (
    ConfigComposition,
    EvaluationProtocol,
    Experiment,
    ExperimentRegistry,
    ScenarioRef,
    SeedSpec,
)
from python.experiment.input_lock_artifacts import (
    load_resolved_input_lock_artifacts,
    write_resolved_input_lock_artifacts,
)
from python.experiment.resolved_input_lock import (
    InputLockError,
    ResolvedInputLock,
    assert_run_receipt_input_lock_binding,
    assert_run_receipt_input_lock_path,
    build_resolved_input_lock,
    canonical_json_bytes,
    load_resolved_input_lock_path,
)
from tests.support.run_receipt_qualification import build_run_receipt


def _candidate(*, seed=239, **kwargs):
    registry = ExperimentRegistry()
    registry.register_config_base("artifact_test", {"n_envs": 1})
    registry.register_evaluation_protocol(EvaluationProtocol("smoke", "bounded smoke"))
    experiment = Experiment(
        "artifact_test",
        ScenarioRef("scenarios/test/test_free_fall.json"),
        ConfigComposition("artifact_test"),
        SeedSpec((seed,)),
        "smoke",
    )
    return build_resolved_input_lock(experiment, registry, **kwargs)


def test_exported_pair_reuses_projection_and_native_payload_identity(tmp_path):
    candidate = _candidate(provenance={"note": "输入锁"})
    original = candidate.as_dict()
    projection = tmp_path / "resolved-experiment.json"
    payload = tmp_path / "native-input-lock.json"
    write_resolved_input_lock_artifacts(
        candidate, projection_path=projection, native_input_lock_path=payload
    )
    assert projection.read_bytes() == canonical_json_bytes(original)
    assert payload.read_bytes() == canonical_json_bytes(original["input_lock"])
    assert hashlib.sha256(payload.read_bytes()).hexdigest() == candidate.digest
    assert hashlib.sha256(projection.read_bytes()).hexdigest() != candidate.digest
    assert load_resolved_input_lock_path(projection).digest == candidate.digest
    reloaded = load_resolved_input_lock_artifacts(
        projection_path=projection, native_input_lock_path=payload
    )
    assert reloaded.as_dict() == original == candidate.as_dict()
    assert reloaded.digest == candidate.digest
    # The native file intentionally is not a full resolved-experiment document.
    with pytest.raises(InputLockError, match="document_schema_invalid"):
        load_resolved_input_lock_path(payload)


def test_projection_metadata_changes_preserve_native_input_bytes(tmp_path):
    original = _candidate()
    changed = _candidate(
        status="unknown", provenance={"report_label": "another report"},
        native_runtime={"host_mode": "dark"},
    )
    projections = []
    payloads = []
    for name, candidate in (("original", original), ("changed", changed)):
        projection = tmp_path / f"{name}-projection.json"
        payload = tmp_path / f"{name}-input-lock.json"
        write_resolved_input_lock_artifacts(
            candidate, projection_path=projection, native_input_lock_path=payload
        )
        loaded = load_resolved_input_lock_artifacts(
            projection_path=projection, native_input_lock_path=payload
        )
        assert loaded.digest == original.digest
        projections.append(projection.read_bytes())
        payloads.append(payload.read_bytes())
    assert projections[0] != projections[1]
    assert payloads[0] == payloads[1]


@pytest.mark.parametrize("damage", ["wrong_lock", "projection_bytes", "noncanonical", "corrupt"])
def test_pair_rejects_native_artifact_identity_changes(tmp_path, damage):
    candidate = _candidate()
    projection = tmp_path / "projection.json"
    payload = tmp_path / "input-lock.json"
    write_resolved_input_lock_artifacts(
        candidate, projection_path=projection, native_input_lock_path=payload
    )
    damaged = {
        "wrong_lock": canonical_json_bytes(_candidate(seed=240).as_dict()["input_lock"]),
        "projection_bytes": projection.read_bytes(),
        "noncanonical": json.dumps(candidate.as_dict()["input_lock"], indent=2).encode(),
        "corrupt": b"not-json",
    }
    payload.write_bytes(damaged[damage])
    with pytest.raises(InputLockError, match="native_artifact_digest_mismatch"):
        load_resolved_input_lock_artifacts(
            projection_path=projection, native_input_lock_path=payload
        )


@pytest.mark.parametrize("missing", ["projection", "payload"])
def test_pair_rejects_missing_artifact(tmp_path, missing):
    projection = tmp_path / "projection.json"
    payload = tmp_path / "input-lock.json"
    write_resolved_input_lock_artifacts(
        _candidate(), projection_path=projection, native_input_lock_path=payload
    )
    (projection if missing == "projection" else payload).unlink()
    with pytest.raises(InputLockError, match="unreadable"):
        load_resolved_input_lock_artifacts(
            projection_path=projection, native_input_lock_path=payload
        )


def test_export_rejects_aliased_paths_before_writing(tmp_path):
    artifact = tmp_path / "input-lock.json"
    artifact.write_bytes(b"existing file")
    with pytest.raises(InputLockError, match="artifact_paths_must_differ"):
        write_resolved_input_lock_artifacts(
            _candidate(), projection_path=artifact,
            native_input_lock_path=artifact.parent / "." / artifact.name,
        )
    assert artifact.read_bytes() == b"existing file"


def test_export_does_not_turn_joined_evidence_into_a_pre_run_projection(tmp_path):
    candidate = _candidate()
    document = candidate.as_dict()
    document["completion_evidence"] = {}
    joined_shape = ResolvedInputLock(document, candidate.digest)
    projection = tmp_path / "projection.json"
    payload = tmp_path / "input-lock.json"
    with pytest.raises(InputLockError, match="unjoined_projection_required"):
        write_resolved_input_lock_artifacts(
            joined_shape, projection_path=projection, native_input_lock_path=payload
        )
    assert not projection.exists() and not payload.exists()


def test_codepoint_finite_profile_preserves_measured_pre_migration_file_facts(tmp_path):
    registry = ExperimentRegistry()
    registry.register_config_base("installed_readback", {
        "n_envs": 1, "metadata": {
            "unicode": "e\u0301", "number": -0.0, "nested": {"\U00010000": 1.0, "\ue000": 2},
        },
    })
    registry.register_evaluation_protocol(EvaluationProtocol("smoke", "bounded smoke"))
    experiment = Experiment(
        "installed_readback", ScenarioRef("scenarios/test/test_free_fall.json"),
        ConfigComposition("installed_readback"), SeedSpec((239,)), "smoke",
    )
    candidate = build_resolved_input_lock(experiment, registry, provenance={"note": "输入锁"})
    projection = tmp_path / "projection.json"
    payload = tmp_path / "input-lock.json"
    write_resolved_input_lock_artifacts(candidate, projection_path=projection, native_input_lock_path=payload)
    # Actual source-owner observations at baseline 4c671f1, not new digests
    # derived from the replacement encoding implementation.
    assert candidate.digest == "15ce646fd3c89b56b857cb32fefef6037e9166ab010b5cc144d04f0b471c0174"
    assert len(payload.read_bytes()) == 313
    assert hashlib.sha256(payload.read_bytes()).hexdigest() == candidate.digest
    assert len(projection.read_bytes()) == 661
    assert hashlib.sha256(projection.read_bytes()).hexdigest() == "044216d1f13bb6066c27a8f59d9aa60cd401212aa470d7c16835cd87c69d77bc"
    assert load_resolved_input_lock_artifacts(
        projection_path=projection, native_input_lock_path=payload,
    ) == candidate


def test_input_lock_profile_retains_distinct_owner_admission_and_number_spelling():
    from python.composition.identity import canonical_v2_bytes

    sample = {"\U00010000": 1.0, "\ue000": -0.0}
    assert canonical_json_bytes(sample) == '{"\ue000":-0.0,"\U00010000":1.0}'.encode()
    assert canonical_json_bytes(sample) != canonical_v2_bytes(sample)
    for value in ({"": 1}, {1: 2}, {"set": {1}}):
        with pytest.raises(TypeError):
            canonical_json_bytes(value)
    for nonfinite in (float("nan"), float("inf"), -float("inf")):
        with pytest.raises(ValueError):
            canonical_json_bytes({"number": nonfinite})


@pytest.mark.parametrize("status", ["unadmitted", []])
def test_unjoined_projection_reader_keeps_experiment_owner_error(tmp_path, status):
    document = _candidate().as_dict()
    document["status"] = status
    path = tmp_path / "projection.json"
    path.write_bytes(canonical_json_bytes(document))
    with pytest.raises(InputLockError):
        load_resolved_input_lock_path(path)


def test_unjoined_projection_reader_keeps_experiment_path_error():
    with pytest.raises(InputLockError):
        load_resolved_input_lock_path("invalid\x00path")


def _receipt_envelope(resolved_input_lock_digest: str) -> dict:
    vector = json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "tests/architecture/composition/fixtures/run_receipt.v1.json"
        ).read_text(encoding="utf-8")
    )
    payload = json.loads(vector["canonical_envelope_json"])["payload"]
    payload["inputs"]["artifacts"]["resolved_input_lock"] = resolved_input_lock_digest
    return build_run_receipt(**payload)


def test_receipt_input_lock_binding_accepts_maintained_envelope(tmp_path):
    candidate = _candidate()
    projection = tmp_path / "resolved.json"
    payload = tmp_path / "input-lock.json"
    receipt_path = tmp_path / "receipt.json"
    write_resolved_input_lock_artifacts(
        candidate, projection_path=projection, native_input_lock_path=payload
    )
    loaded = load_resolved_input_lock_path(projection)
    receipt = _receipt_envelope(candidate.digest)
    assert assert_run_receipt_input_lock_binding(loaded, receipt) is None
    receipt_path.write_bytes(canonical_json_bytes(receipt))
    assert assert_run_receipt_input_lock_path(loaded, receipt_path) is None


def test_receipt_input_lock_binding_rejects_digest_mismatch(tmp_path):
    candidate = _candidate()
    projection = tmp_path / "resolved.json"
    payload = tmp_path / "input-lock.json"
    write_resolved_input_lock_artifacts(
        candidate, projection_path=projection, native_input_lock_path=payload
    )
    loaded = load_resolved_input_lock_path(projection)
    with pytest.raises(InputLockError, match="receipt_input_binding_mismatch"):
        assert_run_receipt_input_lock_binding(loaded, _receipt_envelope("0" * 64))


def test_receipt_input_lock_binding_rejects_invalid_receipt_envelope():
    candidate = _candidate()
    with pytest.raises(InputLockError, match="receipt_invalid"):
        assert_run_receipt_input_lock_binding(candidate, {"payload": {}})
