from __future__ import annotations

from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
CLI_PATH = REPO_ROOT / "tools" / "diagnostics" / "flight_trajectory" / "takeoff_to_landing.py"


def test_air_scripted_cli_uses_current_neutral_runtime_route() -> None:
    source = CLI_PATH.read_text(encoding="utf-8")
    assert "AIR_SCRIPTED_MODEL_REGISTRY.create_for" in source
    assert "AIR_SCRIPTED_EXECUTION_MODEL_ID" in source
    assert "DecisionRuntimeAgent" in source
    assert "DecisionRuntimeAgentSpec" in source
    assert "scripted_runtime_agent.step" in source
    assert "parse_scripted_capability" in source
    assert "resolve_scripted_model_id" in source
    assert "scripted_model.decide" not in source


def test_air_scripted_cli_keeps_learned_wrapper_route_separate() -> None:
    source = CLI_PATH.read_text(encoding="utf-8")
    assert "if scripted:" in source
    assert "wrapper_class = None" in source
    assert "resolve_execution_wrapper_spec(train_config or {})" in source
    assert "scripted_runtime_agent.close" in source
