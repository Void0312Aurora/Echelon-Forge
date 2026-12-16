# Hosted qualification and Windows CI optimization

Original actual workflow_dispatch `ci-smoke`, scope `all`, [run 49801133832](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49801133832), exact revised top `3314431adfdba91d42eeedea30d5e30042575e2c`.

Workflow result **cancelled**; 6/7 jobs success. The original candidate implementation is identical except the separately committed English/Chinese review-status documentation.

| Job | Observed result |
| --- | --- |
| [release / Linux facade and wheel](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49801133832/job/153433314603) | success |
| [kernel / ubuntu-latest / JSON ON](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49801133832/job/153433315060) | success |
| [fast / native labels and runner metadata](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49801133832/job/153433315138) | success |
| [kernel / windows-latest / JSON OFF](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49801133832/job/153433315192) | success |
| [qualification / Windows native](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49801133832/job/153433315626) | cancelled |
| [kernel / windows-latest / JSON ON](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49801133832/job/153433315761) | success |
| [kernel / ubuntu-latest / JSON OFF](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49801133832/job/153433316013) | success |

[Exact original job and step status inventory](hosted-ci-result.json). The historical Draft-skipped runs are not counted. A green hosted workflow is not evidence that optional tests missing the pilot module executed, that the nanobind diagnostic is repaired, or that the whole repository has no defects. Both [supplemental limitations](SUPPLEMENTAL-QUALIFICATION.md) remain pending maintainer disposition per explicit instruction. Independent review of the prerequisite #572 and acceptance of #558 are still required. No merge, issue closure or K5 start.

## Actual Linux release test artifact

[Inventory](hosted-release-verification-inventory.json) records the downloaded `release-verification-results` artifact (ID 17003825911). Its archive SHA-256 matches the GitHub metadata. The separate XML records give 419 Composition, 5 Facade, 2 configured static, 140 static, and 826 smoke passes; 12 smoke skips (one Windows layout and eleven unavailable Torch), zero failures/errors. These are overlapping test gate records, not a unique total or a waiver.

## Windows job cancellation and remediation

[Original Windows job](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49801133832/job/153433315626) completed `cancelled` after 30m52s. The GitHub Check Run failure annotation states `The job has exceeded the maximum execution time of 30m0s`. Native qualification CTest 11/11 (27.88s), Authority CTest 2/2 (1.19s), actual producer/handoff pytest 30 passed (5.68s), and fault qualification pytest 21 passed (24.96s) completed successfully. The isolated wheel step was still compiling Python bindings after linking the private facade DLL; it was cancelled, and installed verification was skipped. The log alone cannot establish the eventual wheel outcome.

The authenticated job log was fetched and reviewed; SHA-256 `6cad468047269542d2fad7bb60d0fd8a12df609b046d34fd9de4ad39c35ca92d`. Raw logs are not committed. The `Operation cancelled by user` subprocess message must be interpreted alongside GitHub's explicit timeout annotation, not as proof of a human cancellation.

The follow-up [CI-only change](https://github.com/Void0312Aurora/Echelon-Forge/commit/c6827d44d48047adddd5c7de2e5900717c18aa5b) splits native qualification and clean production-wheel qualification into separate Windows jobs with independent 40-minute budgets. The original check name remains a fail-closed aggregate requiring both jobs to succeed. All original validation commands, Windows checkout/interpreter settings, other jobs, scope/event conditions, and product source are unchanged. Local structural comparison verified exact step retention and all 16 aggregate result combinations. The corresponding engineering guide is updated. The user authorized the change and targeted re-test after confirming the timeout cause.

[Targeted Windows run 49812817539](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49812817539) at exact head `c6827d44d48047adddd5c7de2e5900717c18aa5b`, dispatch scope `windows-qualification`, has been started. Qualification remains pending until the real results are recorded. The Linux and kernel results above are from the prior full-run revision, with unchanged product and Linux/kernel gates; they are not results of this targeted run.
