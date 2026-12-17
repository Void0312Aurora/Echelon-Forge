"""Check actual native binding import and shutdown in an isolated interpreter.

Run with --repo-build from the configured source lane, or --installed using
the isolated wheel's Python. The driver verifies the child exit status and
unfiltered stderr, including diagnostics emitted only during shutdown.
"""
from __future__ import annotations

import argparse
import gc
import importlib
from importlib.machinery import EXTENSION_SUFFIXES, ExtensionFileLoader
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import weakref


REPO_ROOT = Path(__file__).resolve().parents[3]


def _check_default_tracking(module: object) -> None:
    # A native value retained by a binding default previously had an
    # invisible heap-type edge. Check the concrete default, not just an
    # independently allocated instance, without changing its value or API.
    value_type = module.WorldGeodeticAnchorAssignment
    value = value_type()
    assert gc.is_tracked(value)
    assert any(ref is value_type for ref in gc.get_referents(value))
    if hasattr(module, "WorldBatchRuntime"):
        method = module.WorldBatchRuntime.apply_world_layout
        defaults = [ref for ref in gc.get_referents(method) if type(ref) is value_type]
        assert len(defaults) == 1, "expected the retained native default object"
        assert gc.is_tracked(defaults[0])
        assert any(ref is value_type for ref in gc.get_referents(defaults[0]))


def _probe(
    *, installed: bool, module_name: str, common: bool, forced: bool, removal_only: bool
) -> weakref.ReferenceType | None:
    assert module_name not in sys.modules, "probe must start before native import"
    if installed:
        expected_root = Path(sys.prefix).resolve()
    else:
        # -I removes the checkout from sys.path; opt into this exact checkout
        # only for the source lane and use its canonical build selection.
        sys.path.insert(0, str(REPO_ROOT))
        from python.runtime_bootstrap import build_dir, ensure_repo_imports

        ensure_repo_imports()
        expected_root = Path(build_dir()).resolve()

    assert module_name not in sys.modules, "bootstrap must not import the native binding"
    if common:
        diagnostics_common = importlib.import_module("tools.diagnostics.common")
        assert module_name not in sys.modules, "diagnostics common must resolve the binding lazily"
        original = diagnostics_common._ef_py()
        assert original is importlib.import_module(module_name)
        assert hasattr(original, "ConditionalObjectiveProperty")
        assert hasattr(original, "WorldBatchRuntime")
    else:
        original = importlib.import_module(module_name)

    path = Path(original.__file__).resolve()
    assert path.is_relative_to(expected_root), (path, expected_root)
    assert isinstance(original.__spec__.loader, ExtensionFileLoader), original.__spec__
    assert any(path.name.endswith(suffix) for suffix in EXTENSION_SUFFIXES), path
    bound_type = original.RuntimeFacade
    assert importlib.import_module(module_name) is original
    assert importlib.import_module(module_name).RuntimeFacade is bound_type
    _check_default_tracking(original)

    if forced:
        # Reproduce the original problematic operation, retaining the previous
        # module and bound type until interpreter shutdown. A second import must
        # not create a second module or silently return an unrelated artifact.
        del sys.modules[module_name]
        for _ in range(2):
            try:
                importlib.import_module(module_name)
            except ImportError as exc:
                assert str(exc) == f"{module_name} does not support reinitialization in the same process", exc
            else:
                raise AssertionError("forced reimport unexpectedly succeeded")
            assert module_name not in sys.modules, "failed import published a module"
            assert original.RuntimeFacade is bound_type
            assert callable(original.set_log_level)
        print("Forced native reimport rejected without replacing the original bindings")
    print(f"{module_name}: {path}")
    if removal_only:
        # Deletion alone used to strand an otherwise unreachable module.
        # Unlike the forced-reimport control, this case separately checks
        # collectability after dropping the local module and type references.
        del sys.modules[module_name]
        assert original.RuntimeFacade is bound_type
        return weakref.ref(original)
    return None


def _run(args: argparse.Namespace, options: list[str]) -> None:
    env = os.environ.copy()
    for key in ("PYTHONHOME", "PYTHONPATH"):
        env.pop(key, None)
    if args.installed:
        for key in ("CMO_BUILD_DIR", "LD_LIBRARY_PATH", "LD_PRELOAD"):
            env.pop(key, None)
    with TemporaryDirectory() as clean_cwd:
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve()), *options, "--child"],
            cwd=clean_cwd if args.installed else REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    assert proc.returncode == 0 and not proc.stderr, (
        f"native lifecycle child exited {proc.returncode}\n"
        f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    )
    print(proc.stdout, end="")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--installed", action="store_true")
    mode.add_argument("--repo-build", action="store_true")
    parser.add_argument("--module", choices=("ef_py", "ef_py_diagnostics"), default="ef_py")
    parser.add_argument("--common", action="store_true", help="also test lazy source diagnostics resolution")
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--normal-only", action="store_true", help="test cold and ordinary repeated import only")
    operation.add_argument("--removal-only", action="store_true", help="test collectability after cache deletion alone")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.common and (args.installed or args.module != "ef_py"):
        parser.error("--common requires --repo-build with ef_py")
    if args.removal_only and args.common:
        parser.error("--removal-only requires a direct import without the lazy helper")
    if args.child:
        removed_module = _probe(
            installed=args.installed,
            module_name=args.module,
            common=args.common,
            forced=not (args.normal_only or args.removal_only),
            removal_only=args.removal_only,
        )
        if args.removal_only:
            gc.collect()
            assert removed_module is not None and removed_module() is None, (
                "cache deletion left an unreachable native module alive"
            )
            print("Removed native module collected without restoring its cache entry")
    else:
        _run(args, sys.argv[1:])


if __name__ == "__main__":
    main()
