# Selected prebound prefab authoring inspection

[中文](consumer_prebound_authoring.zh.md)

This selected WP3/WP5 Consumer SDK slice extends the existing
[inline authoring inspection](consumer_authoring_resources.md) without changing
its contract. It qualifies the existing compiler's **top-level prefab import
input set**, not generic scenario dependencies, resource acquisition or live
World materialization.

| Family / reference / version | Mode | Actual EF owner |
| --- | --- | --- |
| `WORLD_AUTHORING` / `ef.scenario.prebound_prefab_compiled_inspection` / `1` | `EMBEDDED` | [ScenarioCompiler](../scenario/compiler/service.py) with exact prebound prefab source bytes |

The [portable contract](../../echelon_forge_sdk/contracts/consumer_authoring.py)
has no engine/provider dependency. `PreboundPrefabScenarioSelection` supplies
the independently selected raw source pin/size and a nonempty unique tuple of
`PrefabSourceSelection` values, each with a literal import reference and
independent raw-byte pin/size. These select exact bytes, not a path, resource
registry entry, rights grant, author identity or publisher proof.

## Actual compiler owner boundary

The maintained `ScenarioCompiler.compile_path` and `compile_data` historically
resolve top-level `imports[].file` via filesystem paths, validate each imported
prefab, and merge the existing `zones` and `entities` fields in authored
occurrence order. Their `ScenarioDependency` records observe timestamps and
group-file existence; they do not bind independently expected source bytes.
This legacy behavior and cache remain intact.

The new `compile_prebound_sources` ingress replaces only the *source of those
inputs* with a fixed trusted map of independently pinned immutable bytes. It
does not introduce a second merger or compiler. The actual owner:

1. Uses [prebound decoding](../scenario/compiler/prebound.py) to check each
   selected raw-file SHA-256 pin/size against the exact bytes decoded, rejecting
   malformed UTF-8/JSON, duplicate keys, and non-finite or invalid scalar text.
   Inline inspection reuses this same decoding boundary.
2. Checks actual owner shape and a positive count limit on import occurrences.
   Only a nonempty explicit top-level `imports` list is qualified, each record
   exactly `{"file": "literal/label.json"}`. Selected labels must be exact
   UTF-8 nonblank relative strings without empty, dot or dot-dot segments,
   backslashes, colon, NUL or surrounding whitespace. Labels are not mapped to
   paths, do not normalize, and do not permit aliases. Missing or unused
   selected references refuse. Groups (including an empty field) and nested
   prefab imports/groups refuse. Other prefab content continues to follow the
   existing compiler's interpretation (only the maintained prefab merge
   fields are consumed), not a new generic schema or asset loader.
3. Reuses the existing
   [prefab merger](../scenario/compiler/merge.py), source/occurrence
   declaration index and `register_bound` reference binding. For each actual
   authored occurrence the owner source declaration carries the actual
   checked content pin, and the reference binds against that exact expected
   pin. Repeated occurrences retain multiplicity and order rather than
   coalescing source references. No filesystem existence/read, timestamp,
   search directory, group expansion, callback loader or path cache occurs.
4. Runs the same owner product compilation path as legacy compilation,
   including maintained projection ingestion, shape/metadata/template
   compilation and the actual semantic digest. The owner returns
   `PreboundScenarioCompilation`, which contains the actual compiled
   product, verified source pin/size and bound references separately. The selected product carries
   no filesystem observations; this wrapped result is distinct from the
   legacy mtime-based dependency list and cannot justify a full source,
   asset, build or runtime dependency closure.

The existing compiler's semantic JSON digest remains the digest of its
actual merged semantic product, not the independent pin of the authored source,
each prefab, a graph manifest, a runtime layout closure, or a live WorldRef.

## Consumer adapter

In trusted serialized local assembly, use the existing
[embedded Host](consumer_host.md) with a fresh
`PreboundPrefabScenarioInspectionService` adapter factory for the exact
`PREBOUND_PREFAB_SCENARIO_INSPECTION` selector:

```python
from echelon_forge_sdk.contracts.consumer_authoring import PREBOUND_PREFAB_SCENARIO_INSPECTION
from python.simulation.consumer_authoring import PreboundPrefabScenarioInspectionService
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost

host = EmbeddedReadHost(bindings=(
    EmbeddedReadBinding(
        PREBOUND_PREFAB_SCENARIO_INSPECTION,
        lambda: PreboundPrefabScenarioInspectionService(
            selected_source_and_prefabs, source_bytes, explicitly_supplied_prefab_bytes,
            contract_ref=PREBOUND_PREFAB_SCENARIO_INSPECTION.contract_ref,
            contract_version=PREBOUND_PREFAB_SCENARIO_INSPECTION.contract_version,
            max_input_bytes=input_budget, max_product_bytes=product_budget,
            max_import_occurrences=occurrence_limit,
        ),
    ),
))
```

The independently selected reference set and the explicitly supplied immutable
byte map must match exactly, and the adapter copies the map at construction.
The positive assembly-defined *total input* byte limit covers independently
expected and actual source/prefab sizes; a separate positive output byte budget
limits returned semantic product bytes, and an import-occurrence limit bounds
repeated merging and supplied prefab count. These are not untrusted input
isolation, compiler CPU/memory limits or global quotas.

Each read of the selected service delegates the actual source admission and
compile to the owner. The detached `PreboundPrefabScenarioInspection` contains
the original independent source/prefab selections, verified actual owner-bound
occurrence order/pins, owner name/counts/warnings, semantic digest and canonical
compiled product bytes. It returns no native object, live World authority,
operation admission or materialization receipt. The adapter checks that the
owner's semantic digest matches the detached bytes, and every returned
occurrence belongs to the selected pin/reference set. Failure refuses with
no fallback (unexpected owner faults are observable). Close releases only
this local source selection; owner access must be externally serialized and
previously returned bytes remain immutable.

## Qualification and held scope

[test_prebound_prefab_consumer_authoring.py](../../tests/runtime/bindings/test_prebound_prefab_consumer_authoring.py)
uses real neutral empty-landscape and garden prefab bytes. It compares
the actual prebound owner's semantic product to a real legacy owner
`compile_path` using separately stored neutral files, verifies its cache and
mtime dependency occurrence behavior, then prohibits path and group calls
and tests actual selected compilation, independently pinned occurrence
order/multiplicity and exact consumer read. Tests cover wrong source/prefab
pins/sizes, missing and unused selections, unbound and aliased references,
malformed documents, unsupported nested dependencies, explicit byte/count
limits, immutable detached outputs, failed preflight isolation, same-family
exact route selection and close. The
[portable selection test](../../tests/architecture/runtime_contracts/test_consumer_prebound_authoring.py)
checks the exact passive value boundary.

This does **not** close W4/U3-W or U3-A, nor qualify general dependency
closure beyond the selected top-level prefab source set. Actual independent
resource discovery, resolution/acquisition, recursive and group imports,
asset/overlay/build closure, materialization of an admitted World/config,
World/entity/environment/GIS query, generation/planning, Dynamics/time
control, authorization/rights, publishing, storage/cache/distribution and
all other original WP3/WP5 acceptance requirements remain in the #636
target. Neither a compiler output nor a raw-byte pin confers authority.
