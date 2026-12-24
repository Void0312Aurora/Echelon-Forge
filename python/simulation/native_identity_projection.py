"""Passive owner-side handoff of public Native identity values.

The public v1 projection owns the canonical value format. Conversion here
reads only the existing public binding fields; it neither issues an identity
nor checks runtime currentness. A live owner must perform those checks before
releasing factual evidence.
"""

from __future__ import annotations

from typing import Any

import ef_py

from echelon_forge_sdk.contracts.runtime_identity_projection import project_runtime_identity


def _identity128(ref: ef_py.RuntimeIdentity128) -> dict[str, int]:
    return {"high": ref.high, "low": ref.low}


def _world_value(ref: ef_py.RuntimeWorldRef) -> dict[str, Any]:
    incarnation = ref.incarnation
    host = incarnation.host
    return {
        "incarnation": {
            "host": {
                "host_id": _identity128(host.host_id),
                "boot_id": _identity128(host.boot_id),
            },
            "incarnation_epoch": incarnation.incarnation_epoch,
        },
        "world_slot": ref.world_slot,
        "world_generation": ref.world_generation,
    }


def project_native_world_ref(ref: ef_py.RuntimeWorldRef) -> tuple[bytes, str]:
    """Project a public Native World reference, without inferring admission."""
    if type(ref) is not ef_py.RuntimeWorldRef:
        raise TypeError("expected actual public Native RuntimeWorldRef")
    return project_runtime_identity("runtime_world_ref", _world_value(ref))


def project_native_entity_ref(ref: ef_py.RuntimeEntityRef) -> tuple[bytes, str]:
    """Project a public Native entity reference, including its full World."""
    if type(ref) is not ef_py.RuntimeEntityRef:
        raise TypeError("expected actual public Native RuntimeEntityRef")
    return project_runtime_identity("runtime_entity_ref", {
        "world": _world_value(ref.world),
        "entity_id": ref.entity_id,
        "entity_generation": ref.entity_generation,
    })


def _request_value(ref: ef_py.RuntimeRequestRef) -> dict[str, Any]:
    episode = ref.episode
    return {
        "episode": {
            "world": _world_value(episode.world),
            "episode_id": _identity128(episode.episode_id),
            "episode_generation": episode.episode_generation,
        },
        "request_sequence": ref.request_sequence,
    }


def project_native_request_ref(ref: ef_py.RuntimeRequestRef) -> tuple[bytes, str]:
    """Project the Native request identity, not a transport correlation key."""
    if type(ref) is not ef_py.RuntimeRequestRef:
        raise TypeError("expected actual public Native RuntimeRequestRef")
    return project_runtime_identity("runtime_request_ref", _request_value(ref))


def project_native_result_ref(ref: ef_py.RuntimeResultRef) -> tuple[bytes, str]:
    """Project the actual Native result identity, without inferring currentness."""
    if type(ref) is not ef_py.RuntimeResultRef:
        raise TypeError("expected actual public Native RuntimeResultRef")
    return project_runtime_identity("runtime_result_ref", {"request": _request_value(ref.request)})
