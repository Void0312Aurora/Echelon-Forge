# External Policy checkpoint example

`air_basic_mission_linear.py` implements an untrained deterministic stand-in
using the existing `Policy.reset/decide/close` lifecycle. Its JSON file
contains coefficients, a version and declared observation order. The loader
accepts JSON data only; importing the module registers no policy and imports no
native runtime or ML framework. This is a qualification example with no flight
performance or production admission claim.

The example consumes the four raw basic mission fields in the order supplied
by `mission_observation_field_names("basic")`. The caller obtains the action
dimension from the existing Air action owner and bounds from the existing
`takeoff4` space. The loader rejects incompatible checkpoint versions, field
order, parameter shapes and nonfinite coefficients. It does not clip an
out-of-bounds action or load executable Python from the artifact.

The focused native proof in
`tests/architecture/composition/test_rfc_qualified_composition.py`:

1. Reads the JSON artifact and binds its exact byte digest through
   `PolicyCheckpoint` and `PolicyRuntimeBinding.from_checkpoint_artifact`.
2. Reads a maintained mission command from the native facade and projects it
   with `build_air_mission_vector`, using the mission packet owner's catalogue.
3. Runs the model through the existing `DecisionRuntimeAgent`; contract checks
   and the explicit qualification authorizer run before the Air action owner
   creates a `PilotAction`.
4. Submits that action to `RuntimeFacade.set_pilot_actions_batch`, advances six
   native steps and checks control, physical movement and a direct-action
   reference world. A native mission speed update from 220 to 110 changes the
   model and observed native throttle from 0.8 to 0.4.
5. Rejects tampered bytes, unsupported schema, wrong field order, nonfinite
   coefficients, closed mask, expired action and out-of-bounds output. Rejected
   operations leave the existing native world snapshots unchanged.

On Windows, after building `ef_py` in the selected local build directory:

```powershell
$env:CMO_BUILD_DIR='build-rfc-mainline'
python -m pytest -q tests/architecture/composition/test_rfc_qualified_composition.py -k external_checkpoint
```

Mask and expiry inputs in this proof belong to the qualification harness.
The proof does not establish a production authorization provider, trained
checkpoint quality, rich ObservationView migration or execution of the Air
training matrix. Existing registries, default profiles and native factory/runtime
authority remain unchanged.

## Maintained scripted execution artifact

`air_execution_scripted.v1.json` configures the existing maintained Air execution
model. The opt-in `python.rl.runtime.air_policy.create_air_execution_policy_agent`
selects the maintained Policy registration, verifies owner-pinned checkpoint identity
and bytes, and requires a live endpoint-owner authorizer before native action
projection. This artifact contains controller configuration, not trained weights.
See the Policy ADR's post-stack consumer section for native parity and timings.

The normal selection also consumes
`air_execution_scripted.checkpoint.v1.json` through the existing
`verify_checkpoint_resource` and `PolicyRuntimeBinding.from_checkpoint_resource`
contract. The Air owner release pins its descriptor independently from the
checkpoint body. Both immutable snapshots must match before the maintained model
factory loads controller configuration; reissuing metadata and body together at
the same name/version does not change that selection. A caller can supply an
identical descriptor snapshot from another permitted location, but not a new pin.

`legacy_body_only=True` explicitly selects the earlier body-pin-only path. It
does not need a descriptor file, and cannot be combined with a descriptor or
claim a resource-aware roster lookup. CMake/wheels install only the exact scripted
body and descriptor in the same root-relative `examples/policies` layout used by
the owning Python module; the linear qualification example is repository-only.
No automatic download, executable
checkpoint loader, model state restore, hot reload or new authorization service
is added. Each factory call constructs independent mutable controller state;
later source-file changes do not mutate an already loaded controller.

## Actual consumer inventory and remaining adoption

| Owner / selecting call point | Current consumption / evidence | Remaining implementation and acceptance |
| --- | --- | --- |
| `python.rl.runtime.air_policy.create_air_execution_policy_agent` | Explicit opt-in only; default `legacy_body_only=False` selects the release descriptor and caller-provided body, verifies both independent pins, then passes retained bytes through `PolicyRuntimeBinding.from_checkpoint_resource` to the registered controller. Missing descriptor fails before loading. | Installed resource layout is tested separately from native action parity. This is not the default Gym/SB3 path. |
| Same factory, explicit `legacy_body_only=True` | Existing raw body pin and admission; descriptor absent by design, conflict with an explicit descriptor rejects. | Compatibility obligation for callers selecting the old body contract; retire only when those callers migrate and native action/lifecycle parity holds. No descriptor-aware claim. |
| `gym_envs.leader_env_parts.scripted_exec.ScriptedExecutiveController` and `python.rl.control.wrappers` | Existing direct scripted-registry construction; no independently selected checkpoint descriptor. | Execution/Gym owners must supply real endpoint binding/authorization and the matching observation/action contract before adopting resource construction. Gate native reset/decision/submission parity, release rejection and independent lifetimes; do not pass a synthetic all-allow authorizer. |
| `python.rl.policy_checkpoint.load_sb3_policy`, ordinary `python.rl.runtime.simulation_provider.load_execution_policy`, `train.py` test/resume | **Retained-byte adoption:** exact ZIP and required launch-sidecar snapshots feed compatibility inspection, historical override, each framework attempt and loaded model/optimizer/replay-manifest validation. Optional `SB3CheckpointSelection` independently pins each consumed member; the provider delegates to this same owner rather than reopening paths in its own loader. | Existing unpinned trusted local-artifact callers remain supported, not relabeled release-selected. Pinning a sidecar requires the actual launch config; launch selection requires both pins. Test/resume use the same loader; `init_from` parameter import and best-EMA re-export remain distinct paths. No new executable trust, endpoint authorization, model-quality or full training-state continuation claim. |
| Live Policy / scheduler / Joint private state | A normal factory call still means fresh construction. The separate `python.rl.runtime.air_continuation` owner captures/restores the exact scripted model, cadence/clocks/decision index and detached held output into an independently resource-admitted fresh binding epoch. | Current endpoint authorization is supplied again, never captured. Joint inbox/grant/native catalog closure and coordinated cross-owner publication remain open. Built-in native-branch composition is a bounded parity fixture, not external database transfer. A body pin alone is not private-state closure. |

These are open UA1/UA3/UA6/UA7 and AG6/AG7 owner obligations under #549/#564,
not completed work inferred from this consumer. Distribution of the selected
two JSON files does not distribute or admit trained weights, sidecars or the
repository-only qualification model. Replacement is explicit fresh construction;
already loaded controllers retain the bytes/configuration they consumed.

### Trusted trained SB3 resources

The SB3 owner reuses `RawFileSnapshot` and `ContentPin`; it does not impose the
scripted Air JSON descriptor on a ZIP/sidecar pair. A trusted release caller may
pass `resource_selection=SB3CheckpointSelection(model_pin, sidecar_pin)` to
`load_sb3_policy`, or to `load_execution_policy` together with `expected_config`
for a launch-decision model. Expected pins come from the caller's independent
release selection, not from the candidate ZIP or an adjacent file. A model-only
selection does not discover/adopt a sidecar. Unpinned launch loads selected by
`expected_config` still require their existing sidecar and owner compatibility.

Each selected file is read once. The loader retains the ZIP and required
sidecar, snapshots the expected config, and hands fresh in-memory streams of the
same ZIP to the existing framework loader (including an explicitly applicable
algorithm fallback). The existing historical policy-class override inspects the
same ZIP. Launch contract/config/migration checks run before loading, and actual
state-dict/optimizer/replay manifests are checked before returning the model.
The launch sidecar identifies both its own schema and the checkpoint schema.
The policy's effective contributors must match the declared owner, even when a
constructor default activates another contributor. The loader reapplies recorded
AdaptiveKLPPO HMoE progress before prediction. Old or plain PPO ZIPs lacking
that record keep the constructor gate; model-only imports do not infer one.
Neither check reopens the candidate path. The pair is not an atomic filesystem
transaction: independent pins select a particular pair, and unpinned legacy
loads depend on owner compatibility/manifests, not release identity.

This remains trusted executable deserialization in the existing process. A hash
does not establish publisher trust, rights, Policy admission or action permission.
No automatic download, new package member, remote store or default pin discovery
is added. Replacement requires a new construction/explicit selection; already
loaded weights/optimizer objects stay independent of later source replacement.
SB3's maintained loader may restore its own optimizer and saved counters, but
does not restore a native World, live grants, environment episode, callback,
scheduler or complete training replay/RNG closure.

`test_sb3_checkpoint_resources.py` exercises the real owner with inert framework
witnesses in the light authoring lane. The explicit RL-equipped Linux release step separately
trains tiny local PPO/AdaptiveKLPPO models, reloads the real ZIP/sidecar, continues
an update, exercises `train.py` test/resume, and runs a loaded policy through the
actual native WorldBatch environment. The standalone installed
`sb3_policy_install_probe.py` requires RL extras and creates its own local model;
no trained weights are checked in, added to the wheel, or redistributed.
