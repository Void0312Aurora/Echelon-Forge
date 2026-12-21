# ADR: spectator presentation and diagnostic boundaries (#492)

Language:
- English canonical: `spectator_presentation_boundary_adr.md`
- Chinese companion: [spectator_presentation_boundary_adr.zh.md](spectator_presentation_boundary_adr.zh.md)

Document kind: `standard`
Lifecycle: `accepted`
Canonical: `docs/architecture/standards/spectator_presentation_boundary_adr.md`
Owner: `architecture/viz-presentation`
Last verified: `2026-12-13`

## 1. Status, purpose and scope

[#492](https://github.com/Void0312Aurora/Echelon-Forge/issues/492) establishes
the product direction: visualization helps observers understand the scene and
its evolution, like an RTS observer interface. **A global spectator view is a
normal presentation mode, not a debugger.** Developer diagnostics have a
different purpose, even when both consumers use the same simulation source.

Implementation slices S1–S6 are now integrated into `examples/viz/`:
- **S1** (`selectors.js`): pure stowed-unit classification, explicit scope
  descriptors, perspective visibility/projection, and selection validation.
- **S2** (`presentation.js`, `viz_session.py`, `types.js`, `session.js`): availability-aware telemetry
  and force-balance summaries, explicit wire promotion to `examples.viz.state_frame.v2`
  (nullable `pitch`/`roll`/`speed`/`ias`/`hp`/`max_hp: number | null`, `source_capabilities`,
  and monotonic `session_id` per ADR D3/D4) with explicit frontend read compatibility for
  legacy `examples.viz.state_frame.v1` frames (omitted Air replay speed/HP remain `null` -> `—`).
- **S3** (`frame-sampling.js`): pure data-only 2D/3D visual motion sampling
  decoupled from Three.js/WebGL initialization.
- **S4** (`selectors.js`, `tactical-map.js`, `spectator.js`): coherent
  observed-contact projection across fit/draw/pick/label/telemetry and explicit
  observer-facing scope labels while preserving PR #394 weapon gates.
- **S5** (`history-model.js`): DOM/renderer-free history ring-buffer and
  provenance-tagged (`reported` vs `inferred`) event derivation.
- **S6** (`diagnostics.js`, `main.js`, `viz_session.py`): opt-in `window.vizDebug`
  (`?debug=1`/`?viz_debug=1`), opt-in controller/reward diagnostic logging
  (`--diagnostics` / `EF_VIZ_DIAGNOSTICS=1`), and lazy training/RL imports.

Baseline inspected: `main` at `b97d9661a0b3b31065eb0858b73e10c49d36b1f0`.
[PR #394](https://github.com/Void0312Aurora/Echelon-Forge/pull/394) remains a
bounded, integrated display fix. [#491](https://github.com/Void0312Aurora/Echelon-Forge/issues/491)
was closed as superseded by #492, not because its remaining questions were
implemented. They are carried forward in sections 3, 4 and 6.

Goals:
- Make observer-facing information, source capability and view/time scope clear.
- Separate source adaptation, shared presentation state, rendering and actual
  developer diagnostics without duplicating useful infrastructure.
- Preserve native spectator, recorded-source playback and existing model-driven
  scenarios while migrating one tested slice at a time.

Non-goals: application authorization, new simulation/sensor rules, a new
debugging application, replacing Socket.IO or the render stack, arbitrary
scene rewind, and physical service/executable separation. Display projections
are not an application authorization boundary.

## 2. Current responsibility and dependency inventory

The following is observed implementation, not a claim that target separation
already exists. Line references describe the inspected baseline.

| Responsibility | Classification | Existing owner / evidence | Minimum useful separation |
| --- | --- | --- | --- |
| Global and side-map presentation, forces, events, units and mission summaries | Presentation | [spectator](../../../examples/viz/web_viz/static/js/spectator.js#L22-L56), [UI shell](../../../examples/viz/web_viz/static/js/ui-shell.js#L638-L759) | Keep these observer features; classify individual information by meaning, not by whether it comes from truth data. |
| 2D/3D rendering, geometry, assets, symbology, lighting and layout | Presentation infrastructure | [entry/animation](../../../examples/viz/web_viz/static/js/main.js#L4-L16), [geometry](../../../examples/viz/web_viz/static/js/scene-geometry.js) | Reuse one world/asset representation; no second renderer stack. |
| Session lifecycle, transport, run/pause/speed, source playback | Shared source/session infrastructure | [socket wiring](../../../examples/viz/web_viz/static/js/session.js), [session manager](../../../examples/viz/app/session_manager.py), [recorded playback](../../../examples/viz/runtime/viz_session.py#L1095-L1206) | Keep commands and source lifecycle in the host; keep render consumers out of transport details. |
| Local history cursor, frame/event retention and event derivation | Presentation model plus UI, currently mixed | [record/select/render](../../../examples/viz/web_viz/static/js/spectator.js#L182-L254) | Separate model from DOM/map dependencies when a consumer needs that seam; retain preview semantics. |
| `window.vizDebug` and detailed controller/action/reward reporting | Developer diagnostics | [DevTools hook](../../../examples/viz/web_viz/static/js/main.js#L18-L19), [controller logging](../../../examples/viz/runtime/viz_session.py#L2395-L2439) | Optional development attachment; ordinary observation must work without it. |
| Load errors, unsupported capabilities and protocol warnings | Operational feedback, shared with diagnostics where useful | [error UI](../../../examples/viz/web_viz/static/js/ui-shell.js#L623-L634), [version tolerance](../../../examples/viz/web_viz/static/js/session.js#L59-L72) | Keep meaningful observer feedback; diagnostic detail may use a separate attachment. |

Concrete coupling to remove incrementally:

1. [The state callback](../../../examples/viz/web_viz/static/js/session.js#L337-L393)
   owns ingestion, clock, mission, 2D trails, 3D lifecycle, focus, history and
   lists. Move orchestration behind a presentation host, not into a new server.
2. [2D smoothing](../../../examples/viz/web_viz/static/js/tactical-map.js#L320-L327)
   reads `renderData` maintained by [3D unit sampling](../../../examples/viz/web_viz/static/js/scene3d.js#L1413-L1455).
   [Importing 3D](../../../examples/viz/web_viz/static/js/scene3d.js#L30-L52)
   creates WebGL immediately. Share data-only sampling rather than mesh objects.
3. [Pure stowed-unit classification](../../../examples/viz/web_viz/static/js/ui-shell.js#L31-L40)
   lives in UI code imported by map, 3D and spectator; UI imports renderers back.
   Spectator and map also import each other. Extract concrete pure selectors
   and separate selection state from camera/UI notifications.
4. [Source imports](../../../examples/viz/runtime/viz_session.py#L18-L51)
   bring training/policy dependencies into the shared module, although
   [native spectator execution](../../../examples/viz/runtime/viz_session.py#L1036-L1093)
   does not construct a training environment. Isolate dependencies at source
   boundaries while preserving existing execution behavior.

## 3. Working decisions

### D1 — Logical separation first

Retain one application and shared transport/render/UI infrastructure. Use the
following logical dependency direction; boxes do not mandate packages/classes:

```text
live runtime / recorded artifact / existing model-driven source
                           |
              source adaptation + capability description
                           |
              normalized presentation data and host
                           |
           view projection + selection + visual sampling
                           |
                2D / 3D / lists / details / events

optional diagnostic attachment: development inspection and detailed reports
shared services: transport, source controls, assets, geometry, UI primitives
```

Source adaptation describes what a source supplies. It does not invent sensor
rules. The host owns ingestion/reset and session transitions. Migrated render
consumers receive presentation data rather than retrieving unrelated source
internals. A diagnostic attachment must not become a required model owner.

### D2 — Global spectator is the default; side meanings stay explicit

Keep global spectator as the working default. Distinguish **side emphasis or
filtering**, **side-observed information**, and **camera following**; these are
different operations. Current BLUE/RED is a partial 2D map display policy, not
a promise of application-wide side-observed information.

Do not silently redefine or remove that existing mode. Until a later scope
change is reviewed, preserve its conservative missile gate and identify its
map-local extent. A later mode advertised as side-observed should use a coherent
context across participating map/3D/list/detail consumers. Clearly identified
global summaries may coexist. The exact panel membership and observer-facing
labels are implementation-issue decisions, not a new capability in this ADR.

### D3 — Availability and provenance are part of presentation meaning

Known `0`, known `false`, and a known-empty result differ from not supplied or
not supported by a source. Preserve useful values, but do not fabricate speed,
health or clear EW state to make a panel look complete. Preserve distinctions
between source facts, observations, configured cues and derived summaries.

Start with simple values plus the minimum availability/provenance description
needed by the first slice. The following is an adapter-local design example,
**not a new JSON payload, schema, endpoint or literal field-name commitment**:

| Input meaning | Display result |
| --- | --- |
| Measured speed `0` | `0 m/s` |
| Speed absent from a recorded source | `—` with an unavailable explanation |
| Source reports ECM `false` | `OFF` |
| Source supplies no ECM telemetry | `—`, not `OFF` |
| Source supports contacts and reports an empty set | No current reported contacts |
| Source supplies no contact capability | Contact information unavailable; no inference about real activity |
| Configured range cue | Identify it as configured coverage, not an observed detection |

Do not blanket-clear legitimate global spectator truth. Purpose and provenance,
not the word “truth”, determine whether information belongs in the product.
Additive metadata may retain the existing wire version; changing field meaning
requires an explicit compatibility/version decision, not a silent v1 rewrite.

### D4 — Unit facts and contact reports have different information sets

A complete unit and an observed contact may share presentation primitives but
need not have the same details. If a mode promises observed information, its
contact position/label comes from the observation contract. A linked target ID
is not permission for a renderer to fill unknown contact fields from truth.

Use the same projected object identity and position for fit/draw/pick/focus.
On scope/source reset or disappearance, validate or clear selection; never
silently select a different object with a reused ID. Source/session generation
and observer context must be considered when defining identity. Exact key
encoding, stale-contact lifetime and field layout remain deferred.

### D5 — Source time and local history preview remain distinct

Treat these as independent axes:
- **Source**: live runtime versus recorded-artifact playback.
- **Scope**: global, side emphasis/filtering, or supported observed information.
- **Time**: current source time versus the local log/timeline preview cursor.

Current source time may itself be recorded playback time. Existing local preview
does not move the map, 3D, mission, selected-unit details or force counts back in
time. Keep that behavior until a separately scoped full historical-presentation
design addresses all consumers and state reconstruction. Preserve existing
CSG/Air artifact playback; do not describe local ring-buffer preview as seek.

### D6 — Events distinguish source evidence from presentation inference

Observed launches, source-reported damage and frame-delta hints may be useful
observer information. Identify their origin. In a future migrated event model,
disappearance alone should mean removal/loss of reporting, not a confirmed
kill. The [current delta-derived messages](../../../examples/viz/web_viz/static/js/spectator.js#L80-L179)
are an inventory finding, not an event-authority contract to freeze unchanged.
Authoritative adjudication remains with its source; no new combat rule belongs
in presentation. Event IDs, deduplication and wording are sized with the event
slice rather than designed as a new event platform here.

### D7 — Isolate actual diagnostics, not ordinary observer features

Make mutable DevTools exposure, action/reward traces and detailed controller
reports optional development concerns. Keep operational errors, resource
failures and useful source explanations available to ordinary observers.
Mission/telemetry panels, global truth, 3D inspection and time controls are not
automatically diagnostic just because they show detailed data. Do not remove
model-driven scenes or duplicate their execution in a debugger.

### D8 — Incremental compatibility and evidence

Maintain current entrypoints, source controls and validated profiles while
migrating one consumer group at a time. Test a small pure selector extraction
before changing information semantics. Migrated consumers must not fall back
to raw fields when projection says unavailable. Define ownership/reset before
adding a second cache. A documentation merge accepts no runtime implementation
claim; acceptance of each behavior belongs to its implementation PR.

## 4. Current-to-target presentation matrix

All current entries below describe the inspected baseline, including known
limitations. “Target” is a working direction, not shipped behavior. Availability
and source provenance from D3 apply to every row.

| Surface | Current scope and time | Working target / decision point |
| --- | --- | --- |
| 2D map units and trails | GOD global; BLUE/RED map gates; current source time. Own truth trails only in restricted views. | Preserve #394 gates. Later observed contacts use reported coordinates/details and common fit/draw/pick/focus projection; no fabricated prior truth trail. |
| Weapons, target lines and TTI | GOD only when weapons layer enabled; BLUE/RED hides all, including friendly missiles. | Retain conservative behavior until source ownership/capability and a reviewed product decision justify a change. |
| 3D scene, unit list and focused details | Global current source state; BLUE/RED button does not scope them. Some missing values use defaults. | Clearly label current scope. Migrate availability first; product-wide observed modes require agreed membership and consistent selection. |
| Force counts | Global, current source time even during local preview; missing HP defaults to alive. | Keep valid global summary. Make unavailable health explicit rather than silently certifying an alive count; exact counting/label policy belongs to its slice. |
| Combat log and timeline | Global events; local cursor previews log/time marker while new source frames continue. | Preserve independent cursor, expiration and return-to-current behavior; distinguish reported from inferred events. |
| Mission status and transition list | Current source status; independent of the local preview cursor. | Keep this distinction visible; do not imply historical mission reconstruction. |
| Sensor rings and datalinks | Global overlays from the legacy loop; some ranges/links are configured or constructed cues. Native CSG overlay arrays are empty. | Identify provenance/capability. Empty unsupported input is not “no sensors/links”; choose scope before filtering, without inventing simulation rules. |
| Recorded-source playback | Existing CSG/Air artifact/session paths advance source frames with controls. | Preserve as an input capability distinct from local preview and arbitrary full-scene seeking. |
| Diagnostics | DevTools hook plus logs mixed with normal code. | Optional attachment, with ordinary presentation and operational feedback intact. |

Relevant source limitations: [Air replay projection](../../../examples/viz/runtime/viz_session.py#L169-L207)
currently fills speed/HP defaults; [native CSG overlays](../../../examples/viz/runtime/viz_session.py#L1030-L1034)
do not provide telemetry; [focused display](../../../examples/viz/web_viz/static/js/ui-shell.js#L643-L665)
defaults missing values; [rings/links](../../../examples/viz/runtime/viz_session.py#L2464-L2504)
include constructed cues. [Contact-admitted map labels](../../../examples/viz/web_viz/static/js/tactical-map.js#L1097-L1122)
still read truth-backed fields. These are carried-forward #491 questions, not
claims of new #394 regressions or fixes made by this document.

## 5. Representative journeys and acceptance examples

1. **Global observation:** load a supported scenario/profile, understand forces,
   movement and events, select a unit. Global information remains available with
   meaningful detail and provenance; no diagnostic toggle is required.
2. **Incomplete recorded data:** position is available, speed/health/EW are not.
   Show the position without manufacturing a stopped, healthy, clear-warning
   state. Actual zero speed, zero health and explicit false remain distinguishable.
3. **Contact presentation:** report position differs deliberately from target
   truth. In an observed mode, marker, hit test and details agree on that report;
   unknown target details remain unavailable. Global mode still has global facts.
4. **History preview during updates:** drag the log cursor while source frames
   arrive, then return to current. Map/3D/details/mission/forces continue on the
   current source clock; cursor retention, eviction and stale links stay correct.
5. **Source reset:** reload a profile or switch a recording. Clear old samples,
   cursor/selection and source identity as appropriate; no cross-session object
   or event reuse. Keep load/stop resource behavior intact.

These examples are acceptance inputs for later implementation, not assertions
that all of them already pass on the inspected baseline.

## 6. Implementation-sized backlog and decision checkpoints

The IDs below are scoped work-package descriptions, not claims that separate
GitHub issues/PRs already exist. Open implementation issues as each slice is
started, referencing #492 and this ADR. Refine field names and module placement
there without blocking the first reversible extraction on a complete schema.

| Package | Dependency and scope | Proportionate acceptance / decisions before behavior changes |
| --- | --- | --- |
| S1 — pure selectors and selection seam | After design review; extract classification/view helpers from UI/map/history cycles, preserve behavior. | Existing positive/negative map gates and normal selection pass; pure helpers load without UI/WebGL. No unannounced whole-UI FoW. |
| S2 — availability-aware selected-unit summary | After S1; normalize native CSG, Air recording and legacy source capabilities; migrate focused summary plus one map consumer. | Known zero/false vs missing/unsupported fixtures and actual-module browser assertions. Choose additive metadata or explicit version transition; maintain old source support. |
| S3 — source ingest and shared sampling | After S1, coordinated with S2; separate frame ingestion/live model from Three.js samples and lifecycle objects. | Map-only frame/smoothing test needs no WebGL initialization; 2D/3D sample positions agree; remove/reset/focus/profile transitions remain correct. |
| S4 — coherent scope and overlay semantics | After S2/S3 for participating consumers; implement the approved subset of the matrix. | Choose map-local labels versus broader observed-mode membership explicitly. Test deliberately divergent contact/truth, global return, lists/details, ring/link provenance and weapon tradeoff. |
| S5 — history/event model and chrome | After S1, attach to S3 when available; isolate cursor/retention and event derivation from DOM/map without adding seek. | Retention caps, tick rollback, eviction/stale links, reported/inferred events and current-vs-preview clocks; no simulation command from history selection. |
| S6 — diagnostics/source dependency isolation | After design review; independent of S2 where ownership does not overlap. | Normal presentation works without `vizDebug`/controller traces; native/recorded source import does not pull unrelated policy packages; model-driven source and operational errors remain usable. |

First implementation recommendation: **S1, then the bounded S2 vertical slice**.
Avoid a simultaneous rewrite of transport, stores, both renderers and history.
Full scene seek/reconstruction, a separate debugger and physical deployment
separation remain separate proposals justified by actual need.

Verification authority:
- This design PR: bilingual parity, source/link review, documentation-only diff.
- Pure model/projection changes: deterministic source fixtures and reset/identity
  tests; no new testing framework merely for this work.
- Browser behavior: reuse the existing pytest/Playwright offline real-module
  pattern, with positive and negative cases. Report dependency skips explicitly.
- Source/host integration: compatible local `ef_py`, one native spectator and one
  recorded profile through the real session/server boundary when that boundary
  changes; preserve relevant legacy/model-source coverage.
- Applicable current-head CI remains required. Optional offline browser success,
  native CI and a running-application smoke are distinct evidence, not substitutes.

## 7. Design-phase checklist mapping and consequences

| #492 design criterion | Evidence in this proposal |
| --- | --- |
| Purpose, boundaries and non-goals | Sections 1 and 3, D1/D7 |
| Presentation/shared/diagnostic inventory | Section 2 |
| Coupling and minimum reusable separation | Section 2 concrete seams, D1, S1/S3/S6 |
| Carry forward #491 without claiming implementation | Section 4 matrix and S2/S4/S5 |
| Live, preview and future replay semantics | D5, section 4, journeys 4/5 |
| Separately scoped work and proportionate verification | Section 6 |

Benefits: clearer observer promises, fewer accidental fallback semantics and
renderer dependencies, and reusable source/render infrastructure. Costs:
temporary adapters and mixed migrated/unmigrated consumers require explicit
scope labels and compatibility tests. The detailed scope labels, contact key
format, stale-information policy and overlay treatment can evolve in their
slices; changes to observer promises must update the matrix and tests together.

For current operation rather than target architecture, see the
[visualization guide](../../operations/howto/visualization_guide.md).
