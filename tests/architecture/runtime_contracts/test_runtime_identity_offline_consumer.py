"""Actual detached artifact consumption from relocated stdlib owner sources.

The interpreter has no repository import path, maintenance tools, installed
wheel or native runtime. This qualifies a source-based adopter of the exact
P3-B profile; neither wheel installation nor live reference validity.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.runtime_identity_artifact_files import DIGEST_NAME, PAYLOAD_NAME
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    DIGEST_PROFILE,
    MAX_ARTIFACT_BYTES,
    SCHEMA_VERSION,
    RuntimeIdentityArtifactSelection,
)
from tools.maintenance.runtime_identity_artifacts import (
    produce_identity_artifacts,
    republish_identity_artifacts,
)


_ROOT = Path(__file__).resolve().parents[3]
_KIND = "runtime_identity_128"
_VALUE = {"high": 2**64 - 1, "low": 2**53 + 1}

# The harness models an independent process with the selected owner sources
# and an external copy of the example only. Refuse import-path mutation,
# imports from the original checkout and any new non-stdlib dependency.
_ISOLATED_CONSUMER = """
import runpy
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve(strict=True)
example = Path(sys.argv[2]).resolve(strict=True)
sys.argv = [str(example), *sys.argv[3:]]
sys.path.insert(0, str(root))
path = tuple(sys.path)
startup = frozenset(sys.modules)
assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
assert not Path.cwd().resolve().is_relative_to(root)
assert not example.is_relative_to(root)
main = runpy.run_path(str(example))["main"]
status = main()
assert tuple(sys.path) == path
for name, module in sys.modules.items():
    if name == "echelon_forge_sdk" or name.startswith("echelon_forge_sdk."):
        location = Path(module.__file__).resolve(strict=True)
        assert location.is_relative_to(root), (name, location)
    elif name not in startup:
        assert name.split(".", 1)[0] in sys.stdlib_module_names, name
        location = getattr(module, "__file__", None)
        assert location is None or not Path(location).resolve().is_relative_to(root)
assert "echelon_forge_sdk.client.offline" in sys.modules
assert "echelon_forge_sdk.contracts.consumer_capabilities" in sys.modules
assert "echelon_forge_sdk.contracts.runtime_identity_projection" in sys.modules
assert "echelon_forge_sdk.contracts.runtime_identity_artifact_files" in sys.modules
raise SystemExit(status)
"""


@pytest.fixture
def consumer(tmp_path):
    root = tmp_path / "selected-owner-sources"
    external = tmp_path / "independent-tool"
    external.mkdir()
    sources = [
        _ROOT / "echelon_forge_sdk/__init__.py",
        *(_ROOT / "echelon_forge_sdk/composition").glob("*.py"),
        *(_ROOT / "echelon_forge_sdk/client" / name for name in ("__init__.py", "offline.py")),
        *(_ROOT / "echelon_forge_sdk/contracts" / name for name in (
            "__init__.py", "runtime_identity_projection.py", "runtime_identity_artifact_files.py",
            "consumer_capabilities.py",
        )),
    ]
    for source in sources:
        target = root / source.relative_to(_ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    example = external / "read_runtime_identity_artifact.py"
    shutil.copyfile(_ROOT / "examples/consumer" / example.name, example)

    def read(artifacts, digest, *, kind=_KIND, version=SCHEMA_VERSION, profile=DIGEST_PROFILE):
        return subprocess.run(
            [
                sys.executable, "-I", "-S", "-B", "-c", _ISOLATED_CONSUMER, str(root), str(example),
                "--artifact-dir", str(artifacts), "--kind", kind,
                "--schema-version", version, "--digest-profile", profile,
                "--sha256", digest,
            ],
            cwd=external, capture_output=True, check=False, timeout=30,
        )

    return read


def _produce(tmp_path, *, value=_VALUE):
    path = tmp_path / "source.json"
    raw = json.dumps(value).encode("utf-8")
    path.write_bytes(raw)
    artifacts = tmp_path / "artifact"
    digest = produce_identity_artifacts(
        path, artifacts, kind=_KIND, expected_source_sha256=hashlib.sha256(raw).hexdigest(),
    )
    return artifacts, digest


def test_isolated_consumer_returns_exact_bytes_to_owner(tmp_path, consumer):
    artifacts, digest = _produce(tmp_path)
    result = consumer(artifacts, digest)
    assert result.returncode == 0, result.stderr
    assert result.stdout == (artifacts / PAYLOAD_NAME).read_bytes()
    assert hashlib.sha256(result.stdout).hexdigest() == digest
    assert json.loads(result.stdout)["value"] == {
        "high": str(_VALUE["high"]), "low": str(_VALUE["low"]),
    }
    # An existing producer independently verifies the external handoff before
    # publication. It never trusts a consumer claim or a reserialized value.
    external_payload = tmp_path / "external-payload.json"
    external_payload.write_bytes(result.stdout)
    selection = RuntimeIdentityArtifactSelection(_KIND, SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, digest))
    copied = tmp_path / "republished"
    received = republish_identity_artifacts(
        artifacts, copied, selection=selection, verified_payload_path=external_payload,
    )
    assert received.value == _VALUE
    assert (copied / PAYLOAD_NAME).read_bytes() == result.stdout
    assert (copied / DIGEST_NAME).read_bytes() == (artifacts / DIGEST_NAME).read_bytes()


@pytest.mark.parametrize("changed", [
    "digest", "payload", "noncanonical-pinned", "missing-digest", "missing-payload", "stale", "oversize",
])
def test_isolated_consumer_refuses_changed_or_absent_pair(tmp_path, consumer, changed):
    artifacts, digest = _produce(tmp_path)
    payload = artifacts / PAYLOAD_NAME
    sidecar = artifacts / DIGEST_NAME
    if changed == "digest":
        sidecar.write_bytes(digest.encode("ascii") + b"\r\n")
    elif changed == "payload":
        payload.write_bytes(payload.read_bytes() + b"\n")
    elif changed == "noncanonical-pinned":
        noncanonical = payload.read_bytes() + b"\n"
        payload.write_bytes(noncanonical)
        digest = hashlib.sha256(noncanonical).hexdigest()
        sidecar.write_bytes((digest + "\n").encode("ascii"))
    elif changed == "missing-digest":
        sidecar.unlink()
    elif changed == "missing-payload":
        payload.unlink()
    elif changed == "stale":
        # Both files are replaced with a different *valid* pair; the consumer's
        # unchanged independently selected pin must still be authoritative.
        _, new_digest = _produce(tmp_path, value={"high": 3, "low": 4})
        assert new_digest != digest
    else:
        oversize = b"x" * (MAX_ARTIFACT_BYTES + 1)
        payload.write_bytes(oversize)
        # Even a caller-selected pin matching the entire oversized payload
        # cannot override the maintained reader limit.
        digest = hashlib.sha256(oversize).hexdigest()
        sidecar.write_bytes((digest + "\n").encode("ascii"))
    result = consumer(artifacts, digest)
    assert result.returncode == 1
    assert not result.stdout
    assert b"detached identity artifact read failed:" in result.stderr
    if changed == "oversize":
        assert b"does not match expected bytes" in result.stderr


@pytest.mark.parametrize("changed", [
    {"kind": "not-a-kind"}, {"version": "future-version"}, {"profile": "unknown-profile"},
])
def test_isolated_consumer_refuses_unsupported_selection_before_file_access(tmp_path, consumer, changed):
    result = consumer(tmp_path / "absent-pair", "0" * 64, **changed)
    assert result.returncode == 1
    assert not result.stdout
    assert b"unsupported runtime identity" in result.stderr
    assert b"No such file" not in result.stderr


def test_isolated_consumer_refuses_independently_selected_wrong_kind_and_pin(tmp_path, consumer):
    artifacts, digest = _produce(tmp_path)
    for result in (
        consumer(artifacts, digest, kind="runtime_host_identity"),
        consumer(artifacts, "0" * 64),
        consumer(artifacts, digest.upper()),
    ):
        assert result.returncode == 1
        assert not result.stdout
        assert b"detached identity artifact read failed:" in result.stderr
