"""Canonical repository/runtime import bootstrap for the local ``ef_py`` extension.

Production entry points use :func:`configure_repo_imports` to prefer an in-tree
build while still allowing an installed wheel when no repository build exists.
Tests and developer tools use :func:`ensure_repo_imports` when falling back to a
potentially stale installed extension would make the result untrustworthy.
"""

from __future__ import annotations

from glob import glob
import os
import shutil
import sys
from typing import Iterable


_DLL_DIRECTORY_HANDLES: dict[str, object] = {}

#: Discovery results for :func:`configure_repo_imports`, keyed by every input
#: outside the file system that can change them. One pytest process calls the
#: bootstrap dozens of times (``tests/conftest.py`` plus module-level
#: ``ensure_repo_imports()`` calls), and each scan globs the build tree and
#: walks ``PATH`` looking for the MinGW runtime. A changed ``CMO_BUILD_DIR``
#: lands on a different key and is therefore always revalidated; a build tree
#: rewritten in place under an unchanged key needs
#: :func:`_reset_import_plan_cache`.
_IMPORT_PLAN_CACHE: dict[
    tuple[str, ...], tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]
] = {}


def repo_root() -> str:
    return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _normalize_build_path(base: str, value: str) -> str:
    candidate = str(value or "").strip()
    if not candidate:
        return ""
    if os.path.isabs(candidate):
        return os.path.abspath(candidate)
    return os.path.abspath(os.path.join(base, candidate))


def _is_windows() -> bool:
    return os.name == "nt"


def _candidate_build_names() -> tuple[str, ...]:
    if _is_windows():
        return (
            "build-local-win",
            "build-workshop",
            "build-gpu",
            "build",
            "build-facade-local",
            "build-ground-endurance",
        )
    return (
        "build-workshop",
        "build-gpu",
        "build",
        "build-facade-local",
        "build-ground-endurance",
    )


def _ef_py_artifact_paths(path: str) -> list[str]:
    search_dirs = [path]
    if _is_windows():
        search_dirs.extend(
            os.path.join(path, config)
            for config in ("Release", "RelWithDebInfo", "Debug")
            if os.path.isdir(os.path.join(path, config))
        )

    patterns = ("ef_py*.pyd", "ef_py*.so", "ef_py")
    artifacts: list[str] = []
    for search_dir in search_dirs:
        for pattern in patterns:
            artifacts.extend(glob(os.path.join(search_dir, pattern)))
    return artifacts


def _has_ef_py_artifact(path: str) -> bool:
    return bool(_ef_py_artifact_paths(path))


def _ef_py_import_dirs(path: str) -> tuple[str, ...]:
    """Return the directories Python must search to import discovered artifacts."""

    seen: set[str] = set()
    import_dirs: list[str] = []
    for artifact in _ef_py_artifact_paths(path):
        parent = os.path.abspath(os.path.dirname(artifact))
        if parent in seen:
            continue
        seen.add(parent)
        import_dirs.append(parent)
    return tuple(import_dirs)


def _newest_ef_py_artifact_mtime(path: str) -> float:
    mtimes: list[float] = []
    for artifact in _ef_py_artifact_paths(path):
        try:
            mtimes.append(os.path.getmtime(artifact))
        except OSError:
            continue
    return max(mtimes, default=0.0)


def build_dirs(root: str | None = None) -> list[str]:
    base = root or repo_root()
    env_build = _normalize_build_path(base, os.environ.get("CMO_BUILD_DIR", ""))
    if env_build:
        if not os.path.isdir(env_build):
            raise RuntimeError(f"CMO_BUILD_DIR does not exist: {env_build}")
        if not _has_ef_py_artifact(env_build):
            raise RuntimeError(
                "CMO_BUILD_DIR does not contain an ef_py artifact: "
                f"{env_build}"
            )
        return [env_build]

    candidates = [os.path.join(base, name) for name in _candidate_build_names()]
    existing: list[str] = []
    seen: set[str] = set()
    for path in candidates:
        normalized = os.path.abspath(path)
        if normalized in seen:
            continue
        seen.add(normalized)
        if os.path.isdir(normalized):
            existing.append(normalized)

    with_artifacts = [path for path in existing if _has_ef_py_artifact(path)]
    if with_artifacts and not _is_windows():
        with_artifacts.sort(key=_newest_ef_py_artifact_mtime, reverse=True)
    return with_artifacts


def build_dir(root: str | None = None) -> str:
    dirs = build_dirs(root)
    if dirs:
        return dirs[0]
    raise RuntimeError(
        "No local ef_py build artifact found. Configure and build ef_py, or set "
        "CMO_BUILD_DIR to a build directory containing the extension."
    )


def _iter_windows_dll_dirs(build: str) -> tuple[str, ...]:
    if os.name != "nt":
        return ()

    candidates: list[str] = []
    for candidate in (
        build,
        os.path.join(build, "_deps", "flecs-build"),
        os.path.join(build, "Release"),
        os.path.join(build, "RelWithDebInfo"),
        os.path.join(build, "Debug"),
    ):
        if os.path.isdir(candidate):
            candidates.append(os.path.abspath(candidate))

    compiler = shutil.which("g++.exe")
    if compiler:
        compiler_dir = os.path.abspath(os.path.dirname(compiler))
        if os.path.isdir(compiler_dir):
            candidates.append(compiler_dir)

    seen: set[str] = set()
    ordered: list[str] = []
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        ordered.append(candidate)
    return tuple(ordered)


def _import_plan_key(root: str) -> tuple[str, ...]:
    """Everything outside the file system that steers a bootstrap scan.

    ``CMO_BUILD_DIR`` is normalized the way :func:`build_dirs` normalizes it, so
    the pin written back at the end of :func:`configure_repo_imports` maps onto
    the same entry the first call created instead of forcing a second scan.
    """

    return (
        root,
        _normalize_build_path(root, os.environ.get("CMO_BUILD_DIR", "")),
        os.environ.get("PATH", ""),
    )


def _discover_import_plan(
    root: str,
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Return ``(builds, import_dirs, dll_dirs)`` for ``root``."""

    builds = build_dirs(root)

    import_dirs: list[str] = []
    seen_import_dirs: set[str] = set()
    for build in builds:
        for import_dir in _ef_py_import_dirs(build):
            if import_dir in seen_import_dirs:
                continue
            seen_import_dirs.add(import_dir)
            import_dirs.append(import_dir)

    dll_dirs = _iter_windows_dll_dirs(builds[0]) if builds else ()
    return tuple(builds), tuple(import_dirs), dll_dirs


def _reset_import_plan_cache() -> None:
    """Drop memoized scans; for tests that mutate the build tree in-process."""

    _IMPORT_PLAN_CACHE.clear()


def _cached_plan_still_valid(
    plan: tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]],
) -> bool:
    """Whether a memoized plan still matches the artifacts on disk.

    The memo keys on everything *outside* the file system, so a build whose
    ef_py artifact was deleted -- or moved between the build root and a
    configuration subdirectory, which changes the import directories -- would
    otherwise keep riding the cache and steer sys.path at a stale location.
    Re-deriving the import directories per build is a few globs and much
    cheaper than the candidate probing and PATH walk the memo exists to skip.
    """

    builds, cached_import_dirs, _ = plan
    if not builds:
        return False
    current_import_dirs: list[str] = []
    seen: set[str] = set()
    for build in builds:
        for import_dir in _ef_py_import_dirs(build):
            if import_dir in seen:
                continue
            seen.add(import_dir)
            current_import_dirs.append(import_dir)
    return bool(current_import_dirs) and tuple(current_import_dirs) == cached_import_dirs


def configure_repo_imports(*, require_local: bool = False) -> str:
    """Put the repository and any local ``ef_py`` builds first on ``sys.path``.

    An explicitly configured ``CMO_BUILD_DIR`` is always validated and fails
    closed. When ``require_local`` is false, the absence of an in-tree build is
    allowed so installed-wheel usage remains valid.

    The scan behind that decision is memoized per process; both fail-closed
    checks and the resulting paths are still applied on every call, so callers
    keep their guarantees even if something reordered ``sys.path`` in between.
    """

    root = repo_root()
    key = _import_plan_key(root)
    plan = _IMPORT_PLAN_CACHE.get(key)
    if plan is not None and not _cached_plan_still_valid(plan):
        # The artifact this plan was built around is gone; serving the stale
        # hit would bypass the fail-closed contract, so rescan instead.
        del _IMPORT_PLAN_CACHE[key]
        plan = None
    if plan is None:
        plan = _discover_import_plan(root)
        if plan[0]:
            # An empty result is the cheap path anyway (no artifact globbing, no
            # PATH walk) and caching it would hide a build produced mid-process.
            _IMPORT_PLAN_CACHE[key] = plan
    builds, import_dirs, dll_dirs = plan
    if require_local and not builds:
        raise RuntimeError(
            "No local ef_py build artifact found; refusing to fall back to an installed "
            "site-packages extension."
        )

    if root in sys.path:
        sys.path.remove(root)
    sys.path.insert(0, root)
    for import_dir in reversed(import_dirs):
        if import_dir in sys.path:
            sys.path.remove(import_dir)
        sys.path.insert(0, import_dir)

    for dll_dir in dll_dirs:
        if dll_dir in _DLL_DIRECTORY_HANDLES:
            continue
        try:
            _DLL_DIRECTORY_HANDLES[dll_dir] = os.add_dll_directory(dll_dir)
        except (AttributeError, OSError):
            pass
    if builds:
        # Pin child processes and later imports to the same selected build.
        os.environ["CMO_BUILD_DIR"] = builds[0]
    return root


def ensure_repo_imports() -> str:
    return configure_repo_imports(require_local=True)


def iter_build_dirs(root: str | None = None) -> Iterable[str]:
    return tuple(build_dirs(root))


def configure_sim_log_level(level: str = "warn") -> str:
    """Set the environment and the optional legacy-compatible logging hook.

    A missing hook leaves only the environment setting. Import and hook
    execution failures propagate instead of silently reporting success.
    """
    root = ensure_repo_imports()
    normalized = str(level or "warn").strip().lower() or "warn"
    os.environ["CMO_SIM_LOG_LEVEL"] = normalized
    import ef_py  # type: ignore

    set_log_level = getattr(ef_py, "set_log_level", None)
    if set_log_level is not None:
        set_log_level(normalized)
    return root


def resolve_repo_path(*parts: str) -> str:
    return os.path.join(repo_root(), *parts)


__all__ = [
    "build_dir",
    "build_dirs",
    "configure_repo_imports",
    "configure_sim_log_level",
    "ensure_repo_imports",
    "iter_build_dirs",
    "repo_root",
    "resolve_repo_path",
]
