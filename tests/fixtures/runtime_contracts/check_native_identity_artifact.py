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

from echelon_forge_sdk.composition.declarations import ContentPin  # noqa: E402
from echelon_forge_sdk.contracts.runtime_identity_projection import (  # noqa: E402
    SCHEMA_VERSION, DIGEST_PROFILE, RuntimeIdentityArtifactSelection,
)
from echelon_forge_sdk.contracts.runtime_identity_artifact_files import (  # noqa: E402
    DIGEST_NAME,
    PAYLOAD_NAME,
    read_identity_artifact_files,
)
from tools.maintenance.runtime_identity_artifacts import (  # noqa: E402
    check_identity_artifacts,
    produce_identity_artifacts,
    republish_identity_artifacts,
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
            # Actual owner-to-owner handoff: selected pair -> independently
            # reading native owner -> immutable returned artifact bytes ->
            # independently selected Python publisher/reader. No source JSON
            # reparsing or live reference lookup is needed for republication.
            selection = RuntimeIdentityArtifactSelection(
                kind, SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, expected),
            )
            read_command = [
                executable, "read-pair", str(native_out), kind,
                SCHEMA_VERSION, DIGEST_PROFILE, expected,
            ]
            returned = subprocess.run(read_command, check=False, capture_output=True, timeout=15)
            assert returned.returncode == 0, returned.stderr
            assert returned.stdout == (native_out / PAYLOAD_NAME).read_bytes()
            handoff = root / f"{kind}-handoff.json"
            handoff.write_bytes(returned.stdout)
            republished = root / f"{kind}-republished"
            verified = republish_identity_artifacts(
                native_out, republished, selection=selection, verified_payload_path=handoff,
            )
            assert verified.data == returned.stdout
            assert verified.value == value
            actual = read_identity_artifact_files(republished, selection=selection)
            assert actual.data == returned.stdout
            assert actual.selection == selection
            assert actual.value == value
            for index, bad in ((3, "unsupported-kind"), (4, "unsupported-version"),
                               (5, "other-profile"), (6, "0" * 64)):
                rejected = list(read_command)
                rejected[index] = bad
                failed = subprocess.run(rejected, check=False, capture_output=True, timeout=15)
                assert failed.returncode != 0 and not failed.stdout
            # A producer cannot override an independently selected format.
            profiled_projection = subprocess.run(
                [*project_command, SCHEMA_VERSION, DIGEST_PROFILE],
                check=False, capture_output=True, timeout=15,
            )
            assert profiled_projection.returncode == 0, profiled_projection.stderr
            assert profiled_projection.stdout == native.stdout
            for version, profile in (("unsupported-version", DIGEST_PROFILE),
                                     (SCHEMA_VERSION, "other-profile")):
                failed = subprocess.run(
                    [*project_command, version, profile], check=False, capture_output=True, timeout=15,
                )
                assert failed.returncode != 0 and not failed.stdout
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
            if kind == "runtime_identity_128":
                # New consuming read-pair path revalidates the actual sidecar
                # and payload independently, including a newline-only change.
                sidecar = native_out / DIGEST_NAME
                sidecar.write_bytes((expected + "\r\n").encode("ascii"))
                failed = subprocess.run(read_command, check=False, capture_output=True, timeout=15)
                assert failed.returncode != 0 and not failed.stdout
                sidecar.write_bytes((expected + "\n").encode("ascii"))
                candidate = native_out / PAYLOAD_NAME
                candidate.write_bytes(candidate.read_bytes() + b"\n")
                failed = subprocess.run(read_command, check=False, capture_output=True, timeout=15)
                assert failed.returncode != 0 and not failed.stdout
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
          "published and read in Python; 8/8 explicit selected Native reads and byte-identical Python "
          "republications including independently selected profile/version; 24 existing pair/source-pin "
          "refusals, 48 new incompatible selections, 2 new read-pair byte/sidecar refusals, shared BOM refusal")


if __name__ == "__main__":
    main(sys.argv[1])
