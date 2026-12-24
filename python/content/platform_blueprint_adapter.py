"""Bridge a resolved platform assembly into the maintained typed spawn DTO.

The bridge is deliberately content-side and opt-in.  It turns the already
validated platform blueprint plan into the plain ``ExpandedTypedPlatformRequest``
tree owned by the capability-bundle registry; ``bindings_adapter`` remains the
only module that knows how to construct ``ef_py`` objects.  Native materialization
and the existing ``DefaultUnitFactory`` remain authoritative.
"""

from __future__ import annotations

from typing import Any, Mapping

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import Declaration, DeclarationError, DeclarationIndex, DeclarationKey
from python.content.capability_bundles.registry import (
    ExpandedCapability,
    ExpandedCapabilityBundle,
    ExpandedResolvedSpawnPlan,
    ExpandedTypedPlatformRequest,
    SpawnPlacement,
)
from python.content.platform_blueprint import (
    _index_modules_by_ref,
    LegacyUnitProjection,
    NativePlatformDefinition,
    ModuleRecord,
    PlatformAssemblyError,
    PlatformBlueprint,
    ResolvedPlatformSpawnPlan,
    SCHEMA_VERSION,
    revalidate_resolved_platform_plan,
    validate_legacy_unit_projection,
    validate_native_platform_definition,
)
from python.content.capability_bundles.schema import (
    PLATFORM_CAPABILITY_FAMILY_VOCABULARY,
    PLATFORM_CAPABILITY_KEY_VOCABULARY,
    PlatformCapabilityKeyVocabulary,
)


_NATIVE_CAPABILITY_FAMILIES = frozenset(PLATFORM_CAPABILITY_FAMILY_VOCABULARY)


def _field(value: Any, name: str) -> Any:
    if isinstance(value, Mapping):
        return value.get(name)
    return getattr(value, name, None)


def _capability_identity(value: Any) -> tuple[Any, ...]:
    return (
        _field(value, "family"),
        _field(value, "capability_type"),
        _field(value, "implementation_ref"),
        _field(value, "required"),
        _field(value, "supported"),
    )


def _capability_key_entry(
    vocabulary: PlatformCapabilityKeyVocabulary, key: str, slot: str
) -> Any:
    entry = vocabulary._find_entry(key)
    if entry is None:
        raise PlatformAssemblyError(f"platform.native_capability_key_unknown:{slot}:{key}")
    if entry.native_family not in _NATIVE_CAPABILITY_FAMILIES:
        raise PlatformAssemblyError(
            f"platform.native_capability_family_unsupported:{slot}:{entry.native_family}"
        )
    return entry


def _declare_capability_id(
    index: DeclarationIndex, capability_id: str, owner_ref: str, ordinal: int,
) -> None:
    # The wire spelling is an opaque key. Slot and loadout occurrences share
    # one identity population but retain their owner-specific expansion order.
    try:
        index.register(Declaration(
            DeclarationKey("content.platform_expanded_capability", capability_id),
            "expanded_capability", owner_ref, ordinal,
        ))
    except DeclarationError:
        raise PlatformAssemblyError(f"platform.native_capability_id_duplicate:{capability_id}") from None


def validate_factory_resolved_capability_plan(
    expanded: ExpandedResolvedSpawnPlan,
    factory_plan: Any,
) -> None:
    """Compare content lowering with a plan already resolved by the factory.

    The factory remains authoritative. This function only checks the shared
    identity and capability projection that a typed request claims to carry.
    Source-kind and materialization-strategy labels may differ between the
    typed bridge and the factory's maintained projection.
    """

    if not _field(factory_plan, "source_type_name"):
        raise PlatformAssemblyError("platform.factory_plan_source_type_missing")
    if _field(factory_plan, "source_type_name") != expanded.source_type_name:
        raise PlatformAssemblyError("platform.factory_plan_source_type_name_mismatch")
    if _field(factory_plan, "admitted") is not True:
        raise PlatformAssemblyError("platform.factory_plan_not_admitted")
    factory_capabilities = _field(factory_plan, "resolved_capabilities")
    if not isinstance(factory_capabilities, (list, tuple)):
        raise PlatformAssemblyError("platform.factory_plan_capabilities_missing")
    expected_capabilities = tuple(
        sorted(_capability_identity(capability) for capability in expanded.resolved_capabilities)
    )
    actual_capabilities = tuple(sorted(_capability_identity(capability) for capability in factory_capabilities))
    if actual_capabilities != expected_capabilities:
        raise PlatformAssemblyError("platform.factory_plan_capability_semantics_mismatch")


def _evidence_refs(
    *,
    plan: ResolvedPlatformSpawnPlan,
    slot: str,
    module: ModuleRecord,
) -> tuple[str, ...]:
    refs = list(module.evidence_refs)
    refs.extend(
        (
            f"platform.blueprint:{plan.blueprint_ref}",
            f"platform.assembly:{plan.assembly_id}",
            f"platform.identity:{plan.identity_digest}",
            f"platform.module:{slot}:{module.module_id}@{module.version}",
            f"platform.module_digest:{slot}:{module.content_digest}",
        )
    )
    return tuple(dict.fromkeys(refs))


def _loadout_evidence_refs(
    *,
    plan: ResolvedPlatformSpawnPlan,
    hardpoint: str,
    module: ModuleRecord,
    quantity: int,
) -> tuple[str, ...]:
    refs = list(_evidence_refs(plan=plan, slot=hardpoint, module=module))
    refs.extend(
        (
            f"platform.hardpoint:{hardpoint}",
            f"platform.loadout_quantity:{hardpoint}:{quantity}",
        )
    )
    return tuple(dict.fromkeys(refs))


def to_expanded_typed_platform_request(
    *,
    plan: ResolvedPlatformSpawnPlan,
    blueprint: PlatformBlueprint,
    modules: Mapping[str, ModuleRecord],
    projection: LegacyUnitProjection | None = None,
    native_definition: NativePlatformDefinition | None = None,
    source_type_name: str,
    request_id: str,
    placement: SpawnPlacement,
    factory_plan: Any | None = None,
    capability_vocabulary: PlatformCapabilityKeyVocabulary = PLATFORM_CAPABILITY_KEY_VOCABULARY,
) -> ExpandedTypedPlatformRequest:
    """Project one resolved assembly into the maintained typed request shape.

    Reuse a sealed native definition imported once at authoring/startup. The
    projection argument is the explicit v1 legacy compatibility path. A plan
    that changes that definition must first use legacy lowering and loading;
    typed metadata alone cannot apply module or parameter changes. The caller
    must load this exact source snapshot through the existing native loader.
    These content declarations do not prove that a behavior model executes.
    """

    if not source_type_name.strip():
        raise PlatformAssemblyError("platform.native_source_type_name_required")
    if (projection is None) == (native_definition is None):
        raise PlatformAssemblyError("platform.native_definition_source_required")
    definition = native_definition.definition if native_definition is not None else projection.definition
    if definition.get("name") != source_type_name:
        raise PlatformAssemblyError("platform.native_source_definition_name_mismatch")
    if not request_id.strip():
        raise PlatformAssemblyError("platform.native_request_id_required")
    expected_blueprint_ref = f"{blueprint.blueprint_id}@{blueprint.version}"
    if plan.blueprint_ref != expected_blueprint_ref:
        raise PlatformAssemblyError("platform.blueprint_version_mismatch")
    if plan.schema_version != SCHEMA_VERSION:
        raise PlatformAssemblyError("platform.schema_version_mismatch")
    if plan.platform_family != blueprint.platform_family:
        raise PlatformAssemblyError("platform.platform_family_mismatch")

    expected_slots = dict(blueprint.slots)
    selected_slots = dict(plan.modules)
    if set(selected_slots) != set(expected_slots):
        raise PlatformAssemblyError("platform.native_slot_cardinality_mismatch")
    indexed_modules = _index_modules_by_ref(modules, include_conflicting_ref=True)
    # Quantity is a native bridge limit until #236, independent of resolver
    # validity. A mutated boolean must not compare equal to integer one.
    for hardpoint, _, quantity in plan.loadout:
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity != 1:
            raise PlatformAssemblyError(
                f"platform.native_loadout_quantity_unsupported:{hardpoint}:{quantity}"
            )
    resolution_digest = revalidate_resolved_platform_plan(plan, blueprint, indexed_modules)
    if native_definition is not None:
        definition_digest = validate_native_platform_definition(native_definition, resolution_digest)

    capabilities: list[ExpandedCapability] = []
    capability_index = DeclarationIndex()
    for slot, module_ref in plan.modules:
        module = indexed_modules.get(module_ref)
        if module is None:
            raise PlatformAssemblyError(f"platform.native_module_unknown:{slot}:{module_ref}")
        if not module.native_ref.strip() or not module.content_digest.strip():
            raise PlatformAssemblyError(f"platform.native_module_evidence_missing:{slot}:{module_ref}")

        for family in sorted(module.capabilities):
            vocabulary_entry = _capability_key_entry(capability_vocabulary, family, slot)
            capability_id = f"{plan.assembly_id}:{slot}:{vocabulary_entry.key}"
            _declare_capability_id(capability_index, capability_id, f"modules.{slot}", len(capabilities))
            capabilities.append(
                ExpandedCapability(
                    capability_id=capability_id,
                    family=vocabulary_entry.native_family,
                    capability_type=module.kind,
                    implementation_ref=module.native_ref,
                    evidence_refs=_evidence_refs(plan=plan, slot=slot, module=module),
                    required=family in blueprint.required_capabilities,
                    supported=True,
                )
            )

    for hardpoint, module_ref, quantity in plan.loadout:
        module = indexed_modules.get(module_ref)
        if module is None:
            raise PlatformAssemblyError(
                f"platform.native_loadout_module_unknown:{hardpoint}:{module_ref}"
            )
        if not module.native_ref.strip() or not module.content_digest.strip():
            raise PlatformAssemblyError(
                f"platform.native_loadout_module_evidence_missing:{hardpoint}:{module_ref}"
            )
        for family in sorted(module.capabilities):
            vocabulary_entry = _capability_key_entry(capability_vocabulary, family, hardpoint)
            capability_id = f"{plan.assembly_id}:loadout:{hardpoint}:{vocabulary_entry.key}"
            _declare_capability_id(capability_index, capability_id, f"loadout.{hardpoint}", len(capabilities))
            capabilities.append(
                ExpandedCapability(
                    capability_id=capability_id,
                    family=vocabulary_entry.native_family,
                    capability_type=module.kind,
                    implementation_ref=module.native_ref,
                    evidence_refs=_loadout_evidence_refs(
                        plan=plan,
                        hardpoint=hardpoint,
                        module=module,
                        quantity=quantity,
                    ),
                    required=family in blueprint.required_capabilities,
                    supported=True,
                )
            )

    if not capabilities:
        raise PlatformAssemblyError("platform.native_capabilities_required")

    if projection is not None:
        definition_digest = validate_legacy_unit_projection(plan, projection, modules=modules)
    request_digest = raw_sha256(
        f"{plan.identity_digest}:{definition_digest}:{capability_vocabulary.identity_digest}".encode(
            "utf-8"
        )
    )
    capabilities_tuple = tuple(capabilities)
    bundle_id = f"platform.bundle.{request_digest}"
    plan_id = f"platform.spawn.{request_digest}"
    plan_evidence = (
        f"platform.blueprint:{plan.blueprint_ref}",
        f"platform.assembly:{plan.assembly_id}",
        f"platform.identity:{plan.identity_digest}",
        *(
            f"platform.mechanism_binding:{binding.binding_id}:{binding.identity_digest}"
            for binding in plan.mechanism_bindings
        ),
        f"platform.definition:{source_type_name}:{definition_digest}",
        "platform.capability_vocabulary:"
        f"{capability_vocabulary.vocabulary_id}@{capability_vocabulary.version}:"
        f"{capability_vocabulary.identity_digest}",
    )
    bundle = ExpandedCapabilityBundle(
        bundle_id=bundle_id,
        source_type_name=source_type_name,
        capabilities=capabilities_tuple,
        template_evidence_ref=plan_evidence[0],
        evidence_refs=plan_evidence,
        type_name_projection_preserved=False,
        diagnostics_reason="platform_blueprint_to_typed_capability_bundle",
    )
    resolved_plan = ExpandedResolvedSpawnPlan(
        plan_id=plan_id,
        source_request_kind="typed_platform_request",
        source_type_name=source_type_name,
        capability_bundle_id=bundle_id,
        resolved_platform_definition_ref=f"{source_type_name}#{definition_digest}",
        materialization_strategy="resolved_spawn_plan_bridge",
        template_evidence_ref=plan_evidence[0],
        resolution_evidence_ref=plan_evidence[2],
        materialization_evidence_ref="RuntimeFacade.apply_world_setup.maintained_typed_setup",
        evidence_refs=plan_evidence,
        resolved_capabilities=capabilities_tuple,
        type_name_projection_preserved=False,
        admitted=True,
        diagnostics_reason="platform_blueprint_to_native_typed_spawn_plan",
        mechanism_bindings=tuple(binding.as_dict() for binding in plan.mechanism_bindings),
    )
    if factory_plan is not None:
        validate_factory_resolved_capability_plan(resolved_plan, factory_plan)
    return ExpandedTypedPlatformRequest(
        request_id=request_id,
        source_type_name=source_type_name,
        placement=placement,
        capability_bundle=bundle,
        resolved_spawn_plan=resolved_plan,
        facade_evidence_refs=(
            "BatchWorldSetupRequest.typed_platform_spawn_requests",
            "platform_blueprint.native_typed_plan_adapter",
        ),
        type_name_projection_preserved=False,
    )


__all__ = [
    "to_expanded_typed_platform_request",
    "validate_factory_resolved_capability_plan",
]
