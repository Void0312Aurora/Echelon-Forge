"""Tests for WorldBatchCore stage contracts and execution mode plugin registry."""

from __future__ import annotations

from unittest import mock

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.rl.runtime.world_batch.core import (
    BATCH_STEP_STAGES,
    CooperativePlugin,
    ExecutionModePlugin,
    LeaderPlugin,
    StageContract,
    StandardExecutionPlugin,
    register_execution_mode,
    registered_execution_modes,
    resolve_execution_mode,
    validate_stage_extension_points,
)

class TestExtensionPointValidation:
    """Import-time consistency between stage contracts and plugin hooks."""

    def test_module_level_validation_passes(self):
        validate_stage_extension_points(
            BATCH_STEP_STAGES, ExecutionModePlugin.stage_bindings,
        )

    def test_stage_bindings_cover_every_declared_extension_point(self):
        declared = {
            point
            for stage in BATCH_STEP_STAGES
            for point in stage.extension_points
        }
        bound = {
            f"execution_mode_plugin.{hook}"
            for hook in ExecutionModePlugin.stage_bindings
        }
        assert declared == bound

    def test_validation_rejects_unbound_extension_point(self):
        bad_stage = StageContract(
            name="behavior_update",
            semantic_stages=("P2 TaskingIntent",),
            read_set=frozenset({"x"}),
            write_set=frozenset({"y"}),
            clock_domain="outer_step",
            information_layer_consumed=(),
            information_layer_produced=(),
            extension_points=("execution_mode_plugin.not_a_hook",),
        )
        with pytest.raises(ValueError, match="do not match plugin"):
            validate_stage_extension_points(
                (bad_stage,),
                {"update_post_step_behavior": "behavior_update"},
            )

    def test_validation_rejects_binding_to_undeclared_stage(self):
        with pytest.raises(ValueError, match="undeclared stages"):
            validate_stage_extension_points(
                BATCH_STEP_STAGES,
                {"update_post_step_behavior": "no_such_stage"},
            )

    def test_validation_rejects_missing_hook(self):
        stage = StageContract(
            name="behavior_update",
            semantic_stages=("P2 TaskingIntent",),
            read_set=frozenset({"x"}),
            write_set=frozenset({"y"}),
            clock_domain="outer_step",
            information_layer_consumed=(),
            information_layer_produced=(),
            extension_points=("execution_mode_plugin.ghost_hook",),
        )
        with pytest.raises(ValueError, match="missing hooks"):
            validate_stage_extension_points(
                (stage,), {"ghost_hook": "behavior_update"},
            )


class TestExecutionModeRegistry:
    """Registry semantics: registration, resolution, duplicate rejection."""

    def test_all_three_modes_registered(self):
        modes = registered_execution_modes()
        for name in ("cooperative", "execution", "leader"):
            assert name in modes

    def test_resolve_execution_mode(self):
        plugin = resolve_execution_mode("execution")
        assert isinstance(plugin, StandardExecutionPlugin)
        assert plugin.mode_name == "execution"

    def test_resolve_cooperative_plugin(self):
        plugin = resolve_execution_mode("cooperative")
        assert isinstance(plugin, CooperativePlugin)
        assert isinstance(plugin, ExecutionModePlugin)
        assert plugin.mode_name == "cooperative"

    def test_resolve_leader_plugin(self):
        plugin = resolve_execution_mode("leader")
        assert isinstance(plugin, LeaderPlugin)
        assert isinstance(plugin, ExecutionModePlugin)
        assert plugin.mode_name == "leader"

    def test_unknown_mode_raises(self):
        with pytest.raises(ValueError, match="unknown execution mode"):
            resolve_execution_mode("nonexistent_mode")

    def test_duplicate_registration_raises(self):
        with pytest.raises(ValueError, match="already registered"):
            register_execution_mode("execution", lambda: StandardExecutionPlugin())

    def test_registered_modes_sorted(self):
        modes = registered_execution_modes()
        assert modes == sorted(modes)


class _FakeLoader:
    def __init__(self, calls):
        self._calls = calls

    def update_behaviors(self, sim_time, *, truth, inst, sync_to_kernel):
        self._calls.append(("update_behaviors", sim_time, truth, inst, sync_to_kernel))


class _FakeHandle:
    def __init__(self, calls, last_truth="truth_after"):
        self.loader = _FakeLoader(calls)
        self.last_truth = last_truth


class TestStandardExecutionPlugin:
    """StandardExecutionPlugin behavior parity with the pre-extraction code."""

    def test_default_skip_post_behavior_sync_is_false(self):
        plugin = StandardExecutionPlugin()
        assert plugin.skip_post_behavior_command_sync is False

    def test_update_post_step_standard_calls_update_behaviors(self):
        calls = []
        plugin = StandardExecutionPlugin()
        plugin.update_post_step_behavior(_FakeHandle(calls), 1.0, "truth", "inst")
        assert [call[0] for call in calls] == ["update_behaviors"]

    def test_hybrid_requires_injected_finalizer(self):
        with pytest.raises(ValueError, match="air_combat_event_finalizer"):
            StandardExecutionPlugin(is_air_combat_hybrid=True)

    def test_hybrid_finalizer_called_when_truth_before_is_none(self):
        # Parity pin: the pre-extraction inline code called
        # finalize_air_combat_event_action_info unconditionally for hybrid
        # action modes; the finalizer itself handles truth_before=None.
        finalizer = mock.Mock()
        plugin = StandardExecutionPlugin(
            is_air_combat_hybrid=True,
            air_combat_event_finalizer=finalizer,
        )
        handle = _FakeHandle([], last_truth="truth_after")
        plugin.finalize_post_step_truth(0, handle, None)
        assert finalizer.call_count == 1
        finalizer.assert_called_once_with(
            handle.loader, truth_before=None, truth_after="truth_after",
        )

    def test_hybrid_finalizer_called_with_truth_before(self):
        finalizer = mock.Mock()
        plugin = StandardExecutionPlugin(
            is_air_combat_hybrid=True,
            air_combat_event_finalizer=finalizer,
        )
        handle = _FakeHandle([], last_truth="truth_after")
        plugin.finalize_post_step_truth(3, handle, "truth_before")
        finalizer.assert_called_once_with(
            handle.loader, truth_before="truth_before", truth_after="truth_after",
        )

    def test_non_hybrid_finalizer_not_called(self):
        finalizer = mock.Mock()
        plugin = StandardExecutionPlugin(
            is_air_combat_hybrid=False,
            air_combat_event_finalizer=finalizer,
        )
        plugin.finalize_post_step_truth(0, _FakeHandle([]), "truth_before")
        finalizer.assert_not_called()

    def test_plugin_resolved_via_registry_with_kwargs(self):
        finalizer = mock.Mock()
        plugin = resolve_execution_mode(
            "execution",
            is_air_combat_hybrid=True,
            air_combat_event_finalizer=finalizer,
        )
        assert isinstance(plugin, StandardExecutionPlugin)
        assert plugin.skip_post_behavior_command_sync is False
        assert plugin._air_combat_event_finalizer is finalizer


class TestExecutionModePluginBase:
    """Base class default behavior."""

    def test_default_skip_post_behavior_is_false(self):
        plugin = ExecutionModePlugin()
        assert plugin.skip_post_behavior_command_sync is False

    def test_default_update_post_step_calls_update_behaviors(self):
        calls = []
        plugin = ExecutionModePlugin()
        plugin.update_post_step_behavior(_FakeHandle(calls), 1.0, "t", "i")
        assert [call[0] for call in calls] == ["update_behaviors"]

    def test_default_finalize_post_step_truth_is_noop(self):
        plugin = ExecutionModePlugin()
        plugin.finalize_post_step_truth(0, None, None)


class TestCooperativePlugin:
    """CooperativePlugin: wired production consumer in CooperativeWorldBatchVecEnv."""

    def test_mode_name(self):
        plugin = CooperativePlugin()
        assert plugin.mode_name == "cooperative"

    def test_skip_post_behavior_sync_is_false(self):
        plugin = CooperativePlugin()
        assert plugin.skip_post_behavior_command_sync is False

    def test_finalize_post_step_truth_is_noop(self):
        plugin = CooperativePlugin()
        plugin.finalize_post_step_truth(0, None, None)

    @pytest.mark.parametrize("finalizer", [None, object()], ids=["missing", "not-callable"])
    def test_hybrid_requires_an_injected_finalizer(self, finalizer):
        with pytest.raises(ValueError, match="requires an injected"):
            CooperativePlugin(
                is_air_combat_hybrid=True,
                air_combat_event_finalizer=finalizer,
            )

    @pytest.mark.parametrize("truth_before", [None, "truth_before"])
    def test_hybrid_finalizer_receives_the_selected_slot_truth(self, truth_before):
        finalizer = mock.Mock()
        plugin = resolve_execution_mode(
            "cooperative",
            is_air_combat_hybrid=True,
            air_combat_event_finalizer=finalizer,
        )
        handle = _FakeHandle([], last_truth="truth_after")
        plugin.finalize_post_step_truth(3, handle, truth_before)
        finalizer.assert_called_once_with(
            handle.loader, truth_before=truth_before, truth_after="truth_after",
        )

    def test_non_hybrid_does_not_call_injected_finalizer(self):
        finalizer = mock.Mock()
        plugin = CooperativePlugin(air_combat_event_finalizer=finalizer)
        plugin.finalize_post_step_truth(0, _FakeHandle([]), "truth_before")
        finalizer.assert_not_called()

    def test_resolved_via_registry(self):
        plugin = resolve_execution_mode("cooperative")
        assert isinstance(plugin, CooperativePlugin)
        assert plugin.mode_name == "cooperative"

class TestLeaderPlugin:
    """LeaderPlugin: wired production consumer in LeaderWorldBatchExecutionRuntimeGroup."""

    def test_mode_name(self):
        plugin = LeaderPlugin()
        assert plugin.mode_name == "leader"

    def test_skip_post_behavior_sync_is_false(self):
        plugin = LeaderPlugin()
        assert plugin.skip_post_behavior_command_sync is False

    def test_finalize_post_step_truth_is_noop(self):
        plugin = LeaderPlugin()
        plugin.finalize_post_step_truth(0, None, None)

    def test_resolved_via_registry(self):
        plugin = resolve_execution_mode("leader")
        assert isinstance(plugin, LeaderPlugin)
        assert plugin.mode_name == "leader"

class TestCooperativePluginBehaviorEquivalence:
    """Cooperative behavior-update call contract."""

    def test_cooperative_plugin_hook_semantic_equivalence(self):
        """Prove that the plugin hook reproduces the pre-wiring inline behavior."""
        calls = []
        plugin = CooperativePlugin()

        class _SlotLikeHandle:
            def __init__(self):
                self.loader = _FakeLoader(calls)

        handle = _SlotLikeHandle()
        plugin.update_post_step_behavior(handle, 2.5, "truth_val", "inst_val")
        assert len(calls) == 1
        assert calls[0] == ("update_behaviors", 2.5, "truth_val", "inst_val", False)

class TestLeaderPluginBehaviorEquivalence:
    """Leader behavior-update call contract."""

    def test_leader_plugin_hook_semantic_equivalence(self):
        """Prove that the plugin hook reproduces the pre-wiring inline behavior."""
        calls = []
        plugin = LeaderPlugin()
        handle = _FakeHandle(calls)
        plugin.update_post_step_behavior(handle, 3.0, "t", "i")
        assert len(calls) == 1
        assert calls[0] == ("update_behaviors", 3.0, "t", "i", False)
