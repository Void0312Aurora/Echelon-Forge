"""Versioned finite document identity controls using synthetic request metadata."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json

import pytest

from python.scenario.environment_substrate import (
    EnvironmentGeneratorEvidenceRef,
    EnvironmentGeneratorRequest,
    EnvironmentRegionExtent,
    EnvironmentTileScheme,
    build_deterministic_generated_environment_manifest,
    canonical_environment_bytes,
    derive_environment_seed,
    validate_environment_generator_request,
)


def _request():
    return EnvironmentGeneratorRequest(
        request_id="fixture:sample", generator_id="fixture-generator", generator_version="1",
        deterministic_seed=17, coordinate_frame="local_enu_m",
        region_extent=EnvironmentRegionExtent(0.0, 0.0, 10.0, 10.0),
        tile_scheme=EnvironmentTileScheme("fixture-grid", 0.0, 0.0, 10.0, 10.0, 1, 1),
        catalog_refs=("catalog:deterministic_hardstand_surface",),
        evidence_refs=(EnvironmentGeneratorEvidenceRef("fixture:evidence", "note", "sample"),),
        output_manifest_id="fixture:manifest",
        constraints={"label": "例", "nested": [True, 1, 1.0, -0.0]},
        source_inputs=("fixture:source",),
    )


def _seed_kwargs(request):
    return {
        "stage_id": "g0-k-fixture", "tile_id": request.tile_scheme.tile_ids()[0],
        "catalog_ref": request.catalog_refs[0], "local_key": "0",
    }


def test_finite_profile_exact_ascii_codepoint_number_bytes():
    value = {"\U00010000": "e\u0301", "\ue000": "é", "a": [True, 1, 1.0, -0.0]}
    expected = (
        b'{"a":[true,1,1.0,-0.0],"\\ue000":"\\u00e9","\\ud800\\udc00":"e\\u0301"}'
    )
    assert canonical_environment_bytes(value) == expected


def test_current_contract_token_and_full_request_seed_are_explicit():
    request = _request()
    assert request.request_version == "1"
    assert request.contract_version == "environment_substrate.generator_catalog.v2"
    assert validate_environment_generator_request(request).valid
    kwargs = _seed_kwargs(request)
    material = {"request": request.to_metadata(), **kwargs}
    independent = json.dumps(material, sort_keys=True, ensure_ascii=True,
                             separators=(",", ":"), allow_nan=False).encode("utf-8")
    expected = int(hashlib.sha256(independent).hexdigest()[:16], 16)
    assert derive_environment_seed(request, **kwargs) == expected
    for changed in (
        replace(request, evidence_refs=(EnvironmentGeneratorEvidenceRef("fixture:other", "note", "sample"),)),
        replace(request, constraints={"label": "other"}),
    ):
        assert derive_environment_seed(changed, **kwargs) != expected
    actual = build_deterministic_generated_environment_manifest(request)
    assert actual.objects[0].provenance["derived_seed"] == expected
    assert actual.validation_evidence[0]["contract_version"] == request.contract_version


@pytest.mark.parametrize("token", ["environment_substrate.g0_k.generator_catalog.v1", "unknown"])
def test_producer_and_seed_derivation_reject_legacy_or_unknown_token(token):
    request = replace(_request(), contract_version=token)
    result = validate_environment_generator_request(request)
    assert not result.valid and result.fail_closed
    assert result.rejection_reason == "environment_substrate_generator_contract_version_unsupported"
    with pytest.raises(ValueError, match=result.rejection_reason):
        build_deterministic_generated_environment_manifest(request)
    with pytest.raises(ValueError, match=result.rejection_reason):
        derive_environment_seed(request, **_seed_kwargs(request))


@pytest.mark.parametrize("number", [float("nan"), float("inf"), -float("inf")])
def test_nested_nonfinite_request_fails_before_generation(number):
    request = replace(_request(), constraints={"nested": [{"value": number}]})
    result = validate_environment_generator_request(request)
    assert not result.valid and result.fail_closed
    assert result.rejection_reason == "environment_substrate_generator_nonfinite_request"
    with pytest.raises(ValueError, match=result.rejection_reason):
        build_deterministic_generated_environment_manifest(request)
    with pytest.raises(ValueError):
        derive_environment_seed(request, **_seed_kwargs(request))
    with pytest.raises(ValueError):
        canonical_environment_bytes(request.to_metadata())
