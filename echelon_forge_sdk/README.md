# Echelon Forge Consumer SDK source boundary

[简体中文](README.zh.md)

The EF repository maintains one canonical, portable Python namespace
`echelon_forge_sdk`. The namespace contains:

- [composition](composition/README.md): dependency-terminal structural and
  identity mechanisms, not domain validation or owner authority.
- [contracts](contracts/README.md): public passive identity, selected-read,
  capability inventory and service boundaries. Held rows do not grant access.
- [client](client/README.md): supported consumer-side reading/connection
  lifetimes, not owner/runtime construction.

Runtime-specific Authority and RunReceipt semantics remain with
[EF Runtime contracts](../python/runtime_contracts/README.md); actual
World, Information, execution, content and Host authority remain with the
EF owners. The SDK has no reverse EF runtime, native, or maintenance import.
The migration retires the former internal `python.composition`,
`python.consumer_sdk` and five moved `python.runtime_contracts` modules;
no copied implementation or hidden fallback is supplied. The canonical
class identity is shared via this namespace. Existing detached identity
artifact schema, profile and bytes do not change.

The source boundary is not by itself an independent distribution
qualification, ABI/wire promise or all-capability SDK release. See the
[proposed distribution decision and qualification gates](../docs/decisions/consumer_sdk_distribution_and_interface_adr.md).
