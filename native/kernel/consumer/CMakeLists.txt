cmake_minimum_required(VERSION 3.20)
project(EchelonForgeKernelConsumer LANGUAGES CXX)

# Copy this directory's two files to a source directory outside Echelon Forge.
# Neither the kernel location nor the executable source is inferred from the
# checkout: this project compiles its own local main.cpp through the public alias.
set(EF_KERNEL_SOURCE_DIR "" CACHE PATH "Absolute path to Echelon Forge native/kernel")
if (NOT IS_ABSOLUTE "${EF_KERNEL_SOURCE_DIR}"
    OR NOT EXISTS "${EF_KERNEL_SOURCE_DIR}/include/echelon_forge/kernel/lifecycle.h")
    message(FATAL_ERROR "Set EF_KERNEL_SOURCE_DIR to the absolute native/kernel source directory")
endif()
file(REAL_PATH "${EF_KERNEL_SOURCE_DIR}" _kernel_source)
get_filename_component(_ef_source_root "${_kernel_source}/../.." REALPATH)
file(RELATIVE_PATH _consumer_relative "${_ef_source_root}" "${CMAKE_CURRENT_SOURCE_DIR}")
if (NOT IS_ABSOLUTE "${_consumer_relative}" AND NOT _consumer_relative MATCHES "^\\.\\.(/|$)")
    message(FATAL_ERROR
        "This is a separate-source consumer. Copy CMakeLists.txt and main.cpp outside "
        "the Echelon Forge source tree before configuring it.")
endif()

include(CTest)
option(EF_KERNEL_BUILD_TESTS "Build the kernel's own tests in the consumer project" OFF)
option(EF_KERNEL_WITH_JSON "Also consume the optional structural JSON target" OFF)
add_subdirectory("${_kernel_source}" "${CMAKE_CURRENT_BINARY_DIR}/kernel")

add_executable(ef_kernel_consumer main.cpp)
target_link_libraries(ef_kernel_consumer PRIVATE EchelonForge::kernel)
set_target_properties(ef_kernel_consumer PROPERTIES CXX_EXTENSIONS OFF)
ef_enable_project_warnings(ef_kernel_consumer)
if (EF_KERNEL_WITH_JSON)
    target_link_libraries(ef_kernel_consumer PRIVATE EchelonForge::kernel_json)
    target_compile_definitions(ef_kernel_consumer PRIVATE EF_KERNEL_CONSUMER_WITH_JSON=1)
endif()

if (BUILD_TESTING)
    add_test(NAME kernel_consumer COMMAND ef_kernel_consumer)
    set_tests_properties(kernel_consumer PROPERTIES
        LABELS "native;kernel;consumer"
        FIXTURES_SETUP kernel_consumer_execution
    )

    # Generate probe TUs in the binary tree so the outside source project remains
    # exactly these two copied files. Negative builds are excluded from ALL and
    # executed individually; success would demonstrate a real boundary leak.
    set(_boundary_checker "${CMAKE_CURRENT_BINARY_DIR}/check_boundary_build.cmake")
    file(WRITE "${_boundary_checker}" [=[
# GNU diagnostics are translated according to the inherited locale. Keep both
# builds deterministic without changing the caller's environment or weakening
# the required named header/symbol and failure category below.
# Preserve the nested build output bytes on Windows: codepage decoding of an
# already-UTF-8 quote can otherwise consume the next ASCII header character.
execute_process(
    COMMAND "${CMAKE_COMMAND}" -E env LC_ALL=C LANG=C
        "${CMAKE_COMMAND}" --build "${BUILD_DIR}" --config "${BUILD_CONFIG}"
        --target ef_kernel_consumer
    RESULT_VARIABLE positive_result OUTPUT_VARIABLE positive_output ERROR_VARIABLE positive_error
    ENCODING NONE
)
if (NOT positive_result EQUAL 0)
    message(FATAL_ERROR "Positive consumer build failed; negative result has no boundary evidence:\n${positive_output}\n${positive_error}")
endif()
execute_process(
    COMMAND "${CMAKE_COMMAND}" -E env LC_ALL=C LANG=C
        "${CMAKE_COMMAND}" --build "${BUILD_DIR}" --config "${BUILD_CONFIG}"
        --target "${PROBE_TARGET}"
    RESULT_VARIABLE probe_result OUTPUT_VARIABLE probe_output ERROR_VARIABLE probe_error
    ENCODING NONE
)
set(diagnostics "${probe_output}\n${probe_error}")
if (probe_result EQUAL 0)
    message(FATAL_ERROR "Boundary leak: ${PROBE_TARGET} unexpectedly built successfully")
endif()
string(FIND "${diagnostics}" "${EXPECTED_TOKEN}" token_position)
if (token_position EQUAL -1)
    message(FATAL_ERROR "Probe failed for a different reason; missing '${EXPECTED_TOKEN}':\n${diagnostics}")
endif()
if (PROBE_CATEGORY STREQUAL "include")
    if (NOT diagnostics MATCHES "C1083|[Nn]o such file or directory|file not found")
        message(FATAL_ERROR "Probe did not fail with the expected missing-header diagnostic:\n${diagnostics}")
    endif()
elseif (PROBE_CATEGORY STREQUAL "link")
    if (NOT diagnostics MATCHES "LNK2019|LNK2001|[Uu]nresolved external|undefined reference|Undefined symbols")
        message(FATAL_ERROR "Probe did not fail with the expected missing-symbol diagnostic:\n${diagnostics}")
    endif()
else()
    message(FATAL_ERROR "Unknown probe category: ${PROBE_CATEGORY}")
endif()
message(STATUS "Verified expected ${PROBE_CATEGORY} failure: ${PROBE_TARGET}\n${diagnostics}")
]=])

    function(ef_kernel_include_boundary probe_name header)
        set(_source "${CMAKE_CURRENT_BINARY_DIR}/${probe_name}.cpp")
        file(WRITE "${_source}" "#include <${header}>\nint main() { return 0; }\n")
        add_executable(${probe_name} EXCLUDE_FROM_ALL "${_source}")
        target_link_libraries(${probe_name} PRIVATE EchelonForge::kernel)
        if (EF_KERNEL_WITH_JSON)
            target_link_libraries(${probe_name} PRIVATE EchelonForge::kernel_json)
        endif()
        add_test(NAME ${probe_name}
            COMMAND "${CMAKE_COMMAND}"
                "-DBUILD_DIR=${CMAKE_CURRENT_BINARY_DIR}"
                "-DBUILD_CONFIG=$<CONFIG>"
                "-DPROBE_TARGET=${probe_name}"
                "-DEXPECTED_TOKEN=${header}"
                -DPROBE_CATEGORY=include -P "${_boundary_checker}"
        )
        set_tests_properties(${probe_name} PROPERTIES
            LABELS "native;kernel;consumer;boundary"
            FIXTURES_REQUIRED kernel_consumer_execution
            RESOURCE_LOCK kernel_consumer_build
        )
    endfunction()

    # Each header/file really exists outside the supported public include root.
    ef_kernel_include_boundary(kernel_private_include lifecycle.cpp)
    ef_kernel_include_boundary(kernel_domain_include runtime/contracts/simulation_composition_contract.h)
    ef_kernel_include_boundary(kernel_runtime_public_include echelon_forge/runtime_contracts/runtime_identity.h)
    if (EF_KERNEL_WITH_JSON)
        ef_kernel_include_boundary(kernel_json_backend_include nlohmann/json.hpp)
    endif()

    set(_missing_link_source "${CMAKE_CURRENT_BINARY_DIR}/kernel_missing_core_link.cpp")
    file(WRITE "${_missing_link_source}"
        "#include <echelon_forge/kernel/hash.h>\nint main() { return echelon_forge::kernel::sha256_hex(\"consumer\").size() == 64 ? 0 : 1; }\n")
    add_executable(kernel_missing_core_link EXCLUDE_FROM_ALL "${_missing_link_source}")
    target_include_directories(kernel_missing_core_link PRIVATE "${_kernel_source}/include")
    target_compile_features(kernel_missing_core_link PRIVATE cxx_std_20)
    add_test(NAME kernel_missing_core_link
        COMMAND "${CMAKE_COMMAND}"
            "-DBUILD_DIR=${CMAKE_CURRENT_BINARY_DIR}"
            "-DBUILD_CONFIG=$<CONFIG>"
            -DPROBE_TARGET=kernel_missing_core_link -DEXPECTED_TOKEN=sha256_hex
            -DPROBE_CATEGORY=link -P "${_boundary_checker}"
    )
    set_tests_properties(kernel_missing_core_link PROPERTIES
        LABELS "native;kernel;consumer;boundary"
        FIXTURES_REQUIRED kernel_consumer_execution
        RESOURCE_LOCK kernel_consumer_build
    )
endif()
