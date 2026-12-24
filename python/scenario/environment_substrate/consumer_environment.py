"""Selected passive read of actual Environment-owned static projection metadata."""
from __future__ import annotations

import json

from echelon_forge_sdk.composition.identity import encode_ascii_finite_json_bytes, reject_duplicate_json_pairs
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_environment import (
    STATIC_ENVIRONMENT_PROJECTION,
    StaticEnvironmentProjectionReading,
    StaticEnvironmentProjectionSelection,
    StaticEnvironmentRegionExtent,
    StaticProjectedSurfaceZone,
)
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason, ConsumerServiceSelection
from python.scenario.environment_substrate.components import ENVIRONMENT_SUBSTRATE_CONTRACT_VERSION
from python.scenario.environment_substrate.manifest import EnvironmentManifest
from python.scenario.environment_substrate.projection_setup import (
    ENVIRONMENT_SUBSTRATE_PROJECTION_SETUP_CONTRACT_VERSION,
    build_world_zone_projection_setup_payload,
)


class StaticEnvironmentProjectionConsumerService:
    """Trusted local selection of a v1 authored local-frame projection.

    Require exact serialized owner metadata through its constructor roundtrip,
    then use the existing owner's projection/setup admission and conversion.
    Its result is only inspected/detached; no scenario compiler, dependency
    resolver, generator, World setup target or live environment is used.
    """

    def __init__(
        self, selection: StaticEnvironmentProjectionSelection, source: bytes, *,
        contract: ConsumerServiceSelection, max_source_bytes: int, max_product_bytes: int,
    ) -> None:
        if type(contract) is not ConsumerServiceSelection or contract != STATIC_ENVIRONMENT_PROJECTION:
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        if type(selection) is not StaticEnvironmentProjectionSelection or type(source) is not bytes:
            raise TypeError("expected prebound static environment selection and immutable source bytes")
        if any(type(limit) is not int or limit < 1 for limit in (max_source_bytes, max_product_bytes)):
            raise ValueError("positive local byte budgets required")
        self._source: tuple[StaticEnvironmentProjectionSelection, bytes] | None = (selection, source)
        self._max_source_bytes = max_source_bytes
        self._max_product_bytes = max_product_bytes

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return STATIC_ENVIRONMENT_PROJECTION.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return STATIC_ENVIRONMENT_PROJECTION.contract_ref

    @property
    def contract_version(self) -> str:
        return STATIC_ENVIRONMENT_PROJECTION.contract_version

    @property
    def closed(self) -> bool:
        return self._source is None

    def read(self) -> StaticEnvironmentProjectionReading:
        selected = self._source
        if selected is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        selection, source = selected
        if (max(len(source), selection.source.size_bytes) > self._max_source_bytes
                or selection.expected_setup_product.size_bytes > self._max_product_bytes):
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "selected environment exceeds local byte budget")
        if not selection.source.matches(source):
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "selected environment source pin mismatch")
        try:
            raw = json.loads(source.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
            if not isinstance(raw, dict):
                raise ValueError("expected serialized Environment manifest metadata object")
            # Compare the owner constructor's complete metadata roundtrip with
            # the decoded source, preserving exact float/scalar spellings and
            # refusing missing/defaulted, normalized or unknown fields.
            canonical_source = encode_ascii_finite_json_bytes(raw)
            manifest = EnvironmentManifest(**raw)
            if encode_ascii_finite_json_bytes(manifest.to_metadata()) != canonical_source:
                raise ValueError("source is not exact complete Environment owner metadata")
        except (ValueError, TypeError, OverflowError, RecursionError) as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        if (
            manifest.manifest_id != selection.manifest_id or manifest.coordinate_frame != selection.coordinate_frame
            or manifest.coordinate_frame != "local_enu_m" or manifest.schema_version != "1"
            or manifest.contract_version != ENVIRONMENT_SUBSTRATE_CONTRACT_VERSION
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "selected environment identity/profile mismatch")

        # The actual owner controls validation, rectangle projection, allowed
        # surface codes, evidence and the no-rich-attribute-drop setup gate.
        try:
            result = build_world_zone_projection_setup_payload(manifest, profile_id=selection.profile_id)
        except (ValueError, TypeError, OverflowError, RecursionError) as error:
            # Existing manifest validation's typed construction/reference
            # checks can reject malformed but roundtrip-exact inputs.
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        if not result.valid:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, f"{result.rejection_reason}: {result.errors}")
        payload = result.payload
        if (
            payload is None or payload.manifest_id != selection.manifest_id or payload.profile_id != selection.profile_id
            or payload.target != "world_zone_definition" or not payload.no_held_capability_release
            or payload.contract_version != ENVIRONMENT_SUBSTRATE_PROJECTION_SETUP_CONTRACT_VERSION
        ):
            raise RuntimeError("environment owner returned incompatible setup metadata")
        product = encode_ascii_finite_json_bytes(payload.to_metadata())
        if len(product) > self._max_product_bytes:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "environment setup exceeds local byte budget")
        if not selection.expected_setup_product.matches(product):
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "selected environment setup pin mismatch")
        zones = tuple(StaticProjectedSurfaceZone(
            source_object_id=evidence["source_object_id"], source_evidence=evidence, **zone,
        ) for zone, evidence in zip(payload.zones, payload.zone_evidence, strict=True))
        return StaticEnvironmentProjectionReading(
            selection=selection, source_schema_version=manifest.schema_version,
            source_contract_version=manifest.contract_version, setup_contract_version=payload.contract_version,
            target=payload.target, region_extent=StaticEnvironmentRegionExtent(**manifest.region_extent.to_metadata()),
            zones=zones, projection_evidence=payload.projection_evidence, source_bytes=source, setup_bytes=product,
        )

    def close(self) -> None:
        self._source = None
