# `python/` Layer Responsibilities

`python/` is not a miscellaneous scripts directory. It is the Python support layer above the C++ runtime. It owns scenario compilation and realization, training callbacks, RL runtime adaptation, world model support, and testing runtime helpers.

The maintained dependency relationships are schematic, with arrows pointing from consumers to dependencies:

```text
python/rl/runtime (explicit world_batch provider assembly)
  -> python/simulation (neutral provider registry)
  -> gym_envs (base Gym wrappers and helpers)
python/simulation/facade_batch (no RL required)
  -> ef_py + python/scenario/{compiler,runtime}
```

The native runtime remains authoritative. Training/evaluation chooses `backend_id="world_batch"` explicitly; the no-RL scenario provider defaults to `facade_batch`.

## Allowed

- Python runtime support modules reused by training entry points.
- Scenario compilation, world layout realization, and mission observation dimension conventions.
- RL runtime, vec-env, policy algo, and tasking glue.
- Training callbacks, benchmark helpers, and contract runner support.
- Pure Python components related to world models and offline datasets.

## Domain Posture

- Air/execution remains the most mature Python runtime path.
- Cooperative/common is the main integration line for shared runtime, tasking, and policy orchestration.
- Active execution training/eval parity is centered on runtime-facade/world-batch adapters; the former raw `UniversalEnv` compatibility shell has been retired.
- Naval support is present in scoped tasking/profile/runtime paths, including N4 stationing and contact-evidence plumbing, but should not be read as a complete maritime simulation layer.
- Ground includes `python/rl/ground/` native probes and Gym adapters for bounded infantry movement, terrain effects, and weapon/damage evidence. This does not admit a production Ground `WorldBatch` training runtime, general sensing, or a full land-combat capability.

## Forbidden

- Dropping one-off manual diagnostics scripts directly into the `python/` root.
- Re-implementing environment responsibilities already maintained by `gym_envs/` at the `python/` root.
- Adding new flat single-file entry points for legacy compatibility instead of placing code in an existing subdomain.
- Putting long-lived C++ binding logic here; that belongs in `src/interfaces/python/`.

## Subdirectory Conventions

- `architecture/`
  - Architecture classification declarations (`information_layer.py`, `consumer_classification.py`) shared by architecture verification.
- `composition/`
  - Dependency-terminal, stdlib-only snapshots, declaration metadata/owner
    ordinals, exact-reference binding, finite dependency ordering, two fixed
    overlay copy profiles, existing-only paths and named canonical identity
    byte mechanics. Domain admission, callable storage, profile selection and execution stay with
    their owners; existing mutable host registries share only private key mechanics.
- `runtime_contracts/`
  - Stdlib Authority and RunReceipt semantic validation, named identity/framing,
    kind/domain/media/writer and immutable field declarations, generating checked-in
    schemas and native metadata. Explicit qualification adapters are separate from
    production admission; Experiment owns input-lock documents.
- `content/`
  - Platform blueprint, capability bundles, and unit loadout substrate helpers.
  - `unit_loadout` remains an offline authored-file query. Executing scripted Air
    demos select stations through their own `RuntimeFacade.resolve_default_loadout_station`,
    which reads the native factory's normalized definition, not an ambient JSON root.
  - [Static presentation resource verification](content/presentation_resource.md)
    for explicitly selected visual assets and exact raw bytes.
- `mechanisms/`
  - Typed mechanism port contracts and closed reference-physics / air-perception / ground-effects graph authoring.
- `tasking_contracts/`
  - [Decision scheduler](tasking_contracts/common/decision_runtime.py) reports
    `clock_s` and `observation_version` for the current poll. `decision_clock_s`
    and `decision_observation_version` identify the last decision producing the
    action. Holds preserve both; another decision at the same clock advances
    `decision_index`. Supported Air/Joint handoffs retain this pair. A Joint
    intent must match it; the receiver still authorizes at its current clock.
    Legacy caches without an origin require a reset or a new decision, not a
    fabricated history using the current poll's label.
  - Air execution reports distinguish the decision, pre-step and completed-step
    clocks. A role may explicitly select the numeric `decision_clock_s` field;
    Policy projections never expose the raw version labels or ungranted fields.
    Report age still uses the completed observation, not the decision clock.
    Neither timestamp grants action validity or command authority.
  - To require actual delivery, select `delivery_owner=runtime` when granting
    information rights. Reads require the original `admit_delivered_report`
    admission from that live receiver, its actual World clock and current rights.
    A copy or sibling receipt cannot substitute. Omit the option for the separate
    trusted-history path.
  - `AirAgencyTaskRuntime` admits reports emitted by the selected execution or
    original reports on retained historical sequences. Rebuilding fields or
    resending another execution's report cannot prove local execution. Information
    grants may bound `max_observation_age_s` and `minimum_confidence`. Admission
    and reads test observation time and asserted confidence, not sensor accuracy.
  - Neutral stdlib-first command, tasking, decision-runtime, and failure-domain protocol definitions shared across domains.
  - The [Joint Agency owner](tasking_contracts/joint/agency_lifecycle.py) keeps
    assignment epochs, current scoped rights and explicit depth-bounded command
    delegation. `has_command_authority` is independent of endpoint readiness;
    `authorize_command` also checks endpoint readiness. Only the scripted
    `commands` relation is acyclic; support and routes grant no rights. The
    Agency inbox rejects competing live sources rather than using arrival order.
    Queue/inbox and native router callbacks cannot substitute reissued grants.
    History keeps withdrawn sequence numbers, not grants. Other traffic needs
    fresh receiver admission. Already accepted domain tasks have their own lifetime. A pending
    appointment requires the actual local succession grant. Report publishers
    specify `source_position=` as well as the position-local assignment epoch.
    For [Air report Policy inputs](tasking_contracts/joint/air_report_observation.py),
    issue a grant with `view=air_report_view(role_id, fields)`. Omitting `view`
    retains host whole-report access only. Each Policy read checks the current
    role, view version and full requested field set, including derived counts.
  - The [Joint director Policy adapter](tasking_contracts/joint/policy.py) optionally
    binds the existing built-in director through ordinary Policy admission. It
    admits no domain observation fields and validates the exact typed intent
    before a current owner callback. The original route/consume gates remain;
    selected continuation re-admits a fresh binding/epoch/current callback and
     held output, not active grants. Its explicit resource binding can admit a
     non-built-in model under the same coordination contract; an independently
     selected model-state adapter captures detached history and restores a fresh
     receiver after resource/pin/current-right checks. There is no inferred codec.
- `simulation/`
  - Neutral provider selection/protocols, `facade_batch`, Air/Joint scripted scenario lifecycle and replay. The RL owner `python.rl.runtime.simulation_provider` explicitly assembles `world_batch` and the RL-specific entry points.
  - The [Joint host-link adapter](simulation/joint/host_link.py) explicitly binds
    native entity positions to declared direct transport availability. It reuses
    Agency assignment epochs and the CommandLink owner's exclusive exact-edge
    writer/batch cancellation. Replacement explicitly releases the old reservation;
    history restores values, not writers. It owns no Agency rights, local sensing,
     general routing, derived route cache or second native clock. The existing
     CommandLink can select fixed simple relay paths over these declared hops;
     native hop loss cancels affected end-to-end traffic without route discovery,
     per-hop packet state, fallback or new command/information rights.
   - The [Air accepted-task adapter](simulation/joint/air_tasking.py) requires
     current finite positive native host health before task admission, execution
     and completed-report issue. Loss within a native step terminates that adapter
     without publishing completion. Native deletion does not change Agency
      assignment/grants or perform succession; issued historical reports retain
      their provenance.
      Its explicit execution handoff prepares independent private controllers and
      schedulers on the same native World/assignments, retains accepted tasks and
      ordering/deadlines, re-admits through a compatible independent Agency receiver,
       then retires the original executor. It restores no grants or old report epoch;
       successor acceptance and cross-World checkpoints are separate operations.
       [Navigation history](simulation/joint/air_task_replay.py) can rejoin a
       host-replayed single World, or explicitly capture a native World with
       `include_world=True` for `restore` without a replay prefix. The latter
       maps controlled slots to local ids, verifies native settings and resources
       before and after receiver admission, and requires a compatible independent
       Agency owner. An explicit `command_link` adds its
       [queue and inbox](../docs/domains/joint/standards/command_link_and_reporting_baseline.md#continuing-the-navigation-queue-and-inbox)
       to either mode. Select matching topology with `link_options`, not a live link.
       The host closes the executor, backend and any restored link separately.
       A restored backend continues the episode without retaining a reset recipe.
  - [`simulation/composition/`](simulation/composition/) owns the pure stdlib Runtime
    manifest, request/catalog lock, profile, plan, evidence, package/provenance
    and producer; native code independently admits and executes the handoff.
    The [artifact graph CLI](../tools/maintenance/runtime_composition_artifacts.py)
    performs repository I/O, not domain admission.
- `scenario/`
  - Main implementation for packaged scenario compilation and runtime, maintained in the `compiler/` and `runtime/` subdomains (plus `environment_substrate/` and `force_package*`). The scenario runtime owns the diagnostic scripted-opponent fixture at `runtime/red_scripted_agent.py`; it is not a playable-policy admission.
  - [World resource bundles](../docs/systems/environment/world_resource_bundles.md) retain Environment/prefab products, an optional exact native unit-catalog closure and the selected frozen metric terrain closure. The compiled Scenario passes retained bytes to the explicitly admitting facade provider; native Content/Environment remain the sole domain interpreters/publishers. Nonadmitting targets fail before dropping a selection; terrain frame conflicts and rotation are not inferred away.
- `rl/`
  - Main Python RL line, including `runtime/` (canonical `world_batch/vec_env.py` and `cooperative_world_batch_vec_env.py`), `policy_algo/`, `tasking/`, `planning/`, `profile/`, `ground/`, and `support/`.
  - The [Air input owner](rl/runtime/air_input.py) optionally wraps the existing
    `read_input` callback with detached input-returned receipts or a strict
    independent replay cursor. Selected admitted field bytes and known scheduler /
    Policy facts fence replay; returned candidates still pass current binding and
    native admission. History/cursor lifetime is host-owned, separate from reset;
    this is not authenticated identity, restored grants or a World checkpoint.
- `training/`
  - Support for the main `train.py` entry point, including CLI, bootstrap, experiment directories, input lock, curriculum, and runtime orchestration.
- `experiment/`
  - Experiment definition contracts, matrices, resolved input lock, and report envelopes.
  - Runtime-candidate session/adapter contracts retain explicit owner seams;
    they do not supply a native execution backend. The historical
    `ef_runtime_candidate_py` extension is not a maintained build or wheel
    capability. `native_pilot_comparison` is an explicitly unsupported,
    external-artifact-only diagnostic, not a maintained runtime entry point.
    See the [test-selection policy](../docs/guides/engineering/testing_and_ci.md#external-native-candidate-specifications).
- `testing/`
  - Testing runtime support (`suite_manifest.py`, `naval/csg_s2_acceptance.py`), plus the main contract runner implementation under `contracts/`.
- `world_model/`
  - World model support such as Dreamer, replay, features, and networks.
- `models/`
  - Python-side model components, currently mainly training helpers such as feature extractors.

## Current Entry Points for Reading

- [scenario/compiler/](scenario/compiler)
- [scenario/runtime/](scenario/runtime)
- [simulation/__init__.py](simulation/__init__.py)
- [tasking_contracts/__init__.py](tasking_contracts/__init__.py)
- [rl/__init__.py](rl/__init__.py)
- [testing/contracts/](testing/contracts)
- [runtime_bootstrap.py](runtime_bootstrap.py)
- [world_model/dreamer.py](world_model/dreamer.py)
- [models/transformer.py](models/transformer.py)

## Current File Locations

- Root
  - [angles.py](angles.py)
    - Canonical dependency-free scalar angle/heading/bearing helpers.
  - [artifact_paths.py](artifact_paths.py)
    - Artifact path resolution and contract/eval path normalization.
  - [coercion.py](coercion.py)
    - Canonical dependency-free scalar coercion helpers.
  - [env_config.py](env_config.py)
    - Entry point for resolving training configs into environment settings and deterministic no-randomization overrides.
  - [composition/values.py](composition/values.py)
    - Shared JSON validation/snapshots and Tasking metadata container traversal;
      opaque leaves remain owner values, not universally deep-copied payloads.
  - [mission_obs_taxonomy.py](mission_obs_taxonomy.py)
    - Mission observation dimensions, field indices, and mode enums.
  - [runtime_bootstrap.py](runtime_bootstrap.py)
    - Canonical `ef_py` build discovery and `sys.path` import bootstrap.
  - [training_callbacks.py](training_callbacks.py)
    - SB3 training diagnostics, curriculum, and training-time statistics callbacks.
- `scenario/`
  - `compiler/`
    - Main implementation for scenario JSON compilation, prefab merging, and preprocessing of routes, objectives, and layouts.
  - `runtime/`
    - Main implementation for realizing compiled scenarios into kernel/world-batch state, randomization, CSG replay capture/verification, and roster mapping.
  - `environment_substrate/`
    - Terrain/environment substrate ingestion and projection helpers.
- `rl/`
  - `control/`
    - Scripted takeoff, landing, and stable-flight controllers and wrappers.
  - `tasking/`
    - Leader/tasking bridge, air/naval/ground adapters, and common-core profile glue.
  - `runtime/`
    - Single-world, canonical `world_batch/vec_env.py`, leader-window, cooperative runtime, and vec-env adapters.
    - `air_joint_continuation.py` composes existing native branch, release-pinned
      admitted Air and scripted Joint checkpoints for two selected aircraft in
      one World. It checks scheduler and delivery progress before stepping or
      capturing, separates endpoint votes from held outputs and compares the
      receiver's re-exported execution state. See the [selected profile](../docs/decisions/policy_observation_action_contract_adr.md#selected-native--air--joint-continuation)
      for current authority and limits on model and task transfer.
  - `policy_algo/`
    - PPO adaptive KL, custom rollout buffers, policies, and HMoE routing.
  - `planning/`
    - Planning helpers such as coarse route propagation.
  - `profile/`
    - Default values and inference for common plus air, naval, and ground profiles; ground remains bootstrap-level.
  - `support/`
    - Benchmarking, nonfinite probes, and SB3 vec-env compatibility support.
- `testing/`
  - `suite_manifest.py`
    - Shared pytest and contract suite manifest loading and path resolution.
  - `contracts/`
    - Main JSON contract runner implementation, organized into submodules such as `loader_command_chain`, `route_generator`, and `unit`.
  - `naval/`
    - Integrated CSG-S2 acceptance helpers.
- `training/`
  - `cli.py`, `bootstrap.py`, `deps.py`, `action_bias.py`, `vec_env_factory.py`, `curriculum.py`, `input_lock.py`, `cooperative_policy_dispatch.py`
    - Entry-side orchestration and bootstrap support for `train.py`. See [training/README.md](training/README.md).
- `world_model/`
  - `dreamer.py`, `networks.py`, `features.py`, `replay.py`, `utils.py`
    - World model training, networks, features, and dataset support.
- `models/`
  - `transformer.py`
    - Reusable Transformer feature extractor and observation preprocessing for training.

## Troubleshooting Guide

If you are looking into:

- "Why does this training config map to these observation/action/environment settings?"
  - Start with [env_config.py](env_config.py)
- "Why was this scenario compiled into this route/objective/roster?"
  - Start with `python/scenario/compiler/`
- "How does the batch runtime apply a compiled scenario to the kernel?"
  - Start with `python/scenario/runtime/`
- "Where does the leader/tasking/HMoE training logic live?"
  - Start with `python/rl/tasking/` and `python/rl/policy_algo/`
- "Why does `train.py` enter this run directory, auto-resume, or set torch threads this way?"
  - Start with `python/training/`
- "Where do the training logs, regressions, and termination stats come from?"
  - Start with [training_callbacks.py](training_callbacks.py)
- "Why can't the contract runner or eval resolve an artifact?"
  - Start with [artifact_paths.py](artifact_paths.py) and `python/testing/contracts/`

## Migration Notes

- `python/rl/` has already been consolidated by subdomain. New RL logic should go into the appropriate package instead of restoring a flat file layout.
- `python/scenario/compiler/` and `python/scenario/runtime/` are the current main implementation entry points. The former `python/scenario/diagnostics/` setup wrapper has been removed; maintained runtime paths should import `python/scenario/runtime/` directly.
- `python/testing/contracts/` is the main contract runner implementation entry point.
- If `world_model/` or `testing/` grows further, prefer splitting them into additional subpackages inside their own directories instead of falling back to root-level compatibility files.
