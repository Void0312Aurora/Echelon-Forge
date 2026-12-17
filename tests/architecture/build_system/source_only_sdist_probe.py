"""Exercise the common stdlib contracts from a freshly extracted source archive.

Run this script directly with -I -S -B from outside the extracted source tree.
This probe does not install a wheel or qualify any domain/native runtime.
"""
from __future__ import annotations

import argparse
import importlib
import json
import sys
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
                raise AssertionError(f"project import did not come from the source archive: {name}")
            origins[name] = Path(location).resolve().relative_to(root).as_posix()
        elif name != "__main__":
            if name.split(".", 1)[0] not in sys.stdlib_module_names:
                raise AssertionError(f"unexpected non-stdlib import: {name}")
            location = getattr(module, "__file__", None)
            if location and Path(location).resolve().is_relative_to(root):
                raise AssertionError(f"stdlib import was shadowed by source archive: {name}")
    if tuple(sys.path) != expected_path:
        raise AssertionError("common modules mutated the isolated import path")
    if not set(modules).issubset(origins):
        raise AssertionError("one or more common modules were not loaded")
    return {
        "source_only_composition": "passed",
        "source_root": str(root),
        "loaded_project_modules": origins,
        "interpreter": sys.executable,
        "wheel_or_domain_runtime_qualified": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_root", type=Path)
    args = parser.parse_args()
    print(json.dumps(run_probe(args.source_root), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
