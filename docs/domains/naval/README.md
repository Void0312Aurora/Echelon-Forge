# Naval Mission Domain

Language: English (`README.md`) | [简体中文](README.zh.md)

See [Domain Maturity & Roadmap](../status_and_roadmap.md) for current Naval & Carrier Strike Group (CSG) status and next milestones.

## Standards & References

- [Naval Minimal Task Structure](standards/minimal_task_structure.md) ([中文](standards/minimal_task_structure.zh.md))
- [Naval Observation Contract](standards/observation_contract.md) ([中文](standards/observation_contract.zh.md))
- [CSG Stage and Evidence Standard](standards/csg_stage_and_evidence.md) ([中文](standards/csg_stage_and_evidence.zh.md))
- [CSG-S3 Iterative Roadmap](standards/csg_s3_roadmap.md) ([中文](standards/csg_s3_roadmap.zh.md))
- [Ship Unit References](reference/ship_unit_references.md) ([中文](reference/ship_unit_references.zh.md))
- [Batch Maritime Setup](design/batch_maritime_setup.md)

## Preserved Scenario & Replay Fixtures

- `reviews/csg_order_of_battle_20260928/csg_order_of_battle_ford_20260928.md` and `csg_order_of_battle_fujian_20260928.md` — referenced by `scenarios/naval/csg/*.json` and CSG composition tests.
- `work/active/carrier_strike_group_engagement/artifacts/csg_s0_ford_mirror_v1.replay.json` and `csg_s0_ford_vs_fujian_named_v1.replay.json` — verified by `tests/smoke/ci_contract_suite.json`.
