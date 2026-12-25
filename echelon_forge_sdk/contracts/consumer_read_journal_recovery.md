# SDK-only local read-attempt recovery

中文：[仅 SDK 的本地读尝试恢复](consumer_read_journal_recovery.zh.md).

The [existing Host v1 metadata journal](../../python/simulation/consumer_host.md#optional-durable-local-read-attempt-metadata)
can now be independently queried with the installed, stdlib-only
`echelon_forge_sdk` package. The [reader and shared codec](consumer_read_journal_files.py)
reuse the existing schema/version, exact selection checks, state decoding and
interrupted-marker interpretation. Writer creation, state transitions and
actual owner invocation remain in the CMO Host implementation; the SDK reader
does not import it or supply a writer.

Trusted assembly must independently retain the local existing path, journal
UUID, exact `ConsumerServiceSelection`, capacity, and original
`LocalReadAttemptRef` including its session UUID and idempotency key. Do not
derive these expectations from the journal or a correlation label.

```python
from echelon_forge_sdk.contracts.consumer_read_journal_files import LocalReadAttemptRecoveryReader

reader = LocalReadAttemptRecoveryReader(
    journal_path, journal_id=expected_journal_id,
    selection=expected_selection, capacity=expected_capacity,
)
try:
    metadata = reader.recover_read_metadata(original_reference)
    print(metadata.state, metadata.refusal_reason)
finally:
    reader.close()
```

This reader implements the existing `LocalReadAttemptRecoveryAccess` protocol.
It returns only `LocalReadAttemptMetadata`: prepared, cancelled, returned,
refused (reason only), indeterminate, or not retained. An existing
`INVOKING` marker becomes `INDETERMINATE` whether a read happened or not.
A returned marker does not recover the previous reading, establish owner
currentness, or prove delivery before a local attachment deadline. The existing
v1 refusal vocabulary retains new local busy as OWNER_REFUSED and local
expiry as LOCAL_ACCESS_CLOSED; it does not recover a new local lifecycle code. An absent exact row is `NOT_RETAINED`; a foreign reference,
mismatched selector, unavailable path or corrupt storage fails closed according to
the existing read-journal refusal meanings. The existing v1 ordinary table,
column types and primary-key order are checked before opening and on each
metadata read; matching projected rows from a substituted view or malformed
schema are insufficient. There is no
owner admission or terminal Runtime result, no execution or retry, and no
new history creation.

The v1 file remains unchanged, with rollback-journal and `synchronous=FULL`.
The reader opens the exact existing path, requiring local permission for
SQLite's autonomous hot-journal rollback before enabling `query_only` for
logical record queries. It is not an untrusted file parser, a writable
journal interface, or a network or storage-hardware recovery guarantee.
Closing this separately selected reader does not close a writer, Host, or
owner. Closing a writer's delegated inline recovery access does not revoke
an independently opened SDK reader of the same trusted historical file.

The shared [existing-file connection primitive](local_sqlite.py) validates
the selected sync level without inferring a schema or state machine. The
separate Native [durable operation journal](consumer_durable_steps.md)
continues to require `synchronous=EXTRA`, not the read-metadata format.
Both use SQLite stdlib only.

Evidence: [actual Host v1 records and interrupted owner read, isolated
SDK-only fresh process](../../tests/runtime/bindings/test_consumer_sdk_read_recovery.py);
[existing Host metadata lifecycle/storage failures](../../tests/runtime/bindings/test_consumer_read_journal.py).
