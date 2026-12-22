# Runtime value contracts

[`authority.py`](authority.py) owns semantic Authority admission; its five existing
kind/domain/media/writer/required-field declarations live in
[`authority_specifications.py`](authority_specifications.py).
[`authority_identity.py`](authority_identity.py) retains the named Authority
encoding domain and delegates shared byte mechanics to
[`composition/identity.py`](../composition/identity.py). The declarations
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

### Public identity projection (reviewable v1 proposal)

The passive [identity projection](runtime_identity_projection.py) implements
the proposed singular versioned JSON shape and detached digest for all eight
public identity DTO shapes. It consumes structured integer values, not native
memory. Exact closed field names and unsigned decimal text preserve uint64
precision; composition owns canonical v2 JSON and raw-byte SHA-256 mechanics.
Expected kind and independently selected digest are explicit reader inputs.

This implementation is pending approval of its artifact version/owner and
publication scope. It does not establish a native producer, existing caller
cutover, cross-release ABI, live-reference validity, or runtime admission.
