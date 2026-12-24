"""Exercise common stdlib contracts from an extracted sdist or an installed wheel.

Use -I -S -B outside the extracted source tree, or -I -B in a clean wheel
virtual environment. Neither mode qualifies any domain/native runtime.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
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
    full_sdk_origins = _exercise_full_sdk_imports(root)
    return {
        "source_only_composition": "passed",
        "source_only_offline_consumer": "passed",
        "loaded_consumer_modules": consumer_origins,
        "source_only_connected_client_import": "passed",
        "source_only_full_sdk_import_closure": "passed", "loaded_full_sdk_modules": full_sdk_origins,
        "loaded_connected_client_modules": connected_origins,
        "source_root": str(root),
        "loaded_project_modules": origins,
        "interpreter": sys.executable,
        "wheel_or_domain_runtime_qualified": False,
    }


def _exercise_common(root: Path, *, startup_modules: frozenset[str] = frozenset()) -> dict[str, str]:
    expected_path = tuple(sys.path)
    common = root / "echelon_forge_sdk" / "composition"
    modules = ["echelon_forge_sdk", "echelon_forge_sdk.composition"]
    modules.extend(
        f"echelon_forge_sdk.composition.{path.stem}"
        for path in sorted(common.glob("*.py"))
        if path.name != "__init__.py"
    )
    for name in modules:
        importlib.import_module(name)

    from echelon_forge_sdk.composition.byte_facts import raw_sha256
    from echelon_forge_sdk.composition.identity import canonical_v2_bytes
    from echelon_forge_sdk.composition.paths import (
        ExistingPathError,
        lookup_dict_list_path,
        replace_dict_list_path,
    )
    from echelon_forge_sdk.composition.values import freeze_json_value, strict_json_equal, thaw_json_value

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
        if name == "echelon_forge_sdk" or name == "echelon_forge_sdk.composition" or name.startswith("echelon_forge_sdk.composition."):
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
    "echelon_forge_sdk.client": "echelon_forge_sdk/client/__init__.py",
    "echelon_forge_sdk.client.offline": "echelon_forge_sdk/client/offline.py",
    "echelon_forge_sdk.contracts": "echelon_forge_sdk/contracts/__init__.py",
    "echelon_forge_sdk.contracts.consumer_capabilities": "echelon_forge_sdk/contracts/consumer_capabilities.py",
    "echelon_forge_sdk.contracts.runtime_identity_artifact_files":
        "echelon_forge_sdk/contracts/runtime_identity_artifact_files.py",
    "echelon_forge_sdk.contracts.runtime_identity_projection":
        "echelon_forge_sdk/contracts/runtime_identity_projection.py",
}


def _exercise_offline_consumer(root: Path) -> dict[str, str]:
    # Common modules and their origins have already been checked by the
    # existing probe. Capture that verified baseline before importing SDK.
    startup = frozenset(sys.modules)
    expected_path = tuple(sys.path)
    from echelon_forge_sdk.composition.declarations import ContentPin
    from echelon_forge_sdk.client.offline import OfflineIdentityClient
    from echelon_forge_sdk.contracts.runtime_identity_artifact_files import (
        DIGEST_NAME, PAYLOAD_NAME, identity_digest_file_bytes,
    )
    from echelon_forge_sdk.contracts.runtime_identity_projection import (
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
    "echelon_forge_sdk.client.transport": "echelon_forge_sdk/client/transport.py",
    "echelon_forge_sdk.contracts.consumer_host": "echelon_forge_sdk/contracts/consumer_host.py",
}


def _exercise_connected_client_import(root: Path) -> dict[str, str]:
    startup = frozenset(sys.modules)
    expected_path = tuple(sys.path)
    from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport
    from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerDeploymentMode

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


def _exercise_full_sdk_imports(root: Path) -> dict[str, str]:
    """Import every portable Python member after the narrower behavior probes."""
    startup, expected_path = frozenset(sys.modules), tuple(sys.path)
    expected = {}
    for path in sorted((root / "echelon_forge_sdk").rglob("*.py")):
        member = path.relative_to(root)
        parts = member.with_suffix("").parts
        if parts[-1] == "__init__":
            parts = parts[:-1]
        expected[".".join(parts)] = member.as_posix()
    for name in expected:
        importlib.import_module(name)
    origins = {}
    for name, module in sorted(sys.modules.items()):
        location = getattr(module, "__file__", None)
        if name == "echelon_forge_sdk" or name.startswith("echelon_forge_sdk."):
            if location is None or not Path(location).resolve().is_relative_to(root):
                raise AssertionError(f"SDK import outside selected artifact: {name}")
            origins[name] = Path(location).resolve().relative_to(root).as_posix()
        elif name not in startup:
            if name.partition(".")[0] not in sys.stdlib_module_names:
                raise AssertionError(f"unexpected SDK dependency: {name}")
            if location and Path(location).resolve().is_relative_to(root):
                raise AssertionError(f"stdlib import shadowed by SDK artifact: {name}")
    if origins != expected or tuple(sys.path) != expected_path:
        raise AssertionError("full SDK module closure or import path changed")
    return origins


def _verify_isolation(root: Path) -> None:
    if not (sys.flags.isolated and sys.flags.dont_write_bytecode) or sys.flags.no_site:
        raise RuntimeError("installed probe requires an isolated interpreter with venv site packages (-I -B)")
    if sys.prefix == sys.base_prefix:
        raise RuntimeError("installed probe requires a clean virtual environment")
    checkout = Path(__file__).resolve().parents[3]
    if not root.is_relative_to(Path(sys.prefix).resolve()) or Path.cwd().resolve().is_relative_to(checkout):
        raise RuntimeError("run the installed probe outside the checkout with an installed wheel")
    if any(Path(entry).resolve().is_relative_to(checkout) for entry in sys.path if entry):
        raise RuntimeError("checkout on installed interpreter import path")


def _verify_sdk_resolver_report(report_path: Path, digest: str) -> None:
    """A dependency resolved by name has no PEP 610 direct URL metadata.

    Use the actual isolated pip invocation's report, not a filename or
    installed version inference, and require the selected exact archive hash.
    All independent installed-byte/RECORD/metadata checks still apply.
    """
    report = json.loads(report_path.read_text(encoding="utf-8"))
    entries = [
        item for item in report.get("install", ())
        if item.get("metadata", {}).get("name") == "echelon-forge-consumer-sdk"
    ]
    if report.get("version") != "1" or len(entries) != 1:
        raise ValueError("resolver report has no unique SDK selection")
    item = entries[0]
    location = item.get("download_info", {})
    actual_digest = location.get("archive_info", {}).get("hashes", {}).get("sha256")
    if (item.get("metadata", {}).get("version") != "0.2.0"
            or item.get("requested") is not False or item.get("is_direct") is not False
            or actual_digest != digest or not location.get("url", "").startswith("file:")):
        raise ValueError("resolver report does not identify the exact SDK dependency archive")


def verify_installed_product(wheel: Path, receipt: Path, *, sdk: bool,
                             sdk_install_report: Path | None = None):
    """Verify installed bytes, installer origin and exact ownership; no imports."""
    from importlib.metadata import distribution

    name = "echelon-forge-consumer-sdk" if sdk else "cmo"
    dist = distribution(name)
    root = Path(dist.locate_file("")).resolve(strict=True)
    _verify_isolation(root)
    report = json.loads(receipt.read_text(encoding="utf-8"))
    if report["wheel_archive_integrity"] != "passed" or report.get(
        "sdk_archive_scope" if sdk else "production_archive_scope"
    ) != "passed":
        raise ValueError("installed probe requires a passing product archive receipt")
    if (dist.metadata["Name"] != name or dist.version != "0.2.0"
            or report.get("distribution") != name or report.get("version") != dist.version):
        raise ValueError("installed distribution name/version mismatch")
    requirements = dist.metadata.get_all("Requires-Dist", [])
    if requirements != report["requires_dist"] or (sdk and requirements) or (
        not sdk and [item for item in requirements if item.casefold().startswith("echelon-forge-consumer-sdk")]
        != ["echelon-forge-consumer-sdk==0.2.0"]
    ):
        raise ValueError("installed distribution dependency metadata mismatch")
    digest = hashlib.sha256()
    with wheel.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != report["wheel_sha256"]:
        raise ValueError("wheel archive receipt does not identify this wheel")
    direct_text = dist.read_text("direct_url.json")
    if sdk and sdk_install_report is not None:
        if direct_text is not None:
            raise ValueError("resolver SDK unexpectedly has direct-install provenance")
        _verify_sdk_resolver_report(sdk_install_report, digest.hexdigest())
    else:
        direct = json.loads(direct_text or "{}")
        if direct.get("archive_info", {}).get("hashes", {}).get("sha256") != digest.hexdigest():
            raise ValueError("installed wheel provenance does not match the verified archive")

    key = "exact_sdk_source_members" if sdk else "exact_installed_source_members"
    files = report[key]
    prefixes = ("echelon_forge_sdk",) if sdk else ("python", "gym_envs", "examples/config", "scenarios")
    actual = {
        path.relative_to(root).as_posix()
        for prefix in prefixes
        for path in (root / prefix).rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    }
    expected = {member for member in files if member.startswith(tuple(prefix + "/" for prefix in prefixes))}
    if actual != expected:
        raise ValueError("installed product source/resource inventory differs from wheel receipt")
    for member, expected_hash in files.items():
        path = (root / member).resolve(strict=True)
        if not path.is_relative_to(root) or hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
            raise ValueError(f"installed product source/resource differs from wheel: {member}")
    native = {} if sdk else report["native_artifacts"]
    for member, facts in native.items():
        path = (root / member).resolve(strict=True)
        if (not path.is_relative_to(root) or path.stat().st_size != facts["bytes"]
                or hashlib.sha256(path.read_bytes()).hexdigest() != facts["sha256"]):
            raise ValueError(f"installed native artifact differs from wheel: {member}")

    owned = {path.as_posix() for path in (dist.files or ()) if path.suffix != ".pyc"}
    # pip adds its own installer/provenance/RECORD metadata. All other
    # installed ownership must match this distribution's exact product scope.
    metadata_roots = {member.split("/", 1)[0] for member in files if ".dist-info/" in member}
    if len(metadata_roots) != 1:
        raise ValueError("installed receipt lacks exactly one dist-info license root")
    metadata_root = metadata_roots.pop()
    generated = {f"{metadata_root}/{item}" for item in ("METADATA", "WHEEL", "RECORD",
                 "INSTALLER", "REQUESTED", "direct_url.json")}
    if sdk:
        generated.add(f"{metadata_root}/top_level.txt")
    expected_owned = set(files) | set(native)
    if not expected_owned <= owned or owned - expected_owned - generated:
        raise ValueError("installed distribution RECORD ownership differs from wheel receipt")
    return root, report, owned


def run_installed_probe(sdk_wheel: Path, sdk_receipt: Path, *,
                        wheel: Path | None = None, receipt: Path | None = None,
                        sdk_install_report: Path | None = None) -> dict[str, object]:
    from importlib.metadata import PackageNotFoundError, distribution

    if (wheel is None) != (receipt is None):
        raise ValueError("CMO wheel and receipt must be supplied together")
    if sdk_install_report is not None and wheel is None:
        raise ValueError("resolver evidence requires the paired CMO wheel")
    root, sdk, sdk_owned = verify_installed_product(
        sdk_wheel, sdk_receipt, sdk=True, sdk_install_report=sdk_install_report,
    )
    production = None
    if wheel is not None:
        cmo_root, production, cmo_owned = verify_installed_product(wheel, receipt, sdk=False)
        if (root != cmo_root or sdk["revision"] != production["revision"]
                or sdk["source_archive_sha256"] != production["source_archive_sha256"]):
            raise ValueError("installed paired archive provenance mismatch")
        if sdk_owned & cmo_owned:
            raise ValueError("installed distributions overlap RECORD ownership")
    else:
        try:
            distribution("cmo")
        except PackageNotFoundError:
            pass
        else:
            raise ValueError("standalone SDK probe must not have CMO installed")
        for module in ("python", "gym_envs", "ef_py"):
            if importlib.util.find_spec(module) is not None:
                raise ValueError(f"standalone SDK interpreter exposes incumbent module: {module}")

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
    if set(origins.values()) != set(sdk["exact_common_source_members"]):
        raise AssertionError("installed project module origins differ from wheel receipt")
    consumer_origins = _exercise_offline_consumer(root)
    connected_origins = _exercise_connected_client_import(root)
    full_sdk_origins = _exercise_full_sdk_imports(root)
    if not set((*consumer_origins.values(), *connected_origins.values(), *full_sdk_origins.values())).issubset(sdk["exact_sdk_source_members"]):
        raise AssertionError("installed consumer modules are outside the SDK receipt")
    return {
        "installed_common_composition": "passed",
        "installed_offline_consumer": "passed",
        "loaded_consumer_modules": consumer_origins,
        "installed_connected_client_import": "passed",
        "installed_full_sdk_import_closure": "passed", "loaded_full_sdk_modules": full_sdk_origins,
        "loaded_connected_client_modules": connected_origins,
        "wheel_sha256": sdk["wheel_sha256"] if production is None else production["wheel_sha256"],
        "sdk_wheel_sha256": sdk["wheel_sha256"],
        "standalone_sdk_installed": production is None,
        "paired_sdk_cmo_installed": production is not None,
        "site_packages": str(root),
        "loaded_project_modules": origins,
        "interpreter": sys.executable,
        "verified_installed_production_source_members": (
            len(production["exact_installed_source_members"]) if production is not None else None
        ),
        "native_or_domain_runtime_qualified": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_root", type=Path, nargs="?")
    parser.add_argument("--installed-wheel", type=Path)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--sdk-wheel", type=Path)
    parser.add_argument("--sdk-receipt", type=Path)
    parser.add_argument("--sdk-install-report", type=Path)
    args = parser.parse_args()
    if args.sdk_wheel and args.sdk_receipt and args.source_root is None:
        result = run_installed_probe(args.sdk_wheel, args.sdk_receipt,
                                     wheel=args.installed_wheel, receipt=args.receipt,
                                     sdk_install_report=args.sdk_install_report)
    elif args.source_root and not any((args.installed_wheel, args.receipt, args.sdk_wheel, args.sdk_receipt, args.sdk_install_report)):
        result = run_probe(args.source_root)
    else:
        parser.error("specify extracted source_root or --sdk-wheel/--sdk-receipt and optionally --installed-wheel/--receipt")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
