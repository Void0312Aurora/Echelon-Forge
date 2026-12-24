# Runtime value contracts

Public Consumer contracts live in [the SDK contract namespace](../../echelon_forge_sdk/contracts/README.md); this owner retains Runtime-specific Authority and RunReceipt semantics.

[`authority.py`](authority.py) owns semantic Authority admission; its five existing
kind/domain/media/writer/required-field declarations live in
[`authority_specifications.py`](authority_specifications.py).
[`authority_identity.py`](authority_identity.py) retains the named Authority
encoding domain and delegates shared byte mechanics to
[`composition/identity.py`](../../echelon_forge_sdk/composition/identity.py). The declarations
generate both checked-in Authority schemas and native selector/required-field
metadata. The fifth execution-plan selector repairs an omission, not kind or
trust admission. Native semantic joins remain independently validated.

[`run_receipt.py`](run_receipt.py) and
[`run_receipt_specifications.py`](run_receipt_specifications.py) own Runtime
receipt semantics and receipt field declarations. The code-point/finite-Python
receipt-file encoding remains distinct from v2 payload hashing.
Experiment's [resolved input lock](../experiment/resolved_input_lock.py) owns
InputLock documents and supported binding-reader roles.

[`authority_qualification.py`](../../tests/support/authority_qualification.py) and
[`run_receipt_qualification.py`](../../tests/support/run_receipt_qualification.py) live under
repository test support for explicit qualification only and are not installed in
the production wheel. The independent native production Authority case does not invoke qualification adapters; neither test helpers nor
a producer claim extend the authority boundary.

Refresh or check the dependency-ordered artifact graph from the repository root:

```sh
python -S -B -m tools.maintenance.runtime_composition_artifacts generate
python -S -B -m tools.maintenance.runtime_composition_artifacts check
```

Schemas and native metadata are checked in; native builds/runtime do not invoke
Python or Node generation. The CLI performs repository I/O; pure owner modules
do not import it. See the [composition owner](../simulation/composition/) and
[maintenance instructions](../../tools/maintenance/README.md).
