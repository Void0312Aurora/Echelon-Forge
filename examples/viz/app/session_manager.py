from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import dataclass
import os
import threading
import time
from typing import Iterable

from examples.viz.app.asset_registry import list_asset_registries, load_asset_registry, parse_registry_pin
from examples.viz.app.presentation_assets import LoadedAssetRegistry
from examples.viz.app.profile_loader import list_viz_profiles, load_viz_profile
from examples.viz.runtime.scene_geometry import load_scene_geometry_payload
from examples.viz.runtime.viz_session import VizSession


@dataclass(frozen=True)
class _Presentation:
    registry: LoadedAssetRegistry
    profile: dict | None = None
    geometry: dict | None = None


class SessionManager:
    def __init__(self, socketio, *, default_args: argparse.Namespace | None = None) -> None:
        self.socketio = socketio
        self.default_args = default_args
        self.session: VizSession | None = None
        self.current_profile: dict | None = None
        self.asset_registry = load_asset_registry()
        # A retry is a new load, not a new content identity. Publish both
        # together with the selected bodies in one registry pointer.
        self.asset_registry["load_generation"] = 1
        self.scene_geometry: dict | None = None
        # Bumped on every scene-geometry (re)load; part of the cache key so
        # frontends refetch even across bundles with colliding declared ids.
        self._scene_geometry_generation = 0
        # Bumped on every session creation/replacement so frontends can isolate
        # sample caches, history cursors, and selection across reused unit IDs
        # without resetting on same-session map_setup re-emissions (ADR D4).
        self._session_generation = 0
        self._tasks: list = []
        # Serializes session transitions (load/stop/shutdown): concurrent
        # threaded socket handlers must never race two replacements.
        self._transition_lock = threading.Lock()
        # Worker callbacks can report status while the transition lock drains
        # their task. Never wait for a worker while holding this short lock.
        self._publication_lock = threading.Lock()
        self._status_revision = 0

    def list_scenarios(self, roots: Iterable[str] | None = None) -> list[str]:
        search_roots = list(roots or ["scenarios"])
        found: list[str] = []
        for root in search_roots:
            abs_root = os.path.abspath(root)
            if not os.path.isdir(abs_root):
                continue
            for current_root, _dirs, files in os.walk(abs_root):
                for filename in sorted(files):
                    if not filename.endswith(".json"):
                        continue
                    abs_path = os.path.join(current_root, filename)
                    found.append(os.path.relpath(abs_path, os.getcwd()))
        found.sort()
        return found

    def list_profiles(self) -> list[dict]:
        return list_viz_profiles()

    def list_asset_registries(self, *, selected: LoadedAssetRegistry | None = None) -> list[dict]:
        registries = list_asset_registries()
        # A custom registry outside the shipped root stays selectable while it is active.
        current = self.asset_registry if selected is None else selected
        if all(row["path"] != current["path"] for row in registries):
            registries.append({
                "path": current["path"], "name": current["name"],
                "description": current["description"], "valid": True,
            })
        return registries

    def presentation_asset(self, digest: str):
        # One registry pointer selects both metadata and its retained snapshots.
        registry = self.asset_registry
        return registry.verified_assets.get(digest)

    def asset_registry_payload(self) -> dict:
        # Only detached display metadata crosses the status/HTTP boundary.
        return deepcopy(dict(self.asset_registry))

    def _install_registry_locked(self, staged: LoadedAssetRegistry) -> None:
        staged["load_generation"] = self.asset_registry["load_generation"] + 1
        self.asset_registry = staged

    def _install_presentation_locked(self, selection: _Presentation) -> None:
        self.current_profile = selection.profile
        self._install_registry_locked(selection.registry)
        self.scene_geometry = selection.geometry
        self._scene_geometry_generation += 1

    def current(self) -> VizSession | None:
        return self.session

    def _scene_geometry_status(self) -> dict:
        payload = self.scene_geometry
        if not isinstance(payload, dict):
            return {"available": False}
        bundle = payload.get("bundle", {})
        return {
            "available": True,
            "bundle_id": str(bundle.get("bundle_id", "")),
            # Backend-authoritative cache key: a monotonically increasing
            # load generation combined with the declared digest. Frontends
            # must key their caches on this, never on the bundle's
            # self-declared id (which is unvalidated and could collide).
            "cache_key": (
                f"{int(self._scene_geometry_generation)}:"
                f"{bundle.get('content_digest_sha256', '')}"
            ),
            "summary": payload.get("summary", {}),
            "held_total": int(payload.get("held", {}).get("total", 0)),
        }

    def status_payload(self) -> dict:
        with self._publication_lock:
            # Order the whole snapshot at capture, not after slow discovery or
            # socket delivery. A session update need not change the registry.
            self._status_revision += 1
            revision = self._status_revision
            session = self.session.status_payload() if self.session is not None else None
            profile = self.current_profile
            registry = self.asset_registry
            geometry = self._scene_geometry_status()
        return {
            "status_revision": revision,
            "loaded": session is not None,
            "session": session,
            "scenarios": self.list_scenarios(),
            "profiles": self.list_profiles(),
            "asset_registries": self.list_asset_registries(selected=registry),
            "profile": deepcopy(profile["summary"]) if profile is not None else None,
            "asset_registry": deepcopy(dict(registry)),
            "scene_geometry": geometry,
        }

    def emit_status(self) -> None:
        status = self.status_payload()
        self.socketio.emit("viz_app_status", status)
        # Keep the session-only feed for older clients, but never resample a
        # different session between the two emits.
        if status["session"] is not None:
            self.socketio.emit("viz_session_status", {
                **status["session"], "status_revision": status["status_revision"],
            })

    def load_session(self, scenario: str, overrides: dict | None = None) -> VizSession:
        selection = _Presentation(load_asset_registry())
        with self._transition_lock:
            return self._load_session_locked(scenario, overrides, selection=selection)

    def _load_session_locked(
        self, scenario: str, overrides: dict | None = None, *, selection: _Presentation | None = None,
    ) -> VizSession:
        base = argparse.Namespace(**vars(self.default_args)) if self.default_args is not None else argparse.Namespace()
        setattr(base, "scenario", str(scenario))
        if overrides:
            for key, value in overrides.items():
                setattr(base, key, value)

        old_session = self.session
        if old_session is not None:
            old_session.stop()
        # Every live worker must be gone before a replacement starts -- not
        # just the one referenced by self.session: stop_current() clears the
        # reference while its worker may still be draining. Two live workers
        # would interleave unscoped state_update streams. Startup can be
        # slow (env build, model load), so the session's stop checkpoints
        # bound the wait; if a worker still will not die, refuse the
        # replacement instead of abandoning it.
        if self._tasks:
            self._drain_tasks(timeout_s=15.0)
        if self._tasks:
            raise RuntimeError(
                "a previous viz session worker has not terminated; "
                "retry once it stops instead of running two sessions"
            )

        self._session_generation += 1
        session = VizSession(
            base,
            self.socketio,
            status_callback=self.emit_status,
            session_id=self._session_generation,
        )
        # The first status (including an immediate worker callback) must pair
        # the new scenario with its own selection, never the retired profile.
        with self._publication_lock:
            previous = _Presentation(self.asset_registry, self.current_profile, self.scene_geometry)
            previous_generation = self._scene_geometry_generation
            self.session = session
            if selection is not None:
                self._install_presentation_locked(selection)
        try:
            task = self.socketio.start_background_task(session.run_loop)
        except Exception:
            with self._publication_lock:
                self.session = None  # the prior worker already stopped
                self.current_profile = previous.profile
                self.asset_registry = previous.registry
                self.scene_geometry = previous.geometry
                self._scene_geometry_generation = previous_generation
            raise
        self._tasks.append(task)
        self.emit_status()
        return session

    def load_profile(self, profile_ref: str) -> VizSession:
        # Stage everything outside the lock (pure loads, no manager state),
        # then commit metadata and start the session atomically under the
        # transition lock: a refused replacement or a concurrent load must
        # never leave one profile's metadata paired with another scenario.
        profile = load_viz_profile(profile_ref)
        registry_ref = str(profile.get("asset_registry") or "").strip()
        pin = parse_registry_pin(profile["asset_registry_pin"]) if "asset_registry_pin" in profile else None
        staged_registry = load_asset_registry(registry_ref or None, expected_pin=pin)
        snapshot_id = str(profile.get("scene_geometry_snapshot") or "").strip()
        staged_geometry = load_scene_geometry_payload(snapshot_id) if snapshot_id else None

        with self._transition_lock:
            session = self._load_session_locked(
                profile["scenario"], overrides=profile.get("session_overrides"),
                selection=_Presentation(staged_registry, profile, staged_geometry),
            )

        startup = profile.get("startup", {}) if isinstance(profile, dict) else {}
        try:
            speed = float(startup.get("speed", 1.0))
        except Exception:
            speed = 1.0
        session.set_speed({"value": speed})
        if bool(startup.get("auto_start", False)):
            session.start()
        self.emit_status()
        return session

    def clear_profile_selection(self) -> None:
        staged = load_asset_registry()
        with self._transition_lock, self._publication_lock:
            self._install_presentation_locked(_Presentation(staged))

    def load_asset_registry_only(self, registry_ref: str) -> None:
        # An explicitly pinned profile constrains the picker too, including aliases.
        # Replacing or clearing that profile is the explicit release of its pin.
        profile = self.current_profile
        pin = parse_registry_pin(profile["asset_registry_pin"]) if profile and "asset_registry_pin" in profile else None
        staged = load_asset_registry(registry_ref, expected_pin=pin)
        with self._transition_lock, self._publication_lock:
            if self.current_profile is not profile:
                raise ValueError("viz.presentation.profile_changed_during_selection")
            self._install_registry_locked(staged)
        self.emit_status()

    def start_current(self) -> None:
        if self.session is None:
            return
        self.session.start()
        self.emit_status()

    def pause_current(self) -> None:
        if self.session is None:
            return
        self.session.pause()
        self.emit_status()

    def resume_current(self) -> None:
        if self.session is None:
            return
        self.session.resume()
        self.emit_status()

    def stop_current(self) -> None:
        with self._transition_lock:
            if self.session is None:
                return
            self.session.stop()
            with self._publication_lock:
                self.session = None
            self._drain_tasks(timeout_s=5.0)
            self.emit_status()

    @staticmethod
    def _task_finished(task) -> bool:
        # threading.Thread exposes is_alive(); eventlet/gevent greenlets
        # expose .dead. Support both so the async model stays swappable.
        is_alive = getattr(task, "is_alive", None)
        if callable(is_alive):
            return not bool(is_alive())
        return bool(getattr(task, "dead", True))

    def _drain_tasks(self, *, timeout_s: float) -> None:
        deadline = time.monotonic() + max(0.0, float(timeout_s))
        for task in list(self._tasks):
            while not self._task_finished(task) and time.monotonic() < deadline:
                self.socketio.sleep(0.05)
            if not self._task_finished(task):
                # Greenlets can be killed; threads exit via the session's
                # stop flag and are daemonized by flask-socketio, so an
                # overrunning thread is abandoned rather than force-killed.
                kill_fn = getattr(task, "kill", None)
                if callable(kill_fn):
                    try:
                        kill_fn()
                    except Exception:
                        pass
        self._tasks = [task for task in self._tasks if not self._task_finished(task)]

    def shutdown(self, *, timeout_s: float = 5.0) -> None:
        with self._transition_lock:
            with self._publication_lock:
                session = self.session
                self.session = None
            if session is not None:
                session.stop()
            self._drain_tasks(timeout_s=timeout_s)
            self.emit_status()

    def set_speed(self, data) -> None:
        if self.session is None:
            return
        self.session.set_speed(data)
        self.emit_status()
