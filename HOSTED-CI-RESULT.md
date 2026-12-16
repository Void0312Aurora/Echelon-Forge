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

[Targeted Windows run 49812817539](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49812817539) at exact head `c6827d44d48047adddd5c7de2e5900717c18aa5b`, dispatch scope `windows-qualification`, has been started. The targeted run reached the final outcome below. The Linux and kernel results above are from the prior full-run revision, with unchanged product and Linux/kernel gates; they are not results of this targeted run.

## Targeted Windows qualification outcome

[Run 49812817539](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49812817539) on exact head `c6827d44d48047adddd5c7de2e5900717c18aa5b` completed **success**.

| Job | Actual conclusion |
| --- | --- |
| [qualification / Windows native and contracts](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49812817539/job/153474104264) | success |
| [qualification / Windows production wheel](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49812817539/job/153474105133) | success |
| [release / Linux facade and wheel](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49812817539/job/153474107226) | skipped |
| [kernel / ${{ matrix.os }} / JSON ${{ matrix.json }}](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49812817539/job/153474108166) | skipped |
| [fast / native labels and runner metadata](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49812817539/job/153474108286) | skipped |
| [qualification / Windows native](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49812817539/job/153488891576) | success |

[Exact job/step results, failure annotations and log digests](optimized-hosted-ci-result.json). The raw authenticated job logs were obtained and reviewed; raw runner logs are not committed.

- `100% tests passed out of 11`
- `100% tests passed out of 2`
- `30 passed in 5.20s`
- `21 passed in 24.64s`
- `Created wheel for cmo: filename=cmo-0.2.0-cp312-cp312-win_amd64.whl size=5040978 sha256=32bcf8408645bd925a89349e6dd615151c234322aa1385a2d94f9ee9fa194a6a`
- `Successfully built cmo`
- `Successfully installed cmo-0.2.0`
- `Runtime owner consumer validated packaged resources, seven owner products, evidence, receipt, InputLock readback and qualification isolation`
- `Windows native and contracts: success`
- `Windows production wheel: success`

The targeted revision differs from the original full run only in the Windows CI configuration and engineering guide. Linux/kernel/fast results are from the preceding full run; they were not rerun here. The original timeout remains an observed non-pass, never overwritten. The optional pilot and nanobind limitations remain pending explicit maintainer disposition, and prerequisite review is still required. No formal K4 closure or K5 start.
