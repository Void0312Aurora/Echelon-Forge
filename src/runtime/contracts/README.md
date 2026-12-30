# Runtime Contracts Boundaries

`src/runtime/contracts` stores repository-internal maintained DTOs plus
explicitly identified compatibility DTOs shared between `runtime/facade` and
lower-level runtime owners. Types here may be referenced by the facade, engine,
Python bindings, and tests, but they must not own world state, ECS registries,
or system scheduling logic. P3-A makes the bare `WorldEntityRef` identity
predecessor transitional; it does not downgrade the lifecycle of unrelated
command, tasking, composition, policy, or evidence contracts in this directory.

The P3-A public identity family instead lives under
`include/echelon_forge/runtime_contracts/` and is owned by the independent
`ef_runtime_contracts` target. Those `v1` value contracts separate stable host
identity from published incarnation and carry every enclosing generation. They
remain same-build/in-process types: their native bytes are not a wire/storage
format. A separate non-installed passive artifact adapter in
`identity_artifacts/` implements the maintained P3-B detached v1 canonical
projection and reader with the existing Kernel JSON and hash owners. Its only
consumers are the standalone maintainer checker and focused qualification target.
The dependency-free public DTO target additionally admits the actual native
facade owner (both maintained static and shared backend build routes), which
publishes and validates supported host/incarnation/world values, ordinary-room
entity values, and one selected single-world ordinary-room episode with its
latest successfully completed request/result; see
[native owner identity](../facade/README.md#native-public-owner-identity-p4).
P4 admits caller-serialized operation-scoped actual-owner checks only. A value
or detached artifact does not confer access to runtime truth, currentness or
an active lease. Actual owner admission for retained/concurrent access and
other episode/request/result lifetimes remains separate; other production
consumers and the install/SDK graph are not admitted by the DTO target.

The contract surface is multi-domain/common-first. `world_batch_contracts.h`
currently carries typed platform setup, terrain/wind/zones, maintained
mission-command and tasking batch contracts with shared, air, and naval slices.
`engagement_contracts.h` carries track/contact evidence, launch requests/events,
munition lifecycle, effects, damage, and diagnostics trace DTOs used by the N4
pre-fire/contact plus bounded engagement-evidence path. Ground support here is
setup/evidence-aware only; no full ground movement, sensing, fires, damage, or
runtime contract is maintained yet.

`simulation_composition_contract.h` and the generated
`composition/simulation_composition_manifest.v1.schema.json` plus
`composition/resolved_simulation_composition.v1.schema.json` define the
host-neutral composition value contract. They name versions, scopes, services,
provider/system contributions, backend requests, evidence policy, and stable
validation errors. They do not construct providers, own scope resources, parse
host producer objects, or register Flecs systems. The executable schema source and
canonical fixtures live in
[`python/simulation/composition/manifest.py`](../../../python/simulation/composition/manifest.py) and
`tests/architecture/composition/fixtures/`. The Runtime artifact graph CLI
[`runtime_composition_artifacts.py`](../../../tools/maintenance/runtime_composition_artifacts.py)
coordinates generation and exact-byte freshness checks.

Read-only native composition implementations live under `composition/` in the
`ef_runtime_composition_contracts` target: closed DTO ingestion, factory-independent
value validation, Runtime-owned canonical configuration/identity, projection and
evidence. Actual kernel declarations and explicit binding supply uniqueness and
reference/required-slot mechanics; owner code maps diagnostic vocabulary and
selects dependency edges. The target consumes
the kernel core and optional structural JSON reader (private backend), never
the lifecycle adapter, engine or provider publisher. Authority directly consumes
these read-only contracts. This is distinct from the public identity-only
`ef_runtime_contracts` target above. Runtime factory/session adaptation belongs
in `runtime/composition`, not this directory.

Authority retains independent semantic admission in `authority/`. Its five-kind
domain/media/writer/required-field table and both JSON Schemas are generated from
[`python/runtime_contracts/authority_specifications.py`](../../../python/runtime_contracts/authority_specifications.py).
The actual native validator consumes this table and the optional Kernel integer
UTF-16 writer, rejecting decoded duplicate names and recursively unsafe integers
before hashing Authority bytes. The existing native integer-token admission still
rejects fractions, exponent tokens and negative zero. Outer closed plans and their
owner inputs retain the separate sorted-UTF8 v1 identity and direct Runtime v1
int64/ASCII rules; no implicit profile switch or new authority is selected.
Manifest, configuration, projection, Authority and closed-plan documents are all
parsed through [`json_ingress.h`](json_ingress.h) with one nesting budget and one
byte budget, because admission traverses them recursively and keeps them in memory;
deeper or larger input returns each owner's ordinary input error. A stricter owner
rule, such as depth 64 for request configuration, still applies within it.
Production Authority validation is separate from explicit test qualification.
Its Python semantic owner is [authority.py](../../../python/runtime_contracts/authority.py);
qualification adaptations cannot be called by production admission.

Native closed-plan consumers use `resolved_manifest_from_execution_plan_json`
when they need both admission and the resolved manifest. It performs the complete
validator once and returns a kernel `Result<std::string>` with the same failure
code/detail, extracting only after every check succeeds. It introduces no
validation cache or unchecked extraction path; standalone validation remains
available to callers that do not need the manifest. Direct native Runtime v1
manifest admission remains separate.

## Allowed

[ChildOfPartitionReadout](child_of_partition_readout.h) is an internal C++-only
immutable relation projection for the actual native top-level SimObject subtree
owner. It shares [StateSourceReference](state_source_reference.h) vocabulary with
the room Entity and elevation Field readouts, not the public identity ABI.
Its copied sorted index owns no ECS state and grants no hierarchy-write rights;
only the native owner can revalidate it. It is neither a mutation journal nor a
persistent transfer format; see the [facade contract](../facade/README.md#native-childof-root-partition-c-only).

[TerrainResourceWriter](environment/terrain_resource_writer.h) is a different,
internal native setup authority issued only by the actual kernel. It is not
constructed from a `StateSourceReference` or a successful read. The native setup
owner explicitly selects an exclusive current Field publication; only the
existing Environment owner can publish the selected exact terrain resource.
Copies share one short-lived authority and never retain the World/provider.
See [scoped terrain setup publication](../../core/engine/README.md#scoped-terrain-setup-publication)
for conflict, lifetime, outcome and compatibility boundaries. It is not part of
the installed public identity ABI, a persistent grant format or a generic ACL.

- Lightweight references such as `WorldEntityRef`.
- DTOs for batch setup, commands, tasking, and episode-step requests.
- Request/result types composed only of value types, component DTOs, and mission runtime DTOs.
- Engagement/tasking evidence DTOs that remain pure contracts and do not execute domain logic.
- Host-neutral composition manifests, stable service keys, and pure validation/result values.

## Forbidden

- `SimulationKernel`, `WorldBatchRuntime`, or other owner classes.
- Flecs system registration, step scheduling, or GPU helper implementations.
- Python/nanobind binding logic.
- Pulling in `core/engine/*` just for include convenience.
- Expanding ground-specific runtime semantics before a maintained ground owner and schema exist.
- Provider construction, lifecycle effects, service locator state, or composition-time Flecs registration.

## Generated detail layout

Generated X-macro lists under `src/runtime/contracts/detail/` are grouped by contract domain:
`damage`, `engagement`, `kill_chain`, `learning`, `platform`, `scenario`, and
`tasking`. The public identity field lists under
`include/echelon_forge/runtime_contracts/detail/` are generated from the
`runtime_contracts` schema package. Keep new generated lists in the matching
contract directory and update the corresponding declarative source in
`tools/maintenance/dto_schema/schemas/<domain>/`; the schema and output domains
need not have the same name. Do not add flat `.inc` files directly to `detail/`.

## Migration Notes

New engine-independent host/world/entity/episode/request/result identity types
belong in the versioned public target and its existing schema family. Existing
maintained contracts keep their current lifecycle unless a later reviewed
P3/P5 decision explicitly names their successor and adapter/retirement gates.
When adding domain-specific fields, prefer `common` plus explicit domain slices
over widening shared contracts with air-, naval-, or ground-only semantics.

## Passive identity artifact adapter (P3-B)

The non-installed `ef_runtime_identity_artifacts` target owns the native
mapping and byte reader for the eight public identity value shapes, paired
with the Runtime Python contract owner and repository maintenance publisher.
The supported format is `ef.runtime-identity-projection.v1` and
`raw-file-sha256.v1` over the exact complete canonical artifact bytes.
It preserves closed v1 fields and full uint64 decimal text, and rejects
other versions/profiles rather than selecting a new format from input.
The maintained owner, file-pair compatibility and refusal contract is
specified in [public identity projection](../../../python/runtime_contracts/README.md#public-identity-projection-p3-b-maintained-detached-v1-contract).

The passive adapter also projects independently pinned bare JSON integer-token
source values through the same shape visitor. The native maintenance tool
emits canonical ASCII bytes; the existing Python staged publisher can consume
and independently validate that output. Kernel JSON construction remains
private to the adapter; only neutral Kernel/DTO requirements are public.
This does not change runtime identity meaning or the public DTO target.

The existing detached maintainer reader now has an explicit
`IdentityArtifactSelection` (kind, projection schema version and Kernel
`ContentPin`) and `VerifiedIdentityArtifact` owning the exact selected bytes
and passive value. `read_verified_runtime_identity_artifact` refuses other
profiles/versions or inconsistent pin, shape or canonical bytes. The same
standalone checker offers `read-pair`, sending the owned exact body to stdout
without rereading or reserialization. A selected `project-source` overload
checks version and source-pin profile before authoring. The existing Python
maintenance publisher can consume the independently checked body unchanged;
see [selected immutable detached handoff](../../../python/runtime_contracts/README.md#selected-immutable-detached-handoff).
The approved publication scope is the repository-local maintenance pair
only. The actual native facade use of public identity DTOs does not consume
this adapter and does not require live-produced artifact publication. The
artifact route supplies no P4 validity, live authority, facade/engine artifact
cutover, installed ABI/wire/storage support or cross-release compatibility
guarantee.

### Exact-evaluation applicability

`admit_fidelity_profile_request` checks a CPU baseline and comparison budget only.
`P0-P10 semantic lifecycle`, `observation_packet` and `diagnostics_trace` constrain
event/snapshot identity, the observation envelope and numerical payload, and
structured ancestry respectively. Unknown, duplicate or out-of-scope evidence
fails. Neither prose nor `validation_gate` proves model validity. The live
`RuntimeFacade.admit_fidelity_request` also requires a healthy batch, realized
certified Worlds, matching backend and the selected profile's committed export
stage. It does not switch models, grant observation rights or select rendering detail.
