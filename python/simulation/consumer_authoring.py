"""Selected inline authoring inspection through the existing ScenarioCompiler."""

from __future__ import annotations

import json

from echelon_forge_sdk.composition.byte_facts import matches_raw_bytes
from echelon_forge_sdk.composition.identity import (
    encode_codepoint_finite_json_bytes,
    reject_duplicate_json_pairs,
)
from echelon_forge_sdk.contracts.consumer_authoring import (
    INLINE_SCENARIO_INSPECTION, InlineScenarioInspection, InlineScenarioSelection,
)
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason


class InlineScenarioInspectionService:
    """Read an actual inline compile product of explicitly prebound source bytes.

    The trusted assembly supplies bytes and independent expectations. No
    consumer-provided paths, import/group resolution, world writes, dynamic
    source selection, or execution admission is supported by this service.
    """

    def __init__(
        self,
        selection: InlineScenarioSelection,
        source: bytes,
        *,
        contract_ref: str,
        contract_version: str,
        max_source_bytes: int,
        max_product_bytes: int,
    ) -> None:
        if not INLINE_SCENARIO_INSPECTION.matches(
            self.family, contract_ref=contract_ref, contract_version=contract_version,
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        if type(selection) is not InlineScenarioSelection or type(source) is not bytes:
            raise TypeError("inline scenario inspection requires prebound pinned immutable bytes")
        if any(type(limit) is not int or limit <= 0 for limit in (max_source_bytes, max_product_bytes)):
            raise ValueError("positive local authoring byte budgets are required")
        self._bound: tuple[InlineScenarioSelection, bytes] | None = (selection, source)
        self._max_source_bytes = max_source_bytes
        self._max_product_bytes = max_product_bytes

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return INLINE_SCENARIO_INSPECTION.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return INLINE_SCENARIO_INSPECTION.contract_ref

    @property
    def contract_version(self) -> str:
        return INLINE_SCENARIO_INSPECTION.contract_version

    @property
    def closed(self) -> bool:
        return self._bound is None

    def read(self) -> InlineScenarioInspection:
        bound = self._bound
        if bound is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        selection, source = bound
        try:
            if max(len(source), selection.source.size_bytes) > self._max_source_bytes:
                raise ValueError("selected inline source exceeds local byte budget")
            if not selection.source.matches(source):
                raise ValueError("selected inline source bytes do not match pin/size")
            raw = json.loads(source.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
            if not isinstance(raw, dict):
                raise ValueError("selected inline scenario must contain a JSON object")
            # Check finite JSON and UTF-8 before handing the exact decoded
            # source to the current compiler. No normalization or filtering.
            encode_codepoint_finite_json_bytes(raw)
            # Existing compiler imports/groups read external dependencies.
            # This selected inline-only contract refuses those before compilation
            # instead of treating mtime/existence observations as exact pins.
            if "imports" in raw or "groups" in raw:
                raise ValueError("external scenario inputs require a separately qualified owner contract")
        except (ValueError, RecursionError) as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error

        # The actual owner performs compiler admission and construction; no
        # duplicated validator, layout implementation, or simulated product.
        from python.scenario.compiler import ScenarioCompiler

        try:
            compiled = ScenarioCompiler.compile_data(raw)
        except (ValueError, TypeError, OverflowError, RecursionError) as error:
            # The current compiler uses numeric coercions and recursive document
            # handling for input validation; malformed selected values must
            # refuse at this exact boundary, rather than escape as input errors.
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        # Other unexpected owner failures stay observable. A future compiler using
        # external inputs cannot accidentally qualify the inline-only slice.
        if compiled.source_path != "<inline>" or compiled.dependencies:
            raise ConsumerRefusal(
                ConsumerRefusalReason.OWNER_REFUSED, "compiler reported external provenance",
            )
        product = encode_codepoint_finite_json_bytes(compiled.instantiate())
        if not matches_raw_bytes(product, sha256=compiled.semantic_digest):
            raise RuntimeError("compiler semantic digest does not match detached product bytes")
        if len(product) > self._max_product_bytes:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "compiled product exceeds local byte budget")
        return InlineScenarioInspection(
            selection, compiled.scenario_name, compiled.zone_count, compiled.entity_count,
            tuple(compiled.warnings), compiled.semantic_digest, product,
        )

    def close(self) -> None:
        """Release only the local source selection; no live World exists here."""
        self._bound = None
