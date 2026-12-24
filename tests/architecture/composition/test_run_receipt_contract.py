"""Existing RunReceipt v1 owner and its distinct digest/qualification boundaries."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from python.runtime_contracts import authority, run_receipt
from echelon_forge_sdk.composition.identity import authority_digest_sha256, canonical_v2_bytes
from python.runtime_contracts.run_receipt import RunReceiptError, validate_run_receipt, validate_run_receipt_payload
from tests.support.run_receipt_qualification import build_run_receipt
from python.runtime_contracts.run_receipt_specifications import DOMAIN, MEDIA_TYPE, run_receipt_schema
from tools.maintenance.generate_run_receipt_contract import OUTPUT, render_schema

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = Path(__file__).with_name("fixtures") / "run_receipt.v1.json"


def _vector():
    return json.loads(FIXTURE.read_bytes())


def _envelope():
    return json.loads(_vector()["canonical_envelope_json"])


def test_receipt_schema_exact_bytes_and_fresh_snapshots():
    import jsonschema

    expected = (ROOT / OUTPUT).read_bytes()
    assert render_schema().encode("utf-8") == expected
    assert run_receipt_schema() == json.loads(expected)
    schema = run_receipt_schema()
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(schema).validate(_envelope())
    schema["$defs"]["sha256"]["pattern"] = "forged"
    assert run_receipt_schema() == json.loads(expected)


def test_existing_receipt_vector_framing_and_qualification_rebuild():
    vector = _vector()
    envelope = _envelope()
    payload = envelope["payload"]
    assert validate_run_receipt(envelope) == envelope
    assert canonical_v2_bytes(payload) == vector["canonical_payload_bytes"].encode("utf-8")
    assert authority_digest_sha256(DOMAIN, MEDIA_TYPE, canonical_v2_bytes(payload)) == vector["payload_sha256"]
    rebuilt = build_run_receipt(**payload)
    assert canonical_v2_bytes(rebuilt) == vector["canonical_envelope_json"].encode("utf-8")


@pytest.mark.parametrize("path,bad,error", [
    (("receipt_id",), "not an identifier", "receipt_id must be an admitted identifier"),
    (("admission_binding_sha256",), "A"*64, "must be a lowercase SHA-256 digest"),
    (("writer_generation",), "01", "must be a decimal generation string"),
    (("reader_generation_min",), "9", "reader generation window is inverted"),
    (("plan_binding", "request_sha256"), "short", "plan_binding.request_sha256"),
    (("execution_scope", "world_ids"), ["z", "a"], "sorted and identity-unique"),
    (("execution_scope", "world_ids"), ["a", "a"], "sorted and identity-unique"),
    (("lifecycle", 0, "sequence"), True, "non-negative interoperable integer"),
    (("lifecycle", 0, "sequence"), 2, "contiguous from zero"),
    (("lifecycle", 0, "event"), "unadmitted", "events are not admitted"),
    (("lifecycle", 0, "event"), [], "events are not admitted"),
    (("lifecycle", 0, "durable_sequence"), 999999, "durable sequence"),
    (("completion", "durable_ack"), False, "requires a durable acknowledgement"),
    (("results", "native_validation", "accepted"), False, "completed receipt requires a validated result digest"),
    (("results", "output_artifacts"), [], "completed receipt requires at least one durable output artifact"),
    (("terminal_state",), "invented", "terminal_state is not admitted"),
    (("terminal_state",), {}, "terminal_state is not admitted"),
    (("retention_class",), "invented", "retention_class is not admitted"),
    (("retention_class",), [], "retention_class is not admitted"),
    (("results", "output_artifacts", 0, "retention_class"), [], "retention class is not admitted"),
])
def test_receipt_owner_rejects_invalid_scalar_reference_and_completion_policy(path, bad, error):
    payload = _envelope()["payload"]
    target = payload
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = bad
    with pytest.raises(RunReceiptError, match=error):
        validate_run_receipt_payload(payload)


@pytest.mark.parametrize("field,bad,error", [
    ("payload_sha256", "0"*64, "detached payload digest mismatch"),
    ("domain", "wrong", "envelope profile, domain, or media type mismatch"),
    ("payload", {}, "payload fields are not exact"),
    ("signatures", None, "envelope signatures must be an array"),
])
def test_receipt_envelope_owner_rejects_tampering(field, bad, error):
    envelope = _envelope()
    envelope[field] = bad
    with pytest.raises(RunReceiptError, match=error):
        validate_run_receipt(envelope)


@pytest.mark.static_check
def test_synthetic_issuance_and_legacy_adapter_live_outside_production_package():
    """The actual source package must not expose qualification builders."""
    for retired_module in (
        "python.runtime_contracts.authority_qualification",
        "python.runtime_contracts.run_receipt_qualification",
    ):
        assert importlib.util.find_spec(retired_module) is None
    assert not hasattr(authority, "adapt_current_resolved_manifest")
    assert not hasattr(run_receipt, "build_run_receipt")


def test_receipt_and_input_lock_owner_paths_import_without_optional_dependencies():
    probe = """
import sys
from python.experiment.input_lock_artifacts import load_resolved_input_lock_artifacts
from python.experiment.resolved_input_lock import load_resolved_input_lock_path
from python.runtime_contracts import authority, run_receipt
for name in ("tools", "tests", "numpy", "gymnasium", "torch", "ef_py", "jsonschema", "python.rl"):
    assert not any(value == name or value.startswith(name + ".") for value in sys.modules), name
"""
    subprocess.run([sys.executable, "-S", "-B", "-c", probe], cwd=ROOT, check=True)
