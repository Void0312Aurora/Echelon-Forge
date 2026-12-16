cmake_minimum_required(VERSION 3.20)
project(EchelonForgeCompositionContractProbe LANGUAGES CXX)

# This source consumer has its own binary tree. It neither reads a root build
# cache. JSON-path conformance is a separate explicit opt-in; the core probe
# continues to configure without optional dependency discovery.
set(EF_KERNEL_SOURCE_DIR "" CACHE PATH "Absolute native/kernel source directory")
if (NOT IS_ABSOLUTE "${EF_KERNEL_SOURCE_DIR}"
    OR NOT EXISTS "${EF_KERNEL_SOURCE_DIR}/include/echelon_forge/kernel/declarations.h")
    message(FATAL_ERROR "Set EF_KERNEL_SOURCE_DIR to the absolute native/kernel source directory")
endif()
option(EF_COMPOSITION_JSON_PATH_PROBE "Build the optional structural JSON path probe" OFF)
set(EF_KERNEL_WITH_JSON "${EF_COMPOSITION_JSON_PATH_PROBE}" CACHE BOOL "JSON is needed only by the path probe" FORCE)
set(EF_KERNEL_BUILD_TESTS OFF CACHE BOOL "Probe does not acquire doctest" FORCE)
set(BUILD_TESTING OFF CACHE BOOL "pytest drives this source consumer" FORCE)
add_subdirectory("${EF_KERNEL_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/kernel")

add_executable(ef_composition_contract_probe contract_probe.cpp)
target_link_libraries(ef_composition_contract_probe PRIVATE EchelonForge::kernel)
target_compile_features(ef_composition_contract_probe PRIVATE cxx_std_20)
set_target_properties(ef_composition_contract_probe PROPERTIES CXX_EXTENSIONS OFF)
ef_enable_project_warnings(ef_composition_contract_probe)

if (EF_COMPOSITION_JSON_PATH_PROBE)
    add_executable(ef_composition_json_path_probe json_path_probe.cpp)
    target_link_libraries(ef_composition_json_path_probe PRIVATE EchelonForge::kernel_json)
    target_compile_features(ef_composition_json_path_probe PRIVATE cxx_std_20)
    set_target_properties(ef_composition_json_path_probe PROPERTIES CXX_EXTENSIONS OFF)
    ef_enable_project_warnings(ef_composition_json_path_probe)
endif()
