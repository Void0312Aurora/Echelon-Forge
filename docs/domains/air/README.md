# Air Mission Domain

Language: English (`README.md`) | [简体中文](README.zh.md)

See [Domain Maturity & Roadmap](../status_and_roadmap.md) for current Air flight, cooperative execution, air combat, and EW status.

## Standards & References

- [Air Mission Command and Tasking Contract](standards/mission_command_and_tasking_contract.md) ([中文](standards/mission_command_and_tasking_contract.zh.md))
- [Pilot Action Contract](standards/pilot_action_contract.md) ([中文](standards/pilot_action_contract.zh.md))
- [Pilot Observation Contract](standards/pilot_observation_contract.md) ([中文](standards/pilot_observation_contract.zh.md))
- [Pilot Reporting Contract](standards/pilot_reporting_contract.md) ([中文](standards/pilot_reporting_contract.zh.md))
- [Landing Task Reference](reference/landing_task.md) ([中文](reference/landing_task.zh.md))

## Preserved Test Fixture

- `work/active/ew_completion/artifacts/ew_named_terminal_acceptance_20261007.json` — read by `tests/runtime/air_combat/test_air_ew_terminal_acceptance.py`.

The preserved fixture is a **repository-only verification fixture**, under the
joint resource-owner and release-owner disposition. Its original bytes, source
Git-provenance assertion and existing source validation obligations remain
unchanged. Use a checkout with the requisite Git history for ancestry
verification; neither a shallow history nor absence from a Wheel or sdist
licenses skipping the source test or rewriting the receipt. Installed-package
support does not promise redistribution of this fixture.
