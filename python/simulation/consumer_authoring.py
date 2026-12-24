"""Selected inline and explicitly prebound authoring inspection through the ScenarioCompiler."""

from __future__ import annotations

from typing import Mapping

from echelon_forge_sdk.composition.byte_facts import matches_raw_bytes
from echelon_forge_sdk.composition.identity import encode_codepoint_finite_json_bytes
from echelon_forge_sdk.contracts.consumer_authoring import (
    INLINE_SCENARIO_INSPECTION,
    PREBOUND_PREFAB_SCENARIO_INSPECTION,
    InlineScenarioInspection,
    InlineScenarioSelection,
    PreboundPrefabScenarioInspection,
    PreboundPrefabScenarioSelection,
)
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason


def _detach_compiled_product(compiled, max_product_bytes: int) -> bytes:
    product = encode_codepoint_finite_json_bytes(compiled.instantiate())
    if not matches_raw_bytes(product, sha256=compiled.semantic_digest):
        raise RuntimeError("compiler semantic digest does not match detached product bytes")
    if len(product) > max_product_bytes:
        raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "compiled product exceeds local byte budget")
    return product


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
            from python.scenario.compiler.prebound import decode_prebound_json

            raw = decode_prebound_json(source, selection.source, label="selected inline source")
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
        product = _detach_compiled_product(compiled, self._max_product_bytes)
        return InlineScenarioInspection(
            selection, compiled.scenario_name, compiled.zone_count, compiled.entity_count,
            tuple(compiled.warnings), compiled.semantic_digest, product,
        )

    def close(self) -> None:
        """Release only the local source selection; no live World exists here."""
        self._bound = None


class PreboundPrefabScenarioInspectionService:
    """Actual top-level prefab compile of explicitly prebound pinned inputs.

    Trusted assembly provides the source and each independently selected exact
    label/byte pair. No consumer paths, locator, file loading, source mutation,
    general dependency closure, World writes or materialization are supported.
    """

    def __init__(
        self,
        selection: PreboundPrefabScenarioSelection,
        source: bytes,
        prefab_bytes: Mapping[str, bytes],
        *,
        contract_ref: str,
        contract_version: str,
        max_input_bytes: int,
        max_product_bytes: int,
        max_import_occurrences: int,
    ) -> None:
        if not PREBOUND_PREFAB_SCENARIO_INSPECTION.matches(
            self.family, contract_ref=contract_ref, contract_version=contract_version,
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        if type(selection) is not PreboundPrefabScenarioSelection or type(source) is not bytes:
            raise TypeError("prebound prefab inspection requires selected immutable source bytes")
        if not isinstance(prefab_bytes, Mapping):
            raise TypeError("prebound prefab inspection requires explicit reference mapping")
        supplied = dict(prefab_bytes)
        if any(type(ref) is not str or type(data) is not bytes for ref, data in supplied.items()):
            raise TypeError("prebound prefab inspection requires exact reference labels and immutable bytes")
        if any(type(limit) is not int or limit <= 0 for limit in (
            max_input_bytes, max_product_bytes, max_import_occurrences,
        )):
            raise ValueError("positive local authoring input/product/occurrence budgets required")
        # Copy the trusted assembly map. No caller-held map or file path is
        # observed after construction, and all payloads are immutable bytes.
        self._bound: tuple[PreboundPrefabScenarioSelection, bytes, dict[str, bytes]] | None = (
            selection, source, supplied,
        )
        self._max_input_bytes = max_input_bytes
        self._max_product_bytes = max_product_bytes
        self._max_import_occurrences = max_import_occurrences

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return PREBOUND_PREFAB_SCENARIO_INSPECTION.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return PREBOUND_PREFAB_SCENARIO_INSPECTION.contract_ref

    @property
    def contract_version(self) -> str:
        return PREBOUND_PREFAB_SCENARIO_INSPECTION.contract_version

    @property
    def closed(self) -> bool:
        return self._bound is None

    def read(self) -> PreboundPrefabScenarioInspection:
        bound = self._bound
        if bound is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        selection, source, supplied = bound
        expected = {item.file_ref: item for item in selection.prefabs}
        if supplied.keys() != expected.keys():
            raise ConsumerRefusal(
                ConsumerRefusalReason.OWNER_REFUSED, "supplied prefab bytes must exactly match selected reference set",
            )
        actual_size = len(source) + sum(len(data) for data in supplied.values())
        expected_size = selection.source.size_bytes + sum(item.content.size_bytes for item in selection.prefabs)
        if max(actual_size, expected_size) > self._max_input_bytes:
            raise ConsumerRefusal(
                ConsumerRefusalReason.OWNER_REFUSED, "selected prefab inputs exceed local byte budget",
            )
        from python.scenario.compiler import ScenarioCompiler

        try:
            selected_product = ScenarioCompiler.compile_prebound_sources(
                source,
                source_selection=selection.source,
                prefabs={ref: (expected[ref].content, data) for ref, data in supplied.items()},
                max_import_occurrences=self._max_import_occurrences,
            )
        except (ValueError, TypeError, OverflowError, RecursionError) as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        if selected_product.source_selection != selection.source:
            raise RuntimeError("compiler reported incompatible selected source identity")
        compiled = selected_product.product
        if compiled.source_path != "<inline>" or compiled.dependencies:
            raise ConsumerRefusal(
                ConsumerRefusalReason.OWNER_REFUSED, "prebound compiler reported filesystem provenance",
            )
        occurrences = []
        for ordinal, binding in enumerate(selected_product.import_occurrences):
            source_ref = binding.target.key.local_id
            item = expected.get(source_ref)
            if (
                item is None or binding.target.content_pin != item.content.pin
                or binding.slot != "source"
                or binding.target.key.namespace != "scenario.prefab-source"
                or binding.target.kind != "prefab" or binding.target.owner_ref != source_ref
                or binding.consumer.namespace != "scenario.prefab-occurrence"
                or binding.consumer.local_id != str(ordinal)
            ):
                raise RuntimeError("compiler reported incompatible selected prefab binding")
            occurrences.append(item)
        if {item.file_ref for item in occurrences} != expected.keys():
            raise RuntimeError("compiler did not bind exactly the selected prefab set")
        product = _detach_compiled_product(compiled, self._max_product_bytes)
        return PreboundPrefabScenarioInspection(
            selection, tuple(occurrences), compiled.scenario_name, compiled.zone_count,
            compiled.entity_count, tuple(compiled.warnings), compiled.semantic_digest, product,
        )

    def close(self) -> None:
        """Release only this selected local source set."""
        self._bound = None
