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
- `consumer_sdk/`
  - Explicit consumer-side APIs over public contracts, with held/unsupported
    capabilities and independent source/wheel qualification scoped by actual
    evidence. See [Consumer SDK client boundary](consumer_sdk/README.md).
- `runtime_contracts/`
  - Stdlib Authority and RunReceipt semantic validation, named identity/framing,
    kind/domain/media/writer and immutable field declarations, generating checked-in
    schemas and native metadata. Explicit qualification adapters are separate from
    production admission; Experiment owns input-lock documents.
- `content/`
  - Platform blueprint, capability bundles, and unit loadout substrate helpers.
  - [Static presentation resource verification](content/presentation_resource.md)
    for explicitly selected visual assets and exact raw bytes.
- `mechanisms/`
  - Typed mechanism port contracts and closed reference-physics / air-perception / ground-effects graph authoring.
- `tasking_contracts/`
  - Neutral stdlib-first command, tasking, decision-runtime, and failure-domain protocol definitions shared across domains.
- `simulation/`
  - Neutral provider selection/protocols, `facade_batch`, Air/Joint scripted scenario lifecycle and replay. The RL owner `python.rl.runtime.simulation_provider` explicitly assembles `world_batch` and the RL-specific entry points.
  - [`simulation/composition/`](simulation/composition/) owns the pure stdlib Runtime
    manifest, request/catalog lock, profile, plan, evidence, package/provenance
    and producer; native code independently admits and executes the handoff.
    The [artifact graph CLI](../tools/maintenance/runtime_composition_artifacts.py)
    performs repository I/O, not domain admission.
- `scenario/`
  - Main implementation for packaged scenario compilation and runtime, maintained in the `compiler/` and `runtime/` subdomains (plus `environment_substrate/` and `force_package*`). The scenario runtime owns the diagnostic scripted-opponent fixture at `runtime/red_scripted_agent.py`; it is not a playable-policy admission.
- `rl/`
  - Main Python RL line, including `runtime/` (canonical `world_batch/vec_env.py` and `cooperative_world_batch_vec_env.py`), `policy_algo/`, `tasking/`, `planning/`, `profile/`, `ground/`, and `support/`.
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
