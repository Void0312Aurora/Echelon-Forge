"""Isolated installed-wheel consumer of the maintained pure Runtime owners.

Invoke from outside the checkout with an installed wheel and python -I.
The caller explicitly supplies retained repository fixture/native registry
inputs and producer source inventory; the wheel need not install maintenance
commands, the repository fixture tree, or a standalone producer CLI.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.abc
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import zipfile


class _NoOptionalRuntimeImports(importlib.abc.MetaPathFinder):
    """The pure owner consumer must work before optional modules are installed."""

    def find_spec(self, fullname: str, path=None, target=None):
        if fullname.partition(".")[0] in {
            "tools", "tests", "ef_py", "numpy", "gymnasium", "jsonschema",
        }:
            raise AssertionError(f"pure Runtime owner attempted optional import: {fullname}")
        return None


def main(repo_root: Path, *, wheel: Path | None = None,
         sdk_wheel: Path | None = None, sdk_receipt: Path | None = None) -> None:
    if (wheel is None) != (sdk_wheel is None) or (wheel is None) != (sdk_receipt is None):
        raise ValueError("installed runtime consumer requires CMO wheel, SDK wheel and SDK receipt")
    import echelon_forge_sdk as sdk_package
    sys.meta_path.insert(0, _NoOptionalRuntimeImports())

    import python as installed_package
    from python.experiment.definition import (
        ConfigComposition, EvaluationProtocol, Experiment, ExperimentRegistry, ScenarioRef, SeedSpec,
    )
    from python.experiment.input_lock_artifacts import (
        load_resolved_input_lock_artifacts, write_resolved_input_lock_artifacts,
    )
    from python.experiment.resolved_input_lock import (
        build_resolved_input_lock, load_resolved_input_lock_path, validate_run_receipt_document,
    )
    from python.runtime_contracts import authority, authority_identity, run_receipt
    from python.simulation.composition import (
        evidence, manifest, package, package_provenance, plan, producer, profile,
        projection, registry_metadata,
    )

    python_package = Path(installed_package.__file__).resolve().parent
    resource_root = Path(package.__file__).resolve().parent
    if wheel is not None:
        assert python_package.is_relative_to(Path(sys.prefix).resolve()), python_package
        assert not python_package.is_relative_to(repo_root), python_package

    sdk_root = Path(sdk_package.__file__).resolve().parent.parent
    inventory = {
        name: ((sdk_root if name.startswith("echelon_forge_sdk/") else
                python_package.parent if name.startswith("python/") else repo_root) / name).read_bytes()
        for name in package_provenance.SOURCE_INVENTORY_PATHS
    }
    resource_names = {
        package.DEFAULT_DESCRIPTOR_PATH,
        "profiles/default-compatibility.bundle.json",
        "profiles/default-compatibility.definition.json",
        "overlays/default-compatibility.default.v1.json",
        "contracts/runtime_package.v1.schema.json",
        "contracts/runtime_configuration_overlay.v1.schema.json",
        *(f"contracts/{name}" for name in package_provenance.provenance_schemas()),
    }
    if wheel is not None:
        from importlib.metadata import distribution
        sdk_dist = distribution("echelon-forge-consumer-sdk")
        direct = json.loads(sdk_dist.read_text("direct_url.json") or "{}")
        sdk = json.loads(sdk_receipt.read_text(encoding="utf-8"))
        assert sdk["sdk_archive_scope"] == "passed"
        assert sdk_root == python_package.parent and sdk_dist.version == sdk["version"]
        assert hashlib.sha256(sdk_wheel.read_bytes()).hexdigest() == sdk["wheel_sha256"] == direct["archive_info"]["hashes"]["sha256"]
        sdk_members = {name for name in inventory if name.startswith("echelon_forge_sdk/")}
        with zipfile.ZipFile(sdk_wheel) as archive:
            for name in sdk_members:
                raw = archive.read(name)
                assert hashlib.sha256(raw).hexdigest() == sdk["exact_sdk_source_members"][name]
                assert raw == (sdk_root / name).read_bytes() == (repo_root / name).read_bytes()
        with zipfile.ZipFile(wheel) as archive:
            names = set(archive.namelist())
            assert not sdk_members & names
            expected = {name for name in inventory if name.startswith("python/")}
            expected.update((resource_root / name).relative_to(python_package.parent).as_posix()
                            for name in resource_names)
            expected.update({
                "python/runtime_contracts/run_receipt.py",
                "python/experiment/resolved_input_lock.py",
            })
            assert expected <= names, sorted(expected - names)
            assert not any(
                name.startswith(("tools/", "tests/", "packages/cordis-runtime/"))
                or "node_modules/" in name
                or name.endswith((".mjs", "package-lock.json"))
                or name in {
                    "python/rl/runtime/resolved_input_lock_binding.py",
                    "python/runtime_contracts/authority_qualification.py",
                    "python/runtime_contracts/run_receipt_qualification.py",
                }
                for name in names
            )
            for name in expected:
                assert archive.read(name) == (python_package.parent / name).read_bytes(), name
        for retired_module in (
            "python.runtime_contracts.authority_qualification",
            "python.runtime_contracts.run_receipt_qualification",
        ):
            assert importlib.util.find_spec(retired_module) is None, retired_module
        assert not hasattr(authority, "adapt_current_resolved_manifest")
        assert not hasattr(authority, "validate_resolved_manifest")
        assert not hasattr(run_receipt, "build_run_receipt")

    parse = package.parse_runtime_package_json
    descriptor_raw = (resource_root / package.DEFAULT_DESCRIPTOR_PATH).read_bytes()
    descriptor = parse(descriptor_raw)
    admitted = package.define_runtime_package(descriptor)
    deps = {row["dependency_id"]: row for row in admitted["dependencies"]}
    definition_raw = (resource_root / deps[admitted["profile"]["definition_dependency_id"]]["path"]).read_bytes()
    bundle_raw = (resource_root / deps[admitted["profile"]["bundle_dependency_id"]]["path"]).read_bytes()
    overlays = []
    for row in admitted["overlays"]:
        raw = (resource_root / row["path"]).read_bytes()
        overlays.append({"overlay": parse(raw), "bytes": raw})
    resolved_package = package.resolve_runtime_package(
        descriptor=descriptor,
        descriptor_bytes=descriptor_raw,
        profile=parse(definition_raw),
        profile_definition_bytes=definition_raw,
        profile_bundle=parse(bundle_raw),
        profile_bundle_bytes=bundle_raw,
        overlays=overlays,
    )
    raw_artifacts = {
        name: (repo_root / pin["path"]).read_bytes()
        for name, pin in resolved_package["profile_bundle"]["artifacts"].items()
    }
    products = producer.produce_runtime_package(resolved_package, raw_artifacts, source_inventory=inventory)
    fixture_root = repo_root / "tests/architecture/composition/fixtures"
    frozen = {
        "runtime_composition_request.v1.json": "default_runtime_composition_request.v1.json",
        "admitted_catalog_lock.v1.json": "default_admitted_catalog_lock.v1.json",
        "owner_authority_registry.v1.json": "owner_authority_registry.v1.json",
        "runtime_profile_projection.v1.json": "default_runtime_profile_projection.v1.json",
        "default_compatibility_manifest.requested.json": "default_compatibility_manifest.requested.json",
        "default_compatibility_manifest.resolved.json": "default_compatibility_manifest.resolved.json",
        "default_resolved_execution_plan.v1.json": "default_resolved_execution_plan.v1.json",
    }
    assert tuple(products) == producer.OUTPUT_NAMES
    for name, fixture in frozen.items():
        assert products[name] == (fixture_root / fixture).read_bytes(), name

    request, catalog, projected, requested, resolved, closed = (
        json.loads(products[name]) for name in frozen
        if name != "owner_authority_registry.v1.json"
    )
    backend = plan.backend_provider_request(catalog, resolved)
    assert projection.validate_request(request) == []
    assert projection.validate_catalog_lock(catalog, request=request) == []
    assert projection.validate_authority_registry(json.loads(products["owner_authority_registry.v1.json"])) == []
    assert manifest.validate_manifest(requested) == []
    assert manifest.resolve_manifest(requested) == resolved
    assert profile.validate_profile_projection(projected, request, catalog, requested, resolved) == []
    plan.validate_closed_plan(closed, request, catalog, projected, backend, requested, resolved)
    authority.validate_authority_envelope(json.loads(closed["authority_envelope_json"]))
    assert authority_identity.canonical_json_bytes(json.loads(closed["authority_envelope_json"]))
    registry_source = inventory["src/core/engine/system_contribution_registry_rows.inc"].decode("utf-8")
    census = registry_metadata.parse_registry_metadata(registry_source)
    assert len(census.default_components) == 94
    assert len(census.kernel_systems) == 3
    assert len(census.default_systems) == 37
    observed = evidence.build_evidence(
        request, catalog, projected, backend, resolved, registry_source=registry_source,
    )
    assert manifest.pretty_json_text(observed).encode("utf-8") == (
        fixture_root / "default_runtime_composition_evidence.v1.json"
    ).read_bytes()
    assert evidence.validate_evidence(
        observed, request, catalog, projected, backend, resolved, registry_source=registry_source,
    ) == []
    vector = json.loads((fixture_root / "run_receipt.v1.json").read_bytes())
    receipt = json.loads(vector["canonical_envelope_json"])
    assert run_receipt.validate_run_receipt(receipt) == receipt
    assert validate_run_receipt_document(receipt) == receipt
    legacy = json.loads((fixture_root / "authority_resolved_composition_plan.v1.json").read_bytes())
    try:
        authority.validate_authority_envelope(json.loads(legacy["envelope_json"]))
    except authority.AuthorityContractError as exc:
        assert "qualification" in str(exc), exc
    else:
        raise AssertionError("production Authority admitted retired legacy compatibility")
    # Compare the real installed writer and both reader roles to measured
    # persisted bytes from the original branch, not another new-code oracle.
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
    lock = build_resolved_input_lock(experiment, registry, provenance={"note": "输入锁"})
    with TemporaryDirectory() as temp:
        projection_path = Path(temp) / "projection.json"
        payload_path = Path(temp) / "input-lock.json"
        write_resolved_input_lock_artifacts(
            lock, projection_path=projection_path, native_input_lock_path=payload_path,
        )
        assert lock.digest == "15ce646fd3c89b56b857cb32fefef6037e9166ab010b5cc144d04f0b471c0174"
        assert hashlib.sha256(payload_path.read_bytes()).hexdigest() == lock.digest
        assert hashlib.sha256(projection_path.read_bytes()).hexdigest() == (
            "044216d1f13bb6066c27a8f59d9aa60cd401212aa470d7c16835cd87c69d77bc"
        )
        assert load_resolved_input_lock_path(projection_path) == lock
        assert load_resolved_input_lock_artifacts(
            projection_path=projection_path, native_input_lock_path=payload_path,
        ) == lock
    if wheel is not None:
        for module in (
            authority, authority_identity, run_receipt, evidence, manifest, package, package_provenance,
            plan, producer, profile, projection, registry_metadata,
        ):
            assert Path(module.__file__).resolve().is_relative_to(python_package), module
    assert not any(name.partition(".")[0] in {
        "tools", "tests", "ef_py", "numpy", "gymnasium", "jsonschema",
    } for name in sys.modules)
    print("Runtime owner consumer validated packaged resources, seven owner products, evidence, receipt, InputLock readback and qualification isolation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo_root", type=Path)
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--sdk-wheel", type=Path)
    parser.add_argument("--sdk-receipt", type=Path)
    args = parser.parse_args()
    main(args.repo_root.resolve(strict=True), wheel=args.wheel,
         sdk_wheel=args.sdk_wheel, sdk_receipt=args.sdk_receipt)
