# Runtime Providers

`src/runtime/providers` is the native integration seam for admitted provider
catalogs and composition-root adapters. It binds concrete engine/model
implementations through the Runtime domain adapter in `src/runtime/composition`
to the real standalone native kernel catalog/session. `RuntimeFactory` supplies
domain identity, while kernel `ProviderInstance`, `ConstructionContext`,
`LifecycleEffect` and `BorrowedService<T>` supply the common mechanisms. Both the
static core/facade and separately compiled shared backend use this same route.

This layer may depend on native engine ownership, abstract model interfaces,
components, models, and runtime contracts. It must not define a second
manifest resolver, bypass native admission, or place provider callbacks in the
simulation step hot path. The stdlib Python Runtime producer remains a separate host-side
value layer and lowers into the same independent native composition boundary.
A Node host adapter is not admitted.
