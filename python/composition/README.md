# Shared composition mechanics

This dependency-terminal package uses only the standard library. Domain owners
choose their admitted inputs and identity profiles; sharing a snapshot does not
make a value an admitted artifact, execution request, or lifecycle resource.

## Value snapshots

[`values.py`](values.py) has two closed container profiles over one private walk:

| Entry | Mapping keys | Sequences | Sets and other leaves |
| --- | --- | --- | --- |
| `freeze_json_mapping` | Validate nonempty strings before snapshot | Lists/tuples become tuples | Reject sets, unsupported leaves and nonfinite floats |
| `freeze_json_value` / `thaw_json_value` | Preserve keys, without admission | Freeze lists/tuples; thaw both to lists | Preserve unchecked leaves |
| `freeze_metadata` | Apply `str(key)` in insertion order; later collisions replace the value without moving the first key | Lists/tuples become tuples | Sets/frozensets become frozensets; opaque leaves stay the same objects |
| `thaw_metadata` | Apply `str(key)` | Tuples become lists; raw lists stay unchanged | Frozensets become `repr`-sorted lists; other leaves stay unchanged |

JSON admission preserves finite floats, arbitrary Python integers, scalar types,
string spelling and insertion order. It performs no NFC, numeric narrowing,
sorting or canonical encoding. The unchecked JSON value entry retains its prior
unchecked behavior; callers that need admission use `ensure_json_value` or the
validated mapping entry. Existing recursion behavior is unchanged: these are
not cycle-aware, alias-preserving graph copiers.

Both profiles snapshot ordinary mappings/sequences into detached containers.
This is not deep immutability for arbitrary metadata leaves, a generic payload
freezer, a configurable registry, or a native-extension dependency. Experiment,
Content, Mechanism, Force/CSG and Tasking consumers import the named entries
directly instead of keeping historical forwarding modules or incidental exports.
