# Runtime contract declarations

[`authority_specifications.py`](authority_specifications.py) is the single owner
of the five existing Authority kinds, their exact domain/media/writer values and
immutable field/type declarations. It generates the two checked-in Authority
schemas and native selector/required-field metadata. The fifth execution-plan
envelope selector repairs an omission; it is not new kind or trust admission.

Refresh outputs from the repository root:

```sh
python -B -m tools.maintenance.generate_runtime_authority_contracts
python -B -m tools.maintenance.generate_runtime_authority_contracts --check
```

Both schemas and the native table are checked in; native builds/runtime need no
Python or Node. Declarations reuse shared JSON snapshots, schema exports are
fresh mutable copies, and encoding bytes come from
[`composition/identity.py`](../composition/identity.py). Native semantic joins
remain independently validated. This directory currently owns declaration
metadata, not all Authority/RunReceipt/closed-plan semantic validators; their
remaining migration out of tools and production Cordis retirement are separate
obligations, not completed by this extraction.
