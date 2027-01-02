# `python/training/` Layer Responsibilities

`python/training/` holds the bootstrap and orchestration support for the main training entry point.

Its positioning is not to replace the algorithm, policy, or vec-env logic in `python/rl/`, but rather to centralize responsibilities in the top-level script that are strongly related to "entry coordination", such as:

- CLI argument table and default values
- Training configuration and scenario path validation
- Experiment directory, resume / init-from directory conventions
- Seed and PyTorch runtime bootstrap
- Unified runtime summary print before training starts

## Entry Points and Reusable Owners

- [train.py](../../train.py) owns CLI execution; its argument table is in [cli.py](cli.py). Reusable entry helpers belong to the modules below, not imports from the top-level script.
- [world_model_train.py](../../world_model_train.py) is already a thin CLI delegating to [_world_model_train_impl/cli.py](../../_world_model_train_impl/cli.py). That private package owns command orchestration; reusable world-model algorithms, networks, and replay live in [python/world_model/](../world_model/).

## Implemented Training Surfaces

- `agent_layer="execution"` is the single-policy air/execution path. The maintained production setup uses `runtime.world_batch_vec_env=true` and `python.rl.runtime.world_batch.vec_env.WorldBatchVecEnv`; raw `UniversalEnv` / SB3 vec-env compatibility is no longer accepted through maintained training config.
- `agent_layer="cooperative_execution"` is the cooperative/common integration line. It builds `python.rl.runtime.cooperative_world_batch_vec_env.CooperativeWorldBatchVecEnv`, supports the maintained multi-timescale wrapper, and is the active cooperative training surface.
- `agent_layer="leader"` builds `python.rl.runtime.leader_env.LeaderTrainingEnv` for leader-layer policy work. The single-process batched leader inference path is still opt-in experimental; normal multi-process vectorization is the default.
- Naval N4 train configs may declare `naval_entry`; bootstrap validates the declared scenario/contract paths and requires `action_mode="naval_station3"` plus `mission_obs_mode="naval_screen_station_v1"`. This is a scoped pre-fire/tasking/contact gate, not a learned naval weapon-outcome acceptance.
- Ground currently has tasking/profile/schema bootstrap only. There is no maintained full ground runtime or active ground RL training entry here.

## Helper Owners

- [cli.py](cli.py)
  - `argparse` definitions reused by `train.py`.
- [bootstrap.py](bootstrap.py)
  - Path validation, configuration loading, experiment directory preparation, lock file, seed / torch runtime initialization.
- [deps.py](deps.py)
  - Lazy loader for the heavyweight SB3/torch/policy/vec-env imports used by the training entry, plus `get_policy_kwargs`.
- [action_bias.py](action_bias.py)
  - Safe action-head bias initialization (`apply_safe_action_bias`, `apply_leader_action_bias`, `infer_full_action_safe_defaults`) and HMoE shared-head bootstrap (`maybe_initialize_hmoe_from_shared`). Callers should import these helpers directly from `python.training.action_bias` rather than `train.py`.
- [vec_env_factory.py](vec_env_factory.py)
  - Vec-env backend selection (`resolve_vec_env_spec`) and per-agent-layer vec-env construction/runtime-summary printing for `train.py`.
- [curriculum.py](curriculum.py) owns initial curriculum admission; [input_lock.py](input_lock.py) checks opted-in frozen experiment inputs before runtime construction.

## Selecting a training scenario

For `execution`, `cooperative_execution` or `leader`, set
`runtime.production_evidence.resolved_input_lock_path` to the canonical
[Experiment projection](../../docs/architecture/standards/resolved_experiment_input_lock_adr.md#training-invocation-preflight),
not the native payload. The older `runtime.resolved_input_lock_path` works as
an alternative. Supply exactly one nonempty path or omit both keys. An empty
path, malformed evidence object or duplicate declaration stops construction.
The leader factory uses WorldBatch by default. Explicitly disabling
`runtime.execution_world_batch_runtime` is an error: the raw fallback was retired.

[World resource consumption](../../docs/systems/environment/world_resource_bundles.md)
also applies to execution and cooperative execution training. A selected catalog
conflicts with an explicit `database_path`. Individual resets re-admit retained
terrain and optional metadata only to that World. See the [lock and reset tests](../../tests/training/test_training_input_lock.py).

The lock counts worlds, not policy slots. Both WorldBatch factories pass the
admitted compilation to the environment. Each slot resets from that selection.
For new policies, the full and hybrid action heads use the compiled mission
code and the first agent's nominal altitude and speed, including agents from
imports or World products. This shared prior precedes episode randomization;
it is neither per-slot state nor a second read of the scene. Standalone path
calls to `infer_full_action_safe_defaults` still inspect just the root file.

### Locked leader workers

Keep `leader_env.execution_train_config` and `execution_model_path` in the
training config. Add the following pins to **`input_lock.dependencies.leader_execution`**
alongside the compiler's scenario dependencies when building the projection.
Each pin has `profile` equal to `raw-file-sha256.v1` and `digest` equal to
64 lowercase hexadecimal digits. Use the trusted producer's selection, not
a digest computed from an unverified replacement at load time.

| Member | Required exactly when |
| --- | --- |
| `config_pin` | An execution training config file is selected. Otherwise use the built-in defaults. |
| `model_pin` | The backend is `frozen_model`. Use the ZIP pin returned by `prepare_sb3_checkpoint`. |
| `sidecar_pin` | That frozen model's execution config activates the launch-decision contract. Use the corresponding sidecar pin. |

For `frozen_model`, a `receipt_pin` in the same raw-pin format may **replace**
`model_pin` and `sidecar_pin` together, never supplement them. A selected
execution config still needs `config_pin`. The parent verifies the receipt
and its members, then hands the detached receipt to the workers. Both the
individual and batched predictors verify their own ZIP and sidecar against
those facts. This selects the frozen executor, not the outer learner.

Omit the dependency if no files are selected. Missing or unused pins fail
admission. The parent decodes one verified config and checks the checkpoint
files before starting workers. Workers receive that config and the compiled
scenario, not a second lookup by path. Each actual model loader, including
batched inference, verifies its own retained bytes. Reset does not refresh the
selection; start a new invocation to select a replacement. Pins do not confer
permission to deserialize a model or restore a training session.

## Cooperative test and evaluation models

[Route dispatch](cooperative_policy_dispatch.py) resolves `cooperative_execution.policy_models`
for both `train.py --test_only` and [cooperative evaluation](../../tools/eval/policy_execution_eval.py).
Use a mapping from route names to paths or objects, or a list of objects with `route`.
Each object has one `model_path` (`path` is the legacy alias). Paths are absolute or
relative to the configuration directory. Spell former working-directory or repository
fallbacks explicitly. Evaluation records the selected ZIP locator without searching again.
Routes and a shared `--model`, resume (including automatic resume) or `--init_from`
are mutually exclusive. Synchronized multi-policy training remains unsupported.

Path-only routes are trusted local model-only loads, not pinned releases. For a launch
route, supply `expected_config` as the original effective producer configuration,
including its migration metadata when present. The dispatch file is not that configuration.
A launch-enabled outer config requires a launch config for each route. For independent
byte selection, add `model_pin` and, for launch, `sidecar_pin`, each an object with
`profile` equal to `raw-file-sha256.v1` and the selected lowercase hex `digest`.
The coordinator validates the declarations first; the existing SB3 owner verifies and
loads each pair separately. There is no cross-route filesystem transaction. The path-only
projection raises for enriched declarations rather than losing their checks.

## Boundary

Stage-0 curriculum overrides are admitted before the initial environment reset.
Missing override fields are optional; authored dictionaries (including an empty
randomization dictionary that clears overrides) must apply successfully. Invalid
values, unsupported methods and partial application abort startup and close the
environment and experiment lock. Successful admission is recorded in the run's
`curriculum_stage0.json`; it records settings accepted by the environment setters,
not a claim that a subsequent episode has already executed those settings.

- This is the place for training entry argument parsing, experiment directory management, runtime bootstrap, and entry-side orchestration (dependency loading, action-bias initialization, vec-env construction wiring).
- Algorithm, policy, and vec-env *implementations* stay in `python/rl/`; this package only selects, constructs, and summarizes them for the entry. Do not duplicate those implementations here.
- `train.py` enforces the fail-closed `runtime.world_batch_vec_env=true` check for maintained execution configs.

## Checkpoint publication and selection

Periodic, best-EMA, final and interrupted saves write the ZIP and any required launch-decision sidecar.
Nonfinite aborts retain a diagnostic receipt that cannot be selected for resume. Producers that need an
explicit handoff can request `<model>.checkpoint.json` via `prepare_sb3_checkpoint(..., save_kind=...)`.
Existing receipts still require an independent pin; ordinary saves neither discover nor trust stale receipts.

Obtain the digest independently from the trusted producer. Supply
`--checkpoint_receipt_sha256 <64 lowercase hex digits>` alongside `train.py`
`--resume_path`, `--init_from` or `--test_only`, or with the single selected
model in `evaluate.py` or `tools/eval/policy_execution_eval.py`. For multiple
models set `receipt_sha256` on each `policy_models` route instead of raw member
pins or a shared-model option. Launch routes still need their own `expected_config`.
No mismatch falls back. `auto` selects the recorded algorithm without trying
another one. Diagnostic abort receipts cannot be loaded. Omitting this option
keeps the existing trusted path behavior, never trusting an adjacent receipt by
discovery. Replacing a save requires selecting its new digest; an already loaded
model survives file replacement or removal.

For periodic, best-EMA, final, interrupted and nonfinite-probe saves, the
[SB3 owner](../rl/policy_checkpoint.py) prepares the ZIP in memory, checks
the required PPO members and archive integrity, and prepares a matching v1
sidecar when the launch surface is active. Budget memory for one serialized
ZIP in addition to the model. The [training entry](../../train.py) uses the
[staged publisher](../../tools/maintenance/README.md#local-publication-and-replacement)
under the experiment lock. Preparation failure leaves the destination alone;
synchronous installation errors trigger rollback. Inspect the reported recovery
directory if restoration fails. Serialize access: this is not a crash-atomic
pair or a concurrent-reader guarantee. Model-only saves leave unrelated files,
including any adjacent sidecar, untouched.

Best-EMA selection starts empty on each `learn`, including resume. Only a
successful save records the current member pins. If there was no save, or
`export_best_as_final` is false, export the current model. Otherwise re-open
that exact selection: missing or replaced members stop export before replacing
the final model. A historical best in the same directory is never selected by
existence alone. `interrupted_model` retains its existing bootstrap behavior;
`nonfinite_probe_abort_model` remains diagnostic output, not an automatic
resume source. The standalone sidecar writer still writes **only** metadata.

Test-only, resume and best-EMA re-export model construction delegate to
`python.rl.policy_checkpoint.load_sb3_policy`: ZIP inspection, required
launch-sidecar checks, framework loading and loaded manifests consume one
retained pair rather than re-opening mutable paths. Existing unpinned local
training remains a trusted-artifact contract, not a release or rights assertion.
The framework's saved weights/optimizer/counters are distinct from a complete
environment/World/Agency checkpoint.
`init_from` uses that retained loader but copies policy parameters only, preserving
the new run's optimizer, replay, counters, HMoE gate and hyperparameters.
AdaptiveKLPPO saves the progress last applied to its HMoE policy; the retained
loader reapplies that value for immediate inference, never guessing from the
framework counter for historical or plain PPO ZIPs. Launch loads require an
effective policy contract matching the ZIP, versioned sidecar and configuration.
State-only validation is distinct from execution. `init_from` also checks the
receiving launch policy before any weight copy. It rejects matching
parameter shape/dtype conflicts before mutating the target. The launch owner
and migration metadata must match. For `init_from`, the source fingerprint
must agree with a selected receipt, not with unrelated settings of the new run.
Resume and test-only still check the full configuration when the fingerprint
is present. None of these
routes grants artifact trust, release rights or a complete environment restore.
