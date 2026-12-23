"""Actual bidirectional Python/native static artifact handoff qualification."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from tools.maintenance.runtime_identity_artifacts import (  # noqa: E402
    DIGEST_NAME,
    PAYLOAD_NAME,
    check_identity_artifacts,
    produce_identity_artifacts,
)

WORD = {"high": 2**64 - 1, "low": 2**53 + 1}
HOST = {"host_id": WORD, "boot_id": {"high": 11, "low": 12}}
INCARNATION = {"host": HOST, "incarnation_epoch": 21}
WORLD = {"incarnation": INCARNATION, "world_slot": 0, "world_generation": 31}
ENTITY = {"world": WORLD, "entity_id": 41, "entity_generation": 42}
EPISODE = {"world": WORLD, "episode_id": {"high": 51, "low": 52}, "episode_generation": 53}
REQUEST = {"episode": EPISODE, "request_sequence": 61}
VALUES = {
    "runtime_identity_128": WORD,
    "runtime_host_identity": HOST,
    "runtime_incarnation_ref": INCARNATION,
    "runtime_world_ref": WORLD,
    "runtime_entity_ref": ENTITY,
    "runtime_episode_ref": EPISODE,
    "runtime_request_ref": REQUEST,
    "runtime_result_ref": {"request": REQUEST},
}


def main(executable: str) -> None:
    with tempfile.TemporaryDirectory(prefix="ef-passive-identity-") as directory:
        root = Path(directory)
        for kind, value in VALUES.items():
            source = root / f"{kind}.json"
            raw = json.dumps(value).encode("utf-8")
            source.write_bytes(raw)
            out = root / kind
            digest = produce_identity_artifacts(
                source, out, kind=kind, expected_source_sha256=hashlib.sha256(raw).hexdigest(),
            )
            expected = hashlib.sha256((out / PAYLOAD_NAME).read_bytes()).hexdigest()
            assert digest == expected
            command = [executable, str(out), kind, expected]
            result = subprocess.run(command, check=False, capture_output=True, timeout=15)
            assert result.returncode == 0, result.stderr
            assert b"verified passive identity artifact" in result.stdout
            # The independently pinned bare, full-width JSON input is now
            # actually projected by the native tool. A real Python publisher
            # consumes the exact native bytes after independently validating
            # the same source and kind; the normal Python reader reads the pair.
            project_command = [
                executable, "project-source", str(source), kind, hashlib.sha256(raw).hexdigest(),
            ]
            native = subprocess.run(project_command, check=False, capture_output=True, timeout=15)
            assert native.returncode == 0, native.stderr
            assert native.stdout == (out / PAYLOAD_NAME).read_bytes()
            projection = root / f"{kind}.native.json"
            projection.write_bytes(native.stdout)
            native_out = root / f"{kind}-native"
            native_digest = produce_identity_artifacts(
                source, native_out, kind=kind, expected_source_sha256=hashlib.sha256(raw).hexdigest(),
                projected_payload_path=projection,
            )
            assert native_digest == expected
            assert (native_out / PAYLOAD_NAME).read_bytes() == native.stdout
            assert check_identity_artifacts(
                native_out, expected_kind=kind, expected_sha256=expected,
            ) == value
            wrong = subprocess.run(
                [*project_command[:-1], "0" * 64], check=False, capture_output=True, timeout=15,
            )
            assert wrong.returncode != 0 and not wrong.stdout

            # The detached ref and payload are independently checked against
            # the original externally selected digest, not a local override.
            sidecar = out / DIGEST_NAME
            sidecar.write_bytes((digest + "\r\n").encode("ascii"))
            assert subprocess.run(command, check=False, capture_output=True, timeout=15).returncode != 0
            sidecar.write_bytes((digest + "\n").encode("ascii"))
            payload = out / PAYLOAD_NAME
            payload.write_bytes(payload.read_bytes() + b"\n")
            assert subprocess.run(command, check=False, capture_output=True, timeout=15).returncode != 0
        # The prior Python source reader rejects a UTF-8 BOM even when pinned.
        # The native authoring path must agree rather than emit an unusable body.
        bom_source = root / "bom.json"
        bom_raw = b"\xef\xbb\xbf" + json.dumps(WORD).encode("utf-8")
        bom_source.write_bytes(bom_raw)
        bom_pin = hashlib.sha256(bom_raw).hexdigest()
        bom_native = subprocess.run(
            [executable, "project-source", str(bom_source), "runtime_identity_128", bom_pin],
            check=False, capture_output=True, timeout=15,
        )
        assert bom_native.returncode != 0 and not bom_native.stdout
        try:
            produce_identity_artifacts(
                bom_source, root / "bom-out", kind="runtime_identity_128", expected_source_sha256=bom_pin,
            )
        except ValueError:
            assert not (root / "bom-out").exists()
        else:
            raise AssertionError("Python unexpectedly accepted a BOM source")
    print("8/8 passive Python-produced pairs native-checked; 8/8 native-produced payloads "
          "published and read in Python; 24 pair/source-pin refusals plus a shared BOM refusal")


if __name__ == "__main__":
    main(sys.argv[1])
