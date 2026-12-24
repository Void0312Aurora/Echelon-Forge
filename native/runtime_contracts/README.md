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

## Qualification

The existing native identity-contract executable source is also used as an
external consumer of the installed package. Run the independent build/install,
relocation, package inventory, version refusal and consumer test:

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
