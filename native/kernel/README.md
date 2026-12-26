# Native kernel foundation

This directory owns the same-build, domain-neutral C++20 foundation in namespace
`echelon_forge::kernel`. The
[final K1 scope freeze and K2 approval](<https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7704666608>)
authorize this extraction. Approval of the design is not acceptance of every
later migration or a record that the commands below have passed.

## Minimal usage

The supported order is register, freeze, prepare, realize, borrow, stop. This is
the marked section of the outside-tree [consumer](<consumer/main.cpp>), which is
compiled and run as described [below](#real-outside-tree-source-consumer):

```cpp
#include <echelon_forge/kernel/lifecycle.h>

namespace kernel = echelon_forge::kernel;

struct Clock {
    int ticks = 41;
};

// A provider owns its service and hands it out as exactly the declared type.
class ClockInstance final : public kernel::ProviderInstance {
  public:
    void *query_service(std::string_view key, const std::type_info &type) noexcept override {
        return key == "clock" ? kernel::typed_service(clock_, type) : nullptr;
    }

  private:
    Clock clock_;
};

class ClockFactory final : public kernel::ProviderFactory {
  public:
    kernel::FactoryDeclaration declaration() const override {
        return {{"example", "clock-factory", std::nullopt},
                "clock-factory-v1",
                {{"clock", &typeid(Clock)}}};
    }
    kernel::Result<std::unique_ptr<kernel::ProviderInstance>>
    construct(kernel::ConstructionContext &) override {
        return kernel::Result<std::unique_ptr<kernel::ProviderInstance>>::success(
            std::make_unique<ClockInstance>());
    }
};

kernel::Result<int> read_clock_once() {
    using Reading = kernel::Result<int>;

    // 1. Register every factory, then freeze the catalog.
    kernel::FactoryCatalog catalog;
    auto status = catalog.register_factory(std::make_shared<ClockFactory>());
    if (status) {
        status = catalog.freeze();
    }
    if (!status) {
        return Reading::failure(status.error());
    }

    // 2. Describe the composition: one provider, one external consumer, and the
    //    explicit binding between them. Nothing is constructed yet.
    const kernel::ConsumerKey display{"application", "display"};
    kernel::LifecyclePlan plan;
    plan.scopes.ancestor_first = {"session"};
    plan.providers.push_back({"wall-clock",
                              {"example", "clock-factory", std::nullopt},
                              "clock-factory-v1",
                              "session",
                              "",
                              {"clock"},
                              {}});
    plan.external_consumers.push_back({display, {{"clock", &typeid(Clock)}}});
    plan.bindings.push_back({display, "clock", "wall-clock"});
    plan.claimed_construction_order = {"wall-clock"};
    auto prepared = kernel::prepare_lifecycle(std::move(plan), catalog);
    if (!prepared) {
        return Reading::failure(prepared.error());
    }

    // 3. Construct the providers and publish them together, or not at all.
    auto session = kernel::realize(std::move(prepared).value());
    if (!session) {
        return Reading::failure(session.error());
    }

    // 4. Borrow the service. The borrow owns nothing, so check it at each use.
    const auto clock = session.value().service_for<Clock>(display, "clock");
    int reading = 0;
    if (auto *live = clock.try_get()) {
        reading = ++live->ticks;
    }

    // 5. Stop once every user is done. The borrow is invalid from here on.
    session.value().stop();
    return clock.valid() ? Reading::failure({"example.live_borrow", {}, {}, {}})
                         : Reading::success(reading);
}
```

- Test a `Result` or `Status` before reading `value()` or `error()`; the wrong
  alternative throws.
- `claimed_construction_order` must equal the complete dependency order, and every
  required service needs one binding. Preparation reports a mismatch before any
  provider is constructed.
- A `BorrowedService` neither extends its provider's lifetime nor locks it. Finish
  all use, and drop raw pointers, before `replace_suffix()` or `stop()`.
- The prepared plan retains the factories it selected, so the catalog need not
  outlive it. A factory must keep returning the declaration it registered with.

The consumer's `check_lifecycle()` extends this with staged effects and rollback,
and `check_declarations_and_graph()` covers declarations and explicit binding
without a lifecycle.

## Ownership and public targets

| Target / alias | Responsibility and dependency boundary |
| --- | --- |
| `ef_kernel` / `EchelonForge::kernel` | Compiled declarations, exact reference binding, deterministic dependency ordering, raw-byte SHA-256, size-checked file bytes, factory catalog, construction context, borrowed services, staged effects and finite linear-scope lifecycle. C++20 standard library only. |
| `ef_kernel_json` / `EchelonForge::kernel_json` | Optional compiled immutable structural JSON document/cursor, typed reads and integer/UTF-16 identity emission. Links the core and a privately pinned nlohmann backend; public headers expose no nlohmann types. |
| `ef_kernel_test` | Focused core behavior tests, with this directory's own doctest [test main](<tests/test_main.cpp>). Registered as CTest `kernel_core` with fast/nightly labels. |
| `ef_kernel_json_test` | Optional structural JSON behavior tests. Registered as CTest `kernel_json` with fast/nightly labels. |

Consumers include only `echelon_forge/kernel/<semantic>.h` from the
[public header tree](<include/echelon_forge/kernel>). Neither the repository's
whole public include root nor its private source root is exported. These targets
are source/build-tree facilities, not an installed SDK, cross-release ABI,
dynamic plugin loader, scheduler or execution authority. No kernel headers,
static archives or CMake package metadata are installed by this subproject.

The concrete public contracts are:

- [result.h](<include/echelon_forge/kernel/result.h>): move-capable `Result<T>`,
  `Status` and `Diagnostic{code,path,subject,detail}`. Check `ok()` or the explicit
  Boolean conversion before selecting `value()` or `error()`.
- [declarations.h](<include/echelon_forge/kernel/declarations.h>): copied metadata,
  exact namespace/local-ID/optional-version keys, one-way freeze and explicit
  binding. An absent version is exactly unversioned, not latest. Duplicate
  registration fails without mutation. Raw registration permits later forward
  binding; `register_bound` checks already registered targets before appending.
  Kind, exact version and both content-pin fields are checked. A failed report
  exposes issues, never usable partial bindings. Payload indices refer only to
  the associated owner snapshot. `register_bound`, content pins and the bindings
  of a successful report have no production C++ consumer yet: they stay as the
  native side of the contract that the
  [conformance probe](<../../tests/composition/native/contract_probe.cpp>) compares
  with its Python counterpart, which has real consumers.
- [graph.h](<include/echelon_forge/kernel/graph.h>) and
  [text.h](<include/echelon_forge/kernel/text.h>): Kahn ordering with unsigned UTF-8
  byte tie-breaking, explicit duplicate/endpoint errors and deduplicated edges.
  Positive-indegree residual nodes include blocked descendants; they are not an
  SCC or minimal-cycle report. Structural names are nonempty UTF-8 without NUL,
  not a universal domain identifier grammar or normalization policy.
- [hash.h](<include/echelon_forge/kernel/hash.h>): the relocated existing SHA-256
  implementation hashes exact bytes, including embedded NUL. It reads its input
  in place, retains uint64 bit-length arithmetic and emits exactly 64 lowercase
  hexadecimal characters independently of the process locale. Field selection,
  encoding, domain prefixes and admission remain caller-owned; a digest is not authenticity.
- [file_bytes.h](<include/echelon_forge/kernel/file_bytes.h>): the relocated
  existing size-checked regular-file byte read and exact resolved-child check.
  Containment ignores trailing separators and supports filesystem roots while
  retaining other exact spelling distinctions. File-kind/size errors fail the read.
  Path choice/resolution, pin comparison, diagnostics and admission stay
  caller-owned. It does not guarantee
  atomic filesystem selection or authenticate a payload.
- [lifecycle.h](<include/echelon_forge/kernel/lifecycle.h>): frozen complete factory
  metadata, prepared non-forgeable plans, typed synchronous borrows and
  candidate-before-commit lifecycle. Failure releases effects before their
  instances in reverse order; stop is idempotent. Successful suffix replacement
  invalidates retired borrows and advances affected scope generations. External
  publication overlap requires explicit effect handover support. A provider's
  `query_service()` returns an untyped pointer that must point to exactly the
  requested type; `typed_service()` performs that conversion.
- [json.h](<include/echelon_forge/kernel/json.h>): immutable owning documents and
  synchronous non-owning cursors. Duplicate decoded object names are rejected,
  including literal/escaped equivalents. Signed, unsigned and lexical floating
  numbers stay distinct; integer reads never coerce `1.0`, `1e0` or `-0.0`.
  `read_uint64` admits the full nonnegative integer range (including integer
  `-0` as zero); negative integers and non-integer kinds are refused. This
  typed read does not extend the narrower canonical JSON identity number range.
  Byte/depth limits are optional and unset by default. Exact-object diagnostics
  report extras before missing fields; an explicit missing-field order preserves
  an owner's declared ordering when needed. No mutable writer or schema is introduced.
- [identity.h](<include/echelon_forge/kernel/identity.h>): optional integer-only
  canonical JSON v2 value emission, Unicode scalars/no NFC, UTF-16 object-key
  order and recursive integers in `[-9007199254740991, 9007199254740991]`.
  It consumes the existing immutable cursor and does not narrow structural
  parsing or direct Runtime v1 int64 admission. Owners retain BOM and lexical
  fraction/exponent/negative-zero rejection: a parsed cursor does not preserve
  every original token. This is not a native full-binary64 renderer.
  [text.h](<include/echelon_forge/kernel/text.h>) additionally exposes scalar
  UTF-8 to UTF-16 sort keys, allowing JSON empty/NUL text without changing the
  separate structural-name restrictions.

Lifecycle control serialization does not make concurrent service use safe. A
`BorrowedService<T>` neither pins its instance/module nor leases active readers.
Owners quiesce workers and finish all raw-pointer borrows before replacement or
stop. For a published/frozen Session's public synchronous `root_service()` and
`service_for()` lookups, a `query_service()` callback cannot replace that Session:
re-entrant replacement returns `kernel.lifecycle.operation_in_progress`. Stop
requested during those lookups, including public-wrapper destruction, is deferred
until the outermost nested public lookup unwinds, keeping active provider
callbacks alive; the outer lookup then returns an invalid borrow. This guarantee
does not apply to construction-context service queries or other transaction
callbacks: recursive stop during construction/replacement transactions remains
a no-op. This is synchronous callback protection, not a lease extending beyond
lookup or concurrent service use.
`require_root_service()` is the same root lookup for a caller that must report why
it got no borrow: unknown provider, unselected key, another native type, a null
answer from the provider, a replacement in progress or a stopped Session.
Only the prepared final publication swap is allocation-free/no-throw;
parsing, preparation, staging, diagnostics and construction allocate. There is no
whole-world transaction or guaranteed out-of-memory diagnostic.

Runtime retains serialized DTOs, schema/profile identity, admission, its exact
scope/service vocabulary, provider thunks, native publication and simulation
truth. The foundation does not discover or include those owners.

## Results, exceptions and API preconditions

`Result<T>` and `Status` represent an operation's documented validation or
lifecycle failure, not a universal exception boundary. A successful result owns
its value; a failed result owns its `Diagnostic`. Inspect `ok()` or the explicit
Boolean conversion before accessing that alternative. Calling `value()` on a
failure or `error()` on a success throws `std::bad_variant_access`; it does not
return a second diagnostic. A moved-from payload has its own type's moved-from
state even when the result still selects success. The existing
[Result tests](<tests/test_result.cpp>) exercise checked access, move-only values
and failure-preserving assignment.

| Boundary | Existing failure behavior |
| --- | --- |
| Declarations, references, ordering, structural JSON and integer identity | Return the documented validation diagnostics. A `Result` return does not translate every allocation, standard-library or backend exception. The file reader instead uses a Boolean for its documented read failures. |
| Factory declaration during registration or lifecycle checking | Callback exceptions are translated to the relevant catalog/lifecycle diagnostic. Metadata validation and diagnostic construction can themselves allocate. |
| Provider construction and effect commit | Callback exceptions are translated to construction/commit failures. The existing guards compensate staged effects and candidates before an unsuccessful realization or replacement exits. |
| `realize()` and `replace_suffix()` | Catch exceptions inside their transaction boundaries and attempt to return a construction-failure diagnostic. Setup outside a catch and creating that diagnostic can still throw. This is not guaranteed recovery from allocation failure. |
| `noexcept` operations and callbacks | Exceptions must not escape. In particular `query_service()`, effect rollback/dispose and destructors must honor their no-throw contracts; an escaping exception terminates rather than becoming a `Result`. |

Only the final prepared publication swap is allocation-free/no-throw; these
contracts do not make preparation, lookup, staging or diagnostic formatting
allocation-free. The exception policy does not widen the rollback guarantee to
irreversible external effects or create a whole-world transaction. A factory
must still transfer compensatable effects through the construction context and
meet the handover contract before overlapping publication.

Access preconditions remain distinct from input validation. A `JsonCursor` is a
borrow: its document storage must remain alive and unchanged, and a moved-from
document may only be destroyed or assigned another document. A
`BorrowedService<T>` is also non-owning: check it before access and quiesce users
before lifecycle changes. Violating a lifetime precondition is not a supported
path to a diagnostic. See the [JSON header](<include/echelon_forge/kernel/json.h>)
and [lifecycle header](<include/echelon_forge/kernel/lifecycle.h>) for the specific
borrow and callback boundaries.

## Factory, plan and session concurrency

Synchronization follows the existing ownership boundaries; shared ownership is
not shared synchronization:

- **Catalog:** The owner serializes registration, freeze, moves and destruction
  against readers. After freeze, copied declaration metadata is immutable.
  Freezing does not freeze the actual `ProviderFactory` object: its live
  declaration is checked against the retained snapshot when preparing and
  executing a plan. The factory declaration must remain stable, including all
  offered service types.
- **Prepared plan:** Copies share immutable plan data and retain the selected
  factory objects independently of the catalog's lifetime. Distinct copies may
  be used to create independent sessions; moving or assigning one handle still
  requires ordinary caller synchronization against access to that handle. The
  plan is not a factory clone, a worker pool or a cross-session lock.
- **Shared factory:** Multiple plans, sessions or catalogs may refer to the same
  factory. The caller/factory owner must externally serialize those uses, or the
  factory must support overlapping `declaration()` and `construct()` calls and
  synchronize its own mutable state. A `const declaration()` method alone is not
  such a guarantee. Metadata mutation checks detect contract drift; they are
  not race detection or permission for concurrent writes. Shared external state
  touched by construction, effects or services needs its own owner coordination.
- **Session:** The session's recursive mutex serializes its own control and
  synchronous service-query operations, including callbacks. Other sessions
  have different mutexes; `realize()` has no existing session to lock. Same-session
  control serialization therefore provides no cross-session factory guarantee.
  The [lifecycle tests](<tests/test_lifecycle.cpp>) exercise callback reentrancy,
  wrapper lifetime and same-session control serialization, not arbitrary
  factory thread safety.
- **Wrappers and borrows:** Keep wrappers and borrowed storage alive for every
  operation. In-flight same-thread callbacks may move/destroy their public
  session wrapper under the documented lifetime protection; this does not allow
  unsynchronized moves/destruction from another thread. A returned service
  pointer has no reader lease. Finish service use at the owner barrier before
  replacement/stop; a validity check is not protection against concurrent
  retirement or a promise that the service implementation is thread-safe.

No global lock, installed-SDK/cross-release ABI guarantee or automatic service
thread-safety is implied. A source consumer that shares factories chooses and
enforces its own external serialization or factory-local synchronization.

## JSON parsing resource-use contract

`parse_json()` accepts optional `max_bytes` and `max_depth` budgets; both are
unset by default. A configured byte budget rejects oversized input before any
parse pass. Depth counts the root value as zero, and the preflight checks both
container and scalar values, so an empty root object/array fits depth zero while
its child values do not.

The supported range is an ingress decision. The standalone reader chooses no
universal size/depth ceiling, and no project-wide supported-document maximum or
parser latency/memory SLA is implied here. Every owner that reads input it did not
produce through `parse_json()` sets its own budget, because later traversal of the
admitted document, such as canonical emission, may recurse once per level.
The current owners are:

- Runtime contracts (manifest, configuration, projection, Authority, closed plan):
  320 levels and 8 MiB in
  [`json_ingress.h`](<../../src/runtime/contracts/json_ingress.h>);
- identity artifacts: 16 levels and 4 KiB in
  [`runtime_identity_artifact.cpp`](<../../src/runtime/contracts/identity_artifacts/runtime_identity_artifact.cpp>).

Runtime contracts are admitted only through `json_ingress.h`; a
[static check](<../../tests/architecture/runtime_contracts/test_json_ingress.py>)
rejects any new direct parser call and lists the existing ones with the reason why
each needs no further budget.

Measured on Linux x86-64 (GCC 13, Release) with synthetic arrays, objects, keys,
strings and 319-level nesting from 1 to 16 MiB, cost followed input size in every
shape. Expect roughly:

| | Parsing | Canonical emission |
| --- | --- | --- |
| Time per MiB of input | up to 80 ms | up to 95 ms |
| Peak heap | up to 25 times the input | up to 20 times the input |
| Stack | below 10 KiB at any depth | 1 KiB per level, 311 KiB at 319 levels |

At the 8 MiB limit that is about half a second and 200 MiB for each pass. The
largest maintained execution plan (0.47 MiB) validates in 27 ms with 5 MiB of heap.
These are expectations for choosing limits, not a performance guarantee.

A new ingress picks a value above its deepest legitimate document and below what its
smallest supported thread stack can traverse; it does not raise another owner's.

After a raw-NUL scan, the structural reader runs the pinned backend's SAX parser
to reject duplicate decoded member names and enforce the optional depth budget;
on success it runs that backend again to materialize the immutable DOM. This
avoids a second parser implementation but requires two parser passes over
accepted input. During preflight, each active object retains an ordered set of
decoded member-name copies for duplicate detection. The final document owns the
parsed DOM; it is not a zero-copy/streaming reader. Cursor `members()` and paths
allocate additional ordered/member/path storage. Duplicate checks use logarithmic set
comparisons in each object's member count, with string-comparison work depending
on the key lengths. Preflight keeps only the current slot of each open container
and spells a path from those slots when it reports a diagnostic, so its storage
follows input size, not the product of size and depth. Cursors are different:
each one owns its full path, so a caller that descends through nested cursors
holds storage quadratic in depth. Set ingress byte/depth budgets to bound
admitted work; neither option is a time or memory quota. No behavior here converts
allocation or backend exceptions into universal limit diagnostics. Preserve
duplicate rejection and its first source-path diagnostic when changing internal
bookkeeping. Existing byte/depth and nested-reader cases are in the
[JSON tests](<tests/test_json.cpp>).

## JSON integer/UTF-16 canonicalization input contract

`parse_json()` preserves structural signed, unsigned and floating number kinds;
it does not choose a domain number profile. `canonical_json_integer_utf16()` is
a narrower, recursive **value** emitter over its cursor: null, Boolean, string,
arrays and objects, with each integer in `[-9007199254740991,
9007199254740991]`. It sorts decoded object keys by UTF-16 code units, keeps array
order and preserves Unicode scalar values without normalization. It is not a
fractional/binary64 renderer. A structural floating value fails with
`kernel.identity.noninteger_number`; a signed/unsigned value outside the stated
range fails with `kernel.identity.number_out_of_range`; diagnostics carry the
original cursor path and no partial string is returned. Recursive traversal and
output construction can use stack and allocate; no implicit default depth or
allocation-failure diagnostic is added to the emitter. Successful parsing alone
does not establish that arbitrary nesting fits the emitter's call stack: x86-64
Linux builds measured about 1 KiB of stack per level when optimized, up to
2.3 KiB unoptimized and 4.3 KiB under AddressSanitizer. Owners
must select ingress bounds suitable for both parsing and subsequent traversal;
the bounded regression cases are not an unlimited-depth guarantee.

Parsing loses source token spelling. In particular, structural parsing can
accept a leading UTF-8 BOM and `-0` as a numeric zero, and accepts floating
spellings such as `1.0` and `1e0` as floating values. The owning Authority
ingress rejects BOM and lexical negative zero before parsing and performs its
own number checks; a generic cursor cannot recover those original tokens.
Do not move those owner checks into the domain-neutral parser or claim that a
parse-then-canonicalize round trip proves they were performed.

`JsonCursor::member()` and `exact_object()` require lookup/required names to be
well-formed UTF-8 encoding Unicode scalars; empty strings and embedded NUL are
valid names. Member names produced from parsed JSON satisfy that requirement.
Malformed byte strings are outside the API precondition, not a promised
`Result` diagnostic. Their JSON quoting is for paths, not validation. Retain the
existing UTF-8 structural member order separately from the canonical emitter's
UTF-16 key order. The exact bytes and failure paths are covered by the
[identity tests](<tests/test_identity.cpp>) and [JSON tests](<tests/test_json.cpp>).

## Standalone configuration

Use CMake 3.20 or newer and a C++20 compiler. The standalone
[CMake entry](<CMakeLists.txt>) declares only `LANGUAGES CXX`; it performs no
Python, Node, Flecs, Threads, spdlog, nanobind, engine or GPU discovery. The actual
recursive-mutex lifecycle control uses the native standard-library toolchain;
there is no inherited `find_package(Threads)` step or worker creation here.
Parent toolchain, runtime-library and sanitizer settings stay parent-owned. The
subproject does not enable a compiler cache or override an existing launcher.

| Option | Default / behavior |
| --- | --- |
| `EF_KERNEL_WITH_JSON` | `ON` when configured directly, `OFF` when embedded unless the parent selects it. Only `ON` acquires nlohmann. |
| `EF_KERNEL_BUILD_TESTS` | Defaults to the parent's `BUILD_TESTING` when defined, otherwise `OFF`; a direct standalone configure includes CTest, whose normal default is `BUILD_TESTING=ON`. |
| `BUILD_TESTING` | `OFF` suppresses kernel tests and doctest acquisition even if `EF_KERNEL_BUILD_TESTS=ON`. Embedding projects include CTest at their own top level before adding the kernel if they want registered tests. |
| `EF_ENABLE_PROJECT_WARNINGS` | `ON`; the shared warning helper applies flags privately to maintained targets, with `-Wshadow` added for this directory's targets on GCC and Clang. |
| `CMAKE_COMPILE_WARNING_AS_ERROR` | CMake's own option (3.24 or newer), off by default. `ON` in a standalone configure makes warnings fail the kernel and its tests; dependencies here are header-only. Set by an embedding project it also covers that project's targets. |
| `EF_FETCHCONTENT_REVALIDATE_PINS` | `ON`; opt-out requires CMake 3.27 or newer. Source identity is still verified on every requested dependency use. |

From the repository root, use fresh binary directories. These commands work with
single- and multi-configuration generators; Windows callers first enter their
normal MSVC developer environment.

```sh
# JSON-free core and its nonempty executable test suite.
cmake -S native/kernel -B build-kernel-core -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON -DEF_KERNEL_BUILD_TESTS=ON -DEF_KERNEL_WITH_JSON=OFF
cmake --build build-kernel-core --config Release --target ef_kernel_test
ctest --test-dir build-kernel-core -C Release --output-on-failure --no-tests=error

# The same core plus the optional privately pinned JSON implementation/tests.
cmake -S native/kernel -B build-kernel-json -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON -DEF_KERNEL_BUILD_TESTS=ON -DEF_KERNEL_WITH_JSON=ON
cmake --build build-kernel-json --config Release --target ef_kernel_test ef_kernel_json_test
ctest --test-dir build-kernel-json -C Release --output-on-failure --no-tests=error

# Dependency-free core configuration: no tests and no JSON acquisition.
cmake -S native/kernel -B build-kernel-minimal -DBUILD_TESTING=OFF -DEF_KERNEL_WITH_JSON=OFF
cmake --build build-kernel-minimal --config Release --target ef_kernel
```

### Exact pins and offline sources

[kernel_dependencies.cmake](<../../cmake/kernel_dependencies.cmake>) is the single
shared declaration/acquisition source for root and standalone:

| Dependency | Exact Git revision | Requested by |
| --- | --- | --- |
| nlohmann_json | `9cca280a4d0ccf0c08f47a99aa71d1b0e52f8d03` | Optional JSON target only, unless another root-owned consumer requests it. |
| doctest | `1da23a3e8119ec5cce4f9388e91b065e20bf06f5` | Executable tests only. |

Including the helper has no acquisition/discovery side effects.
`ef_declare_kernel_dependencies()` declares both pins once;
`ef_make_kernel_dependency_available(nlohmann_json)` or
`ef_make_kernel_dependency_available(doctest)` acquires only the requested input.
Upstream SDK install rules and upstream test projects are not added. The root
build uses these same functions and
[project_warnings.cmake](<../../cmake/project_warnings.cmake>)'s
`ef_enable_project_warnings(target_name)`, not copied declarations or warning
bodies. Unrelated root dependency patches and pin checks remain root-owned.

For offline configuration, supply clean exact-pin Git checkouts, for example:

```sh
cmake -S native/kernel -B build-kernel-offline -DBUILD_TESTING=ON -DEF_KERNEL_WITH_JSON=ON -DFETCHCONTENT_SOURCE_DIR_NLOHMANN_JSON=/absolute/deps/json -DFETCHCONTENT_SOURCE_DIR_DOCTEST=/absolute/deps/doctest
```

The helper verifies each source is its actual repository root, `HEAD` equals the
declared commit, and no tracked or untracked source changes exist. It reports the
verified revision and path. A stale cache, wrong override, unverified archive
directory, arbitrary installed package or pre-created dependency target is not a
fallback. A Git executable is needed only when a pinned dependency is requested.
Read-only shared caches owned by another account are supported with an exact,
command-local `safe.directory` setting; no global Git configuration is changed.

The opt-in `-DEF_KERNEL_SHALLOW_FETCH=ON` requests the exact
declared commit with `git fetch --depth=1`, not a branch/tag. The checkout is
verified before publishing to the normal FetchContent source directory and
again through the existing owner. A successful warm configure revalidates the
existing checkout; a dirty or stale pin fails instead of being overwritten.
Use a fresh build directory for changed pins. Explicit source overrides keep
their original validation; fully disconnected mode never initiates a fetch.
Local CMake defaults retain the original acquisition path; the selected Fast/Kernel Smoke jobs enable the exact checkout explicitly.


## Real outside-tree source consumer

The [consumer CMake project](<consumer/CMakeLists.txt>) compiles its own local
[main.cpp](<consumer/main.cpp>) and links `EchelonForge::kernel`, plus
`EchelonForge::kernel_json` when selected. Copy **both** files into a source
directory outside the repository before configuring it. The project rejects
in-tree execution; it is not an in-project passthrough to a checkout source file.
The only source-location input is an explicit absolute `EF_KERNEL_SOURCE_DIR`.

For POSIX shells, from the repository root:

```sh
kernel_source="$(pwd)/native/kernel"
consumer_source="$(mktemp -d /tmp/ef-kernel-consumer-source.XXXXXX)"
consumer_build="$(mktemp -d /tmp/ef-kernel-consumer-build.XXXXXX)"
cp native/kernel/consumer/CMakeLists.txt native/kernel/consumer/main.cpp "$consumer_source/"
cmake -S "$consumer_source" -B "$consumer_build/core" -DEF_KERNEL_SOURCE_DIR="$kernel_source" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON -DEF_KERNEL_WITH_JSON=OFF
cmake --build "$consumer_build/core" --config Release --target ef_kernel_consumer
ctest --test-dir "$consumer_build/core" -C Release --output-on-failure --no-tests=error
cmake -S "$consumer_source" -B "$consumer_build/json" -DEF_KERNEL_SOURCE_DIR="$kernel_source" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON -DEF_KERNEL_WITH_JSON=ON
cmake --build "$consumer_build/json" --config Release --target ef_kernel_consumer
ctest --test-dir "$consumer_build/json" -C Release --output-on-failure --no-tests=error
```

For PowerShell, from the repository root in the MSVC environment:

```powershell
$kernelSource = (Resolve-Path native/kernel).Path
$consumerSource = Join-Path $env:TEMP ("ef-kernel-consumer-source-" + [guid]::NewGuid())
$consumerBuild = Join-Path $env:TEMP ("ef-kernel-consumer-build-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $consumerSource | Out-Null
Copy-Item native/kernel/consumer/CMakeLists.txt,native/kernel/consumer/main.cpp -Destination $consumerSource
cmake -S $consumerSource -B "$consumerBuild/core" "-DEF_KERNEL_SOURCE_DIR=$kernelSource" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON -DEF_KERNEL_WITH_JSON=OFF
cmake --build "$consumerBuild/core" --config Release --target ef_kernel_consumer
ctest --test-dir "$consumerBuild/core" -C Release --output-on-failure --no-tests=error
cmake -S $consumerSource -B "$consumerBuild/json" "-DEF_KERNEL_SOURCE_DIR=$kernelSource" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON -DEF_KERNEL_WITH_JSON=ON
cmake --build "$consumerBuild/json" --config Release --target ef_kernel_consumer
ctest --test-dir "$consumerBuild/json" -C Release --output-on-failure --no-tests=error
```

The executable uses runtime checks that remain active with `NDEBUG`: actual
declaration binding and duplicate/version/kind/pin/missing negatives, compiled
graph/hash calls, a real factory and publication effect, missing-service rejection,
typed borrow/type rejection, idempotent teardown, stale-handle rejection and
failed-commit rollback before instance destruction. JSON mode also exercises
typed reads, exact shape, decoded duplicate names and lexical-number rejection.
The consumer's own kernel tests default `OFF`, so core-only consumption needs no
third-party dependency; its CTest `kernel_consumer` still executes the consumer.
Additional CTests compile real expected-failure probes for a private implementation
include, Runtime's private domain and separate public include roots, the optional
JSON backend header and a missing core-library link. The generated checker first
requires a successful positive consumer build, then checks the failed probe's
actual named-header/missing-symbol diagnostic. A generic toolchain error is not
counted as a passed boundary test. Probe builds are excluded from ordinary builds
and serialized during CTest; no additional source files need copying. The checker
sets `LC_ALL=C` and `LANG=C` only for its build subprocesses so translated GNU
diagnostics do not change the required failure-category check.

Independent acceptance records clean configure, compilation, nonempty tests and
outside-tree consumer execution **separately**, for core-only and JSON-enabled
modes on Windows/MSVC and Linux/GCC. Include source/toolchain/cache/pin identity,
compiler include/link closure and meaningful private/domain include and forbidden
link negatives. A passing focused consumer is not application qualification.

Each kernel binary directory contains generated
`ef_kernel_boundary_manifest.txt` and, when enabled,
`ef_kernel_json_boundary_manifest.txt`. They capture actual target properties at
generation time, after parent mutations: sources, compile features/options,
include interfaces, direct/interface links and PIC. Language-conditioned compile
options are emitted separately as `<target>_compile_options_<config>_<language>.txt`
so configurations/languages do not overwrite each other's evaluated flags.
Combine these records with actual
compiler/link commands and CMake's generated `cmake_install.cmake` for the
no-SDK-install check; a property dump alone does not establish transitive closure.
For a static JSON archive, a private backend may appear as a `LINK_ONLY` interface
edge to complete downstream links; its include directories/types still remain
private compile requirements.

## Migration status and exact retirement duty

The foundation is independently consumable without Runtime. Runtime production
now uses the narrow [contracts](<../../src/runtime/contracts/README.md>) and
[lifecycle adapter](<../../src/runtime/composition/README.md>) over these targets.
Both static `ef_core`/`ef_facade` and separately compiled `ef_facade_backend`
consume actual kernel catalog, construction contexts, effects, borrowed services
and lifecycle sessions. The old mixed `ef_composition` route and local generic
catalog/context/handle/result/lifecycle bodies are retired, without permanent
forwarding shells. Authority depends only on the read-only Runtime contract
target; DTOs, admission, canonical profiles and concrete publication remain with
their domain owners.

The migration is accepted: the
[disposition](<../../docs/reference/architecture/composition_migration.md#migration-disposition>)
links the final #558 decision, its exact revision and its historical validation.
Later changes need their own validation.

A further migration covers actual includes/callers, both static/shared links, test
selectors, warnings, generated outputs, exports, install/package surfaces, CI and
living documentation together. Preserve full native owner/fault/authority and
facade regressions, inspect test-definition isolation and actual link/include
closure, and execute fresh wheel/sdist-derived outside-tree consumers. These are
additional migration gates, not replaced by the focused foundation commands.
