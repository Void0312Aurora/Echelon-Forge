#!/usr/bin/env python3
"""One dependency-ordered Runtime artifact graph and explicit stdlib producer."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Callable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]
RESOURCE_ROOT = REPO_ROOT / "python/simulation/composition"
if __package__ in (None, ""):
    sys.path.insert(0, str(REPO_ROOT))

from tools.maintenance.artifact_publication import publish_products, require_independent_outputs


def _confined(root: Path, candidate: Path, label: str) -> Path:
    root = root.resolve(strict=True)
    target = candidate.resolve(strict=True)
    if target == root or not target.is_relative_to(root):
        raise ValueError(f"{label} escapes its repository root")
    if not target.is_file():
        raise ValueError(f"{label} is not a regular file")
    return target


def _read_resource(root: Path, relative: str, label: str, inputs: list[Path] | None = None) -> bytes:
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts or "\\" in relative:
        raise ValueError(f"{label} escapes its repository root")
    source = _confined(root, root / path, label)
    if inputs is not None:
        inputs.append(source)
    return source.read_bytes()


def _source_inventory(
    expected: Mapping[str, bytes] | None = None, *, inputs: list[Path] | None = None,
) -> dict[str, bytes]:
    from python.simulation.composition.package_provenance import SOURCE_INVENTORY_PATHS

    # Future generated source bytes are used only for discarded preflight.
    # Actual published producer evidence comes from the executing checkout.
    return {
        name: expected[name] if expected is not None and name in expected
        else _read_resource(REPO_ROOT, name, "producer source inventory", inputs)
        for name in SOURCE_INVENTORY_PATHS
    }


def _compile_package(
    descriptor_bytes: bytes,
    read_resource: Callable[[str, str], bytes],
    read_artifact: Callable[[str, str], bytes],
    inventory: Mapping[str, bytes],
) -> dict[str, bytes]:
    from python.simulation.composition import package, producer

    parse = package.parse_runtime_package_json
    descriptor = parse(descriptor_bytes, "runtime package descriptor")
    admitted = package.define_runtime_package(descriptor)
    dependencies = {row["dependency_id"]: row for row in admitted["dependencies"]}
    prof = admitted["profile"]
    profile_bytes = read_resource(dependencies[prof["definition_dependency_id"]]["path"], "profile definition path")
    bundle_bytes = read_resource(dependencies[prof["bundle_dependency_id"]]["path"], "profile bundle path")
    overlays = []
    for row in admitted["overlays"]:
        data = read_resource(row["path"], f"overlay path {row['overlay_id']}")
        overlays.append({"overlay": parse(data, "configuration overlay"), "bytes": data})
    resolved = package.resolve_runtime_package(
        descriptor=descriptor, descriptor_bytes=descriptor_bytes,
        profile=parse(profile_bytes, "profile definition"), profile_definition_bytes=profile_bytes,
        profile_bundle=parse(bundle_bytes, "profile bundle"), profile_bundle_bytes=bundle_bytes,
        overlays=overlays,
    )
    raw = {
        name: read_artifact(row["path"], f"bundle artifact path {name}")
        for name, row in resolved["profile_bundle"]["artifacts"].items()
    }
    return producer.produce_runtime_package(resolved, raw, source_inventory=inventory)


def package_outputs(
    descriptor_path: Path, resource_root: Path, artifact_root: Path, *, output_dir: Path | None = None,
) -> dict[str, bytes]:
    # Track actual reads, including relocated members. Neither the default
    # fixture names nor the producer's emitted receipts describe those paths.
    descriptor = _confined(resource_root, descriptor_path, "runtime package descriptor")
    inputs = [descriptor]
    products = _compile_package(
        descriptor.read_bytes(),
        lambda name, label: _read_resource(resource_root, name, label, inputs),
        lambda name, label: _read_resource(artifact_root, name, label, inputs),
        _source_inventory(inputs=inputs),
    )
    if output_dir is not None:
        require_independent_outputs(inputs, (output_dir / name for name in products), label="runtime package")
    return products


def _maintained_products() -> dict[str, bytes]:
    from python.simulation.composition.artifacts import default_owner_products
    from python.simulation.composition.registry_metadata import parse_registry_metadata
    from tools.maintenance.generate_engine_registration_metadata import REGISTRY_SOURCE_PATH
    from tools.maintenance.generate_runtime_authority_contracts import generated_artifacts as authority_products
    from tools.maintenance.generate_run_receipt_contract import OUTPUT as receipt_path, render_schema
    from tools.maintenance.mechanism_reference_composition import generated_artifacts as reference_products

    source = REGISTRY_SOURCE_PATH.read_text(encoding="utf-8")
    products = default_owner_products(source)
    supplemental = {
        **{path.relative_to(REPO_ROOT).as_posix(): value.encode("utf-8")
           for path, value in reference_products(registry_metadata=parse_registry_metadata(source)).items()},
        **{path.as_posix(): value for path, value in authority_products().items()},
        receipt_path.as_posix(): render_schema().encode("utf-8"),
    }
    if set(products) & set(supplemental):
        raise ValueError("duplicate product in maintained Runtime artifact graph")
    products.update(supplemental)
    return products


def _maintenance(*, check: bool) -> None:
    from python.simulation.composition.artifacts import RESOURCES
    from python.simulation.composition.package import DEFAULT_DESCRIPTOR_PATH
    from python.simulation.composition.producer import OUTPUT_NAMES

    products = _maintained_products()
    preflight = _compile_package(
        products[RESOURCES + DEFAULT_DESCRIPTOR_PATH],
        lambda name, label: products[RESOURCES + name],
        lambda name, label: products[name],
        _source_inventory(expected=products),
    )
    if tuple(preflight) != OUTPUT_NAMES:
        raise ValueError("Runtime producer output contract changed")
    if check:
        stale = [name for name, expected in products.items()
                 if not (REPO_ROOT / name).is_file()
                 or (REPO_ROOT / name).read_bytes() != expected]
        if stale:
            raise ValueError("stale Runtime composition artifacts: " + ", ".join(stale))
    else:
        publish_products(REPO_ROOT, products)
    actual = package_outputs(RESOURCE_ROOT / DEFAULT_DESCRIPTOR_PATH, RESOURCE_ROOT, REPO_ROOT)
    if preflight != actual:
        raise ValueError("Runtime artifact graph preflight differs from actual handoff")
    print(f"Runtime composition artifacts {'match' if check else 'generated'} ({len(products)} products; ten-file handoff validated)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("generate", help="regenerate the ordered repository artifact graph")
    commands.add_parser("check", help="verify exact product bytes and actual handoff")
    produce = commands.add_parser("produce", help="produce the ten validated handoff files")
    produce.add_argument("--package", type=Path, required=True)
    produce.add_argument("--out", type=Path, required=True)
    produce.add_argument("--resource-root", type=Path, default=RESOURCE_ROOT)
    produce.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)
    try:
        if args.command == "produce":
            products = package_outputs(args.package, args.resource_root, args.repo_root, output_dir=args.out)
            publish_products(args.out, products)
            print(args.out.absolute())
        else:
            _maintenance(check=args.command == "check")
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(f"Runtime composition artifacts: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
