# `src/runtime/facade` Boundaries

`runtime/facade` is a maintained C++ application-layer API. It targets training environments, Python bindings, and future frontend mainlines, providing typed request/result instead of exposing the full details of the underlying world owner.

The facade should describe the platform as multi-domain/common-first rather
than air-only. It can expose maintained request/result methods for common setup,
air execution, naval tasking/engagement evidence, and ground-aware typed setup
evidence. It must not imply that ground movement, sensing, fires, damage, or a
full ground runtime are available.

## Allowed

- `RuntimeFacade`.
- Facade request/result/capability types.
- Bulk reset, setup, step, command, tasking, and observation operations.
- Tasking packet and engagement-event exports that carry common, air, and naval evidence contracts.
- Typed platform setup/capability evidence for early ground-aware admission.
- Dedicated diagnostics-trace query/export operations.
- Controlled wrapping of `WorldBatchRuntime`.
- Public header only exposes facade/contracts types; the underlying `WorldBatchRuntime` owner should remain in the implementation.

## Prohibited

- Implementing ECS systems or physics models.
- Inlining Python binding logic.
- Blindly copying all low-level APIs of `WorldBatchRuntime` into the facade API.
- Adding new mainline entry points without designed request/result.
- Directly including `core/engine/*` in `*_types.h` or facade public headers.
- Advertising held ground-domain runtime behavior through facade naming or capability flags.

## Production shared boundary

The production extension consumes the private `ef_facade_backend` image through
`RuntimeFacade` and its existing owned `RuntimeFacadeNativeBranch` interface.
The shared [export declaration](<runtime_facade_export.h>) applies to their
out-of-line methods and `RuntimeNativeSnapshotFacts::well_formed`; it is a
same-build boundary, not an installed SDK or cross-release ABI. Snapshot/branch
implementation and the broadphase provider registration stay backend-owned.
Production bindings omit the raw engine registration at compile time while
retaining the shared DTO registration order. Diagnostics keep their explicit
raw-engine binding path.

Installed Windows wheels place the backend DLL beside `ef_py`; ELF wheels keep
the backend in `lib/` and resolve it through the extension's `$ORIGIN/lib` RPATH.
Direct `import ef_py` must work outside the source tree without bootstrap calls,
build-directory environment variables, or caller-added DLL search paths.

## Generated detail layout

Generated facade X-macro lists under `detail/` are grouped into `batch`,
`runtime`, and `window`. Keep new lists in the matching facade directory and
update the corresponding declarative source in
`tools/maintenance/dto_schema/schemas/<domain>/`; the schema and output domains
need not have the same name. Do not add flat `.inc` files directly to `detail/`.

## Escape Hatch Retirement

`RuntimeFacade` no longer exposes a raw `WorldBatchRuntime` escape hatch. Maintained frontends must use facade-level request/result APIs, and low-level diagnostics or capability verification should instantiate `WorldBatchRuntime` directly in a diagnostics/test scope instead of drilling through the facade.

Mainline frontends must not cache raw `WorldBatchRuntime`, re-expose a compatibility runtime from an adapter, or branch based on raw runtime availability. When a long-term capability is needed, add a designed facade request/result method and bind that facade method at the Python layer.

Keep raw diagnostics/test access in one explicit adapter; do not reintroduce `RuntimeFacade.runtime_compatibility_quarantine()`.

When adding long-term APIs, priority should be given to supplementing facade request/result types, and binding the facade at the Python layer, rather than directly exposing new low-level runtime methods.

## Diagnostics Surface

`DiagnosticsTrace` is a maintained facade surface in its own right. It may
share kernel evidence with engagement export, but the facade must expose a
dedicated diagnostics query path instead of requiring consumers to piggyback on
`export_engagement_event_packet()` just to read traces.

Engagement export is also the maintained facade path for N4 pre-fire/contact
and bounded engagement-evidence DTOs such as track packets, launch
requests/events, effects, damage, and diagnostics traces. Keep those as
exported evidence surfaces; do not move engagement ownership into the facade.

## Split Threshold

Use this counting rule for `RuntimeFacade` governance:

- Count maintained public request/result methods only.
- Exclude constructors and simple accessors.
- When the maintained count approaches roughly 40 methods, plan the next split
  around Session, Setup, Execution, Observation, Diagnostics, Engagement, and
  Capability groups before expanding the mainline surface further.
