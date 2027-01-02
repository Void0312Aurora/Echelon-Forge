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


def test_neutral_backend_requires_explicit_world_batch_owner(monkeypatch) -> None:
    monkeypatch.setattr(backend, "_REGISTRATIONS", {})
    imports = []

    def forbidden_import(name):
        imports.append(name)
        raise AssertionError("neutral backend must not load an RL implementation")

    monkeypatch.setattr(backend, "import_module", forbidden_import)
    with pytest.raises(KeyError, match="unknown simulation backend 'world_batch'"):
        backend.get_backend_registration("world_batch")
    with pytest.raises(KeyError, match="unknown simulation backend 'world_batch'"):
        backend.create_single_backend(backend_id="world_batch")
    assert imports == []
    assert backend._REGISTRATIONS == {}


def test_explicit_provider_dispatch_is_lazy_and_keeps_single_registry(monkeypatch) -> None:
    from types import SimpleNamespace
    from unittest.mock import Mock

    from python.rl.runtime import simulation_provider

    monkeypatch.setattr(backend, "_REGISTRATIONS", {})
    single = Mock(return_value=object())
    cooperative = Mock(return_value=object())
    execution = Mock(return_value=object())
    modules = {
        "python.rl.runtime.world_batch.vec_env": SimpleNamespace(WorldBatchVecEnv=single),
        "python.rl.runtime.cooperative_world_batch_vec_env": SimpleNamespace(CooperativeWorldBatchVecEnv=cooperative),
        "python.rl.runtime.single_world_batch_runtime": SimpleNamespace(build_single_world_batch_execution_runtime=execution),
    }
    imports = Mock(side_effect=lambda name: modules[name])
    monkeypatch.setattr(simulation_provider, "import_module", imports)

    with pytest.raises(ValueError, match="backend_id is required"):
        simulation_provider.create_single_backend()
    imports.assert_not_called()

    assert simulation_provider.create_single_backend(backend_id=" WORLD_BATCH ", value=1) is single.return_value
    reg = backend.get_backend_registration("world_batch")
    assert reg.requires_rl is True
    assert reg.implementation_owner == "python.rl.runtime"
    assert simulation_provider.register_world_batch_provider() is reg
    assert simulation_provider.create_cooperative_backend(backend_id="world_batch", value=2) is cooperative.return_value
    assert simulation_provider.create_single_execution_runtime(backend_id="world_batch", value=3) is execution.return_value
    single.assert_called_once_with(value=1)
    cooperative.assert_called_once_with(value=2)
    execution.assert_called_once_with(value=3)
    assert imports.call_count == 3


def test_explicit_provider_does_not_intercept_registered_custom_backend(monkeypatch) -> None:
    from python.rl.runtime import simulation_provider

    monkeypatch.setattr(backend, "_REGISTRATIONS", {})
    registration = backend.SimulationBackendRegistration("custom", single_factory=lambda **kw: kw)
    backend.register_backend(registration)

    def forbidden_import(name):
        raise AssertionError(f"custom selection attempted provider import: {name}")

    monkeypatch.setattr(simulation_provider, "import_module", forbidden_import)
    assert simulation_provider.create_single_backend(backend_id="custom", value=4) == {"value": 4}
    assert backend.get_backend_registration("custom") is registration


def test_provider_only_operations_preserve_dispatch_with_opaque_inputs(monkeypatch, tmp_path) -> None:
    from types import SimpleNamespace
    from unittest.mock import Mock

    from python.rl.runtime import simulation_provider
    from python.rl import policy_checkpoint

    wrapper_spec = (object(), {"arg": 2})
    wrapper = Mock(return_value=wrapper_spec)
    local = Mock(return_value=object())
    batched = Mock(return_value=object())
    model_loader = Mock(return_value=object())
    adapter = Mock(return_value=object())
    modules = {
        "python.rl.control.wrappers": SimpleNamespace(get_action_wrapper_spec=wrapper),
        "python.rl.runtime.leader_window_runtime": SimpleNamespace(
            LocalLeaderWindowRuntime=local, WorldBatchLeaderWindowRuntime=batched,
        ),
        "python.rl.runtime.world_batch.adapter": SimpleNamespace(RuntimeFacadeAdapter=adapter),
    }
    monkeypatch.setattr(simulation_provider, "import_module", modules.__getitem__)
    monkeypatch.setattr(policy_checkpoint, "load_sb3_policy", model_loader)
    config = {"arbitrary": "opaque"}
    assert simulation_provider.resolve_execution_wrapper_spec(config) == wrapper_spec
    wrapper.assert_called_once_with(config)
    env = object()
    assert simulation_provider.create_leader_window_runtime(env) is local.return_value
    local.assert_called_once_with(env)
    selected_env = SimpleNamespace(
        execution_world_batch_runtime=True, _exec_runtime=SimpleNamespace(rollout_window=object()),
    )
    assert simulation_provider.create_leader_window_runtime(selected_env) is batched.return_value
    batched.assert_called_once_with(selected_env)
    selection = object()
    path = tmp_path / "nested" / ".." / "opaque.zip"
    assert simulation_provider.load_execution_policy(
        str(path), algo_name="AdaptiveKLPPO", device="cuda:1", fallback_on_error=True,
        resource_selection=selection, expected_config=config,
    ) is model_loader.return_value
    model_loader.assert_called_once_with(
        str(tmp_path.resolve() / "opaque.zip"), algo="AdaptiveKLPPO", device="cuda:1", fallback_on_error=True,
        resource_selection=selection, expected_config=config,
    )
    assert simulation_provider.create_scenario_runtime_adapter(2, opaque=True) is adapter.return_value
    adapter.assert_called_once_with(2, opaque=True)


def test_rl_leader_assembly_supplies_provider_without_loading_concrete_runtime() -> None:
    root = Path(__file__).resolve().parents[2]
    code = """
import sys,types
sys.path.insert(0,sys.argv[1])
fake=types.ModuleType('gym_envs.leader_env')
class Environment:
    pass
fake.LeaderTrainingEnv=Environment
sys.modules['gym_envs.leader_env']=fake
from python.rl.runtime import simulation_provider
from python.rl.runtime.leader_env import LeaderTrainingEnv
assert issubclass(LeaderTrainingEnv, Environment)
assert LeaderTrainingEnv._execution_provider is simulation_provider
assert 'python.rl.runtime.world_batch.vec_env' not in sys.modules
"""
    result = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(root)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
