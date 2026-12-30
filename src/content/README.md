# `src/content` Boundary

`content/` stores content schemas, unit definitions, and loaders. It describes "what units and static configurations exist" and does not own runtime behavior.

The content surface is multi-domain aware. It can describe air, naval, and early
ground-aware unit definitions, including `UnitType::Ground` and capability
evidence consumed by typed platform setup. Any ground tasking/native-schema
references should remain bootstrap evidence, not a claim that `src/content`
owns a maintained C++ ground command/tasking subdomain or full ground runtime.

## Allowed

- Unit definition types.
- Loaders for JSON or other content formats.
- Static content validation and transformation.
- Naval platform/stores/weapon-system definitions and ground-aware type/capability metadata.

## Prohibited

- Simulation step, mission episode, reward, or termination logic.
- Python binding.
- Training configuration governance.
- Direct management of ECS world lifecycle.
- Runtime behavior for ground movement, sensing, terrain control, fires, or damage.

## Dependency Direction

`core/engine` and `models/core` may consume `content/`. `content/` does not depend on `core/engine`, `runtime/facade`, or `interfaces/python`.

The selected unit-catalog owner consumes the independent Kernel byte/hash,
structural JSON, declaration binding and finite dependency helpers. Only those
explicit ingress implementation edges are admitted; domain interpretation stays
in the existing unit-definition mapper, not Kernel or a second resolver.

## Selected native unit catalogs

[Catalog admission](../../docs/systems/content/unit_catalog_admission.md) adds an
explicit `echelon_forge.unit_catalog.v1` consumer beside legacy file/directory
loading. An independently selected raw manifest pin fixes the ordered inventory
of raw-pinned unit-definition and optional vulnerability-evidence members.
There is no directory discovery, last-file-wins rule, ambient built-in reference
fallback, Research promotion or network acquisition on this path. Required typed
definition/evidence references close before issuing the immutable snapshot.
