# Domain Maturity & Engineering Roadmap (2026-12)

Echelon Forge is a multi-domain simulation and policy research platform whose domains are intentionally at different maturity stages. This page describes the maintained domain implementation and engineering direction.
The source and check paths were reviewed on
[main@94dd716](https://github.com/Void0312Aurora/Echelon-Forge/tree/94dd7161944e4fb8db97bee4327f31d643148d95)
(2026-12-24), not requalified by a new full test run. Evidence paths below
identify where behavior is implemented or assessed; they are not fresh test
receipts or public release guarantees. Qualification belongs to the exact
revision/artifact and exercised scope. The
[architecture availability and support boundaries](../architecture/overview.md#5-availability-and-support-boundaries)
cover the independent platform layers and how to interpret these claims.

## 1. Domain Maturity Matrix

| Domain / Line | Status (2026-12) | Implemented Scope and Evidence Paths | Key Gaps / Next Milestones |
| --- | --- | --- | --- |
| **Air — Flight & Cooperative Execution** | **Most mature (bounded E2E)** | Full takeoff, stable flight, cruise, waypoint navigation, landing, leader-execution cooperative flight, `WorldBatchVecEnv` & `CooperativeWorldBatchVecEnv` training/eval (`train.py`, `tools/eval/policy_execution_eval.py`; [execution](../../tests/runtime/execution/) and [cooperative](../../tests/runtime/multi_agent/) checks). | Continuous-horizon generalization, multi-ship formation scaling, HMoE policy consolidation. |
| **Air — Combat, EW & Damage** | **Active bounded E2E** | 1v1 and cooperative BVR/WVR engagements, radar/RWR/EW jamming & terminal acceptance ([terminal acceptance](../../tests/runtime/air_combat/test_air_ew_terminal_acceptance.py)), missile guidance & lethality chain, control-surface / structural breakup coupling, selectable Air checkpoint consumer (`#238`). | Multi-aircraft cooperative BVR tactics, broader aircraft/munition database, stronger learned fire-timing policies. |
| **Naval — Surface, Subsurface & CSG** | **Bounded runtime + CSG S2 vertical slices** | Carrier Strike Group (CSG) S0/S1 force-package composition (Ford CVN-78 / Fujian Type-003, escorts, Virginia/093B SSNs, embarked air tokens), surface/air radar & passive acoustic sonar, N4 pre-fire screen/station/ROE/contact-report gate (`tools/eval/naval_station_policy_eval.py`), deterministic CSG replay contracts ([contract suite](../../tests/smoke/ci_contract_suite.json)), Naval Policy parity proof (`#238`), submarine damage-mobility contract, native DDG/CIWS + VLS-SAM S2-A chain (release gates, deterministic hit/miss, same-tick pulse bound, proximity-fuze leaker damage, two-inbound raid), one-hop CEC-like shared-track VLS cueing, bounded mission-command deck-gun (`35`) / ASW torpedo (`37`) / carrier-helo sortie-turnaround gates, and unified S2 acceptance runner (`tools/runners/run_csg_s2_acceptance.py`; [bounded runtime checks](../../tests/runtime/naval/)). | Multi-platform multi-threat CSG-S3 closed loops: calibrated defender/HVU consequence, multi-shooter arbitration & formation fire control, guided anti-ship/torpedo munition closure, full multi-aircraft carrier deck cycles, damage-driven capability degradation/reconstitution, and end-to-end CSG RL training. |
| **Ground — Infantry, Terrain & Arnis** | **Early foundation** | Ground platform & infantry capability schema, native `GroundInfantryMovement` pose/speed/heading, retained Arnis `v3.0.0` historical [fixture evidence](../systems/environment/frozen_arnis_fixture_evidence.md) (producer retired), explicit terrain sampling, [bounded shared bare-earth terrain LOS](../systems/environment/work/active/terrain_line_of_sight_v1/README.md), tracked-hostile rifle fire & progressive damage contracts, static ground tasking contracts ([bounded runtime checks](../../tests/runtime/ground/)). | Terrain-aware pathfinding / cover / broader LOS consumers beyond the admitted query, multi-echelon sensing/suppression/maneuver, combined-arms vehicle/fire-support models, production Ground `WorldBatchVecEnv`. |
| **Joint & Cross-Domain Tasking** | **Shared substrate** | Domain-neutral `TaskOrder` / `LeaderIntent` / `PilotReport` / `MissionCommand` DTOs, service profiles (USAF, USN, USMC, USA), scripted joint tasking contracts, cross-domain scenario compiler ([tasking checks](../../tests/runtime/tasking/), [compiler checks](../../tests/scenario/test_scenario_compiler.py)). | Joint air-naval and air-ground closed-loop mission scenarios exercising cross-domain C2 & kill chains. |
| **Visualization & Frontends** | **Maintained spectator / dev UI** | Web real-time & replay viewer (`examples/viz/web_viz/`), CSG replay profiles (`tools/runners/run_csg_replay.py`), minimal TCP Arma bridge stub (`tools/diagnostics/arma_proxy_backend_stub.py`; [presentation boundary](../architecture/standards/spectator_presentation_boundary_adr.md), [viewer checks](../../tests/viz/)). The stub is not a supported external integration. | Richer tactical symbology for CSG & ground terrain overlays, interactive replay inspection. |
| **GPU / CUDA Acceleration** | **Opt-in research** | `EF_ENABLE_CUDA_EXPERIMENTS=ON` compile/link CI lane ([compile/link lane](../../.github/workflows/ci-cuda-compile.yml)), CUDA-resident backend contracts & broadphase/observation probes (`src/tools/experimental/gpu_probes/`; [GPU checks](../../tests/gpu/)). Compile/link evidence is not device execution or production-backend qualification. | GPU-host throughput benchmarking and selective hot-path promotion without diverging from CPU truth. |

## 2. Primary Entrypoints by Domain

- **Air:** `scenarios/takeoff/`, `scenarios/cruise/`, `scenarios/landing/`, `scenarios/combined/`, `scenarios/air_combat/`, `examples/config/training/{active,frozen}/`, `docs/domains/air/`
- **Naval / CSG:** `scenarios/naval/`, `scenarios/naval/csg/`, `examples/config/database/ships/`, `tools/eval/naval_station_policy_eval.py`, `tools/runners/run_csg_replay.py`, `docs/domains/naval/`
- **Ground:** `scenarios/ground/`, `examples/config/database/ground/`, `tests/runtime/ground/`, `docs/domains/ground/`
- **Joint:** `python/tasking_contracts/`, `docs/domains/joint/`

## 3. Recommended Next Engineering Directions

These domain directions are capability goals, not delivery dates or declarations of completed architecture. They coexist with the platform RFCs and their full qualification obligations:

1. **CSG Naval Combat Closure (CSG-S3):** Advance beyond the bounded S2 vertical slices (DDG/CIWS/VLS-SAM, one-hop shared-track relay, single-pulse deck-gun/torpedo/helo gates) into continuous multi-platform CSG-S3 closed loops: multi-shooter target arbitration, layered raid defense with EW/decoy soft-kill, ship/submarine damage-driven capability degradation and reconstitution, multi-role carrier air cycles, and end-to-end commander/RL naval policies.
2. **Ground / Combined-Arms Runtime Depth:** Extend terrain-aware movement and broader LOS/cover support over Arnis metric bundles beyond the already bounded bare-earth query, squad/platoon sensing & suppression mechanics, and a first maintained Ground `WorldBatchVecEnv` scenario.
3. **Air Combat Policy & Multi-Agent Scale:** Expand 2v2 / cooperative BVR-EW training workflows on top of the clean `RuntimeFacade` + `WorldBatchVecEnv` stack and configured training environments.
4. **Engine Performance & Selective GPU Acceleration:** Profile `WorldBatchRuntime` hot spots using `tools/diagnostics/benchmark.py` and accelerate verified bottlenecks while preserving CPU-exact parity.
