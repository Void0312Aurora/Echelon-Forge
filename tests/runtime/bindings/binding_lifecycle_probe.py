"""Check actual native binding import and shutdown in an isolated interpreter.

Run with --repo-build from the configured source lane, or --installed using
the isolated wheel's Python. The driver verifies the child exit status and
unfiltered stderr, including diagnostics emitted only during shutdown.
"""
from __future__ import annotations

import argparse
import importlib
from importlib.machinery import EXTENSION_SUFFIXES, ExtensionFileLoader
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


REPO_ROOT = Path(__file__).resolve().parents[3]


def _probe(*, installed: bool, module_name: str, common: bool, forced: bool) -> None:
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
    parser.add_argument("--normal-only", action="store_true", help="test cold and ordinary repeated import only")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.common and (args.installed or args.module != "ef_py"):
        parser.error("--common requires --repo-build with ef_py")
    if args.child:
        _probe(
            installed=args.installed,
            module_name=args.module,
            common=args.common,
            forced=not args.normal_only,
        )
    else:
        _run(args, sys.argv[1:])


if __name__ == "__main__":
    main()
