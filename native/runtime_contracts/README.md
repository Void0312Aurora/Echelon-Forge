# Standalone native Runtime Identity value contracts

`EchelonForge::runtime_contracts` is the source-level C++20 identity value
library owned by [the Runtime contract boundary](../../src/runtime/contracts/README.md).
The standalone project builds the same `ef_runtime_contracts` target and sources
as the integrated EF project. Only an explicit configure of this directory
enables an independent installable package. It does not change EF's ordinary
install or Python wheel.

## Build and install

Use CMake 3.20 or later and a compatible C++20 compiler. No Python, JSON
library, EF Core, or dependency download is needed.

```sh
cmake -S native/runtime_contracts -B /path/to/contracts-build -DCMAKE_BUILD_TYPE=Release
cmake --build /path/to/contracts-build --config Release
cmake --install /path/to/contracts-build --config Release --prefix /path/to/contracts
```

The install has the public identity header and its generated include closure,
the static library, relocatable CMake package metadata, and EF license/notices.
Use a fresh prefix; the commands above neither produce a full Consumer SDK nor
make the private Facade or passive identity JSON artifact adapter public.

Example consumer project, built separately from EF:

```cmake
cmake_minimum_required(VERSION 3.20)
project(MyConsumer LANGUAGES CXX)
find_package(EchelonForgeRuntimeContracts 0.2.0 EXACT CONFIG REQUIRED)
add_executable(my_consumer main.cpp)
target_link_libraries(my_consumer PRIVATE EchelonForge::runtime_contracts)
```

```cpp
#include <echelon_forge/runtime_contracts/runtime_identity.h>

int main() {
    namespace rtc = echelon_forge::runtime_contracts::v1;
    return rtc::runtime_identity_contract_generation() ==
        rtc::kRuntimeIdentityContractGeneration ? 0 : 1;
}
```

Configure that project with `-DCMAKE_PREFIX_PATH=/path/to/contracts`. The
package version is separate from the `v1` identity contract generation; an
exact CMake package version match is not a binary ABI guarantee. At release,
review this standalone project’s version and the external consumer fixture’s
explicit required version against the intended source release. Rebuild
consumers against the matching source/install and with compatible compiler,
architecture, configuration and C++ runtime. Other public consumers, live
owner validation and supported deployment/reader profiles remain independently
qualified work; values alone never grant access, a lease, or freshness. Native
object representations are not wire/storage or canonical artifact bytes.

## Optional C11 and foreign-function value interface candidate

The standalone project also supports an explicitly selected **candidate**
shared library for the already-maintained detached Runtime Identity v1
values. Build a fresh prefix with `-DEF_BUILD_RUNTIME_IDENTITY_C_API=ON`.
The default C++ static-only install and integrated CMO/Python product remain
unchanged. The additional CMake target is `EchelonForge::runtime_identity_c`;
include `echelon_forge/runtime_contracts/runtime_identity_c.h` from C11 or FFI.
The target is not a live Host, and the existing proposed stable **service** ABI
in the [distribution ADR](../../docs/decisions/consumer_sdk_distribution_and_interface_adr.md)
remains held pending actual service/lifetime qualification.

The header specifies the versioned, scalar-word input convention and exact
failure statuses. The wrapper reads typed `uint64_t` values through the same
canonical generated field lists and delegates shape/equality to the real C++
value contract; it does not reinterpret struct bytes, introduce a second schema,
transfer ownership or validate permissions. This is a call-only convention,
never a persisted or transmitted encoding. The P3-B artifact stays unchanged.

```cmake
project(CValueConsumer LANGUAGES C)
find_package(EchelonForgeRuntimeContracts 0.2.0 EXACT CONFIG REQUIRED)
add_executable(my_consumer main.c)
target_link_libraries(my_consumer PRIVATE EchelonForge::runtime_identity_c)
```

```c
#include <echelon_forge/runtime_contracts/runtime_identity_c.h>
int main(void) {
    const uint64_t words[] = {1, 2};
    uint32_t valid = 0;
    uint32_t status = ef_runtime_identity_c_v1_well_formed(
        EF_RUNTIME_IDENTITY_C_GENERATION_V1, EF_RUNTIME_IDENTITY_C_IDENTITY128,
        words, 2, &valid);
    return (status == EF_RUNTIME_IDENTITY_C_OK && valid == 1) ? 0 : 1;
}
```

The same-build C candidate is qualified by an independently compiled C11
consumer for all eight identity kinds, malformed shapes, exact counts,
full-width integers, equality and version/kind/argument refusal; an independent
Python ctypes process also loads the exact relocated shared library and exercises
all eight kinds, each scalar position, zero-shape versus equality, and unchanged
output on incompatible generation or word counts. Windows
consumers arrange access to the installed DLL directory (the verification
subprocess does this explicitly); no source checkout or private engine symbol
is needed. No cross-version/cross-compiler ABI or live owner support is claimed.


## Qualification

The existing native identity-contract executable source is also used as an
external consumer of the installed package. Run the independent build/install,
relocation, package inventory, version refusal and consumer test. The probe
retains the default C++-only qualification and independently builds, relocates
and checks the opt-in C/FFI candidate:

```sh
python -I -S -B tests/architecture/build_system/runtime_contracts_distribution_probe.py "$PWD"
```

The script requires CMake and a C++20 toolchain on PATH; its temporary build
and consumer projects are outside the source tree. CI runs it against the
already verified extracted source archive in the existing Linux and Windows
production-wheel source qualification steps. It reports installed hashes and
the actual qualification scope; it does not certify a wheel, live runtime,
cross-release ABI or all platforms. The integrated boundary verifier separately
continues to prohibit both library and header/package installs into the normal
EF build.
