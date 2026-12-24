"""Measure actual selected scalar/batch read and independent detached-buffer parsing.

Run against a maintained Native build, or from an installed paired environment
using an explicit test checkout as the script source. This is a measurement
tool, not a unit test or a speedup/throughput threshold. The Native workload,
selected owner list and immutable publication are identical in both read paths.
"""

from __future__ import annotations

import argparse
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import platform
import statistics
import sys
import time


def _fixtures():
    path = Path(__file__).with_name("consumer_neutral_owner_fixtures.py")
    spec = spec_from_file_location("batch_measurement_owner_fixture", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("owner fixtures unavailable")
    module = module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _measure(call, *, warmup: int, samples: int, repeats: int) -> dict:
    for _ in range(warmup):
        call()
    runs = []
    for _ in range(repeats):
        start = time.perf_counter_ns()
        for _ in range(samples):
            call()
        runs.append((time.perf_counter_ns() - start) / samples)
    return {"ns_per_call_by_repeat": runs, "median_ns_per_call": statistics.median(runs)}


def measure(count: int, *, warmup: int, samples: int, repeats: int) -> dict:
    from echelon_forge_sdk.composition.byte_facts import raw_sha256
    from echelon_forge_sdk.composition.declarations import ContentPin
    from echelon_forge_sdk.contracts.consumer_batch import (
        ROOM_TEMPERATURE_BATCH_SERVICE, encode_owned_float64_rows, read_owned_float64_rows,
    )
    from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
    from echelon_forge_sdk.contracts.consumer_publication import ROOM_TEMPERATURE_PUBLICATION_SERVICE
    from python.simulation.consumer_batch import RoomTemperatureBatchReadService
    from python.simulation.consumer_publication import RoomTemperatureLatestPublicationAccess
    from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner

    fixture = _fixtures()
    runtime, _, refs = fixture._worlds(count)
    owners = tuple(RoomTemperatureObservationOwner(
        runtime, runtime.runtime_entity_ref(runtime.read_room_temperature(ref)),
    ) for ref in refs)
    runtime.step_batch()
    scalar_route, batch_route = ROOM_TEMPERATURE_PUBLICATION_SERVICE, ROOM_TEMPERATURE_BATCH_SERVICE
    scalar = tuple(RoomTemperatureLatestPublicationAccess(
        owner, contract_ref=scalar_route.contract_ref, contract_version=scalar_route.contract_version,
    ) for owner in owners)
    batch = RoomTemperatureBatchReadService(
        owners, contract_ref=batch_route.contract_ref, contract_version=batch_route.contract_version,
    )

    def scalar_read():
        return tuple(reader.read_latest() for reader in scalar)

    try:
        reading = batch.read()
        assert tuple(member.publication for member in reading.members) == scalar_read()
        raw = encode_owned_float64_rows(reading.values)
        pin = PinnedByteSelection(ContentPin("raw-file-sha256.v1", raw_sha256(raw)), len(raw))
        assert read_owned_float64_rows(raw, selection=pin) == reading.values
        workload = {
            "warmup": warmup, "samples": samples, "repeats": repeats,
        }
        return {
            "world_count": count, "publication_index": 1, "shape": reading.values.shape,
            "numeric_bytes": len(reading.values.data), "validity_bytes": len(reading.values.validity),
            "detached_encoding_bytes": len(raw),
            "scalar_selected_publications": _measure(scalar_read, **workload),
            "batch_selected_publications_plus_owned_values": _measure(batch.read, **workload),
            "encode_detached_buffer": _measure(lambda: encode_owned_float64_rows(reading.values), **workload),
            "verify_pin_and_decode_detached_buffer": _measure(
                lambda: read_owned_float64_rows(raw, selection=pin), **workload,
            ),
        }
    finally:
        batch.close()
        for reader in scalar:
            reader.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--counts", default="1,8,32")
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    counts = tuple(map(int, args.counts.split(",")))
    if not (1 <= len(counts) <= 8 and all(1 <= count <= 64 for count in counts)
            and 1 <= args.warmup <= 100 and 1 <= args.samples <= 200 and 1 <= args.repeats <= 10):
        parser.error("benchmark limits exceeded")

    # In checkout mode use ordinary bootstrap; in isolated installed mode do
    # not add the repository to sys.path or silently use its Python packages.
    if not sys.flags.isolated:
        from python.runtime_bootstrap import ensure_repo_imports
        ensure_repo_imports()
    import ef_py
    from echelon_forge_sdk.contracts import consumer_batch

    result = {
        "profile": "ef.consumer.cpu_batch_measurement.v1",
        "python": sys.version, "platform": platform.platform(),
        "native_module": str(Path(ef_py.__file__).resolve()),
        "sdk_module": str(Path(consumer_batch.__file__).resolve()),
        "isolated": bool(sys.flags.isolated),
        "settings": {"warmup": args.warmup, "samples": args.samples, "repeats": args.repeats},
        "results": [measure(count, warmup=args.warmup, samples=args.samples, repeats=args.repeats)
                    for count in counts],
        "limitations": [
            "Same already-published neutral selected facts; no advancement, native vectorized mutation, or global barrier.",
            "Batch path includes ordered source metadata and validated owned numeric/mask buffers; scalar path returns publications only.",
            "Local monotonic timing, no regression threshold or device/remote/zero-copy claim.",
        ],
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
