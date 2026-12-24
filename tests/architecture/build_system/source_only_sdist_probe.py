"""Exercise common stdlib contracts from an extracted sdist or an installed wheel.

Use -I -S -B outside the extracted source tree, or -I -B in a clean wheel
virtual environment. Neither mode qualifies any domain/native runtime.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import sys
import tempfile
from pathlib import Path


def run_probe(source_root: Path) -> dict[str, object]:
    root = source_root.resolve(strict=True)
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        raise RuntimeError("source probe requires an isolated interpreter (-I -S -B)")
    if Path(__file__).resolve().parents[3] != root or not (root / "PKG-INFO").is_file():
        raise RuntimeError("run the probe from the extracted source distribution")
    if (root / ".git").exists():
        raise RuntimeError("source probe must not run against a Git checkout")
    if Path.cwd().resolve().is_relative_to(root):
        raise RuntimeError("source probe requires a working directory outside the source tree")

    # -I -S excludes the working/script directory, PYTHONPATH, and site packages.
    # Add only the explicitly selected source archive, not the original checkout.
    sys.path.insert(0, str(root))
    origins = _exercise_common(root)
    consumer_origins = _exercise_offline_consumer(root)
    connected_origins = _exercise_connected_client_import(root)
    return {
        "source_only_composition": "passed",
        "source_only_offline_consumer": "passed",
        "loaded_consumer_modules": consumer_origins,
        "source_only_connected_client_import": "passed",
        "loaded_connected_client_modules": connected_origins,
        "source_root": str(root),
        "loaded_project_modules": origins,
        "interpreter": sys.executable,
        "wheel_or_domain_runtime_qualified": False,
    }


def _exercise_common(root: Path, *, startup_modules: frozenset[str] = frozenset()) -> dict[str, str]:
    expected_path = tuple(sys.path)
    common = root / "python" / "composition"
    modules = ["python", "python.composition"]
    modules.extend(
        f"python.composition.{path.stem}"
        for path in sorted(common.glob("*.py"))
        if path.name != "__init__.py"
    )
    for name in modules:
        importlib.import_module(name)

    from python.composition.byte_facts import raw_sha256
    from python.composition.identity import canonical_v2_bytes
    from python.composition.paths import (
        ExistingPathError,
        lookup_dict_list_path,
        replace_dict_list_path,
    )
    from python.composition.values import freeze_json_value, strict_json_equal, thaw_json_value

    value = {"items": [{"name": "sample", "enabled": False}]}
    if lookup_dict_list_path(value, ("items", 0, "name")) != "sample":
        raise AssertionError("existing path lookup changed")
    snapshot = freeze_json_value(value)
    replace_dict_list_path(value, ("items", 0, "enabled"), True)
    if thaw_json_value(snapshot) != {"items": [{"name": "sample", "enabled": False}]}:
        raise AssertionError("frozen source snapshot was not independent")
    try:
        replace_dict_list_path(value, ("items", 0, "missing"), 1)
    except ExistingPathError:
        pass
    else:
        raise AssertionError("existing-only replacement created a new slot")
    if strict_json_equal(False, 0):
        raise AssertionError("type-exact JSON equality coerced bool to int")
    if canonical_v2_bytes({"b": True, "a": 1}) != b'{"a":1,"b":true}':
        raise AssertionError("canonical bytes changed")
    if raw_sha256(b"abc") != "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad":
        raise AssertionError("raw-byte digest changed")

    origins = {}
    for name, module in sorted(sys.modules.items()):
        if name == "python" or name == "python.composition" or name.startswith("python.composition."):
            location = getattr(module, "__file__", None)
            if location is None or not Path(location).resolve().is_relative_to(root):
                raise AssertionError(f"project import did not come from selected artifact: {name}")
            origins[name] = Path(location).resolve().relative_to(root).as_posix()
        elif name != "__main__" and name not in startup_modules:
            if name.split(".", 1)[0] not in sys.stdlib_module_names:
                raise AssertionError(f"unexpected non-stdlib import: {name}")
            location = getattr(module, "__file__", None)
            if location and Path(location).resolve().is_relative_to(root):
                raise AssertionError(f"stdlib import was shadowed by source archive: {name}")
    if tuple(sys.path) != expected_path:
        raise AssertionError("common modules mutated the isolated import path")
    if not set(modules).issubset(origins):
        raise AssertionError("one or more common modules were not loaded")
    return origins



# This is the exact imported SDK closure beyond the already checked common
# mechanisms. The test must fail if an owner, engine or provider becomes an
# implicit dependency of the detached client. Do not treat this as an inventory
# of all public APIs or all files in the production distribution.
OFFLINE_CONSUMER_MODULES = {
    "python.consumer_sdk": "python/consumer_sdk/__init__.py",
    "python.consumer_sdk.offline": "python/consumer_sdk/offline.py",
    "python.runtime_contracts": "python/runtime_contracts/__init__.py",
    "python.runtime_contracts.consumer_capabilities": "python/runtime_contracts/consumer_capabilities.py",
    "python.runtime_contracts.runtime_identity_artifact_files":
        "python/runtime_contracts/runtime_identity_artifact_files.py",
    "python.runtime_contracts.runtime_identity_projection":
        "python/runtime_contracts/runtime_identity_projection.py",
}


def _exercise_offline_consumer(root: Path) -> dict[str, str]:
    # Common modules and their origins have already been checked by the
    # existing probe. Capture that verified baseline before importing SDK.
    startup = frozenset(sys.modules)
    expected_path = tuple(sys.path)
    from python.composition.declarations import ContentPin
    from python.consumer_sdk.offline import OfflineIdentityClient
    from python.runtime_contracts.runtime_identity_artifact_files import (
        DIGEST_NAME, PAYLOAD_NAME, identity_digest_file_bytes,
    )
    from python.runtime_contracts.runtime_identity_projection import (
        DIGEST_PROFILE, SCHEMA_VERSION, RuntimeIdentityArtifactSelection,
        RuntimeIdentityProjectionError, project_runtime_identity,
    )

    kind = "runtime_identity_128"
    value = {"high": (1 << 64) - 1, "low": (1 << 53) + 1}
    payload, digest = project_runtime_identity(kind, value)
    if hashlib.sha256(payload).hexdigest() != digest:
        raise AssertionError("producer's detached identity digest does not match exact bytes")
    client = OfflineIdentityClient(RuntimeIdentityArtifactSelection(
        kind, SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, digest),
    ))
    with tempfile.TemporaryDirectory(prefix="ef-offline-consumer-") as directory:
        pair = Path(directory)
        (pair / PAYLOAD_NAME).write_bytes(payload)
        (pair / DIGEST_NAME).write_bytes(identity_digest_file_bytes(digest))
        verified = client.read(pair)
        if verified.data != payload or verified.value_copy() != value:
            raise AssertionError("installed detached identity client changed pinned bytes or values")
        (pair / PAYLOAD_NAME).write_bytes(payload + b"\n")
        try:
            client.read(pair)
        except RuntimeIdentityProjectionError:
            pass
        else:
            raise AssertionError("detached identity client accepted tampered payload")

    return _verify_client_import_delta(
        root, startup, expected_path, OFFLINE_CONSUMER_MODULES,
    )


# Separate from the offline closure. Importing an embedded client must not
# start or import a Host/provider. Actual owner calls are qualified elsewhere.
CONNECTED_CLIENT_MODULES = {
    "python.consumer_sdk.transport": "python/consumer_sdk/transport.py",
    "python.runtime_contracts.consumer_host": "python/runtime_contracts/consumer_host.py",
}


def _exercise_connected_client_import(root: Path) -> dict[str, str]:
    startup = frozenset(sys.modules)
    expected_path = tuple(sys.path)
    from python.consumer_sdk.transport import EmbeddedConsumerTransport
    from python.runtime_contracts.consumer_capabilities import ConsumerDeploymentMode

    if EmbeddedConsumerTransport().deployment_mode is not ConsumerDeploymentMode.EMBEDDED:
        raise AssertionError("connected client did not retain explicit embedded deployment")
    return _verify_client_import_delta(
        root, startup, expected_path, CONNECTED_CLIENT_MODULES,
    )


def _verify_client_import_delta(
    root: Path, startup: frozenset[str], expected_path: tuple[str, ...],
    expected_modules: dict[str, str],
) -> dict[str, str]:
    origins = {}
    for name, module in sorted(sys.modules.items()):
        if name in expected_modules:
            location = getattr(module, "__file__", None)
            if location is None or not Path(location).resolve().is_relative_to(root):
                raise AssertionError(f"consumer import did not come from selected artifact: {name}")
            origins[name] = Path(location).resolve().relative_to(root).as_posix()
        elif name not in startup:
            if name.split(".", 1)[0] not in sys.stdlib_module_names:
                raise AssertionError(f"unexpected consumer dependency: {name}")
            location = getattr(module, "__file__", None)
            if location and Path(location).resolve().is_relative_to(root):
                raise AssertionError(f"stdlib import was shadowed by consumer artifact: {name}")
    if origins != expected_modules or tuple(sys.path) != expected_path:
        raise AssertionError("detached or connected SDK import closure or import path changed")
    return origins


def run_installed_probe(wheel: Path, receipt: Path) -> dict[str, object]:
    if not (sys.flags.isolated and sys.flags.dont_write_bytecode) or sys.flags.no_site:
        raise RuntimeError("installed probe requires an isolated interpreter with venv site packages (-I -B)")
    if sys.prefix == sys.base_prefix:
        raise RuntimeError("installed probe requires a clean virtual environment")
    from importlib.metadata import distribution

    dist = distribution("cmo")
    root = Path(dist.locate_file("")).resolve(strict=True)
    checkout = Path(__file__).resolve().parents[3]
    if not root.is_relative_to(Path(sys.prefix).resolve()) or Path.cwd().resolve().is_relative_to(checkout):
        raise RuntimeError("run the installed probe outside the checkout with an installed wheel")
    if any(Path(entry).resolve().is_relative_to(checkout) for entry in sys.path if entry):
        raise RuntimeError("checkout on installed interpreter import path")

    report = json.loads(receipt.read_text(encoding="utf-8"))
    if report["wheel_archive_integrity"] != "passed":
        raise ValueError("installed probe requires a passing wheel archive receipt")
    digest = hashlib.sha256()
    with wheel.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != report["wheel_sha256"]:
        raise ValueError("wheel archive receipt does not identify this wheel")
    direct = json.loads(dist.read_text("direct_url.json") or "{}")
    if direct.get("archive_info", {}).get("hashes", {}).get("sha256") != digest.hexdigest():
        raise ValueError("installed wheel provenance does not match the verified archive")

    files = report["exact_common_source_members"]
    actual = {"python/__init__.py"}
    actual.update(path.relative_to(root).as_posix() for path in (root / "python/composition").glob("*.py"))
    if set(files) != actual:
        raise ValueError("installed common member inventory differs from wheel receipt")
    for name, expected in files.items():
        path = (root / name).resolve(strict=True)
        if not path.is_relative_to(root) or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"installed common source differs from wheel: {name}")

    # The production archive receipt additionally binds every installed owner,
    # bundled resource, license and native artifact. The synthetic common-only
    # test receipt intentionally has no such production scope claim.
    production = report.get("exact_installed_source_members")
    if production is not None:
        if report.get("production_archive_scope") != "passed":
            raise ValueError("installed production sources require a passing production archive scope")
        actual_members = set()
        for prefix in ("python", "gym_envs", "examples/config", "scenarios"):
            actual_members.update(
                path.relative_to(root).as_posix() for path in (root / prefix).rglob("*")
                if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
            )
        expected_members = {name for name in production if name.startswith((
            "python/", "gym_envs/", "examples/config/", "scenarios/",
        ))}
        if actual_members != expected_members:
            raise ValueError("installed production source/resource inventory differs from wheel receipt")
        for name, expected in production.items():
            path = (root / name).resolve(strict=True)
            if not path.is_relative_to(root) or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError(f"installed production source/resource differs from wheel: {name}")
        for name, facts in report["native_artifacts"].items():
            path = (root / name).resolve(strict=True)
            if (not path.is_relative_to(root) or path.stat().st_size != facts["bytes"]
                    or hashlib.sha256(path.read_bytes()).hexdigest() != facts["sha256"]):
                raise ValueError(f"installed native artifact differs from wheel: {name}")

    # Some venv providers load a packaging startup hook. Permit only modules
    # already loaded before the common imports, never a new non-stdlib dependency.
    unexpected_startup = {
        name for name in sys.modules
        if name != "__main__" and name.split(".", 1)[0] not in sys.stdlib_module_names
        and name.split(".", 1)[0] != "_distutils_hack"
    }
    if unexpected_startup:
        raise RuntimeError(f"installed interpreter was not fresh: {sorted(unexpected_startup)}")
    origins = _exercise_common(root, startup_modules=frozenset(sys.modules))
    if set(origins.values()) != set(files):
        raise AssertionError("installed project module origins differ from wheel receipt")
    # A common-only probe does not claim an installed SDK. The production
    # receipt already binds all installed source members to the exact wheel;
    # exercise the independently selected client only against those members.
    consumer_origins = _exercise_offline_consumer(root) if production is not None else {}
    connected_origins = _exercise_connected_client_import(root) if production is not None else {}
    if production is not None and not set(
        (*consumer_origins.values(), *connected_origins.values())
    ).issubset(production):
        raise AssertionError("installed consumer modules are outside the production receipt")
    return {
        "installed_common_composition": "passed",
        "installed_offline_consumer": "passed" if production is not None else None,
        "loaded_consumer_modules": consumer_origins,
        "installed_connected_client_import": "passed" if production is not None else None,
        "loaded_connected_client_modules": connected_origins,
        "wheel_sha256": digest.hexdigest(),
        "site_packages": str(root),
        "loaded_project_modules": origins,
        "interpreter": sys.executable,
        "verified_installed_production_source_members": len(production) if production is not None else None,
        "native_or_domain_runtime_qualified": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_root", type=Path, nargs="?")
    parser.add_argument("--installed-wheel", type=Path)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    if args.installed_wheel and args.receipt and args.source_root is None:
        result = run_installed_probe(args.installed_wheel, args.receipt)
    elif args.source_root and args.installed_wheel is None and args.receipt is None:
        result = run_probe(args.source_root)
    else:
        parser.error("specify an extracted source_root or both --installed-wheel and --receipt")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
