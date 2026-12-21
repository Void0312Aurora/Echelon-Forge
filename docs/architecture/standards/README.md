# Specialized Simulation Contracts & Proposals

This is an owner-local index of simulation, domain, and presentation contracts,
not a second general-engineering classification. Their units, timestep/phase
semantics, admission, native evidence, and information/truth boundaries stay with
their owners. Read each document's status: a proposed ADR is not an accepted
decision. Start with the [Architecture Overview](../overview.md) for topology and
the [typed documentation map](../../README.md) for general specifications/guides.

The accepted [Policy observation/action decision (#238)](../../decisions/policy_observation_action_contract_adr.md)
([中文](../../decisions/policy_observation_action_contract_adr.zh.md)) is canonical in
`docs/decisions/`. The proposed [binding registration specification](../../specifications/python/binding_registration_order.md)
([中文](../../specifications/python/binding_registration_order.zh.md)) is canonical in
`docs/specifications/`; neither has an old-path copy here.

## Core Architecture & Conventions

- [Simulation System Architecture Design](simulation_system_architecture_design.md) ([中文](simulation_system_architecture_design.zh.md)) — five-face model, P0–P10 semantic stages, layering, and authority boundaries.
- [Simulation Conventions](simulation_conventions.md) ([中文](simulation_conventions.zh.md)) — coordinate frames, SI units, angles, observations, arrays, and determinism rules.
- [Runtime Composition Baseline](runtime_composition_baseline.md) ([中文](runtime_composition_baseline.zh.md)) — default CPU-exact composition chain and backend profiles.
- [Runtime Workflow and Contract Baseline](runtime_workflow_and_contract_baseline.md) ([中文](runtime_workflow_and_contract_baseline.zh.md)) — scenario-loader to runtime handoff seams.

## Runtime, Facade & Backend Contracts

- [Backend SPI Setup Contract](backend_spi_setup_contract.md) ([中文](backend_spi_setup_contract.zh.md))
- [Python RuntimeFacade Capability Admission](python_runtime_facade_capability_admission.md) ([中文](python_runtime_facade_capability_admission.zh.md))
- [Legacy WorldBatch Command Transport Inventory](legacy_world_batch_command_transport_inventory.md) ([中文](legacy_world_batch_command_transport_inventory.zh.md))
- [WorldBatch Failure Contract](world_batch_failure_contract.md) ([中文](world_batch_failure_contract.zh.md))
- [WorldBatch Thread Matrix Benchmark](world_batch_thread_benchmark.md) ([中文](world_batch_thread_benchmark.zh.md))
- [Timestep Fallback Contract](timestep_fallback_contract.md) ([中文](timestep_fallback_contract.zh.md))

## Domain, Physics & Damage Contracts

- [Aircraft Structural-Envelope Damage Contract](aircraft_structural_envelope_damage_contract.md) ([中文](aircraft_structural_envelope_damage_contract.zh.md))
- [Stabilator Failure Semantics](stabilator_failure_semantics.md) ([中文](stabilator_failure_semantics.zh.md))
- [Structural Breakup Topology Contract](structural_breakup_topology_contract.md) ([中文](structural_breakup_topology_contract.zh.md))
- [Submarine Damage Mobility Contract](submarine_damage_mobility_contract.md) ([中文](submarine_damage_mobility_contract.zh.md))
- [Ground Progressive Damage Contract](ground_progressive_damage_contract.md) ([中文](ground_progressive_damage_contract.zh.md))
- [Ground Infantry Endurance and Movement Coupling ADR](ground_infantry_endurance_adr.md) ([中文](ground_infantry_endurance_adr.zh.md))

## Specialized Architecture Proposals and Owner Decisions

- [Spectator Presentation & Diagnostic Boundaries (#492)](spectator_presentation_boundary_adr.md) ([中文](spectator_presentation_boundary_adr.zh.md)) — accepted logical separation of spectator presentation, view/time scope, availability-aware summaries, and opt-in developer diagnostics (S1–S6 implemented in `examples/viz/`).
- [Typed Mechanism Ports ADR (#229)](typed_mechanism_ports_adr.md) ([中文](typed_mechanism_ports_adr.zh.md))
- [Platform Blueprint Assembly ADR (#236)](platform_blueprint_assembly_adr.md) ([中文](platform_blueprint_assembly_adr.zh.md))
- [Force Package Composition ADR (#237)](force_package_composition_adr.md) ([中文](force_package_composition_adr.zh.md))
- [Resolved Experiment Input Lock ADR (#239)](resolved_experiment_input_lock_adr.md) ([中文](resolved_experiment_input_lock_adr.zh.md)) — *2026-12 note: input-lock contracts remain active; the opt-in native `RunRecorder` shell was retired in PR `#356`.*
- [Simulation Failure Domain ADR (#251)](simulation_failure_domain_adr.md) ([中文](simulation_failure_domain_adr.zh.md)) — *2026-12 note: the non-production dark/shadow host (`src/runtime/host/`) was retired in PR `#356`.*
