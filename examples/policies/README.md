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
claim a resource-aware roster lookup. This remains a source/repository example,
not a new wheel resource-distribution promise. No automatic download, executable
checkpoint loader, model state restore, hot reload or new authorization service
is added. Each factory call constructs independent mutable controller state;
later source-file changes do not mutate an already loaded controller.
