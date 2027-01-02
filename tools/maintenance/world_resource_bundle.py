"""Publish or inspect a pinned local World selection; never discover or rebuild on read."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from python.composition.byte_facts import RawFileSnapshot, raw_file_facts, raw_sha256, read_raw_file_snapshot
from python.composition.declarations import Declaration
from python.composition.identity import encode_codepoint_finite_json_bytes
from python.scenario.resource_paths import portable_resource_path, resolve_resource_child
from python.scenario.world_resources import (
    RAW_PROFILE, WorldDefinition, WorldResourceInput, compile_world_resources,
    read_pinned_world_document, read_world_bundle_selection, read_world_definition, read_world_publication,
)
from tools.maintenance.artifact_publication import publish_products, require_independent_outputs


def _label(name: str) -> str:
    if not isinstance(name, str):
        raise ValueError("world_publication.invalid_locator")
    path = portable_resource_path(name)
    if not path.parts or path.as_posix() != name:
        raise ValueError("world_publication.invalid_locator")
    return name


def _file(root: Path, name: str) -> Path:
    path = resolve_resource_child(root, _label(name), strict=True)
    if not path.is_file():
        raise ValueError("world_publication.regular_file_required")
    return path


def _inputs(root: Path, definition: WorldDefinition, inputs: dict) -> tuple[WorldResourceInput, ...]:
    if not isinstance(inputs, dict) or set(inputs) != {ref.slot for ref in definition.references}:
        raise ValueError("world_publication.input_inventory_mismatch")
    resources = {}
    snapshots: dict[str, RawFileSnapshot] = {}
    for ref in definition.references:
        row = inputs[ref.slot]
        if (not isinstance(row, dict) or set(row) != {"path", "owner_ref"}
                or not isinstance(row["owner_ref"], str) or not row["owner_ref"].strip()):
            raise ValueError("world_publication.invalid_input")
        name = _label(row["path"])
        if name not in snapshots:
            snapshots[name] = read_raw_file_snapshot(_file(root, name))
        declaration = Declaration(ref.target, ref.expected_kind, row["owner_ref"], content_pin=ref.expected_content_pin)
        resource = WorldResourceInput(declaration, snapshots[name])
        existing = resources.setdefault(ref.target, resource)
        if existing.declaration != declaration or existing.snapshot is not resource.snapshot:
            raise ValueError("world_publication.conflicting_selection")
    return tuple(resources.values())


def build_from_request(
    root: Path, file: str, sha256: str, *, output: str, reference_inputs: bool = False,
) -> dict[str, Any]:
    """Compile explicit sources only. Install the selection after all prerequisites."""
    root = Path(root).resolve(strict=True)
    destination = root / _label(output)
    request = read_pinned_world_document(_file(root, file), sha256)
    if set(request) not in ({"definition", "inputs"}, {"definition", "inputs", "previous"}):
        raise ValueError("world_publication.invalid_request")
    definition = read_world_definition(request["definition"])
    inputs = request["inputs"]
    resources = _inputs(root, definition, inputs)
    previous = None
    if "previous" in request:
        previous, _ = read_world_bundle_selection(request["previous"], project_root=root)
    bundle = compile_world_resources(definition, resources, previous=previous)
    files: dict[str, bytes] = {}

    def retain(group: str, digest: str, data: bytes, suffix: str = ".json") -> str:
        name = f"{group}/{digest}{suffix}"
        files[name] = data
        return f"{output}/{name}"

    payloads = []
    for product in bundle.products:
        body = product.snapshot
        if reference_inputs and product.role in inputs:
            # Use the selected occurrence, never a locator from a previous build.
            label = inputs[product.role]["path"]
            if raw_file_facts(_file(root, label)) != (body.sha256, body.size):
                raise ValueError("world_publication.external_input_changed")
        else:
            binary = product.role.startswith("terrain_member:") and not product.role.endswith(".json")
            label = retain("payloads", body.sha256, body.data, ".bin" if binary else ".json")
        payloads.append(label)
    selection = {
        "manifest_file": retain("manifests", bundle.manifest.sha256, bundle.manifest.data),
        "manifest_pin": {"profile": RAW_PROFILE, "digest": bundle.manifest.sha256},
        "key": definition.to_metadata()["key"], "payload_files": list(dict.fromkeys(payloads)),
    }
    receipt = bundle.build_receipt
    receipt_file = retain("receipts", receipt.sha256, receipt.data)
    data = encode_codepoint_finite_json_bytes(selection)
    digest = raw_sha256(data)
    selection_file = retain("selections", digest, data)
    require_independent_outputs(
        [root / file, *(item.snapshot.path for item in resources)],
        (destination / name for name in files), label="World publication",
    )
    publish_products(destination, files, immutable=True)
    return {"world_bundle": selection, "selection_file": selection_file, "selection_sha256": digest,
            "receipt_file": receipt_file, "receipt_sha256": receipt.sha256}


def inspect_publication(root: Path, file: str, sha256: str) -> dict[str, Any]:
    """Return static inspection data, not a simulation or a capability grant."""
    bundle, selection = read_world_publication(Path(root), _label(file), sha256)
    products = json.loads(bundle.product("derived_products").snapshot.data)["products"]
    report = {"manifest_pin": selection["manifest_pin"], "key": selection["key"], "no_runtime_admission": True,
              "indexes": {row["product_kind"]: row["entries"] for row in products}}
    for product in bundle.products:
        if product.role == "environment_lineage":
            # Already admitted by the historical reader. Never import a producer
            # or follow source locators to explain how this selection was made.
            report["environment_lineage"] = json.loads(product.snapshot.data)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    build = commands.add_parser("build")
    build.add_argument("--output", required=True)
    build.add_argument("--reference-inputs", action="store_true", help="Require original passthrough files on read")
    for command in (build, commands.add_parser("inspect")):
        command.add_argument("--root", required=True, type=Path)
        command.add_argument("--file", required=True, help="Root-relative request (build) or selection (inspect)")
        command.add_argument("--sha256", required=True, help="Independent raw digest of --file")
    args = vars(parser.parse_args())
    action = args.pop("action")
    try:
        result = build_from_request(**args) if action == "build" else inspect_publication(**args)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    main()
