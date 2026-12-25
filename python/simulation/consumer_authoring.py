"""Selected inline and explicitly prebound authoring inspection through the ScenarioCompiler."""

from __future__ import annotations

from collections import Counter
import math
from typing import Mapping, TYPE_CHECKING

from echelon_forge_sdk.composition.byte_facts import matches_raw_bytes
from echelon_forge_sdk.composition.identity import encode_codepoint_finite_json_bytes
from echelon_forge_sdk.contracts.consumer_authoring import (
    INLINE_SCENARIO_INSPECTION,
    PREBOUND_PREFAB_SCENARIO_INSPECTION,
    STATIC_SCENARIO_MATERIALIZATION_V2,
    STATIC_SCENARIO_MATERIALIZATION_V3,
    InlineScenarioInspection,
    InlineScenarioSelection,
    PreboundPrefabScenarioInspection,
    PreboundPrefabScenarioSelection,
    StaticScenarioEnvironmentSettings,
    StaticScenarioFrameAnchor,
    StaticScenarioGeometryEvidence,
    StaticScenarioMaritimeSettings,
    StaticScenarioMaterializationEvidence,
    StaticScenarioMaterializationSelection,
    StaticScenarioWorldEvidence,
    StaticScenarioZoneEvidence,
)
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason


if TYPE_CHECKING:
    import ef_py
    from python.scenario.compiler import CompiledScenario


def _detach_compiled_product(compiled: CompiledScenario, max_product_bytes: int) -> bytes:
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
        _, inspection = self._compile()
        return inspection

    def _compile(self) -> tuple[CompiledScenario, InlineScenarioInspection]:
        """Keep the actual private compiler owner object for trusted setup."""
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
        return compiled, InlineScenarioInspection(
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
        _, inspection = self._compile()
        return inspection

    def _compile(self) -> tuple[CompiledScenario, PreboundPrefabScenarioInspection]:
        """Share the real pinned compiler ingress and provenance with trusted setup."""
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
        return compiled, PreboundPrefabScenarioInspection(
            selection, tuple(occurrences), compiled.scenario_name, compiled.zone_count,
            compiled.entity_count, tuple(compiled.warnings), compiled.semantic_digest, product,
        )

    def close(self) -> None:
        """Release only this selected local source set."""
        self._bound = None



def _require_static_world_profile(
    compiled: CompiledScenario, *, selection: StaticScenarioMaterializationSelection,
) -> float:
    """Admission for this explicit static landscape slice, not a second compiler.

    Other authored settings are not implicitly materialized or certified by
    this route. The existing compiler owns data types, geometry, normalization,
    layout and runtime metadata; this limits which owner-compiled features may
    be used under this profile.
    """
    product = compiled.instantiate()
    template = compiled.runtime_metadata.layout_template
    environment = product.get("environment", {})
    allowed_environment = {"time_step", "terrain_type", "zones"}
    if selection.contract_version in (
        STATIC_SCENARIO_MATERIALIZATION_V2.contract_version,
        STATIC_SCENARIO_MATERIALIZATION_V3.contract_version,
    ):
        allowed_environment.add("geodetic_anchor")
    if selection.contract_version == STATIC_SCENARIO_MATERIALIZATION_V3.contract_version:
        allowed_environment.update(("wind", "illumination", "maritime"))
        for name, allowed in (
            ("wind", {"speed_mps", "dir_from_deg", "shear_mps_per_km"}),
            ("illumination", {"sun_azimuth_deg", "sun_elevation_deg"}),
            ("maritime", {"sea_state", "wave_heading_deg", "wave_period_s"}),
        ):
            if name in environment and (
                not isinstance(environment[name], dict) or set(environment[name]) - allowed
            ):
                raise ConsumerRefusal(
                    ConsumerRefusalReason.OWNER_REFUSED,
                    f"unsupported selected static {name} configuration",
                )
    if (
        set(product) - {"scenario_name", "environment", "entities"}
        or set(environment) - allowed_environment
        or product.get("entities", []) != []
        or template.spawns
        or template.env_randomization
        or template.time_step_s is None
        or template.terrain_type != "flat"
        or any(set(zone) - {"name", "surface", "x", "y", "width", "length", "heading"}
               for zone in environment.get("zones", []))
    ):
        raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "unsupported selected static landscape profile")
    # The maintained compiler intentionally coerces some zone scalar inputs
    # (e.g. numeric strings). Validate the actual normalized layout at this
    # stricter materialization profile boundary; neither raw JSON pinning nor
    # the separate Native World payload digest validates zone geometry.
    if any(
        not all(math.isfinite(value) for value in (zone.x, zone.y, zone.width, zone.length, zone.heading))
        or zone.width <= 0 or zone.length <= 0
        for zone in template.zones
    ):
        raise ConsumerRefusal(
            ConsumerRefusalReason.OWNER_REFUSED, "selected static zone geometry must be finite with positive dimensions",
        )
    return float(template.time_step_s)


def _require_static_ambient_settings(
    compiled: CompiledScenario, *, selection: StaticScenarioMaterializationSelection,
) -> None:
    """Admit only already-canonical compiler settings; never emulate owner normalization."""
    if selection.contract_version != STATIC_SCENARIO_MATERIALIZATION_V3.contract_version:
        return
    template = compiled.runtime_metadata.layout_template
    if template.wind_ref_alt_m != 0.0:
        raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "unsupported selected wind origin")
    try:
        configured = StaticScenarioEnvironmentSettings(
            template.wind_speed_mps, template.wind_dir_from_deg, template.wind_shear_mps_per_km,
            template.sun_azimuth_deg, template.sun_elevation_deg,
            StaticScenarioMaritimeSettings(
                template.sea_state, template.wave_heading_deg, template.wave_period_s,
            ) if template.maritime_configured else None,
        )
    except (TypeError, ValueError) as error:
        raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
    if configured != selection.expected_environment:
        raise ConsumerRefusal(
            ConsumerRefusalReason.OWNER_REFUSED, "independent ambient environment settings selection mismatch",
        )


def _read_static_ambient_settings(
    readout: ef_py.WorldGeometryReadout,
) -> StaticScenarioEnvironmentSettings:
    """Project stored settings returned by the same exact provider read as geometry."""
    if readout.thermocline_configured or (
        not readout.maritime_configured
        and (readout.sea_state, readout.wave_heading_deg, readout.wave_period_s) != (0.0, 0.0, 8.0)
    ):
        raise RuntimeError("actual materialized World contains unselected maritime settings")
    try:
        return StaticScenarioEnvironmentSettings(
            readout.wind_speed_mps, readout.wind_dir_from_deg, readout.wind_shear_mps_per_km,
            readout.sun_azimuth_deg, readout.sun_elevation_deg,
            StaticScenarioMaritimeSettings(
                readout.sea_state, readout.wave_heading_deg, readout.wave_period_s,
            ) if readout.maritime_configured else None,
        )
    except (TypeError, ValueError) as error:
        raise RuntimeError("actual materialized World contains noncanonical ambient settings") from error


def materialize_selected_static_scenario(
    authoring: InlineScenarioInspectionService | PreboundPrefabScenarioInspectionService, *,
    selection: StaticScenarioMaterializationSelection,
) -> tuple[ef_py.RuntimeFacade, StaticScenarioMaterializationEvidence]:
    """EF-only trusted fresh materializer using the actual selected compiler product.

    No consumer-supplied Native owner, mutable compiler product, database path
    or callback is accepted. Create a fresh maintained owner only after source,
    independent product and supported-profile checks. Return it solely to EF
    assembly, alongside detached evidence suitable for a Consumer read. No
    partially initialized owner is returned on failure. Keep the Native owner
    alive in trusted assembly when live Worlds are needed. This is not a Host
    operation, concurrent lease, execution receipt or arbitrary setup grant.
    """
    if type(authoring) not in (InlineScenarioInspectionService, PreboundPrefabScenarioInspectionService):
        raise TypeError("expected actual trusted selected authoring adapter")
    if type(selection) is not StaticScenarioMaterializationSelection:
        raise TypeError("expected exact static World materialization selection")
    compiled, inspection = authoring._compile()
    if inspection.selection != selection.authoring or not selection.expected_product.matches(inspection.compiled_bytes):
        raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "independent authoring or compiler product pin mismatch")
    expected_time_step = _require_static_world_profile(compiled, selection=selection)
    expected_anchor = StaticScenarioFrameAnchor(*compiled.runtime_metadata.layout_template.geodetic_anchor)
    if selection.expected_anchor is not None and selection.expected_anchor != expected_anchor:
        raise ConsumerRefusal(
            ConsumerRefusalReason.OWNER_REFUSED, "independent local-frame anchor selection mismatch",
        )
    _require_static_ambient_settings(compiled, selection=selection)
    # Compare the independently pinned compiler's normalized authored geometry
    # against the actual provider, not the forwarded setup request or the
    # legacy World-payload digest (which excludes scenario settings).
    def zone_evidence(zone) -> StaticScenarioZoneEvidence:
        return StaticScenarioZoneEvidence(
            zone.name, zone.x, zone.y, zone.width, zone.length, zone.heading, zone.surface_type,
        )

    expected_zones = Counter(zone_evidence(zone) for zone in compiled.runtime_metadata.layout_template.zones)

    # Optional existing Native and NumPy materialization path; inspection itself
    # remains usable without them. Never materialize from consumer-reserialized
    # detached JSON or discard the actual compiler's runtime metadata.
    import ef_py
    from python.scenario.runtime import load_compiled_scenario_for_setup_target
    from python.simulation.native_identity_projection import project_native_world_ref

    native = ef_py.RuntimeFacade(len(selection.seeds))
    initial = tuple(native.runtime_world_ref(index) for index in range(len(selection.seeds)))
    applied = load_compiled_scenario_for_setup_target(native, compiled, seeds=selection.seeds)
    if (
        len(applied) != len(selection.seeds) or native.world_count() != len(selection.seeds)
        or not native.batch_failure_status().healthy
        or any(native.runtime_world_ref_is_current(ref) for ref in initial)
    ):
        raise RuntimeError("actual Native materialization did not recreate the exact healthy World set")
    facts = []
    for index, (seed, world) in enumerate(zip(selection.seeds, applied, strict=True)):
        if world.layout.seed != seed or world.entities or world.agent_id is not None or world.active_roster:
            raise RuntimeError("actual static setup result violated the selected geometry-only profile")
        current = native.runtime_world_ref(index)
        configured = native.world_time_step(index)
        snapshot = native.native_snapshot_facts(index)
        if (
            not current.well_formed() or current == initial[index]
            or current.world_slot != index or not native.runtime_world_ref_is_current(current)
            or configured != expected_time_step or snapshot.episode_seed != seed
            or not native.batch_failure_status().healthy
        ):
            raise RuntimeError("actual materialized World identity, seed or cadence mismatch")
        readout = native.read_world_geometry(current)
        native_zones = readout.zones
        zones = tuple(zone_evidence(zone) for zone in native_zones)
        frame_anchor = StaticScenarioFrameAnchor(*readout.frame_anchor)
        if (not readout.flat_terrain or any(zone.world_index != index for zone in native_zones)
                or Counter(zones) != expected_zones):
            raise RuntimeError("actual materialized World geometry does not match selected compiler product")
        if frame_anchor != expected_anchor:
            raise RuntimeError("actual materialized World local-frame anchor does not match selected compiler product")
        actual_environment = None
        if selection.contract_version == STATIC_SCENARIO_MATERIALIZATION_V3.contract_version:
            actual_environment = _read_static_ambient_settings(readout)
            if actual_environment != selection.expected_environment:
                raise RuntimeError("actual materialized World ambient settings do not match selected compiler product")
        identity, _ = project_native_world_ref(current)
        facts.append(StaticScenarioWorldEvidence(
            identity, snapshot.episode_seed, configured, snapshot.state_digest,
            StaticScenarioGeometryEvidence(readout.flat_terrain, zones, frame_anchor),
            actual_environment,
        ))
    return native, StaticScenarioMaterializationEvidence(selection, inspection, tuple(facts))
