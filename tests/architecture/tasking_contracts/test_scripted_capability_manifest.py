from __future__ import annotations

from python.tasking_contracts.common.scripted_capability import parse_scripted_capability


def test_capability_manifest_accepts_empty_deferred_claims_for_resolved_surface() -> None:
    manifest = parse_scripted_capability(
        {
            "scripted_capability": {
                "version": "scripted_capability.v1",
                "domain": "air",
                "label": "playable",
                "model_id": "air.execution.phase_scripted",
                "role_id": "autopilot_controller",
                "lifecycle": "reset_decide_close",
                "evidence_refs": ["test:acceptance"],
                "deferred_claims": [],
            }
        }
    )
    assert manifest.deferred_claims == ()
