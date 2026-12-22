"""Actual Python authoring -> standalone native static consumer qualification."""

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
            # The detached ref and payload are independently checked against
            # the original externally selected digest, not a local override.
            sidecar = out / DIGEST_NAME
            sidecar.write_bytes((digest + "\r\n").encode("ascii"))
            assert subprocess.run(command, check=False, capture_output=True, timeout=15).returncode != 0
            sidecar.write_bytes((digest + "\n").encode("ascii"))
            payload = out / PAYLOAD_NAME
            payload.write_bytes(payload.read_bytes() + b"\n")
            assert subprocess.run(command, check=False, capture_output=True, timeout=15).returncode != 0
    print("8/8 passive Python-produced pairs native-checked; 16 refusal cases")


if __name__ == "__main__":
    main(sys.argv[1])
