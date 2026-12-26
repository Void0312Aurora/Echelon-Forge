cmake_minimum_required(VERSION 3.20)

if (CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    project(EchelonForgeKernel VERSION 0.2.0 LANGUAGES CXX)
    set(_ef_kernel_top_level ON)
    include(CTest)
else()
    set(_ef_kernel_top_level OFF)
endif()

set(_ef_kernel_test_default OFF)
if (DEFINED BUILD_TESTING)
    set(_ef_kernel_test_default "${BUILD_TESTING}")
endif()
option(EF_KERNEL_BUILD_TESTS "Build the native kernel behavioral tests" "${_ef_kernel_test_default}")
option(EF_KERNEL_WITH_JSON "Build the optional structural JSON reader" "${_ef_kernel_top_level}")
option(EF_ENABLE_PROJECT_WARNINGS "Enable warning flags for maintained project targets" ON)
option(EF_FETCHCONTENT_REVALIDATE_PINS "Re-run pinned FetchContent git update steps on each configure" ON)

include("${CMAKE_CURRENT_LIST_DIR}/../../cmake/project_warnings.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/../../cmake/kernel_dependencies.cmake")

add_library(ef_kernel STATIC
    src/declarations.cpp
    src/graph.cpp
    src/hash.cpp
    src/file_bytes.cpp
    src/lifecycle.cpp
    src/text.cpp
)
add_library(EchelonForge::kernel ALIAS ef_kernel)
target_include_directories(ef_kernel PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
)
target_compile_features(ef_kernel PUBLIC cxx_std_20)
set_target_properties(ef_kernel PROPERTIES
    CXX_EXTENSIONS OFF
    POSITION_INDEPENDENT_CODE ON
)
ef_enable_project_warnings(ef_kernel SHADOW)

if (EF_KERNEL_WITH_JSON)
    ef_make_kernel_dependency_available(nlohmann_json)
    add_library(ef_kernel_json STATIC src/json.cpp src/identity.cpp)
    add_library(EchelonForge::kernel_json ALIAS ef_kernel_json)
    target_compile_features(ef_kernel_json PUBLIC cxx_std_20)
    target_link_libraries(ef_kernel_json PUBLIC EchelonForge::kernel)
    target_link_libraries(ef_kernel_json PRIVATE nlohmann_json::nlohmann_json)
    set_target_properties(ef_kernel_json PROPERTIES
        CXX_EXTENSIONS OFF
        POSITION_INDEPENDENT_CODE ON
    )
    ef_enable_project_warnings(ef_kernel_json SHADOW)
endif()

# Evaluate after parent target mutations, not from source-text expectations.
# External boundary tests combine these properties with compiler/link and the
# generated cmake_install.cmake evidence; this file alone is not a verifier.
set(_ef_kernel_boundary_targets ef_kernel)
if (TARGET ef_kernel_json)
    list(APPEND _ef_kernel_boundary_targets ef_kernel_json)
endif()
foreach (_ef_kernel_target IN LISTS _ef_kernel_boundary_targets)
    file(GENERATE
        OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/${_ef_kernel_target}_boundary_manifest.txt"
        CONTENT
"type=$<TARGET_PROPERTY:${_ef_kernel_target},TYPE>
sources=$<JOIN:$<TARGET_PROPERTY:${_ef_kernel_target},SOURCES>,|>
compile_features=$<JOIN:$<TARGET_PROPERTY:${_ef_kernel_target},COMPILE_FEATURES>,|>
interface_compile_features=$<JOIN:$<TARGET_PROPERTY:${_ef_kernel_target},INTERFACE_COMPILE_FEATURES>,|>
includes=$<JOIN:$<TARGET_PROPERTY:${_ef_kernel_target},INCLUDE_DIRECTORIES>,|>
interface_includes=$<JOIN:$<TARGET_PROPERTY:${_ef_kernel_target},INTERFACE_INCLUDE_DIRECTORIES>,|>
links=$<JOIN:$<TARGET_PROPERTY:${_ef_kernel_target},LINK_LIBRARIES>,|>
interface_links=$<JOIN:$<TARGET_PROPERTY:${_ef_kernel_target},INTERFACE_LINK_LIBRARIES>,|>
position_independent_code=$<TARGET_PROPERTY:${_ef_kernel_target},POSITION_INDEPENDENT_CODE>
"
        TARGET ${_ef_kernel_target}
    )
    # Warning options are language-conditioned. A generation evaluates them in
    # more than one language/configuration context, even in a CXX-only project.
    file(GENERATE
        OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/${_ef_kernel_target}_compile_options_$<CONFIG>_$<COMPILE_LANGUAGE>.txt"
        CONTENT
"compile_options=$<JOIN:$<TARGET_PROPERTY:${_ef_kernel_target},COMPILE_OPTIONS>,|>
interface_compile_options=$<JOIN:$<TARGET_PROPERTY:${_ef_kernel_target},INTERFACE_COMPILE_OPTIONS>,|>
"
        TARGET ${_ef_kernel_target}
    )
endforeach()

# An embedding project's global opt-out also suppresses dependency acquisition.
# Its top-level CTest setup owns test registration in an integrated build.
if (EF_KERNEL_BUILD_TESTS AND BUILD_TESTING)
    ef_make_kernel_dependency_available(doctest)
    add_executable(ef_kernel_test
        tests/test_main.cpp
        tests/test_result.cpp
        tests/test_hash.cpp
        tests/test_file_bytes.cpp
        tests/test_declarations.cpp
        tests/test_graph.cpp
        tests/test_lifecycle.cpp
    )
    target_link_libraries(ef_kernel_test PRIVATE EchelonForge::kernel doctest::doctest)
    ef_enable_project_warnings(ef_kernel_test SHADOW)
    add_test(NAME kernel_core COMMAND ef_kernel_test)
    set_tests_properties(kernel_core PROPERTIES LABELS "fast;nightly;native;kernel")

    if (EF_KERNEL_WITH_JSON)
        add_executable(ef_kernel_json_test tests/test_main.cpp tests/test_json.cpp tests/test_identity.cpp)
        target_link_libraries(ef_kernel_json_test PRIVATE EchelonForge::kernel_json doctest::doctest)
        ef_enable_project_warnings(ef_kernel_json_test SHADOW)
        add_test(NAME kernel_json COMMAND ef_kernel_json_test)
        set_tests_properties(kernel_json PROPERTIES LABELS "fast;nightly;native;kernel")
    endif()
endif()
