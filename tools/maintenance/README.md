# Maintenance README

`tools/maintenance/` provides repository-local environment bootstrap helpers and schema/contract generators.

## Maintained Helpers

- **[cmo_env.sh](cmo_env.sh)** — Linux/macOS `.venv`, `CMO_BUILD_DIR`, and `PYTHONPATH` setup (`validate`, `validate-rl`, `summary`, `python`).
- **[cmo_env.ps1](cmo_env.ps1)** — Windows/PowerShell `.venv`, `CMO_BUILD_DIR`, and `ef_py*.pyd` setup (`validate`, `validate-rl`, `summary`, `python`).
- **[cmo_env_validate_rl.py](cmo_env_validate_rl.py)** — Shared RL stack import probe (`ef_py`, `gymnasium`, `stable_baselines3`, `torch`).
- **[isolate_repro_workspace.sh](isolate_repro_workspace.sh)** — Moves selected experiment/dataset directories aside for minimal repro runs.
- **[dto_schema/](dto_schema/)** & **[experiment_matrix/](experiment_matrix/)** — C++ DTO schema parser/freshness helpers and experiment matrix generators.
- [`runtime_composition_artifacts.py`](runtime_composition_artifacts.py) — Single
  dependency-ordered Runtime composition artifact graph and explicit stdlib
  producer CLI. Semantic owners are
  [`python/simulation/composition/`](../../python/simulation/composition/) and
  [`python/runtime_contracts/`](../../python/runtime_contracts/); the CLI owns
  repository reads, output publication and exact freshness checks.
- [`world_resource_bundle.py`](world_resource_bundle.py) — Build an explicit local
  World selection or inspect its verified static indexes without rebuilding.
  See the [request, reuse and publication contract](../../docs/systems/environment/world_resource_bundles.md).
- [`runtime_identity_artifacts.py`](runtime_identity_artifacts.py) — Maintained P3-B repository-local
  detached v1 identity pair producer, checker and byte-identical staged
  republication; not a live runtime identity publisher.
  See the [local identity handoff](../../python/runtime_contracts/README.md#selected-immutable-detached-handoff).
- `generate_runtime_authority_vectors.py`, `generate_launch_decision_fixtures.py`
  — Independent test vector / fixture generation, not alternative production
  admission or a second Runtime artifact graph.
- [`room_temperature_report.py`](room_temperature_report.py) — Read-only
  inspection of ordinary recorded room temperatures; see the
  [recording and readout contract](../../python/mechanisms/room_temperature_readout.md).
- [`room_temperature_recording.py`](room_temperature_recording.py) — Save,
  recover, copy and compare explicitly pinned ordinary recordings; the
  report can consume the independently verified saved pair.
- [`policy_checkpoint_resource.py`](policy_checkpoint_resource.py) — Default read-only
  inspection and optional staged copy of explicitly pinned metadata and opaque bytes;
  see the [static handoff contract](../../python/tasking_contracts/policy_checkpoint_resource.md).

## Local publication and replacement

The [staged publisher](artifact_publication.py) snapshots one selection of
named byte strings. It checks each write count and compares the complete
staged set with the selected bytes before installing any output. A short
write, different content or trailing bytes stop installation. A failed
replacement attempts to restore the original files; an incomplete rollback
reports the recovery directory. A cleanup error **after** installation is
reported separately: inspect the installed files before retrying. Serialize
writers and readers during replacement. This is not crash recovery or an
atomic view of an existing directory for concurrent readers.

`produce` may refresh its own ten files in an existing directory. Keep them
separate from the selected package descriptor, profile definition and bundle,
overlays, bundle members and executing producer source inventory. The CLI
checks the actual selected files, including relocated inputs and hard links,
even if bytes currently match. Sharing a parent directory is fine; unrelated
files are preserved. The same file separation applies to detached identity
pairs and room definition products. `generate` remains the explicit in-place
graph writer. Recording copies and `--verified-out` still need new destinations.
These local publications neither replace a live instance nor establish rights
to distribute the results; the [release gate](../../docs/specifications/engineering/release_and_dependency_policy.md#third-party-and-asset-gate) applies separately.

## Room-only static definition identity artifacts

The existing reference identity generator has a separate, explicit maintenance
path for the ordinary room-temperature definition. It does not generate the
combined native header or execute a graph in this mode.

```sh
python -S -B -m tools.maintenance.generate_reference_physics --room-artifact-dir /tmp/room-definition
python -S -B -m tools.maintenance.generate_reference_physics --room-artifact-dir /tmp/room-definition --check
```

Publication prints the receipt's raw SHA-256. Retain that digest independently.
For a historical read, add `--room-receipt-sha256 <digest>` to `--check` (with
optional `--check-room-header`) or `--room-header-out`. `read_pinned_room_artifact`
checks the fixed source inventory, canonical receipt, format, graph identity and
product bytes without compiling or opening receipt-supplied paths. It does not
prove current-source reproduction, trust or distribution rights. Unpinned
`--check` still performs the current-source check below. Neither replaces native
admission.

The first command compiles the existing repository-owned `room_temperature_graph`
definition to its existing exact identity JSON, then publishes
`room-temperature.graph.json` and `room-temperature.graph.receipt.json` together
using the maintained artifact publisher. The receipt's versioned local format
(`ef.room-temperature-definition-artifact.v1`) records a fixed definition key,
owner, graph identity, compatibility, exact product digest/byte count, and the
explicit authoring/compiler source-file inventory. Source pins are whole raw
files, not a reserialized graph or a claimed independent source-data format.
The `--check` reader selects both files and all expected keys/versions itself,
recompiles the current definition without using the published files as inputs,
and refuses obsolete source inventory, incompatible metadata, and changed or
missing product bytes. It never rewrites an artifact during checking.

The checked immutable room product can also be handed directly to the existing
header maintenance owner. The two further commands are:

```sh
python -S -B -m tools.maintenance.generate_reference_physics --room-artifact-dir /tmp/room-definition --check --check-room-header
python -S -B -m tools.maintenance.generate_reference_physics --room-artifact-dir /tmp/room-definition --room-header-out /tmp/room-identity.inc
```

Both independently verify the selected receipt/product first, then consume the
same returned immutable JSON body, selected identity and digest using the
existing generated-header literal formatter. No product reread or second graph
compilation occurs after verification. They compare the exact room constants
(id, digest, JSON) at the existing checked-in header's generated position,
rejecting missing, misplaced or duplicated room declarations and nonuniform
line endings. The first is a read-only room-block check; the second writes only
that rendered three-constant block to a **new** review-fragment file. Under the
existing serialized-writer maintenance rule it refuses an existing destination
then uses the same staged artifact publisher and synchronous-I/O rollback. A successful fragment is byte-identical to the
current header's room block, including its LF/CRLF convention; the checked-in
header and all other definitions stay untouched. Neither qualifies the rest of
the header, emits a new combined header, or establishes native import/admission.
The original combined header generation and full `--check` remain separate.

For the existing explicitly selected native reference room owner, a caller may
also pass the detached product into the already-maintained typed spawn plan:
`read_verified_room_artifact(path).to_native_artifact(ef_py)` constructs the
optional `MechanismBindingDescriptor.compiled_definition_artifact` DTO. This
copies the original immutable bytes, exact definition selection, pin and format;
it does not import `ef_py`, issue a spawn, or confer admission. The existing
`DefaultUnitFactory::admit_spawn_plan` preflight independently expects the room
key/version, compiled-definition kind, owner, media/format/profile and the fixed
native room digest, then checks byte equality and the existing closed native
package contract against the supplied bytes. Rejected supplied artifacts never
fall back to the embedded graph. The legacy no-artifact path and its binding
identity are unchanged. Only a maintained typed setup plan accepts the optional
DTO; legacy type-name projection and content-face identity mappings explicitly
refuse it instead of dropping it. Other definitions and the default profile do
not admit this handoff; it is neither an external distribution format nor an
interpreter or replacement for a native owner.

The source inventory measures the named repository source files at maintenance
time; it is not a full dependency/environment lock or an attestation of the
executing interpreter, signature, native import/admission, or runtime validity.
Use the commands from a stable checkout with serialized writes. This bounded
maintenance product does not replace the existing combined-header workflow or
publish a runtime definition format.

## Runtime Composition Artifacts

Run from the repository root:

```sh
python -S -B -m tools.maintenance.runtime_composition_artifacts generate
python -S -B -m tools.maintenance.runtime_composition_artifacts check
python -S -B -m tools.maintenance.runtime_composition_artifacts produce \
  --package python/simulation/composition/packages/default-compatibility.package.json \
  --out /tmp/runtime-handoff
```

`generate` refreshes the ordered repository graph (including Engine metadata,
schemas, fixtures, generated headers and raw pins), and `check` verifies exact
bytes and compiles the actual package handoff. `produce` reads the explicitly
selected descriptor, dependencies and raw artifact pins, then publishes the
validated ten-file interchange to the specified output directory. Optional
`--resource-root` and `--repo-root` select input roots; use confined paths.
It requires no site dependencies, Node, npm, or native build. Native code still
independently admits the handoff. The read-only check is suitable for CI;
`generate` is the maintained graph writer. Independent JS and native
qualification remain separate tests, not production producer/admission paths.

## Quick Usage

### Linux / macOS

```bash
source tools/maintenance/cmo_env.sh
cmo_env_validate
cmo_python -m pytest -q tests/runtime/core/test_env_config.py
```

### Windows (PowerShell)

```powershell
$env:CMO_BUILD_DIR = "D:\workshop\Research\Echelon-Forge\build-local-win"
.\tools\maintenance\cmo_env.ps1 validate
.\tools\maintenance\cmo_env.ps1 python -m pytest -q tests\runtime\core\test_env_config.py
```

See the [Testing & CI Guide](../../docs/guides/engineering/testing_and_ci.md) for complete build and CI instructions.
