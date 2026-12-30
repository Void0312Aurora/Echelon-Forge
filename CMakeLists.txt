cmake_minimum_required(VERSION 3.20)
project(EchelonForge VERSION 0.2.0 LANGUAGES CXX C)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
option(EF_ENABLE_CUDA_EXPERIMENTS "Enable experimental CUDA GPU helper surface (src/gpu/*.cu)" OFF)
# EF_ENABLE_CUDA_RESIDENT_BACKEND gates the cuda_resident world-step backend
# device sources independently of the GPU helper surface. The two surfaces have
# different semantic standing (optional accelerator helpers vs. a second
# world-step owner) and can be evaluated and enabled independently. Either flag
# being ON triggers enable_language(CUDA) and find_package(CUDAToolkit).
option(EF_ENABLE_CUDA_RESIDENT_BACKEND "Enable experimental CUDA-resident world-step backend" OFF)
option(EF_ENABLE_PROJECT_WARNINGS "Enable warning flags for maintained project targets" ON)
option(EF_ENABLE_COMPILER_CACHE "Route C/C++ compiles through a compiler cache (sccache/ccache) when one is installed" OFF)
option(EF_FETCHCONTENT_REVALIDATE_PINS "Re-run the git update/patch steps of the pinned FetchContent dependencies on every configure" ON)
option(EF_PRODUCTION_FACADE_ONLY "Build the production Python module with facade/contracts only" OFF)
option(EF_BUILD_DIAGNOSTICS_BINDINGS "Build the explicit opt-in ef_py_diagnostics raw binding module" OFF)

include(cmake/project_warnings.cmake)
include(cmake/kernel_dependencies.cmake)

# --- Compiler Cache -------------------------------------------------------
# A compiler cache is a pass-through wrapper: CMake prefixes every compile
# command with it (the LAUNCHER slot the generators already emit), the wrapper
# hashes the preprocessed translation unit together with the argument vector,
# and on a miss it execs the identical compiler command line.  Flags, defines,
# include paths and the emitted object are therefore unchanged; only the wall
# time of a repeated compile changes.
#
# Measured on this repository's Windows toolchain (sccache 0.17.0, MSVC 14.44,
# Ninja, Release) the full ef_py command shape
#     /bigobj /MP /Os /showIncludes /Fo<obj> /Fd<pdb> /FS
# reports zero "Non-cacheable compilations" and zero "Unsupported compiler
# calls".  Two details matter for MSVC correctness and both were verified:
#   * /MP, which nanobind_add_module forces onto ef_py, is normalised away.  It
#     cannot change codegen for the one-translation-unit-per-invocation command
#     lines Ninja generates, so a /MP compile hits the same entry as the /MP-less
#     one instead of being rejected.
#   * The /showIncludes stream is NOT replayed verbatim, and on a toolchain
#     whose diagnostics are not ASCII that costs Ninja its header dependencies.
#     Measured here (MSVC 14.44 with only 2052\clui.dll installed, so cl emits
#     GBK and VSLANG cannot force English): cl writes the prefix as the bytes
#     D7 A2 D2 E2 3A 20 B0 FC BA AC CE C4 BC FE, which is exactly what CMake
#     detects and writes into rules.ninja, but sccache hands Ninja
#     D7 A2 EF BF BD 3A 20 EF BF BD -- the non-UTF-8 bytes replaced by U+FFFD.
#     Ninja compares bytes, so the prefix never matches: it echoes every
#     /showIncludes line instead of consuming it and records "#deps 0" for the
#     object. A minimal two-target Ninja experiment with an identical
#     msvc_deps_prefix confirms the split -- the compiler alone records the
#     header, the same compiler behind sccache records nothing.
#     The consequence is that editing a header does not rebuild its dependents.
#     Configure with -DEF_ENABLE_COMPILER_CACHE=OFF to trade the cache back for
#     correct incremental builds until the cache stops transcoding the stream.
# Separate-PDB configurations (/Zi, i.e. Debug and RelWithDebInfo) stay correct
# as well: when several translation units share one /Fd target PDB, sccache
# classifies the compiles it cannot replay safely as non-cacheable and runs the
# real compiler, so the shared PDB never loses a translation unit; it just
# caches less.
#
# Default OFF: ordinary incremental builds must keep compiler-produced header
# dependency data intact.  Pass -DEF_ENABLE_COMPILER_CACHE=ON only on a
# toolchain whose launcher is known to preserve that data.  An externally
# supplied CMAKE_<LANG>_COMPILER_LAUNCHER always wins over this block.
if (EF_ENABLE_COMPILER_CACHE
    AND NOT CMAKE_C_COMPILER_LAUNCHER
    AND NOT CMAKE_CXX_COMPILER_LAUNCHER)
    find_program(EF_COMPILER_CACHE_EXECUTABLE NAMES sccache ccache)
    mark_as_advanced(EF_COMPILER_CACHE_EXECUTABLE)
    if (EF_COMPILER_CACHE_EXECUTABLE)
        get_filename_component(EF_COMPILER_CACHE_NAME "${EF_COMPILER_CACHE_EXECUTABLE}" NAME_WE)
        if (MSVC
            AND CMAKE_GENERATOR MATCHES "Ninja"
            AND EF_COMPILER_CACHE_NAME STREQUAL "sccache")
            message(WARNING
                "Compiler cache disabled: sccache does not preserve localized "
                "MSVC /showIncludes dependencies for Ninja"
            )
        else()
            set(CMAKE_C_COMPILER_LAUNCHER "${EF_COMPILER_CACHE_EXECUTABLE}")
            set(CMAKE_CXX_COMPILER_LAUNCHER "${EF_COMPILER_CACHE_EXECUTABLE}")
            message(STATUS "Compiler cache: ${EF_COMPILER_CACHE_EXECUTABLE}")
        endif()
    endif()
endif()

if (CMAKE_RANLIB)
    # Ensure static archives get a symbol index on all toolchains.
    set(CMAKE_C_ARCHIVE_FINISH "<CMAKE_RANLIB> <TARGET>")
    set(CMAKE_CXX_ARCHIVE_FINISH "<CMAKE_RANLIB> <TARGET>")
endif()

find_package(Python COMPONENTS Interpreter Development.Module REQUIRED)
find_package(Threads REQUIRED)

include(FetchContent)

# --- Pinned Dependency Re-Validation ---------------------------------------
# Every dependency below is pinned to an exact commit hash.  By default the git
# update step runs on each configure so a reused build tree cannot silently
# retain a checkout that differs from the declared pin.  That confirmation is
# not free.  With UPDATE_DISCONNECTED=FALSE the update step is marked ALWAYS,
# which forces the nested populate project to re-run its whole chain (update -> patch ->
# configure -> build -> install -> test) on every reconfigure.  Measured on this
# tree with CMake 3.31.6 + Ninja on Windows, each connected dependency costs
# 6.5-6.9 s of configure time, while nanobind -- the one declaration that had
# already opted into UPDATE_DISCONNECTED -- costs 1.6 s.
#
# CMake 3.27 fixed UPDATE_DISCONNECTED so a changed declaration re-runs the
# update step.  Older supported CMake versions can retain stale populated
# sources, so the performance opt-out is rejected there instead of weakening
# the pin contract.
if (NOT EF_FETCHCONTENT_REVALIDATE_PINS AND CMAKE_VERSION VERSION_LESS 3.27)
    message(FATAL_ERROR
        "EF_FETCHCONTENT_REVALIDATE_PINS=OFF requires CMake 3.27 or newer; "
        "older CMake versions can retain stale FetchContent revisions"
    )
endif()

if (EF_FETCHCONTENT_REVALIDATE_PINS)
    set(EF_FETCHCONTENT_PIN_MODE "")
else()
    set(EF_FETCHCONTENT_PIN_MODE UPDATE_DISCONNECTED TRUE)
endif()

# 1. Flecs (ECS)
FetchContent_Declare(
    flecs
    GIT_REPOSITORY https://github.com/SanderMertens/flecs.git
    GIT_TAG        eeb9eaa64243536c5d5c19279c9c305a52d0b9b3 # v4.0.0
    SOURCE_SUBDIR  __cmo_no_upstream_cmake_project__
set(_ef_flecs_patch "${CMAKE_CURRENT_SOURCE_DIR}/cmake/patches/flecs_exact_json_precision.cmake")
# Apply the pinned clock/JSON fix once to a build-local translation unit.
# Neither downloaded nor caller-supplied dependency trees are writable inputs.
set(_ef_flecs_patch "${CMAKE_CURRENT_SOURCE_DIR}/cmake/patches/flecs_exact_json_precision.cmake")
# Apply the pinned clock/JSON fix once to a build-local translation unit.
# Neither downloaded nor caller-supplied dependency trees are writable inputs.
set(_ef_flecs_patch "${CMAKE_CURRENT_SOURCE_DIR}/cmake/patches/flecs_exact_json_precision.cmake")
set(_ef_flecs_unit "${CMAKE_CURRENT_BINARY_DIR}/ef_flecs_patched.c")
add_custom_command(
    OUTPUT "${_ef_flecs_unit}"
    COMMAND "${CMAKE_COMMAND}" "-DFLECS_SOURCE_FILE=${flecs_SOURCE_DIR}/flecs.c"
            "-DFLECS_OUTPUT_FILE=${_ef_flecs_unit}" -P "${_ef_flecs_patch}"
    DEPENDS "${flecs_SOURCE_DIR}/flecs.c" "${_ef_flecs_patch}"
    VERBATIM
)
add_library(ef_flecs STATIC "${_ef_flecs_unit}")
# Only the amalgamation needs the root header; consumers use the public headers.
target_include_directories(ef_flecs SYSTEM PRIVATE "${flecs_SOURCE_DIR}")
    VERBATIM
)
add_library(ef_flecs STATIC "${_ef_flecs_unit}")
# Only the amalgamation needs the root header; consumers use the public headers.
target_include_directories(ef_flecs SYSTEM PRIVATE "${flecs_SOURCE_DIR}")
    VERBATIM
)
add_library(ef_flecs STATIC "${_ef_flecs_unit}")
# Only the amalgamation needs the root header; consumers use the public headers.
target_include_directories(ef_flecs SYSTEM PRIVATE "${flecs_SOURCE_DIR}")
    VERBATIM
)
add_library(ef_flecs STATIC "${_ef_flecs_unit}")
# Only the amalgamation needs the root header; consumers use the public headers.
target_include_directories(ef_flecs SYSTEM PRIVATE "${flecs_SOURCE_DIR}")
    VERBATIM
)
add_library(ef_flecs STATIC "${_ef_flecs_unit}")
# Only the amalgamation needs the root header; consumers use the public headers.
target_include_directories(ef_flecs SYSTEM PRIVATE "${flecs_SOURCE_DIR}")
    VERBATIM
)
add_library(ef_flecs STATIC "${_ef_flecs_unit}")
# Only the amalgamation needs the root header; consumers use the public headers.
target_include_directories(ef_flecs SYSTEM PRIVATE "${flecs_SOURCE_DIR}")
    VERBATIM
)
add_library(ef_flecs STATIC "${_ef_flecs_unit}")
# Only the amalgamation needs the root header; consumers use the public headers.
target_include_directories(ef_flecs SYSTEM PRIVATE "${flecs_SOURCE_DIR}")
    VERBATIM
)
add_library(ef_flecs STATIC "${_ef_flecs_unit}")
# Only the amalgamation needs the root header; consumers use the public headers.
target_include_directories(ef_flecs SYSTEM PRIVATE "${flecs_SOURCE_DIR}")
    VERBATIM
)
add_library(ef_flecs STATIC "${_ef_flecs_unit}")
# Only the amalgamation needs the root header; consumers use the public headers.
target_include_directories(ef_flecs SYSTEM PRIVATE "${flecs_SOURCE_DIR}")
    VERBATIM
)
add_library(ef_flecs STATIC "${_ef_flecs_unit}")
# Only the amalgamation needs the root header; consumers use the public headers.
target_include_directories(ef_flecs SYSTEM PRIVATE "${flecs_SOURCE_DIR}")
    VERBATIM
)
add_library(ef_flecs STATIC "${_ef_flecs_unit}")
# Only the amalgamation needs the root header; consumers use the public headers.
target_include_directories(ef_flecs SYSTEM PRIVATE "${flecs_SOURCE_DIR}")
target_include_directories(ef_flecs SYSTEM PUBLIC
    "${flecs_SOURCE_DIR}/include"
)
# The amalgamated flecs.c includes the upstream root flecs.h, which defines
# flecs_STATIC itself.  Consumers use include/flecs.h and need the definition
# propagated without redundantly defining it while compiling flecs.c.
target_compile_definitions(ef_flecs INTERFACE flecs_STATIC)
set_target_properties(ef_flecs PROPERTIES POSITION_INDEPENDENT_CODE ON)
if (WIN32)
    target_link_libraries(ef_flecs PUBLIC wsock32 ws2_32)
elseif (CMAKE_SYSTEM_NAME STREQUAL "Linux")
    target_link_libraries(ef_flecs PUBLIC Threads::Threads)
endif()
add_library(flecs::flecs ALIAS ef_flecs)

# 2. spdlog (Logging)
FetchContent_Declare(
    spdlog
    GIT_REPOSITORY https://github.com/gabime/spdlog.git
    GIT_TAG        7c02e204c92545f869e2f04edaab1f19fe8b19fd # v1.13.0
    PATCH_COMMAND "${CMAKE_COMMAND}"
                  "-DSPDLOG_SOURCE_DIR=<SOURCE_DIR>"
                  -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/patches/pinned_dependency_diagnostics.cmake"
    ${EF_FETCHCONTENT_PIN_MODE}
)
FetchContent_MakeAvailable(spdlog)
# FetchContent source overrides and cached disconnected checkouts skip the
# populate patch step. Verify/apply the same idempotent patch in those modes too.
execute_process(
    COMMAND "${CMAKE_COMMAND}" "-DSPDLOG_SOURCE_DIR=${spdlog_SOURCE_DIR}"
        -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/patches/pinned_dependency_diagnostics.cmake"
    COMMAND_ERROR_IS_FATAL ANY
)

# 3. nanobind (Python Bindings)
#
# The pinned v1.9.2 does not build with MinGW GCC on Windows: NB_EXPORT expands
# to __declspec(dllexport) (default visibility) while NB_NAMESPACE attaches
# visibility("hidden") for any __GNUC__ compiler, and GCC rejects the
# contradiction ("'dllexport' implies default visibility, but 'class
# nanobind::python_error' has already been declared with a different
# visibility").  Upstream fixed this in commit bcd9360, first released in
# v2.0.0, by restricting the hidden-visibility attribute to non-Windows GCC.
#
# Bumping to v2.0.0 is not currently viable: it changes the nb::shape and
# ndarray/lambda-signature APIs that src/interfaces/python uses.  Until those
# bindings are migrated, backport the visibility guard.  The patch is a
# no-op on MSVC and Linux GCC, which already take the intended code path.
# A second exact-preimage patch repairs dependent conversion spelling without
# changing the caster's explicit-conversion semantics and includes CPython first.
#
FetchContent_Declare(
    nanobind
    GIT_REPOSITORY https://github.com/wjakob/nanobind.git
    src/core/engine/simulation_kernel_relations.cpp
    GIT_TAG        80a30c8efb093b14f0e744bc7f6a9ef34beb3f7f # v1.9.2
    PATCH_COMMAND  "${CMAKE_COMMAND}"
                   "-DNANOBIND_DEFS_HEADER=<SOURCE_DIR>/include/nanobind/nb_defs.h"
                   -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/patches/nanobind_mingw_visibility.cmake"
           COMMAND "${CMAKE_COMMAND}"
    src/core/engine/simulation_kernel_relations.cpp
                   "-DNANOBIND_SOURCE_DIR=<SOURCE_DIR>"
                   -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/patches/pinned_dependency_diagnostics.cmake"
    ${EF_FETCHCONTENT_PIN_MODE}
)
FetchContent_MakeAvailable(nanobind)
# Supplied sources skip PATCH_COMMAND. Recover both patches, in order, and
# stop configuration if either pinned-source compatibility check fails.
execute_process(
    COMMAND "${CMAKE_COMMAND}"
        "-DNANOBIND_DEFS_HEADER=${nanobind_SOURCE_DIR}/include/nanobind/nb_defs.h"
    src/systems/domains/air/aero_state_system.cpp
    src/systems/domains/air/aerodynamics_system.cpp
    src/systems/domains/air/propulsion_system.cpp
    src/systems/domains/naval/ship_motion_system.cpp
    src/systems/domains/naval/submarine_motion_system.cpp
        -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/patches/nanobind_mingw_visibility.cmake"
    src/systems/systems/sensor_system.cpp
    COMMAND_ERROR_IS_FATAL ANY
)
    src/systems/physics/force_system.cpp
execute_process(
    COMMAND "${CMAKE_COMMAND}" "-DNANOBIND_SOURCE_DIR=${nanobind_SOURCE_DIR}"
        -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/patches/pinned_dependency_diagnostics.cmake"
    src/core/engine/native_engagement_history.cpp
    src/core/engine/native_reference_physics_transfer.cpp
    src/systems/domains/air/aero_state_system.cpp
    src/systems/domains/air/aerodynamics_system.cpp
    src/systems/domains/air/propulsion_system.cpp
    src/systems/domains/naval/ship_motion_system.cpp
    src/systems/domains/naval/submarine_motion_system.cpp
    COMMAND_ERROR_IS_FATAL ANY
    src/systems/systems/sensor_system.cpp
)

    src/systems/physics/force_system.cpp
function(ef_binding_dependency_headers target_name)
    # nanobind intentionally uses zero-length arrays on GCC/Clang. Treat only
    src/systems/domains/air/aero_state_system.cpp
    src/systems/domains/air/aerodynamics_system.cpp
    src/systems/domains/air/propulsion_system.cpp
    src/systems/domains/naval/ship_motion_system.cpp
    src/systems/domains/naval/submarine_motion_system.cpp
    # that external header tree as SYSTEM; project TUs retain -Wpedantic. Keep
    src/systems/systems/sensor_system.cpp
    # MSVC includes ordinary so the C4864 spelling repair remains observable.
    if (NOT MSVC)
    src/systems/physics/force_system.cpp
        target_include_directories(${target_name} SYSTEM PRIVATE "${nanobind_SOURCE_DIR}/include")
    endif()
    src/systems/domains/air/aero_state_system.cpp
    src/systems/domains/air/aerodynamics_system.cpp
    src/systems/domains/air/propulsion_system.cpp
    src/systems/domains/naval/ship_motion_system.cpp
    src/systems/domains/naval/submarine_motion_system.cpp
endfunction()
    src/systems/systems/sensor_system.cpp

# 4. nlohmann_json (Config Loading)
    src/systems/physics/force_system.cpp
ef_make_kernel_dependency_available(nlohmann_json)

    src/systems/domains/air/aero_state_system.cpp
    src/systems/domains/air/aerodynamics_system.cpp
    src/systems/domains/air/propulsion_system.cpp
    src/systems/domains/naval/ship_motion_system.cpp
    src/systems/domains/naval/submarine_motion_system.cpp
# The generic C++20 foundation is also a standalone CMake entry. It never
    src/systems/systems/sensor_system.cpp
# discovers the domain dependencies above when configured directly.
include(CTest)
    src/systems/physics/force_system.cpp
option(EF_KERNEL_WITH_JSON "Build the optional structural JSON reader" ON)
add_subdirectory(native/kernel)
    src/systems/domains/air/aero_state_system.cpp
    src/systems/domains/air/aerodynamics_system.cpp
    src/systems/domains/air/propulsion_system.cpp
    src/systems/domains/naval/ship_motion_system.cpp
    src/systems/domains/naval/submarine_motion_system.cpp
if (NOT TARGET EchelonForge::kernel_json)
    src/systems/systems/sensor_system.cpp
    message(FATAL_ERROR
        "The Runtime production build requires EF_KERNEL_WITH_JSON=ON. "
    src/systems/physics/force_system.cpp
        "Configure native/kernel directly for the supported core-only standalone build.")
endif()
    src/systems/domains/air/aero_state_system.cpp
    src/systems/domains/air/aerodynamics_system.cpp
    src/systems/domains/air/propulsion_system.cpp
    src/systems/domains/naval/ship_motion_system.cpp
    src/systems/domains/naval/submarine_motion_system.cpp

    src/systems/systems/sensor_system.cpp
# --- Source Groups For Future Target Split ---
set(EF_CORE_ENGINE_SOURCES
    src/systems/physics/force_system.cpp
    src/core/engine/simulation_kernel.cpp
    src/core/engine/simulation_kernel_engagement_event_store.cpp
    src/systems/domains/air/aero_state_system.cpp
    src/systems/domains/air/aerodynamics_system.cpp
    src/systems/domains/air/propulsion_system.cpp
    src/systems/domains/naval/ship_motion_system.cpp
    src/systems/domains/naval/submarine_motion_system.cpp
    src/core/engine/simulation_kernel_services.cpp
    src/systems/systems/sensor_system.cpp
    src/core/engine/simulation_kernel_weapon_release_service.cpp
    src/core/engine/simulation_kernel_command_surface.cpp
    src/systems/physics/force_system.cpp
    src/content/unit_catalog.cpp
    src/core/engine/simulation_kernel_systems.cpp
    src/core/engine/simulation_kernel_command_api.cpp
    src/systems/domains/air/aero_state_system.cpp
    src/systems/domains/air/aerodynamics_system.cpp
    src/systems/domains/air/propulsion_system.cpp
    src/systems/domains/naval/ship_motion_system.cpp
    src/systems/domains/naval/submarine_motion_system.cpp
    src/core/engine/simulation_kernel_observation_api.cpp
    src/systems/systems/sensor_system.cpp
    src/core/engine/simulation_kernel_visual_api.cpp
    src/core/engine/simulation_kernel_weapon_api.cpp
    src/systems/physics/force_system.cpp
    src/core/engine/simulation_kernel_damage_debug_api.cpp
    src/content/unit_catalog.cpp
    src/core/engine/exact_stage_inventory.cpp
    src/core/engine/world_batch_gpu_compatibility.cpp
    src/core/engine/world_batch_runtime.cpp
    src/core/engine/default_executable_composition_graph.cpp
    src/core/engine/system_contribution_registry.cpp
    src/systems/combat/damage_system_common.cpp
    src/systems/systems/data_link_system.cpp
    src/systems/systems/track_manager_system.cpp
    src/systems/physics/reference_physics_systems.cpp
    src/core/engine/state_transfer_component_reflection.cpp
    src/core/engine/legacy_snapshot_migrator.cpp
    src/core/engine/native_world_state_codec.cpp
    src/content/unit_catalog.cpp
    src/core/engine/native_scenario_settings_codec.cpp
    src/runtime/providers/default_simulation_provider_catalog.cpp
)

# The default provider catalog embeds the generated resolved manifest, and the
# facade provider consumes the generated backend-request identity extracted from
# it. Keep explicit dependencies because localized MSVC /showIncludes output is
# not always consumed by every Ninja/CMake toolchain combination.
set_property(
    SOURCE
        src/runtime/providers/default_simulation_provider_catalog.cpp
        src/runtime/facade/internal/world_batch_backend_provider.cpp
    src/content/unit_catalog.cpp
    APPEND PROPERTY OBJECT_DEPENDS
    "${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/contracts/composition/default_compatibility_manifest.v1.generated.h"
)
set_property(
    SOURCE src/core/engine/simulation_kernel.cpp
    APPEND PROPERTY OBJECT_DEPENDS
    "${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/contracts/composition/resolved_execution_plan.v1.generated.h"
)
set_property(
    SOURCE
        src/core/engine/simulation_kernel_systems.cpp
        src/runtime/facade/runtime_facade_composition_evidence.cpp
    src/content/unit_catalog.cpp
    APPEND PROPERTY OBJECT_DEPENDS
    "${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/contracts/composition/runtime_composition_evidence.v1.generated.h"
)

set(EF_CORE_GEOMETRY_SOURCES
    src/core/geometry/spatial_query_runtime.cpp
)

set(EF_CORE_MISSION_RUNTIME_SOURCES
    src/core/mission/runtime/execution_observation_runtime.cpp
    src/core/mission/runtime/mission_runtime.cpp
    src/core/mission/runtime/execution_step_runtime.cpp
    src/content/unit_catalog.cpp
    src/core/mission/runtime/execution_episode_runtime.cpp
    src/core/mission/runtime/reward_runtime.cpp
    src/core/mission/runtime/objective_runtime.cpp
    src/core/mission/runtime/termination_runtime.cpp
)

set(EF_CORE_MISSION_EPISODE_SOURCES
    src/core/mission/episode/execution_episode_state.cpp
    src/core/mission/episode/execution_episode_batch_prepare.cpp
)

set(EF_CORE_MISSION_EPISODE_DETAIL_SOURCES
    src/content/unit_catalog.cpp
    src/core/mission/episode/detail/episode_reward_breakdown.cpp
)

set(EF_CORE_MISSION_SOURCES
    ${EF_CORE_MISSION_RUNTIME_SOURCES}
    ${EF_CORE_MISSION_EPISODE_SOURCES}
    ${EF_CORE_MISSION_EPISODE_DETAIL_SOURCES}
)

set(EF_RUNTIME_FACADE_SOURCES
    src/runtime/facade/internal/flecs_cpu_backend.cpp
    src/runtime/facade/internal/world_batch_backend_provider.cpp
    src/content/unit_catalog.cpp
    src/runtime/facade/runtime_facade.cpp
    src/runtime/facade/runtime_facade_composition_evidence.cpp
    src/runtime/facade/runtime_facade_config.cpp
    src/runtime/facade/runtime_facade_world_setup.cpp
    src/runtime/facade/runtime_facade_query.cpp
    src/runtime/facade/runtime_facade_command_api.cpp
    src/runtime/facade/runtime_facade_packet.cpp
    src/runtime/facade/runtime_facade_native_owner.cpp
)

set(EF_MODEL_DEFAULT_SOURCES
    src/models/weapons/default_effects_model.cpp
    src/content/unit_catalog.cpp
    src/models/systems/default_sensor_model.cpp
    src/models/systems/default_acoustic_model.cpp
    src/models/environment/default_environment_model.cpp
    src/models/domains/air/default_control_model.cpp
    src/models/weapons/default_guidance_model.cpp
    src/content/unit_catalog.cpp
)

set(EF_CONTENT_SOURCES
    src/content/unit_definition_loader.cpp
    src/content/content_compile_passes.cpp
)

set(EF_RUNTIME_COMPOSITION_CONTRACT_SOURCES
    src/runtime/contracts/composition/canonical_configuration.cpp
    src/runtime/contracts/composition/composition_identity.cpp
    src/runtime/contracts/composition/composition_json.cpp
    src/runtime/contracts/composition/composition_validation.cpp
    src/runtime/contracts/composition/runtime_composition_projection_contract.cpp
    src/runtime/contracts/composition/runtime_composition_evidence_contract.cpp
)

set(EF_RUNTIME_COMPOSITION_ADAPTER_SOURCES
    src/runtime/composition/runtime_factory.cpp
    src/runtime/composition/composition_validation.cpp
    src/runtime/composition/lifecycle_adapter.cpp
)

set(EF_CORE_SOURCES
    ${EF_CORE_ENGINE_SOURCES}
    ${EF_CORE_GEOMETRY_SOURCES}
    ${EF_CORE_MISSION_SOURCES}
    ${EF_MODEL_DEFAULT_SOURCES}
    src/models/core/default_unit_factory_preflight.cpp
)

# --- Public Runtime Contracts Foundation ---
# This target owns same-build, engine-independent value contracts consumed
# by the selected native host/facade owner. It does not claim a cross-release
# ABI or wire format, export src/, or link the engine/facade/composition graph.
# Existing WorldEntityRef/facade surfaces remain owner-local compatibility
# paths; the scoped public owner admission is not a general caller cutover.
set(EF_RUNTIME_CONTRACTS_SOURCES
    include/echelon_forge/runtime_contracts/runtime_identity.h
    include/echelon_forge/runtime_contracts/detail/runtime_identity_128_fields.inc
    include/echelon_forge/runtime_contracts/detail/runtime_host_identity_fields.inc
    include/echelon_forge/runtime_contracts/detail/runtime_incarnation_ref_fields.inc
    include/echelon_forge/runtime_contracts/detail/runtime_world_ref_fields.inc
    include/echelon_forge/runtime_contracts/detail/runtime_entity_ref_fields.inc
    include/echelon_forge/runtime_contracts/detail/runtime_episode_ref_fields.inc
    include/echelon_forge/runtime_contracts/detail/runtime_request_ref_fields.inc
    include/echelon_forge/runtime_contracts/detail/runtime_result_ref_fields.inc
    src/runtime/contracts/public/runtime_identity.cpp
)
add_library(ef_runtime_contracts STATIC ${EF_RUNTIME_CONTRACTS_SOURCES})
add_library(EchelonForge::runtime_contracts ALIAS ef_runtime_contracts)
target_include_directories(ef_runtime_contracts PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
)
target_compile_features(ef_runtime_contracts PUBLIC cxx_std_20)

# Passive identity file projection: independent, non-installed adapter. The
# public DTO owner remains dependency-free; only this artifact owner and its
# isolated maintainer consumer may use the optional JSON writer/reader.
add_library(ef_runtime_identity_artifacts STATIC
    src/runtime/contracts/identity_artifacts/runtime_identity_artifact.h
    src/runtime/contracts/identity_artifacts/runtime_identity_artifact.cpp
)
target_include_directories(ef_runtime_identity_artifacts PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_features(ef_runtime_identity_artifacts PUBLIC cxx_std_20)
target_link_libraries(ef_runtime_identity_artifacts PUBLIC
    ef_runtime_contracts
    EchelonForge::kernel
)
target_link_libraries(ef_runtime_identity_artifacts PRIVATE
    EchelonForge::kernel_json
    EchelonForge::kernel
    nlohmann_json::nlohmann_json
)

add_executable(ef_runtime_identity_artifact_check
    src/tools/runtime_identity_artifact_check.cpp
target_link_libraries(ef_content PRIVATE EchelonForge::kernel_json)
)
target_include_directories(ef_runtime_identity_artifact_check PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(ef_runtime_identity_artifact_check PRIVATE ef_runtime_identity_artifacts)

# Runtime-owned composition values and read-only ingestion/canonical identity.
# This is distinct from the public identity DTO target above: it keeps the v1
# JSON/admission vocabulary private and never acquires lifecycle construction.
add_library(ef_runtime_composition_contracts STATIC
    ${EF_RUNTIME_COMPOSITION_CONTRACT_SOURCES}
    EchelonForge::kernel
)
target_include_directories(ef_runtime_composition_contracts PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_features(ef_runtime_composition_contracts PUBLIC cxx_std_20)
target_link_libraries(ef_content PRIVATE EchelonForge::kernel_json)
target_link_libraries(ef_runtime_composition_contracts PRIVATE
    EchelonForge::kernel
    EchelonForge::kernel_json
    nlohmann_json::nlohmann_json
)

# Authority validates canonical bytes and detached digests through the read-only
# contract boundary. Provider catalog, realization and publication are excluded.
    EchelonForge::kernel
add_library(ef_runtime_authority_contracts STATIC
    src/runtime/contracts/authority/runtime_authority_contract.h
    src/runtime/contracts/authority/runtime_authority_contract.cpp
    src/runtime/contracts/authority/authority_metadata.generated.h
)
target_link_libraries(ef_content PRIVATE EchelonForge::kernel_json)
target_include_directories(ef_runtime_authority_contracts PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_features(ef_runtime_authority_contracts PUBLIC cxx_std_20)
target_link_libraries(ef_runtime_authority_contracts PUBLIC
    EchelonForge::kernel
)
target_link_libraries(ef_runtime_authority_contracts PRIVATE
    EchelonForge::kernel
    EchelonForge::kernel_json
    ef_runtime_composition_contracts
    nlohmann_json::nlohmann_json
)
file(GENERATE
target_link_libraries(ef_content PRIVATE EchelonForge::kernel_json)
    OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/ef_runtime_authority_boundary_manifest.txt"
    CONTENT
"type=$<TARGET_PROPERTY:ef_runtime_authority_contracts,TYPE>
links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_authority_contracts,LINK_LIBRARIES>,|>
interface_links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_authority_contracts,INTERFACE_LINK_LIBRARIES>,|>
includes=$<JOIN:$<TARGET_PROPERTY:ef_runtime_authority_contracts,INCLUDE_DIRECTORIES>,|>
interface_includes=$<JOIN:$<TARGET_PROPERTY:ef_runtime_authority_contracts,INTERFACE_INCLUDE_DIRECTORIES>,|>
sources=$<JOIN:$<TARGET_PROPERTY:ef_runtime_authority_contracts,SOURCES>,|>
    EchelonForge::kernel
definitions=$<JOIN:$<TARGET_PROPERTY:ef_runtime_authority_contracts,COMPILE_DEFINITIONS>,|>
composition_contract_type=$<TARGET_PROPERTY:ef_runtime_composition_contracts,TYPE>
composition_contract_links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_composition_contracts,LINK_LIBRARIES>,|>
composition_contract_interface_links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_composition_contracts,INTERFACE_LINK_LIBRARIES>,|>
composition_contract_sources=$<JOIN:$<TARGET_PROPERTY:ef_runtime_composition_contracts,SOURCES>,|>
target_link_libraries(ef_content PRIVATE EchelonForge::kernel_json)
")

# Evaluated at generate time, after all target mutations. The CTest verifier
# consumes actual target properties instead of re-parsing this CMake section.
file(GENERATE
    OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/ef_runtime_contracts_boundary_manifest.txt"
    CONTENT
"type=$<TARGET_PROPERTY:ef_runtime_contracts,TYPE>
    EchelonForge::kernel
links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_contracts,LINK_LIBRARIES>,|>
interface_links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_contracts,INTERFACE_LINK_LIBRARIES>,|>
# The public selected-resource request uses the kernel ContentPin value.
target_link_libraries(ef_facade PUBLIC EchelonForge::kernel)
interface_includes=$<JOIN:$<TARGET_PROPERTY:ef_runtime_contracts,INTERFACE_INCLUDE_DIRECTORIES>,|>
sources=$<JOIN:$<TARGET_PROPERTY:ef_runtime_contracts,SOURCES>,|>
target_link_libraries(ef_content PRIVATE EchelonForge::kernel_json)
")

# --- Runtime Composition Lifecycle Adapter ---
# Runtime admission lowers its own DTOs/factories into the shared kernel plan.
# This target owns only that adaptation, not a second generic lifecycle engine.
# Both static and shared production routes consume this one implementation.
add_library(ef_runtime_composition_adapter STATIC
    ${EF_RUNTIME_COMPOSITION_ADAPTER_SOURCES}
    EchelonForge::kernel
)
target_include_directories(ef_runtime_composition_adapter PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_features(ef_runtime_composition_adapter PUBLIC cxx_std_20)
target_link_libraries(ef_content PRIVATE EchelonForge::kernel_json)
target_link_libraries(ef_runtime_composition_adapter PUBLIC
    EchelonForge::kernel
)
target_link_libraries(ef_runtime_composition_adapter PRIVATE
    ef_runtime_composition_contracts
    nlohmann_json::nlohmann_json
)

    EchelonForge::kernel
# --- Content Library (T3 first physical link-unit split, I46) ---
# content/ is the cleanest T3 leaf layer: its only maintained include edges are
# to the header-only components/ group plus its own content/ headers, and its sole
# translation unit (unit_definition_loader.cpp, ~1.9k lines) references no
# engine/mission/facade symbol.  Compiling it into its own static archive gives
target_link_libraries(ef_content PRIVATE EchelonForge::kernel_json)
# T3 a real, independently buildable/profilable link unit while keeping every
# consumer's include spelling ("content/...") unchanged -- ef_content re-exports
# the same src/ public include directory ef_core does, so no source file moves.
#
# The dependency is strictly one-way (ef_core -> ef_content): the loader calls
# only third-party json/spdlog plus its own header-only content headers, so
# there is no back-edge and therefore no MinGW single-pass link-order hazard.
# The third-party link set mirrors ef_core's so the TU compiles in a
    EchelonForge::kernel
# byte-identical environment to its previous in-ef_core compilation (flecs and
# Threads arrive transitively through the components/ headers content includes).
add_library(ef_content STATIC
    ${EF_CONTENT_SOURCES}
)
target_link_libraries(ef_content PRIVATE EchelonForge::kernel_json)

    EchelonForge::kernel
target_include_directories(ef_content PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)

target_link_libraries(ef_content PUBLIC
target_link_libraries(ef_content PRIVATE EchelonForge::kernel_json)
    flecs::flecs
    spdlog::spdlog
    nlohmann_json::nlohmann_json
    Threads::Threads
)

# --- Core Library ---
add_library(ef_core STATIC
    ${EF_CORE_SOURCES}
)

target_include_directories(ef_core PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)

# ef_content is listed first: ef_core's engine/model TUs call into the content
# loader (e.g. simulation_kernel.cpp -> default_unit_factory.h ->
# load_unit_definitions_json), and content never calls back, so ef_content must
# resolve after ef_core on a single-pass link line.  CMake derives that order
# from this dependency edge automatically for every downstream consumer.
target_link_libraries(ef_core PRIVATE EchelonForge::kernel)
target_link_libraries(ef_core PUBLIC
    ef_runtime_composition_adapter
    ef_runtime_composition_contracts
    ef_content
    ef_runtime_authority_contracts
    flecs::flecs
    spdlog::spdlog
    nlohmann_json::nlohmann_json
    Threads::Threads
)

# --- Facade Library (T3 second physical link-unit split, this iteration) ---
# runtime/facade is the T3 unit whose split direction is the *inverse* of the
# I46 content split: instead of a leaf below ef_core, the facade is the
# application layer strictly ABOVE it.  The governance gates already prove the
# direction is one-way -- nothing left inside ef_core (engine/geometry/mission/
# models) may #include runtime/facade (see
# test_include_direction_gate_has_no_new_violations_beyond_the_ratchet_allowlist),
# while facade TUs call down into engine/mission freely.  The remaining named
# T3 units (engine, mission) stay in one archive: splitting them is deferred
# to the T4 batch-wrapper design per the I41 allowlist verdicts.
#
# Because the facade sits on top, ef_core must NOT link ef_facade (that would
# declare a cycle); instead the two consumers whose TUs reference facade
# symbols (ef_py bindings and the ef_test facade suites) link ef_facade
# directly and receive ef_core transitively, which also guarantees the
# single-pass MinGW link order "consumer objects, ef_facade, ef_core, ..."
# that facade's undefined engine/mission symbols require.  No source file
# moves; every include spelling ("runtime/facade/...") is unchanged because
# ef_facade re-exports the same src/ public include directory ef_core does.
# The third-party link set mirrors ef_core's so each facade TU compiles in a
# byte-identical environment to its previous in-ef_core compilation.
add_library(ef_facade STATIC
    ${EF_RUNTIME_FACADE_SOURCES}
)

target_include_directories(ef_facade PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_include_directories(ef_facade PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)

# ef_core is listed first: facade TUs resolve engine/mission/content symbols
# out of ef_core (and ef_content behind it), and nothing in ef_core calls back
# into the facade, so this is the one allowed direction.  CMake derives the
# "ef_facade before ef_core" final-link order from this edge automatically for
# every downstream consumer.
target_link_libraries(ef_facade PUBLIC
    ef_runtime_contracts
    ef_core
    flecs::flecs
    spdlog::spdlog
    nlohmann_json::nlohmann_json
    Threads::Threads
)
target_link_libraries(ef_facade PRIVATE EchelonForge::kernel)

# Production Python uses a private shared backend so its extension link map
# contains one facade-owned import unit instead of publishing ef_core or the
# mixed experimental GPU archive. Diagnostics keeps the raw targets separate.
add_library(ef_facade_backend SHARED
    ${EF_CORE_SOURCES}
    ${EF_RUNTIME_FACADE_SOURCES}
    src/gpu/gpu_flight_shaping_runtime.cpp
    src/gpu/gpu_interaction_broadphase_runtime.cpp
)
target_include_directories(ef_facade_backend PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)
target_compile_definitions(ef_facade_backend PRIVATE EF_FACADE_BACKEND_BUILD=1)
target_link_libraries(ef_facade_backend PRIVATE
    ef_runtime_contracts
    EchelonForge::kernel
    ef_runtime_composition_adapter
    ef_runtime_composition_contracts
    ef_content
    ef_runtime_authority_contracts
    flecs::flecs
    spdlog::spdlog
    nlohmann_json::nlohmann_json
        # RuntimeFacade's public header exposes kernel ContentPin in the
        # selected Environment request. Keep that transitive header contract
        # available to production binding translation units as well as the
        # backend that implements the operation.
        EchelonForge::kernel
    Threads::Threads
)
install(TARGETS ef_facade_backend
    # Windows resolves the private DLL next to ef_py without bootstrap/PATH
    # changes. ELF uses the extension's $ORIGIN/lib install RPATH instead.
    RUNTIME DESTINATION .
    LIBRARY DESTINATION lib
)
# --- Standalone App ---
# The standalone caller is a maintained facade smoke path.  Raw
# SimulationKernel construction remains in the explicitly quarantined
# compatibility/diagnostics targets and is not the app's execution owner.
add_executable(ef_app src/main.cpp)
target_link_libraries(ef_app PRIVATE ef_facade ef_core ef_gpu_experiments)

set(EF_PYTHON_BINDING_SOURCES
    src/interfaces/python/python_module.cpp
    src/interfaces/python/bindings_command.cpp
    # bind_command() domain slices, listed in nanobind registration order.
    src/interfaces/python/bindings_command_enums.cpp
    src/interfaces/python/bindings_command_comm.cpp
    src/interfaces/python/bindings_command_pilot_report.cpp
    src/interfaces/python/bindings_command_pilot_action.cpp
    src/interfaces/python/bindings_command_mission_command.cpp
    src/interfaces/python/bindings_command_task_order.cpp
    src/interfaces/python/bindings_command_task_order_api.cpp
    src/interfaces/python/bindings_command_leader_intent.cpp
    src/interfaces/python/bindings_core.cpp
    # bind_core() domain slices, listed in nanobind registration order.
    src/interfaces/python/bindings_core_enums.cpp
    src/interfaces/python/bindings_core_instruments.cpp
    src/interfaces/python/bindings_core_weapon_profiles.cpp
    src/interfaces/python/bindings_core_unit_data.cpp
    src/interfaces/python/bindings_core_debug_views.cpp
    src/interfaces/python/bindings_core_observation.cpp
    src/interfaces/python/bindings_core_simulation_kernel.cpp
    # SimulationKernel method-surface slices, in the same registration order;
    # the diagnostics sub-slices follow their own orchestration shell.
    src/interfaces/python/bindings_core_kernel_maintained.cpp
    src/interfaces/python/bindings_core_kernel_diagnostics.cpp
    src/interfaces/python/bindings_core_kernel_diagnostics_views.cpp
    src/interfaces/python/bindings_core_kernel_diagnostics_platform_state.cpp
    src/interfaces/python/bindings_core_kernel_diagnostics_missile.cpp
    src/interfaces/python/bindings_core_kernel_legacy.cpp
    src/interfaces/python/bindings_core_kernel_override.cpp
    src/interfaces/python/bindings_core_kernel_diagnostics_ground.cpp
    src/interfaces/python/bindings_episode.cpp
    # bind_episode() domain slices, listed in nanobind registration order.
    src/interfaces/python/bindings_episode_geometry.cpp
    src/interfaces/python/bindings_episode_mission_nav.cpp
    src/interfaces/python/bindings_episode_waypoint_approach.cpp
    src/interfaces/python/bindings_episode_flight_shaping.cpp
    src/interfaces/python/bindings_episode_objective.cpp
    src/interfaces/python/bindings_episode_termination.cpp
    src/interfaces/python/bindings_episode_execution_runtime.cpp
    src/interfaces/python/bindings_episode_state_batch.cpp
    src/interfaces/python/bindings_episode_geodesy.cpp
    src/interfaces/python/bindings_runtime.cpp
    # bind_runtime() domain slices, listed in nanobind registration order.
    src/interfaces/python/bindings_runtime_runtime.cpp
    src/interfaces/python/bindings_runtime_fidelity.cpp
    src/interfaces/python/bindings_runtime_platform.cpp
    src/interfaces/python/bindings_runtime_engagement.cpp
    # bind_runtime_engagement() sub-slices, in the same registration order.
    src/interfaces/python/bindings_runtime_engagement_events.cpp
    src/interfaces/python/bindings_runtime_engagement_damage.cpp
    src/interfaces/python/bindings_runtime_engagement_track_launch.cpp
    src/interfaces/python/bindings_runtime_engagement_munition.cpp
    src/interfaces/python/bindings_runtime_kill_chain.cpp
    src/interfaces/python/bindings_runtime_policy.cpp
    src/interfaces/python/bindings_runtime_batch_setup.cpp
    src/interfaces/python/bindings_runtime_experiment.cpp
    src/interfaces/python/bindings_runtime_batch_request.cpp
    src/interfaces/python/bindings_runtime_learning.cpp
    src/interfaces/python/bindings_runtime_batch_packet.cpp
    src/interfaces/python/bindings_runtime_tasking.cpp
    src/interfaces/python/bindings_runtime_window.cpp
    src/interfaces/python/bindings_runtime_platform_world.cpp
    src/interfaces/python/bindings_runtime_tasking_world.cpp
    src/interfaces/python/bindings_runtime_engine.cpp
    src/interfaces/python/bindings_runtime_facade.cpp
    src/interfaces/python/bindings_runtime_facade_only.cpp
    src/interfaces/python/bindings_gpu.cpp
)

set(EF_PYTHON_DIAGNOSTICS_BINDING_SOURCES ${EF_PYTHON_BINDING_SOURCES})
if (EF_PRODUCTION_FACADE_ONLY)
    list(FILTER EF_PYTHON_BINDING_SOURCES EXCLUDE REGEX "bindings_core|bindings_gpu|bindings_runtime\.cpp$|bindings_runtime_engine\.cpp$")
    EchelonForge::kernel
    # The maintained scenario/world-batch path needs only the core enum DTOs;
    # keep the SimulationKernel and diagnostic core slices quarantined.
    list(APPEND EF_PYTHON_BINDING_SOURCES
        src/interfaces/python/bindings_core_enums.cpp
        src/interfaces/python/bindings_core_instruments.cpp
        src/interfaces/python/bindings_core_unit_data.cpp
        src/interfaces/python/bindings_core_observation.cpp
        src/interfaces/python/bindings_gpu_facade_only.cpp
        # These are maintained contract helpers, not engine owners. Compile
        # them into the extension so the private backend DLL exports only the
        # facade/owned-branch boundary, not every internal helper symbol.
        ${EF_CORE_MISSION_SOURCES}
        ${EF_CORE_GEOMETRY_SOURCES}
        src/runtime/compatibility/runtime_facade_visual_observation.cpp
        src/gpu/gpu_visual_runtime.cpp
        src/gpu/gpu_world_batch_visual_binding_compatibility.cpp
        src/gpu/gpu_execution_observation_runtime.cpp
        # The broadphase provider/registrar is backend-owned. Its implementation
        # stays in ef_facade_backend; production bindings do not call its helpers.
    )
    EchelonForge::kernel
endif()

# --- Python Module ---
nanobind_add_module(ef_py
    ${EF_PYTHON_BINDING_SOURCES}
)
ef_binding_dependency_headers(ef_py)
target_include_directories(ef_py PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)
# bindings_runtime.cpp/bindings_gpu.cpp reference RuntimeFacade symbols, so the
# bindings link the facade unit ahead of ef_core.  ef_core stays a *direct*
# link item on purpose: the engine's compatibility path calls gpu:: helpers
# (the ratcheted world_batch_runtime -> gpu edges) without a declared
# ef_core -> ef_gpu_experiments dependency, and it is ef_core's direct-item
# status that makes CMake repeat it after ef_gpu_experiments on the
# single-pass MinGW link line.  Dropping it in favour of the transitive edge
# through ef_facade could reorder that repetition away.
if (EF_PRODUCTION_FACADE_ONLY)
    target_compile_definitions(ef_py PRIVATE
        EF_PRODUCTION_FACADE_ONLY=1
        EF_FACADE_BACKEND_CONSUMER=1
    )
    target_link_libraries(ef_py PRIVATE
        ef_facade_backend
        flecs::flecs
        spdlog::spdlog
        nlohmann_json::nlohmann_json
        Threads::Threads
    )
else()
    target_link_libraries(ef_py PRIVATE
        ef_facade
        ef_core
    )
endif()

# Source qualification only: neither the production module/shared backend nor
# the optional diagnostics module compiles or registers synthetic terrain input.
if (BUILD_TESTING AND NOT EF_PRODUCTION_FACADE_ONLY)
    target_sources(ef_py PRIVATE
        src/interfaces/python/testing/bindings_ground_terrain_test.cpp
        src/core/engine/testing/simulation_kernel_terrain_test_access.cpp
    )
    target_compile_definitions(ef_py PRIVATE
        EF_ENVIRONMENT_TESTING
        EF_GROUND_TERRAIN_PYTHON_TESTING
    )
endif()

if (EF_BUILD_DIAGNOSTICS_BINDINGS)
    nanobind_add_module(ef_py_diagnostics
        ${EF_PYTHON_DIAGNOSTICS_BINDING_SOURCES}
    )
    ef_binding_dependency_headers(ef_py_diagnostics)
    target_compile_definitions(ef_py_diagnostics PRIVATE EF_PYTHON_DIAGNOSTICS_MODULE=1)
    target_link_libraries(ef_py_diagnostics PRIVATE ef_facade ef_core ef_gpu_experiments)
    install(TARGETS ef_py_diagnostics DESTINATION diagnostics)
endif()

# --- Experimental GPU Scaffolding ---
set(EF_GPU_MAINTAINED_HELPER_SOURCES
    src/gpu/gpu_visual_runtime.cpp
    src/gpu/gpu_world_batch_visual_binding_compatibility.cpp
    src/gpu/gpu_execution_observation_runtime.cpp
    src/gpu/gpu_flight_shaping_runtime.cpp
    src/gpu/gpu_interaction_broadphase_runtime.cpp
)
set(EF_GPU_EXPERIMENT_SOURCES
    ${EF_GPU_MAINTAINED_HELPER_SOURCES}
)

if (EF_ENABLE_CUDA_EXPERIMENTS OR EF_ENABLE_CUDA_RESIDENT_BACKEND)
    enable_language(CUDA)
    find_package(CUDAToolkit REQUIRED)
endif()
if (EF_ENABLE_CUDA_EXPERIMENTS)
    list(APPEND EF_GPU_EXPERIMENT_SOURCES
        src/gpu/gpu_visual_runtime_cuda.cu
        src/gpu/gpu_execution_observation_runtime_cuda.cu
        src/gpu/gpu_flight_shaping_runtime_cuda.cu
        src/gpu/gpu_interaction_broadphase_runtime_cuda.cu
    )
endif()

# The resident backend is a separate experimental runtime target, not another
# Flecs/GPU-helper implementation. Its C++ lifecycle shell and CUDA-off stub
# are always compiled; only the instance-owned device metadata allocator is
# added when EF_ENABLE_CUDA_RESIDENT_BACKEND is explicitly enabled.
set(EF_CUDA_RESIDENT_BACKEND_SOURCES
    src/runtime/facade/internal/cuda_resident/cuda_resident_backend.cpp
    src/runtime/facade/internal/cuda_resident/cuda_resident_device_consumer.cpp
    src/runtime/facade/internal/cuda_resident/cuda_world_store.cpp
    src/runtime/facade/internal/cuda_resident/cuda_world_store_device_lease.cpp
)
if (EF_ENABLE_CUDA_RESIDENT_BACKEND)
    list(APPEND EF_CUDA_RESIDENT_BACKEND_SOURCES
        src/runtime/facade/internal/cuda_resident/cuda_world_store_cuda_storage.cu
        src/runtime/facade/internal/cuda_resident/cuda_world_store_cuda_barrier.cu
        src/runtime/facade/internal/cuda_resident/cuda_world_store_cuda_control_preparation.cu
        src/runtime/facade/internal/cuda_resident/cuda_world_store_cuda_observation.cu
        src/runtime/facade/internal/cuda_resident/cuda_world_store_cuda_state_readback.cu
        src/runtime/facade/internal/cuda_resident/cuda_world_store_cuda_window.cu
        src/runtime/facade/internal/cuda_resident/cuda_world_store_cuda_window_body.cu
    )
endif()

add_library(ef_cuda_resident_backend STATIC ${EF_CUDA_RESIDENT_BACKEND_SOURCES})
target_include_directories(ef_cuda_resident_backend PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_link_libraries(ef_cuda_resident_backend PUBLIC
    flecs::flecs
)
target_compile_definitions(ef_cuda_resident_backend PRIVATE
    $<$<BOOL:${EF_ENABLE_CUDA_RESIDENT_BACKEND}>:EF_ENABLE_CUDA_RESIDENT_BACKEND=1>
)
if (EF_ENABLE_CUDA_RESIDENT_BACKEND)
    target_link_libraries(ef_cuda_resident_backend PUBLIC CUDA::cudart)
    target_compile_options(ef_cuda_resident_backend PRIVATE
        $<$<COMPILE_LANGUAGE:CUDA>:--ptxas-options=-v>
    )
endif()

add_library(ef_cuda_resident_full_window_runner STATIC
    src/runtime/facade/internal/cuda_resident/cuda_resident_full_window_runner.cpp
    src/runtime/facade/internal/cuda_resident/cuda_resident_replay_harness.cpp
)
target_include_directories(ef_cuda_resident_full_window_runner PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_link_libraries(ef_cuda_resident_full_window_runner PUBLIC
    flecs::flecs
)

add_library(ef_gpu_experiments STATIC ${EF_GPU_EXPERIMENT_SOURCES})
target_include_directories(ef_gpu_experiments PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_link_libraries(ef_gpu_experiments PUBLIC
    ef_core
)
target_compile_definitions(ef_gpu_experiments PUBLIC
    $<$<BOOL:${EF_ENABLE_CUDA_EXPERIMENTS}>:EF_ENABLE_CUDA_EXPERIMENTS=1>
)

if (EF_ENABLE_CUDA_EXPERIMENTS)
    target_link_libraries(ef_gpu_experiments PUBLIC CUDA::cudart)
    set_target_properties(ef_gpu_experiments PROPERTIES
        CUDA_SEPARABLE_COMPILATION ON
    )
endif()

if (NOT EF_PRODUCTION_FACADE_ONLY AND UNIX AND NOT APPLE)
    target_link_libraries(ef_py PRIVATE
        -Wl,--start-group
        ef_core
        ef_gpu_experiments
        -Wl,--end-group
    )
elseif (NOT EF_PRODUCTION_FACADE_ONLY)
    target_link_libraries(ef_py PRIVATE ef_gpu_experiments)
endif()

# Optional GPU parity/performance diagnostics, built explicitly by target name.
# The interaction_broadphase benchmark invokes its native probe; the others
# retain standalone manual workflows. None is registered with CTest. Keep them
# outside default builds to avoid relinking the engine for optional diagnostics.
# Broadphase/candidate probes still use __builtin_popcount; their MSVC
# portability needs a separate fix.
add_executable(ef_gpu_visual_probe EXCLUDE_FROM_ALL
    src/tools/experimental/gpu_probes/gpu_visual_probe.cpp
)
target_link_libraries(ef_gpu_visual_probe PRIVATE
    ef_gpu_experiments
)

add_executable(ef_gpu_execution_observation_probe EXCLUDE_FROM_ALL
    src/tools/experimental/gpu_probes/gpu_execution_observation_probe.cpp
)
target_link_libraries(ef_gpu_execution_observation_probe PRIVATE
    ef_gpu_experiments
)

add_executable(ef_gpu_flight_shaping_probe EXCLUDE_FROM_ALL
    src/tools/experimental/gpu_probes/gpu_flight_shaping_probe.cpp
)
target_link_libraries(ef_gpu_flight_shaping_probe PRIVATE
    ef_gpu_experiments
)

add_executable(ef_gpu_interaction_broadphase_probe EXCLUDE_FROM_ALL
    src/tools/experimental/gpu_probes/gpu_interaction_broadphase_probe.cpp
)
target_link_libraries(ef_gpu_interaction_broadphase_probe PRIVATE
    ef_gpu_experiments
)

add_executable(ef_gpu_sensor_candidate_probe EXCLUDE_FROM_ALL
    src/tools/experimental/gpu_probes/gpu_sensor_candidate_probe.cpp
)
target_link_libraries(ef_gpu_sensor_candidate_probe PRIVATE
    ef_gpu_experiments
)

add_executable(ef_gpu_comm_candidate_probe EXCLUDE_FROM_ALL
    src/tools/experimental/gpu_probes/gpu_comm_candidate_probe.cpp
)
target_link_libraries(ef_gpu_comm_candidate_probe PRIVATE
    ef_gpu_experiments
)

add_executable(ef_gpu_visual_candidate_probe EXCLUDE_FROM_ALL
    src/tests/test_unit_catalog_admission.cpp
    src/tools/experimental/gpu_probes/gpu_visual_candidate_probe.cpp
    src/tests/test_aero_state_publication.cpp
    src/tests/test_aerodynamics_publication.cpp
    src/tests/test_sensor_publication.cpp
)
target_link_libraries(ef_gpu_visual_candidate_probe PRIVATE
    ef_gpu_experiments
)

# --- Testing ---
# 5. doctest (C++ unit test framework)
if (BUILD_TESTING)
# Focused native consumer. It intentionally links only the public contracts
# target; a passing build proves the identity DTO shell has no engine, facade,
    src/tests/test_ship_motion_publication.cpp
# Flecs, binding-runtime, JSON, or Cordis compile/link dependency.
add_executable(ef_runtime_contracts_compile_test
    src/tests/test_runtime_identity_contracts.cpp
)

add_executable(ef_runtime_identity_artifacts_test
    src/tests/test_aero_state_publication.cpp
    src/tests/test_aerodynamics_publication.cpp
    src/tests/test_sensor_publication.cpp
    src/tests/test_main.cpp
    src/tests/test_runtime_identity_artifacts.cpp
)
target_include_directories(ef_runtime_identity_artifacts_test PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
    src/tests/test_force_publication.cpp
target_link_libraries(ef_runtime_identity_artifacts_test PRIVATE
    src/tests/test_propulsion_publication.cpp
    ef_runtime_identity_artifacts
    doctest::doctest
)
add_dependencies(ef_runtime_identity_artifacts_test ef_runtime_identity_artifact_check)

    src/tests/test_ship_motion_publication.cpp
# Retained historical plan vectors use a separately compiled qualification
# archive. The compile definition is private, and no production target links it.
add_library(ef_runtime_authority_qualification_contracts STATIC
    src/runtime/contracts/authority/runtime_authority_contract.cpp
)
    src/tests/test_aero_state_publication.cpp
    src/tests/test_aerodynamics_publication.cpp
    src/tests/test_sensor_publication.cpp
target_include_directories(ef_runtime_authority_qualification_contracts PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_features(ef_runtime_authority_qualification_contracts PUBLIC cxx_std_20)
target_compile_definitions(ef_runtime_authority_qualification_contracts PRIVATE
    src/tests/test_force_publication.cpp
    EF_RUNTIME_AUTHORITY_QUALIFICATION
    src/tests/test_propulsion_publication.cpp
)
target_link_libraries(ef_runtime_authority_qualification_contracts PUBLIC
    EchelonForge::kernel
)
    src/tests/test_ship_motion_publication.cpp
    src/tests/test_child_of_partition.cpp
target_link_libraries(ef_runtime_authority_qualification_contracts PRIVATE
    EchelonForge::kernel_json
    ef_runtime_composition_contracts
    nlohmann_json::nlohmann_json
)
    src/tests/test_aero_state_publication.cpp
    src/tests/test_aerodynamics_publication.cpp
    src/tests/test_sensor_publication.cpp

add_executable(ef_runtime_authority_production_test
    src/tests/test_main.cpp
    src/tests/test_runtime_authority_production.cpp
)
    src/tests/test_force_publication.cpp
target_link_libraries(ef_runtime_authority_production_test PRIVATE
    src/tests/test_propulsion_publication.cpp
    ef_runtime_authority_contracts
    doctest::doctest
    nlohmann_json::nlohmann_json
)
    src/tests/test_ship_motion_publication.cpp
target_include_directories(ef_runtime_authority_production_test PRIVATE
    src/tests/test_child_of_partition.cpp
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_definitions(ef_runtime_authority_production_test PRIVATE
    EF_SOURCE_ROOT="${CMAKE_CURRENT_SOURCE_DIR}"
    src/tests/test_aero_state_publication.cpp
    src/tests/test_aerodynamics_publication.cpp
    src/tests/test_sensor_publication.cpp
)

add_executable(ef_runtime_authority_contract_test
    src/tests/test_main.cpp
    src/tests/test_runtime_authority_contract.cpp
    src/tests/test_force_publication.cpp
    src/tests/test_runtime_authority_unicode.cpp
    src/tests/test_propulsion_publication.cpp
    src/tests/test_runtime_composition_validation.cpp
)
target_link_libraries(ef_runtime_authority_contract_test PRIVATE
    ef_runtime_authority_qualification_contracts
    EchelonForge::kernel
    doctest::doctest
    nlohmann_json::nlohmann_json
)
target_include_directories(ef_runtime_authority_contract_test PRIVATE
    src/tests/test_aero_state_publication.cpp
    src/tests/test_aerodynamics_publication.cpp
    src/tests/test_sensor_publication.cpp
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_definitions(ef_runtime_authority_contract_test PRIVATE
    EF_SOURCE_ROOT="${CMAKE_CURRENT_SOURCE_DIR}"
)
    src/tests/test_force_publication.cpp
add_dependencies(ef_runtime_authority_contract_test ef_runtime_authority_production_test)
    src/tests/test_propulsion_publication.cpp

target_link_libraries(ef_runtime_contracts_compile_test PRIVATE
    ef_runtime_contracts
)

ef_make_kernel_dependency_available(doctest)

add_test(NAME pinned_dependency_diagnostics_patch
    COMMAND "${Python_EXECUTABLE}" -B -m pytest -q --confcutdir=tests/architecture
    src/tests/test_aero_state_publication.cpp
    src/tests/test_aerodynamics_publication.cpp
    src/tests/test_sensor_publication.cpp
        "${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/build_system/test_pinned_dependency_diagnostics_patch.py"
)
set_tests_properties(pinned_dependency_diagnostics_patch PROPERTIES
    WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}" LABELS "qualification;release;build-system")

    src/tests/test_force_publication.cpp
# The terrain point candidate is tested against the actual provider without
    src/tests/test_propulsion_publication.cpp
# pulling in the simulation kernel, Ground systems, bindings or the GPU compatibility provider.
if (NOT EF_PRODUCTION_FACADE_ONLY)
add_executable(ef_environment_terrain_point_test
    src/tests/test_main.cpp
    src/tests/test_environment_terrain_point.cpp
    src/models/environment/default_environment_model.cpp
)
target_link_libraries(ef_environment_terrain_point_test PRIVATE
    doctest::doctest
    src/tests/test_aero_state_publication.cpp
    src/tests/test_aerodynamics_publication.cpp
    src/tests/test_sensor_publication.cpp
    nlohmann_json::nlohmann_json
    EchelonForge::kernel
)
target_include_directories(ef_environment_terrain_point_test PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_compile_definitions(ef_environment_terrain_point_test PRIVATE
    src/tests/test_force_publication.cpp
    EF_ENVIRONMENT_TESTING
    src/tests/test_propulsion_publication.cpp
    EF_SOURCE_ROOT="${CMAKE_CURRENT_SOURCE_DIR}"
)
add_test(NAME environment_terrain_point COMMAND ef_environment_terrain_point_test)
set_tests_properties(environment_terrain_point PROPERTIES LABELS "fast;native")

# Compile the actual normative declaration, rather than parsing C++ source or
# resealing a digest. Python compares this test-only view with mirror/originals.
add_executable(ef_environment_fixture_data_probe src/tests/environment_fixture_data_probe.cpp)
target_include_directories(ef_environment_fixture_data_probe PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
    src/tests/test_aero_state_publication.cpp
    src/tests/test_aerodynamics_publication.cpp
    src/tests/test_sensor_publication.cpp
target_link_libraries(ef_environment_fixture_data_probe PRIVATE nlohmann_json::nlohmann_json)
endif()

set(EF_TEST_SOURCES
    src/tests/test_main.cpp
    src/tests/test_force_publication.cpp
    src/tests/test_runtime_warning_contracts.cpp
    src/tests/test_propulsion_publication.cpp
    src/tests/test_damage_intersection_bounds.cpp
    src/tests/test_queue_reflection_offsets.cpp
    src/core/engine/testing/simulation_kernel_composition_test_access.cpp
    src/tests/test_simulation_kernel_smoke.cpp
    src/tests/test_components_basic.cpp
    src/tests/test_content_compile_passes.cpp
    src/tests/test_aero_physics_common.cpp
    src/tests/test_submarine_bathymetry.cpp
    src/tests/test_acoustic_active_mode.cpp
    src/tests/test_geodesy.cpp
    src/tests/test_navigation_system.cpp
    src/tests/test_ground_contact_solver.cpp
    src/tests/test_ground_movement.cpp
    src/tests/test_ground_damage_system.cpp
    src/tests/test_naval_damage_response.cpp
    src/tests/test_timestep_contract.cpp
    src/tests/test_ship_maneuvering.cpp
    src/tests/test_force_publication.cpp
    src/tests/test_embarked_air_ops_system.cpp
    src/tests/test_propulsion_publication.cpp
    src/tests/test_world_cv_alpha_beta_tracker.cpp
    src/tests/test_air_perception_qualification.cpp
    src/tests/test_reference_physics_execution.cpp
    src/tests/test_data_link_c2_ew.cpp
    src/tests/test_modular_domain_manifests.cpp
    src/tests/test_semantic_pipeline_phases.cpp
    src/tests/test_track_manager_system.cpp
    src/tests/test_kalman_seeker.cpp
    src/tests/test_structural_failure_system.cpp
    src/tests/test_control_surface_damage_coupling.cpp
    src/tests/test_acoustic_model.cpp
    src/tests/test_force_system.cpp
    src/tests/test_propulsion_logistics.cpp
    src/tests/test_world_batch_backend_contract.cpp
    # Only the CUDA-resident suites without a second home stay here.  The
    # lifecycle, state, device-consumer, performance and replay translation
    # units are compiled and run by ef_cuda_resident_lifecycle_test /
    # ef_cuda_resident_replay_test, which link nothing but
    # ef_cuda_resident_backend + doctest -- proof they need no ef_core symbol.
    # Listing them here too compiled each one a second time against the full
    # engine graph and made ctest execute the same doctest cases twice.
    src/tests/test_cuda_resident_backend_admission.cpp
    src/tests/test_cuda_resident_fixed_air_cpu_reference.cpp
    src/tests/test_cuda_resident_control_preparation_cpu_reference.cpp
    src/tests/test_cuda_flight_control_limits_parity.cpp
    src/tests/test_cuda_resident_flight_dynamics_cpu_reference.cpp
    src/tests/test_cuda_propulsion_parity.cpp
    src/tests/test_world_batch_runtime.cpp
    src/tests/test_reference_physics_admission.cpp
    src/tests/test_default_effects_model.cpp
    src/tests/test_fuze_stage.cpp
    src/tests/test_stable_entity_identity.cpp
    src/tests/test_air_ew_decoy.cpp
    src/tests/test_air_ew_jamming.cpp
    src/tests/test_air_ew_rf_contract.cpp
    src/tests/test_air_ew_esm.cpp
    src/tests/test_sensor_scan_boundaries.cpp
    src/tests/test_air_ew_native.cpp
    src/tests/test_simulation_kernel_rng_stream.cpp
    src/tests/test_native_world_state_codec.cpp
)
if (NOT EF_PRODUCTION_FACADE_ONLY)
    list(APPEND EF_TEST_SOURCES
        src/core/engine/testing/simulation_kernel_terrain_test_access.cpp
        src/tests/test_terrain_line_of_sight.cpp
        src/tests/test_environment_raster_boundary.cpp
        src/tests/test_ground_direct_fire_line_of_sight.cpp
        src/tests/test_environment_fixture_transactions.cpp
    )
endif()

# Compile the real release factory/service with the orchestration type unavailable.
# This catches an exact SimulationKernel include, member, constructor argument
# or typed callback even if the ordinary ef_core build would accept it. It is a
# compile boundary, not a link proof against erased callbacks or free helpers.
add_library(ef_weapon_release_boundary OBJECT
    src/core/engine/simulation_kernel_services.cpp
    src/core/engine/simulation_kernel_weapon_release_service.cpp
)
target_include_directories(ef_weapon_release_boundary PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(ef_weapon_release_boundary PRIVATE
    flecs::flecs
    spdlog::spdlog
    nlohmann_json::nlohmann_json
)
set(release_boundary_header
    "${CMAKE_CURRENT_SOURCE_DIR}/src/tests/weapon_release_kernel_dependency_fence.h")
if (MSVC)
    target_compile_options(ef_weapon_release_boundary PRIVATE "/FI${release_boundary_header}")
else()
    target_compile_options(ef_weapon_release_boundary PRIVATE -include "${release_boundary_header}")
endif()

add_executable(ef_test ${EF_TEST_SOURCES})
# Existing Linux and Windows native-suite builds must also compile this fence.
add_dependencies(ef_test ef_weapon_release_boundary)
# These two targets compile the private rollback seam in test-enabled builds.
# A source property would also affect the separate production shared-backend
# compilation of the default provider catalog; keep that compilation unmodified.
target_compile_definitions(ef_core PRIVATE EF_RUNTIME_COMPOSITION_TESTING)
target_compile_definitions(ef_test PRIVATE EF_RUNTIME_COMPOSITION_TESTING)
if (NOT EF_PRODUCTION_FACADE_ONLY)
    target_compile_definitions(ef_core PRIVATE EF_ENVIRONMENT_TESTING)
    target_compile_definitions(ef_test PRIVATE EF_ENVIRONMENT_TESTING)
endif()
# test_runtime_facade_*.cpp reference RuntimeFacade symbols, so ef_test links
# ef_facade ahead of ef_core; the remaining suites keep their direct ef_core /
# ef_gpu_experiments edges unchanged.
target_link_libraries(ef_test PRIVATE
    ef_facade
    ef_core
    ef_cuda_resident_backend
    ef_gpu_experiments
    doctest::doctest
)
target_include_directories(ef_test PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_compile_definitions(ef_test PRIVATE
    EF_SOURCE_ROOT="${CMAKE_CURRENT_SOURCE_DIR}"
)
# Faults inside a running Flecs callback must be exercised in a disposable
# process. This probe is a test executable, never a runtime provider or binding.
add_executable(ef_native_system_fault_probe src/tests/native_system_fault_probe.cpp)
target_link_libraries(ef_native_system_fault_probe PRIVATE ef_facade)
target_include_directories(ef_native_system_fault_probe PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
if (MSVC)
    target_compile_definitions(ef_test PRIVATE _USE_MATH_DEFINES)
    target_compile_definitions(ef_native_system_fault_probe PRIVATE _USE_MATH_DEFINES)
endif()
add_test(NAME ship_motion_publication COMMAND ef_test --test-suite=ship_motion_publication)

    ship_motion_publication
# The composition lifecycle test is intentionally focused. It links only the isolated
# lifecycle library and doctest, so passing this target cannot be mistaken for
# constructor, system, backend, binding, or Cordis integration.
add_executable(ef_composition_lifecycle_test
    src/tests/test_main.cpp
    src/tests/test_composition_lifecycle.cpp
    src/tests/test_runtime_composition_projection_ingestion.cpp
    src/tests/test_runtime_composition_values.cpp
)
target_link_libraries(ef_composition_lifecycle_test PRIVATE
    ef_runtime_composition_adapter
    ef_runtime_composition_contracts
    doctest::doctest
    nlohmann_json::nlohmann_json
    Threads::Threads
)
target_include_directories(ef_composition_lifecycle_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_definitions(ef_composition_lifecycle_test PRIVATE
    EF_SOURCE_ROOT="${CMAKE_CURRENT_SOURCE_DIR}"
)
add_test(NAME ship_motion_publication COMMAND ef_test --test-suite=ship_motion_publication)

    ship_motion_publication
# Runtime conformance seam: Python-produced request, lock, manifest, and
# profile-projection artifacts must survive native revalidation, then exercise
# the production default provider composition for one native step.
add_executable(ef_runtime_composition_conformance_test
    src/tests/test_runtime_composition_conformance.cpp
)
target_link_libraries(ef_runtime_composition_conformance_test PRIVATE
    ef_core
    ef_runtime_composition_adapter
    ef_runtime_composition_contracts
    ef_runtime_authority_contracts
    nlohmann_json::nlohmann_json
)
target_include_directories(ef_runtime_composition_conformance_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)

# Backend provider admission: the generated default backend request must be admitted
# by the native provider catalog, while diagnostics-only, candidate, unknown,
# or capability-mismatched requests fail before any backend factory runs.
add_test(NAME ship_motion_publication COMMAND ef_test --test-suite=ship_motion_publication)
add_executable(ef_backend_provider_migration_test
    ship_motion_publication
    src/tests/test_main.cpp
    src/tests/test_backend_provider_migration.cpp
)
if (UNIX AND NOT APPLE)
    target_link_libraries(ef_backend_provider_migration_test PRIVATE
        -Wl,--start-group
        ef_facade
        ef_core
        ef_gpu_experiments
        -Wl,--end-group
        doctest::doctest
        nlohmann_json::nlohmann_json
    )
else()
    target_link_libraries(ef_backend_provider_migration_test PRIVATE
        ef_facade
        ef_gpu_experiments
        doctest::doctest
        nlohmann_json::nlohmann_json
    )
add_test(NAME ship_motion_publication COMMAND ef_test --test-suite=ship_motion_publication)
endif()
    ship_motion_publication
target_include_directories(ef_backend_provider_migration_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_definitions(ef_backend_provider_migration_test PRIVATE
    EF_SOURCE_ROOT="${CMAKE_CURRENT_SOURCE_DIR}"
)

# Composition evidence: the facade must export owner-joined composition evidence
# from the realized backend/worlds and reject strict identity mismatches without
# inventing a fallback profile.
add_executable(ef_composition_evidence_test
    src/tests/test_main.cpp
    src/tests/test_composition_evidence.cpp
    src/tests/test_mechanism_reference_composition.cpp
    src/tests/test_reference_physics_facade.cpp
    src/tests/test_native_snapshot_expectation.cpp
)
if (UNIX AND NOT APPLE)
    target_link_libraries(ef_composition_evidence_test PRIVATE
        -Wl,--start-group
    ship_motion_publication
        ef_facade
        ef_core
        ef_gpu_experiments
        -Wl,--end-group
        doctest::doctest
        nlohmann_json::nlohmann_json
    )
else()
    target_link_libraries(ef_composition_evidence_test PRIVATE
        ef_facade
        ef_gpu_experiments
        doctest::doctest
        nlohmann_json::nlohmann_json
    )
endif()
target_include_directories(ef_composition_evidence_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_definitions(ef_composition_evidence_test PRIVATE
    EF_SOURCE_ROOT="${CMAKE_CURRENT_SOURCE_DIR}"
)

# Focused target for CUDA-on resident-backend validation. It deliberately avoids
# the full ef_core graph, whose current MSVC portability debt is unrelated to the
# RB3-RB7 lifecycle, state-barrier, Phase A/B, Phase-D, and device-view contracts.
    ship_motion_publication
add_executable(ef_cuda_resident_lifecycle_test
    src/tests/test_main.cpp
    src/tests/test_cuda_resident_backend_lifecycle.cpp
    src/tests/test_cuda_resident_backend_state.cpp
    src/tests/test_cuda_resident_control_preparation.cpp
    src/tests/test_cuda_resident_flight_dynamics.cpp
    src/tests/test_cuda_resident_observation_projection.cpp
    src/tests/test_cuda_resident_observation_projection_cpu_reference.cpp
    src/tests/test_cuda_resident_performance.cpp
    src/tests/test_cuda_resident_device_consumer.cpp
)
target_link_libraries(ef_cuda_resident_lifecycle_test PRIVATE
    ef_cuda_resident_backend
    doctest::doctest
)
target_include_directories(ef_cuda_resident_lifecycle_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)

# RB8 replay/shadow validation keeps the CUDA-on target independent of ef_core's
# pre-existing MSVC portability debt. Its CPU lane is the separately pinned
# fixed-air fixture oracle used by the CUDA CPU-reference tests, not a second
# maintained backend. Shadow results never route into RuntimeFacade or state.
    ship_motion_publication
add_executable(ef_cuda_resident_replay_test
    src/tests/test_main.cpp
    src/runtime/facade/internal/cuda_resident/cuda_resident_replay_harness.cpp
    src/tests/test_cuda_resident_replay.cpp
    src/tests/test_cuda_resident_replay_projection.cpp
    src/tests/test_cuda_resident_replay_support.cpp
)
target_link_libraries(ef_cuda_resident_replay_test PRIVATE
    ef_cuda_resident_backend
    doctest::doctest
)
target_include_directories(ef_cuda_resident_replay_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)

add_executable(ef_cuda_resident_full_window_test
    src/tests/test_main.cpp
    src/tests/test_cuda_resident_full_window.cpp
)
target_link_libraries(ef_cuda_resident_full_window_test PRIVATE
    ef_cuda_resident_backend
    ef_cuda_resident_full_window_runner
    doctest::doctest
    ship_motion_publication
)
target_include_directories(ef_cuda_resident_full_window_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)

# CTest entries for all doctest suites plus focused structural-failure lanes.
add_test(NAME ef_test_all COMMAND ef_test)
set_tests_properties(ef_test_all PROPERTIES WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME native_warning_regressions COMMAND ef_test
    --test-suite=runtime_warning_contracts,damage_intersection_bounds,queue_reflection_offsets)
set_tests_properties(native_warning_regressions PROPERTIES
    WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}" LABELS "qualification;native;release")
add_test(NAME structural_failure_state COMMAND ef_test --test-suite=structural_failure_state)
add_test(NAME structural_failure_events COMMAND ef_test --test-suite=structural_failure_events)
add_test(NAME structural_failure_break_modes COMMAND ef_test --test-suite=structural_failure_break_modes)
add_test(NAME structural_consequence COMMAND ef_test --test-suite=structural_consequence)
add_test(NAME aircraft_damage_lifecycle COMMAND ef_test --test-suite=aircraft_damage_lifecycle)
add_test(NAME world_batch_runtime COMMAND ef_test --test-suite=world_batch_runtime)
set_tests_properties(world_batch_runtime PROPERTIES WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME reference_physics_admission COMMAND ef_test --test-suite=reference_physics_admission)
add_test(NAME reference_physics_execution COMMAND ef_test --test-suite=reference_physics_execution)
set_tests_properties(reference_physics_admission reference_physics_execution
    PROPERTIES WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME cuda_resident_lifecycle COMMAND ef_cuda_resident_lifecycle_test)
add_test(NAME cuda_resident_replay COMMAND ef_cuda_resident_replay_test)
add_test(NAME cuda_resident_full_window COMMAND ef_cuda_resident_full_window_test)
add_test(NAME default_effects_model COMMAND ef_test --test-suite=default_effects_model)
set_tests_properties(default_effects_model PROPERTIES WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME composition_lifecycle COMMAND ef_composition_lifecycle_test)
add_test(NAME backend_provider_migration COMMAND ef_backend_provider_migration_test)
add_test(NAME composition_evidence COMMAND ef_composition_evidence_test)
add_test(NAME runtime_contracts_compile COMMAND ef_runtime_contracts_compile_test)
add_test(NAME runtime_identity_artifacts COMMAND ef_runtime_identity_artifacts_test)
add_test(NAME runtime_identity_artifact_handoff
    COMMAND "${Python_EXECUTABLE}" -B
        "${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures/runtime_contracts/check_native_identity_artifact.py"
        "$<TARGET_FILE:ef_runtime_identity_artifact_check>")
add_test(NAME runtime_authority_contract COMMAND ef_runtime_authority_contract_test)
add_test(NAME runtime_authority_contract_production COMMAND ef_runtime_authority_production_test)
add_test(
    NAME runtime_authority_boundary
    COMMAND ${CMAKE_COMMAND}
        -DMANIFEST=${CMAKE_CURRENT_BINARY_DIR}/ef_runtime_authority_boundary_manifest.txt
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_runtime_authority_boundary.cmake
)
add_test(
    NAME runtime_contracts_boundary
    COMMAND ${CMAKE_COMMAND}
        -DMANIFEST=${CMAKE_CURRENT_BINARY_DIR}/ef_runtime_contracts_boundary_manifest.txt
        -DINSTALL_SCRIPT=${CMAKE_CURRENT_BINARY_DIR}/cmake_install.cmake
        -DEXPECTED_INCLUDE_ROOT=${CMAKE_CURRENT_SOURCE_DIR}/include
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_runtime_contracts_boundary.cmake
)
add_test(
    NAME runtime_composition_boundary
    COMMAND ${CMAKE_COMMAND}
        -DMANIFEST=${CMAKE_CURRENT_BINARY_DIR}/ef_runtime_composition_boundary_manifest.txt
        -DSOURCE_ROOT=${CMAKE_CURRENT_SOURCE_DIR}
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_runtime_composition_boundary.cmake
)
add_test(
    NAME runtime_composition_conformance
    COMMAND ef_runtime_composition_conformance_test
        ${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/default_runtime_composition_request.v1.json
        ${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/default_admitted_catalog_lock.v1.json
        ${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/owner_authority_registry.v1.json
        ${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/default_compatibility_manifest.requested.json
        ${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/default_compatibility_manifest.resolved.json
        ${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/default_runtime_profile_projection.v1.json
        ${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/default_resolved_execution_plan.v1.json
)

# CTest labels are the native lane declaration.  They are additive: existing
# test names and commands remain unchanged, while fast/qualification/nightly/
# release/research runners can select an explicit failure audience without
# maintaining another regex-only inventory.
set_tests_properties(
    ef_test_all
    structural_failure_state
    structural_failure_events
    structural_failure_break_modes
    structural_consequence
    aircraft_damage_lifecycle
    world_batch_runtime
    default_effects_model
    PROPERTIES LABELS "nightly;native"
)
set_tests_properties(
    runtime_contracts_compile
    runtime_identity_artifacts
    runtime_identity_artifact_handoff
    runtime_authority_contract
    runtime_authority_contract_production
    PROPERTIES LABELS "fast;native"
)
set_tests_properties(
    cuda_resident_lifecycle
    cuda_resident_replay
    cuda_resident_full_window
    PROPERTIES LABELS "research;cuda"
)
set_tests_properties(
    composition_lifecycle
    backend_provider_migration
    composition_evidence
    runtime_composition_conformance
    PROPERTIES LABELS "qualification;native;release"
)
# Linux release executes these suites through ef_test_all; Windows qualification
# retains the focused entries without running the aggregate.
set_tests_properties(
    reference_physics_admission
    reference_physics_execution
    PROPERTIES LABELS "qualification;native"
)
set_tests_properties(
    runtime_authority_boundary
    runtime_contracts_boundary
    runtime_composition_boundary
    PROPERTIES LABELS "qualification;native;boundary;release"
)
endif()

set(EF_PROJECT_WARNING_TARGETS
    ef_runtime_contracts
    ef_runtime_identity_artifacts
    ef_runtime_identity_artifact_check
    ef_runtime_identity_artifacts_test
    ef_runtime_authority_contracts
    ef_runtime_composition_contracts
    ef_runtime_composition_adapter
    ef_core
    ef_content
    ef_facade
    ef_app
    ef_py
    ef_cuda_resident_backend
    ef_cuda_resident_full_window_runner
    ef_gpu_experiments
    ef_gpu_visual_probe
    ef_gpu_execution_observation_probe
    ef_gpu_flight_shaping_probe
    ef_gpu_interaction_broadphase_probe
    ef_gpu_sensor_candidate_probe
    ef_gpu_comm_candidate_probe
    ef_gpu_visual_candidate_probe
    ef_test
    ef_weapon_release_boundary
    ef_environment_terrain_point_test
    ef_environment_fixture_data_probe
    ef_runtime_contracts_compile_test
    ef_runtime_authority_contract_test
    ef_runtime_authority_production_test
    ef_runtime_authority_qualification_contracts
    ef_composition_lifecycle_test
    ef_backend_provider_migration_test
    ef_composition_evidence_test
    ef_runtime_composition_conformance_test
    ef_cuda_resident_lifecycle_test
    ef_cuda_resident_replay_test
    ef_cuda_resident_full_window_test
)

foreach(target_name IN LISTS EF_PROJECT_WARNING_TARGETS)
    if (TARGET ${target_name})
        ef_enable_project_warnings(${target_name})
    endif()
endforeach()

# The raw source-test module contains a synthetic input adapter and is never
# distributable. Production and non-testing raw builds retain normal installation.
if (NOT BUILD_TESTING OR EF_PRODUCTION_FACADE_ONLY)
    install(TARGETS ef_py DESTINATION .)
endif()
set_target_properties(ef_py PROPERTIES INSTALL_RPATH "$ORIGIN/lib")

# Keep runtime-relative resource lookup working in installed wheels.  The
# Python runtime resolves these paths from the wheel root, matching the source
# checkout layout.
# Keep the two repository-only research configurations out of distribution.
# Sync these exact path exclusions with pyproject.toml.
install(DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/examples/config" DESTINATION examples
    PATTERN "examples/config/training/active/air_combat/air_combat_1v1_f16c_scripted_red_tg_p7_target_geometry_proxy_world_batch_probe_32k_v1.json" EXCLUDE
    PATTERN "examples/config/training/active/air_combat/air_combat_1v1_f16c_scripted_red_tg_p7_target_geometry_proxy_world_batch_probe_v1.json" EXCLUDE
)
install(DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/scenarios" DESTINATION .)
# The selectable scripted Air owner uses the same root-relative exact two-file
# release in source and installed layouts. Do not distribute the example code
# or imply support for arbitrary trained checkpoint formats.
install(FILES
    "${CMAKE_CURRENT_SOURCE_DIR}/examples/policies/air_execution_scripted.v1.json"
    "${CMAKE_CURRENT_SOURCE_DIR}/examples/policies/air_execution_scripted.checkpoint.v1.json"
    DESTINATION examples/policies
)

# Public-contract consumer boundary. The focused compile test, passive artifact
# adapter, and actual published native owner in maintained facade build routes are admitted.
# Other production consumers remain excluded; keeping this at the end
# observes the complete final directory/target graph rather than a hand-picked
# root-only CMake text region.
function(ef_collect_directory_targets directory output)
    get_property(local_targets DIRECTORY "${directory}" PROPERTY BUILDSYSTEM_TARGETS)
    set(collected ${local_targets})
    get_property(child_directories DIRECTORY "${directory}" PROPERTY SUBDIRECTORIES)
    foreach(child IN LISTS child_directories)
        ef_collect_directory_targets("${child}" child_targets)
        list(APPEND collected ${child_targets})
    endforeach()
    set(${output} ${collected} PARENT_SCOPE)
endfunction()

function(ef_assert_runtime_contract_boundary)
    get_target_property(contract_links ef_runtime_contracts LINK_LIBRARIES)
    get_target_property(contract_interface_links ef_runtime_contracts INTERFACE_LINK_LIBRARIES)
    get_target_property(contract_includes ef_runtime_contracts INCLUDE_DIRECTORIES)
    get_target_property(contract_interface_includes ef_runtime_contracts INTERFACE_INCLUDE_DIRECTORIES)
    get_target_property(contract_sources ef_runtime_contracts SOURCES)

    if (contract_links OR contract_interface_links)
        message(FATAL_ERROR "ef_runtime_contracts must not link another target")
    endif()

    set(expected_include "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>")
    if (NOT "${contract_includes}" STREQUAL "${expected_include}" OR
        NOT "${contract_interface_includes}" STREQUAL "${expected_include}")
        message(FATAL_ERROR "ef_runtime_contracts must expose only the public include root")
    endif()

    if (NOT "${contract_sources}" STREQUAL "${EF_RUNTIME_CONTRACTS_SOURCES}")
        message(FATAL_ERROR "ef_runtime_contracts source ownership drifted")
    endif()

    set(allowed_consumers ef_runtime_contracts_compile_test ef_runtime_identity_artifacts
        ef_facade ef_facade_backend)
    set(allowed_artifact_consumers ef_runtime_identity_artifact_check ef_runtime_identity_artifacts_test)
    ef_collect_directory_targets("${CMAKE_CURRENT_SOURCE_DIR}" all_targets)
    foreach(candidate IN LISTS all_targets)
        if (candidate STREQUAL ef_runtime_contracts)
            continue()
        endif()
        get_target_property(candidate_links ${candidate} LINK_LIBRARIES)
        get_target_property(candidate_interface_links ${candidate} INTERFACE_LINK_LIBRARIES)
        set(candidate_edges "${candidate_links};${candidate_interface_links}")
        string(FIND "${candidate_edges}" "ef_runtime_contracts" contract_edge)
        string(FIND "${candidate_edges}" "EchelonForge::runtime_contracts" alias_edge)
        if ((NOT contract_edge EQUAL -1 OR NOT alias_edge EQUAL -1)
                AND NOT candidate IN_LIST allowed_consumers)
            message(FATAL_ERROR
                "target ${candidate} consumes ef_runtime_contracts outside its allowed consumer boundary")
        endif()
        string(FIND "${candidate_edges}" "ef_runtime_identity_artifacts" artifact_edge)
        if (NOT artifact_edge EQUAL -1 AND NOT candidate IN_LIST allowed_artifact_consumers)
            message(FATAL_ERROR
                "target ${candidate} consumes the passive identity adapter outside its allowed boundary")
        endif()
    endforeach()
endfunction()

ef_assert_runtime_contract_boundary()

# Observe both independent TU compilations after all source/target mutations.
get_source_file_property(provider_source_test_definitions
    src/runtime/providers/default_simulation_provider_catalog.cpp COMPILE_DEFINITIONS)
if (NOT provider_source_test_definitions)
    set(provider_source_test_definitions "")
endif()
file(GENERATE
    OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/ef_runtime_composition_boundary_manifest.txt"
    CONTENT
"core_links=$<JOIN:$<TARGET_PROPERTY:ef_core,LINK_LIBRARIES>,|>
shared_links=$<JOIN:$<TARGET_PROPERTY:ef_facade_backend,LINK_LIBRARIES>,|>
adapter_links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_composition_adapter,LINK_LIBRARIES>,|>
adapter_interface_includes=$<JOIN:$<TARGET_PROPERTY:ef_runtime_composition_adapter,INTERFACE_INCLUDE_DIRECTORIES>,|>
contract_interface_includes=$<JOIN:$<TARGET_PROPERTY:ef_runtime_composition_contracts,INTERFACE_INCLUDE_DIRECTORIES>,|>
kernel_interface_includes=$<JOIN:$<TARGET_PROPERTY:ef_kernel,INTERFACE_INCLUDE_DIRECTORIES>,|>
core_definitions=$<JOIN:$<TARGET_PROPERTY:ef_core,COMPILE_DEFINITIONS>,|>
shared_definitions=$<JOIN:$<TARGET_PROPERTY:ef_facade_backend,COMPILE_DEFINITIONS>,|>
source_test_definitions=$<JOIN:${provider_source_test_definitions},|>
retired_target=$<TARGET_EXISTS:ef_composition>
testing=$<BOOL:${BUILD_TESTING}>
")
