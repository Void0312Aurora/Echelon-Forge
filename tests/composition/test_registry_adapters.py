from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

from python.content.capability_bundles.registry import CapabilityBundleFamilyRegistry
from python.simulation import backend
from python.tasking_contracts.common.decision_registry import PolicyRegistration, PolicyRegistry


def test_content_ordinals_are_insertion_order_but_public_families_are_sorted() -> None:
    registry = CapabilityBundleFamilyRegistry()
    z, a, m = object(), object(), object()
    registry.register("z", z)
    registry.register("a", a)
    assert registry.registered_families() == ("a", "z")
    assert registry.find("a") is a
    with pytest.raises(ValueError) as raised:
        registry.register("a", object())
    assert str(raised.value) == "content_capability_bundle_family_already_registered: 'a'"
    registry.register("m", m)
    assert registry.registered_families() == ("a", "m", "z")
    assert [registry.find(name) for name in ("z", "a", "m")] == [z, a, m]


@pytest.mark.parametrize("name", [" x ", "X", "é", "e\u0301", "a\0b", "\ud800"])
def test_content_keeps_exact_python_family_spelling_without_callable_admission(name) -> None:
    registry = CapabilityBundleFamilyRegistry()
    registry.register(name, None)
    assert registry.registered_families() == (name,)
    assert registry.find(name) is None
    with pytest.raises(ValueError):
        registry.register(name, lambda: None)


@pytest.mark.parametrize("name", ["", "   ", None, 1])
def test_content_invalid_family_fails_before_registering(name) -> None:
    registry = CapabilityBundleFamilyRegistry()
    with pytest.raises(ValueError, match="platform_family must be a non-empty string"):
        registry.register(name, object())
    assert registry.registered_families() == ()


@pytest.mark.parametrize("name", [None, 1, False, ("family",)])
def test_content_hashable_nonstring_lookup_remains_a_miss(name) -> None:
    registry = CapabilityBundleFamilyRegistry()
    registry.register("family", object())
    assert registry.find(name) is None


@pytest.mark.parametrize("name", [[], {}])
def test_content_unhashable_lookup_keeps_dictionary_type_error(name) -> None:
    with pytest.raises(TypeError):
        CapabilityBundleFamilyRegistry().find(name)


def test_policy_live_mapping_and_key_error_cause_survive_shared_keyed_operations() -> None:
    registry = PolicyRegistry()
    view = registry.as_mapping()
    first = PolicyRegistration(" z ", "AIR", ("pilot",), lambda: None)
    second = PolicyRegistration("a", "air", ("pilot",), lambda: None)
    registry.register(first)
    registry.register(second)
    assert list(view) == ["z", "a"]
    assert registry.get(" z ") is first
    with pytest.raises(ValueError) as raised:
        registry.register(first)
    assert str(raised.value) == "Policy already registered: z"
    assert registry.snapshot() == (first, second)
    with pytest.raises(KeyError) as raised:
        registry.get(" absent ")
    assert raised.value.args == ("unknown Policy: absent",)
    assert isinstance(raised.value.__cause__, KeyError)
    assert raised.value.__cause__.args == ("absent",)


def test_backend_reserved_duplicate_missing_and_factory_dispatch_are_unchanged(monkeypatch) -> None:
    monkeypatch.setattr(backend, "_REGISTRATIONS", {})
    calls = []
    registration = backend.SimulationBackendRegistration(" Custom ", single_factory=lambda **kw: calls.append(kw) or kw)
    backend.register_backend(registration)
    assert backend.get_backend_registration(" CUSTOM ") is registration
    assert backend.create_single_backend(backend_id="custom", arg=7) == {"arg": 7}
    assert calls == [{"arg": 7}]
    with pytest.raises(ValueError) as raised:
        backend.register_backend(registration)
    assert str(raised.value) == "simulation backend already registered: custom"
    for name in ("world_batch", "facade_batch"):
        with pytest.raises(ValueError, match="reserved by the built-in provider"):
            backend.register_backend(backend.SimulationBackendRegistration(name, single_factory=lambda: None))
    with pytest.raises(KeyError) as raised:
        backend.get_backend_registration("absent")
    assert raised.value.args == ("unknown simulation backend 'absent'; registered=custom",)
    with pytest.raises(ValueError, match="has no cooperative factory"):
        backend.create_cooperative_backend(backend_id="custom")


def test_backend_none_entry_still_triggers_lazy_loader_and_existing_cache_wins(monkeypatch) -> None:
    first = backend.SimulationBackendRegistration("facade_batch", single_factory=lambda: None)
    calls = []
    monkeypatch.setattr(backend, "_REGISTRATIONS", {"facade_batch": None})
    monkeypatch.setattr(backend, "_load_facade_batch_backend", lambda: calls.append("load") or first)
    assert backend.get_backend_registration("facade_batch") is first
    assert calls == ["load"]
    monkeypatch.setattr(backend, "_REGISTRATIONS", {"facade_batch": first})
    assert backend.get_backend_registration("facade_batch") is first
    assert calls == ["load"]


def test_shared_registration_imports_do_not_load_native_training_or_opt_in_families() -> None:
    root = Path(__file__).resolve().parents[2]
    code = """
import importlib.abc,sys
sys.path.insert(0,sys.argv[1])
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'ef_py','numpy','gymnasium','torch','jsonschema'} or fullname.startswith(('python.rl','tools.')):
            raise AssertionError('unexpected import:'+fullname)
sys.meta_path.insert(0,Block())
from python.content.capability_bundles.registry import CapabilityBundleFamilyRegistry,registered_capability_bundle_families
from python.simulation.backend import SimulationBackendRegistration,register_backend,get_backend_registration
from python.tasking_contracts.common.decision_registry import PolicyRegistry
assert registered_capability_bundle_families()==()
assert 'python.content.capability_bundles.submarine' not in sys.modules
assert CapabilityBundleFamilyRegistry().registered_families()==()
r=SimulationBackendRegistration('community',single_factory=lambda:None)
register_backend(r)
assert get_backend_registration('community') is r
assert PolicyRegistry().snapshot()==()
"""
    result = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(root)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
