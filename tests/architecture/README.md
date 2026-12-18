# Architecture verification

This tree contains both executable contract tests and necessary repository
checks. Static constraints use `static_check`; tests that inject malformed
inputs into a maintained checker remain behavior tests. Manual audits are
reported separately. The full tree is not a smoke selection. In particular,
dependency scans observe source edges against the accepted owner graph; a clean
scan does not replace actual configured target, compiler/include, or link
closure evidence.

Directories describe the owner: `build_system`, `causal_runtime`, `composition`,
`governance` (generated artifacts and dependency rules), `information_state`,
`mechanisms`, `policy_execution`, `runtime_contracts`, `runtime_facade`,
`runtime_profiles`, `structural_boundaries`, and `tasking_contracts`.
`fixtures` contains inputs with actual consumers.

Follow [semantic naming](../../CONTRIBUTING.md#semantic-naming): filenames,
test names, helpers, and fixtures describe the invariant or behavior, without
historical work-package, batch, or implementation-phase prefixes. Meaningful
runtime stages, protocol versions, and domain identities retain their numbers.
Traceability belongs in provenance comments, historical documents, and Git.

Select focused directories, files, or node IDs. Release CI lists the
native-independent static paths explicitly and writes separate static/behavior
JUnit reports. `pytest tests -m static_check` is not native isolation because
collection imports modules before filtering. Update smoke selectors and living
links with moved files; do not add a second registry or tests of prose.
