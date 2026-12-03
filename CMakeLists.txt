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
option(EF_ENABLE_TRAINING_RUN_RECORDER "Enable opt-in native training RunRecorder binding" OFF)
option(EF_PRODUCTION_FACADE_ONLY "Build the production Python module with facade/contracts only" OFF)
option(EF_BUILD_DIAGNOSTICS_BINDINGS "Build the explicit opt-in ef_py_diagnostics raw binding module" OFF)

function(ef_enable_project_warnings target_name)
    if (NOT EF_ENABLE_PROJECT_WARNINGS)
        return()
    endif()
    target_compile_options(${target_name} PRIVATE
        $<$<COMPILE_LANG_AND_ID:C,GNU,Clang,AppleClang>:-Wall>
        $<$<COMPILE_LANG_AND_ID:C,GNU,Clang,AppleClang>:-Wextra>
        $<$<COMPILE_LANG_AND_ID:C,GNU,Clang,AppleClang>:-Wpedantic>
        $<$<COMPILE_LANG_AND_ID:CXX,GNU,Clang,AppleClang>:-Wall>
        $<$<COMPILE_LANG_AND_ID:CXX,GNU,Clang,AppleClang>:-Wextra>
        $<$<COMPILE_LANG_AND_ID:CXX,GNU,Clang,AppleClang>:-Wpedantic>
        $<$<COMPILE_LANG_AND_ID:C,MSVC>:/W4>
        $<$<COMPILE_LANG_AND_ID:CXX,MSVC>:/W4>
    )
endfunction()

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
    PATCH_COMMAND  "${CMAKE_COMMAND}"
                   "-DFLECS_SOURCE_FILE=<SOURCE_DIR>/flecs.c"
                   -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/patches/flecs_exact_json_precision.cmake"
    ${EF_FETCHCONTENT_PIN_MODE}
)
FetchContent_MakeAvailable(flecs)

# Flecs publishes SDK-oriented install rules (headers, archives, and CMake
# package metadata).  CMO only needs the runtime linked into its binaries, so
# build the upstream amalgamation as a private static dependency instead of
# adding the Flecs project to our install graph.  This keeps Python wheels
# self-contained without turning them into Flecs development SDKs.
add_library(ef_flecs STATIC "${flecs_SOURCE_DIR}/flecs.c")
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
    ${EF_FETCHCONTENT_PIN_MODE}
)
FetchContent_MakeAvailable(spdlog)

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
# bindings are migrated, backport just the visibility guard.  The patch is a
# no-op on MSVC and Linux GCC, which already take the intended code path.
#
FetchContent_Declare(
    nanobind
    GIT_REPOSITORY https://github.com/wjakob/nanobind.git
    GIT_TAG        80a30c8efb093b14f0e744bc7f6a9ef34beb3f7f # v1.9.2
    PATCH_COMMAND  "${CMAKE_COMMAND}"
                   "-DNANOBIND_DEFS_HEADER=<SOURCE_DIR>/include/nanobind/nb_defs.h"
                   -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/patches/nanobind_mingw_visibility.cmake"
    ${EF_FETCHCONTENT_PIN_MODE}
)
FetchContent_MakeAvailable(nanobind)

# 4. nlohmann_json (Config Loading)
FetchContent_Declare(
    nlohmann_json
    GIT_REPOSITORY https://github.com/nlohmann/json.git
    GIT_TAG        9cca280a4d0ccf0c08f47a99aa71d1b0e52f8d03 # v3.11.3
    ${EF_FETCHCONTENT_PIN_MODE}
)
FetchContent_MakeAvailable(nlohmann_json)

# --- Source Groups For Future Target Split ---
set(EF_CORE_ENGINE_SOURCES
    src/core/engine/simulation_kernel.cpp
    src/core/engine/simulation_kernel_engagement_event_store.cpp
    src/core/engine/simulation_kernel_services.cpp
    src/core/engine/simulation_kernel_weapon_release_service.cpp
    src/core/engine/simulation_kernel_command_surface.cpp
    src/core/engine/simulation_kernel_systems.cpp
    src/core/engine/simulation_kernel_command_api.cpp
    src/core/engine/simulation_kernel_observation_api.cpp
    src/core/engine/simulation_kernel_visual_api.cpp
    src/core/engine/simulation_kernel_weapon_api.cpp
    src/core/engine/simulation_kernel_damage_debug_api.cpp
    src/core/engine/exact_stage_inventory.cpp
    src/core/engine/world_batch_gpu_compatibility.cpp
    src/core/engine/world_batch_runtime.cpp
    src/core/engine/default_executable_composition_graph.cpp
    src/core/engine/system_contribution_registry.cpp
    src/core/engine/state_transfer_component_reflection.cpp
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
    src/runtime/facade/runtime_facade.cpp
    src/runtime/facade/runtime_facade_composition_evidence.cpp
    src/runtime/facade/runtime_facade_config.cpp
    src/runtime/facade/runtime_facade_training_recorder.cpp
    src/runtime/facade/runtime_facade_world_setup.cpp
    src/runtime/facade/runtime_facade_query.cpp
    src/runtime/facade/runtime_facade_command_api.cpp
    src/runtime/facade/runtime_facade_packet.cpp
    src/runtime/facade/runtime_facade_native_owner.cpp
)

set(EF_MODEL_DEFAULT_SOURCES
    src/models/weapons/default_effects_model.cpp
    src/models/systems/default_sensor_model.cpp
    src/models/systems/default_acoustic_model.cpp
    src/models/environment/default_environment_model.cpp
    src/models/domains/air/default_control_model.cpp
    src/models/weapons/default_guidance_model.cpp
)

set(EF_CONTENT_SOURCES
    src/content/unit_definition_loader.cpp
    src/content/content_compile_passes.cpp
)

set(EF_COMPOSITION_SOURCES
    src/runtime/composition/composition_identity.cpp
    src/runtime/composition/composition_json.cpp
    src/runtime/composition/runtime_composition_projection_contract.cpp
    src/runtime/composition/runtime_composition_evidence_contract.cpp
    src/runtime/composition/provider_catalog.cpp
    src/runtime/composition/composition_validation.cpp
    src/runtime/composition/composition_runtime.cpp
)

set(EF_CORE_SOURCES
    ${EF_CORE_ENGINE_SOURCES}
    ${EF_CORE_GEOMETRY_SOURCES}
    ${EF_CORE_MISSION_SOURCES}
    ${EF_MODEL_DEFAULT_SOURCES}
)

# --- Public Runtime Contracts Foundation (P3-A) ---
# This target owns same-build, engine-independent value contracts for future
# host publication. It does not claim a cross-release ABI or wire format, export
# src/, link the engine/facade/composition graph, or activate a caller cutover.
# Existing WorldEntityRef/facade surfaces remain transitional until the later
# dark/shadow and P5-D gates.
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

# P4-A/P4-B dark/shadow host and state-transfer candidate. This is a native
# lifecycle/authority-only link unit: it consumes engine-independent identity
# contracts, but cannot link ef_core, ef_facade, Flecs, a binding runtime,
# Cordis, or the production package. The candidate has no production mode;
# P5-D remains the only cutover authority.
add_library(ef_runtime_host_candidate STATIC
    src/runtime/host/runtime_host_candidate.h
    src/runtime/host/runtime_host_candidate.cpp
    src/runtime/host/runtime_branch_contract.h
    src/runtime/host/runtime_branch_contract.cpp
    src/runtime/host/runtime_state_transfer_candidate.h
    src/runtime/host/runtime_state_transfer_candidate.cpp
    src/runtime/crypto/sha256.h
)
target_include_directories(ef_runtime_host_candidate
    PUBLIC
        $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/host>
    PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_features(ef_runtime_host_candidate PUBLIC cxx_std_20)
target_link_libraries(ef_runtime_host_candidate PUBLIC ef_runtime_contracts)

# P5-B native RunRecorder boundary.  The recorder owns the admission ordering
# but depends only on a durable ledger interface; it cannot link the engine,
# facade, bindings, or Python/Cordis runtime.
add_library(ef_runtime_run_recorder STATIC
    src/runtime/host/runtime_run_recorder.h
    src/runtime/host/runtime_run_recorder.cpp
    src/runtime/host/runtime_file_artifact_ledger_store.h
    src/runtime/host/runtime_file_artifact_ledger_store.cpp
)
target_include_directories(ef_runtime_run_recorder PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/host>
)
target_include_directories(ef_runtime_run_recorder PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_features(ef_runtime_run_recorder PUBLIC cxx_std_20)
target_link_libraries(ef_runtime_run_recorder PRIVATE nlohmann_json::nlohmann_json)
if(WIN32)
    target_link_libraries(ef_runtime_run_recorder PRIVATE Advapi32)
endif()
file(GENERATE
    OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/ef_runtime_host_candidate_boundary_manifest.txt"
    CONTENT
"type=$<TARGET_PROPERTY:ef_runtime_host_candidate,TYPE>
links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_host_candidate,LINK_LIBRARIES>,|>
interface_links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_host_candidate,INTERFACE_LINK_LIBRARIES>,|>
includes=$<JOIN:$<TARGET_PROPERTY:ef_runtime_host_candidate,INCLUDE_DIRECTORIES>,|>
interface_includes=$<JOIN:$<TARGET_PROPERTY:ef_runtime_host_candidate,INTERFACE_INCLUDE_DIRECTORIES>,|>
sources=$<JOIN:$<TARGET_PROPERTY:ef_runtime_host_candidate,SOURCES>,|>
")

# P4-B dark/shadow owner-integration probe. It exercises the twelve maintained
# kernel/host owner adapters with strict codecs and durable candidate journals.
# This target is deliberately
# separate from ef_runtime_host_candidate so the host library keeps its
# no-Flecs/no-core boundary, and it is not installed or linked by production
# callers before the later P4-C/P5-D activation gates.
add_library(ef_runtime_kernel_state_codec STATIC
    src/core/engine/native_world_state_codec.h
    src/runtime/host/integration/simulation_kernel_state_owner_adapters.h
    src/runtime/host/integration/simulation_kernel_state_owner_adapters.cpp
    src/runtime/host/integration/simulation_kernel_scenario_settings_codec.cpp
)
target_include_directories(ef_runtime_kernel_state_codec PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
    ${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/host
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)
target_compile_definitions(ef_runtime_kernel_state_codec PRIVATE
    EF_RUNTIME_KERNEL_STATE_CODEC_ONLY=1
)
target_compile_features(ef_runtime_kernel_state_codec PUBLIC cxx_std_20)
target_link_libraries(ef_runtime_kernel_state_codec PRIVATE
    ef_core
)

add_library(ef_runtime_state_owner_adapters_candidate STATIC
    src/runtime/host/integration/simulation_kernel_state_owner_adapters.h
    src/runtime/host/integration/simulation_kernel_state_owner_adapters.cpp
)
target_include_directories(ef_runtime_state_owner_adapters_candidate PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
    ${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/host
)
target_compile_definitions(ef_runtime_state_owner_adapters_candidate PRIVATE
    EF_RUNTIME_STATE_OWNER_ADAPTERS_CANDIDATE_ONLY=1
)
target_compile_features(ef_runtime_state_owner_adapters_candidate PUBLIC cxx_std_20)
target_link_libraries(ef_runtime_state_owner_adapters_candidate PRIVATE
    ef_runtime_host_candidate
    ef_runtime_kernel_state_codec
    ef_core
)

# P4-C dark/shadow candidate seam. This target is build-tree-only: it binds a
# real SimulationKernel to the accepted host/state-transfer candidate. The
# experiment/diagnostic binding may consume its bounded child-branch surface;
# the production facade-only module remains unable to link or install it.
add_library(ef_runtime_kernel_candidate STATIC
    src/runtime/host/integration/runtime_kernel_candidate.h
    src/runtime/host/integration/runtime_kernel_candidate.cpp
    src/runtime/host/integration/runtime_pilot_action_codec.cpp
    src/runtime/host/integration/runtime_pilot_action_codec.h
    src/runtime/host/integration/runtime_kernel_candidate_facade.h
    src/runtime/host/integration/runtime_kernel_candidate_facade.cpp
)
target_include_directories(ef_runtime_kernel_candidate PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
    ${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/host
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)
target_compile_features(ef_runtime_kernel_candidate PUBLIC cxx_std_20)
target_link_libraries(ef_runtime_kernel_candidate PRIVATE
    ef_runtime_state_owner_adapters_candidate
    ef_runtime_run_recorder
    ef_core
)

# P3-B authority contract owner: native consumes canonical bytes and detached
# digests from the same schema/vector surface as Python and Cordis.  The one
# legacy `ef_composition` edge is a read-only parser adapter for validating the
# current resolved artifact; this target cannot publish, persist, or replace
# that artifact and has no engine/facade/binding dependency.
add_library(ef_runtime_authority_contracts STATIC
    src/runtime/contracts/authority/runtime_authority_contract.h
    src/runtime/contracts/authority/runtime_authority_contract.cpp
)
target_include_directories(ef_runtime_authority_contracts PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_features(ef_runtime_authority_contracts PUBLIC cxx_std_20)
target_link_libraries(ef_runtime_authority_contracts PRIVATE
    ef_composition
    nlohmann_json::nlohmann_json
)
target_link_libraries(ef_runtime_run_recorder PRIVATE ef_runtime_authority_contracts)
file(GENERATE
    OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/ef_runtime_run_recorder_boundary_manifest.txt"
    CONTENT
"type=$<TARGET_PROPERTY:ef_runtime_run_recorder,TYPE>\n
links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_run_recorder,LINK_LIBRARIES>,|>\n
interface_links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_run_recorder,INTERFACE_LINK_LIBRARIES>,|>\n
includes=$<JOIN:$<TARGET_PROPERTY:ef_runtime_run_recorder,INCLUDE_DIRECTORIES>,|>\n
interface_includes=$<JOIN:$<TARGET_PROPERTY:ef_runtime_run_recorder,INTERFACE_INCLUDE_DIRECTORIES>,|>\n
sources=$<JOIN:$<TARGET_PROPERTY:ef_runtime_run_recorder,SOURCES>,|>\n"
)
file(GENERATE
    OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/ef_runtime_authority_boundary_manifest.txt"
    CONTENT
"type=$<TARGET_PROPERTY:ef_runtime_authority_contracts,TYPE>
links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_authority_contracts,LINK_LIBRARIES>,|>
interface_links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_authority_contracts,INTERFACE_LINK_LIBRARIES>,|>
includes=$<JOIN:$<TARGET_PROPERTY:ef_runtime_authority_contracts,INCLUDE_DIRECTORIES>,|>
interface_includes=$<JOIN:$<TARGET_PROPERTY:ef_runtime_authority_contracts,INTERFACE_INCLUDE_DIRECTORIES>,|>
sources=$<JOIN:$<TARGET_PROPERTY:ef_runtime_authority_contracts,SOURCES>,|>
")

# Evaluated at generate time, after all target mutations. The CTest verifier
# consumes actual target properties instead of re-parsing this CMake section.
file(GENERATE
    OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/ef_runtime_contracts_boundary_manifest.txt"
    CONTENT
"type=$<TARGET_PROPERTY:ef_runtime_contracts,TYPE>
links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_contracts,LINK_LIBRARIES>,|>
interface_links=$<JOIN:$<TARGET_PROPERTY:ef_runtime_contracts,INTERFACE_LINK_LIBRARIES>,|>
includes=$<JOIN:$<TARGET_PROPERTY:ef_runtime_contracts,INCLUDE_DIRECTORIES>,|>
interface_includes=$<JOIN:$<TARGET_PROPERTY:ef_runtime_contracts,INTERFACE_INCLUDE_DIRECTORIES>,|>
sources=$<JOIN:$<TARGET_PROPERTY:ef_runtime_contracts,SOURCES>,|>
")

# --- Native Composition Lifecycle Library ---
# This target realizes the host-neutral composition contract without depending
# on ef_core, Flecs, a binding runtime, or Cordis. Keeping it as an independent
# link unit prevents lifecycle ownership from becoming another engine/facade
# compatibility path before the later provider-migration clusters are accepted.
add_library(ef_composition STATIC
    ${EF_COMPOSITION_SOURCES}
)
target_include_directories(ef_composition PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_link_libraries(ef_composition PRIVATE
    nlohmann_json::nlohmann_json
)

# --- Content Library (T3 first physical link-unit split, I46) ---
# content/ is the cleanest T3 leaf layer: its only maintained include edges are
# to the header-only components/ group plus its own content/ headers, and its sole
# translation unit (unit_definition_loader.cpp, ~1.9k lines) references no
# engine/mission/facade symbol.  Compiling it into its own static archive gives
# T3 a real, independently buildable/profilable link unit while keeping every
# consumer's include spelling ("content/...") unchanged -- ef_content re-exports
# the same src/ public include directory ef_core does, so no source file moves.
#
# The dependency is strictly one-way (ef_core -> ef_content): the loader calls
# only third-party json/spdlog plus its own header-only content headers, so
# there is no back-edge and therefore no MinGW single-pass link-order hazard.
# The third-party link set mirrors ef_core's so the TU compiles in a
# byte-identical environment to its previous in-ef_core compilation (flecs and
# Threads arrive transitively through the components/ headers content includes).
add_library(ef_content STATIC
    ${EF_CONTENT_SOURCES}
)

target_include_directories(ef_content PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)

target_link_libraries(ef_content PUBLIC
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
target_link_libraries(ef_core PUBLIC
    ef_composition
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
# test_facade_application_layer_has_no_incoming_edges_outside_its_permitted_callers),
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
    ${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/host
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)

# ef_core is listed first: facade TUs resolve engine/mission/content symbols
# out of ef_core (and ef_content behind it), and nothing in ef_core calls back
# into the facade, so this is the one allowed direction.  CMake derives the
# "ef_facade before ef_core" final-link order from this edge automatically for
# every downstream consumer.
target_link_libraries(ef_facade PUBLIC
    ef_core
    ef_runtime_kernel_state_codec
    flecs::flecs
    spdlog::spdlog
    nlohmann_json::nlohmann_json
    Threads::Threads
)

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
    ${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/host
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)
target_compile_definitions(ef_facade_backend PRIVATE EF_FACADE_BACKEND_BUILD=1)
target_link_libraries(ef_facade_backend PRIVATE
    ef_composition
    ef_content
    ef_runtime_authority_contracts
    ef_runtime_kernel_state_codec
    flecs::flecs
    spdlog::spdlog
    nlohmann_json::nlohmann_json
    Threads::Threads
)
if(EF_ENABLE_TRAINING_RUN_RECORDER)
    add_library(ef_runtime_training_run_recorder STATIC
        src/runtime/host/integration/runtime_training_run_recorder.cpp
    )
    set_target_properties(ef_runtime_training_run_recorder PROPERTIES
        POSITION_INDEPENDENT_CODE ON
    )
    target_compile_features(ef_runtime_training_run_recorder PUBLIC cxx_std_20)
    target_compile_definitions(ef_runtime_training_run_recorder PRIVATE
        EF_ENABLE_TRAINING_RUN_RECORDER=1
    )
    target_include_directories(ef_runtime_training_run_recorder PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/src
        ${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/host
    )
    target_link_libraries(ef_runtime_training_run_recorder PRIVATE
        ef_runtime_run_recorder
        ef_runtime_authority_contracts
        ef_composition
        nlohmann_json::nlohmann_json
    )
    foreach(recorder_consumer ef_facade ef_facade_backend)
        target_compile_definitions(${recorder_consumer} PRIVATE EF_ENABLE_TRAINING_RUN_RECORDER=1)
        target_link_libraries(${recorder_consumer} PRIVATE ef_runtime_training_run_recorder)
    endforeach()
endif()
install(TARGETS ef_facade_backend
    RUNTIME DESTINATION lib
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
        # RuntimeFacade class and never becomes a catch-all symbol provider.
        ${EF_CORE_MISSION_SOURCES}
        ${EF_CORE_GEOMETRY_SOURCES}
        src/runtime/compatibility/runtime_facade_visual_observation.cpp
        src/gpu/gpu_visual_runtime.cpp
        src/gpu/gpu_world_batch_visual_binding_compatibility.cpp
        src/gpu/gpu_execution_observation_runtime.cpp
        src/gpu/gpu_interaction_broadphase_runtime.cpp
    )
endif()

# --- Python Module ---
nanobind_add_module(ef_py
    ${EF_PYTHON_BINDING_SOURCES}
)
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

# Native experiment consumers must not make ef_py reach candidate targets.
# This source-owned extension imports ef_py only for its existing setup DTOs;
# candidate state and lifecycle stay under the native integration owner.
if (NOT EF_PRODUCTION_FACADE_ONLY)
    nanobind_add_module(ef_runtime_candidate_py
        src/runtime/host/integration/python_runtime_candidate_module.cpp
    )
    target_include_directories(ef_runtime_candidate_py PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/src
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_link_libraries(ef_runtime_candidate_py PRIVATE
        ef_core
        ef_runtime_kernel_candidate
        ef_runtime_state_owner_adapters_candidate
        ef_runtime_run_recorder
    )
endif()

if (EF_BUILD_DIAGNOSTICS_BINDINGS)
    nanobind_add_module(ef_py_diagnostics
        ${EF_PYTHON_DIAGNOSTICS_BINDING_SOURCES}
    )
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

# The phase-0 probes are diagnostics entry points with no test, CI or tooling
# caller: the only references outside their own sources are the two
# tools/diagnostics READMEs, which already build them by name.  Each one
# still relinks the whole engine, and gpu_visual_candidate_phase0_probe.cpp
# does not even compile under MSVC (it calls __builtin_popcount), so leaving
# them in the default target made `cmake --build` fail on Windows for output
# nobody consumes.  EXCLUDE_FROM_ALL keeps every probe buildable by name.
add_executable(ef_gpu_visual_phase0_probe EXCLUDE_FROM_ALL
    src/tools/experimental/gpu_phase0/gpu_visual_phase0_probe.cpp
)
target_link_libraries(ef_gpu_visual_phase0_probe PRIVATE
    ef_gpu_experiments
)

add_executable(ef_gpu_execution_observation_phase0_probe EXCLUDE_FROM_ALL
    src/tools/experimental/gpu_phase0/gpu_execution_observation_phase0_probe.cpp
)
target_link_libraries(ef_gpu_execution_observation_phase0_probe PRIVATE
    ef_gpu_experiments
)

add_executable(ef_gpu_flight_shaping_phase0_probe EXCLUDE_FROM_ALL
    src/tools/experimental/gpu_phase0/gpu_flight_shaping_phase0_probe.cpp
)
target_link_libraries(ef_gpu_flight_shaping_phase0_probe PRIVATE
    ef_gpu_experiments
)

add_executable(ef_gpu_interaction_broadphase_phase0_probe EXCLUDE_FROM_ALL
    src/tools/experimental/gpu_phase0/gpu_interaction_broadphase_phase0_probe.cpp
)
target_link_libraries(ef_gpu_interaction_broadphase_phase0_probe PRIVATE
    ef_gpu_experiments
)

add_executable(ef_gpu_sensor_candidate_phase0_probe EXCLUDE_FROM_ALL
    src/tools/experimental/gpu_phase0/gpu_sensor_candidate_phase0_probe.cpp
)
target_link_libraries(ef_gpu_sensor_candidate_phase0_probe PRIVATE
    ef_gpu_experiments
)

add_executable(ef_gpu_comm_candidate_phase0_probe EXCLUDE_FROM_ALL
    src/tools/experimental/gpu_phase0/gpu_comm_candidate_phase0_probe.cpp
)
target_link_libraries(ef_gpu_comm_candidate_phase0_probe PRIVATE
    ef_gpu_experiments
)

add_executable(ef_gpu_visual_candidate_phase0_probe EXCLUDE_FROM_ALL
    src/tools/experimental/gpu_phase0/gpu_visual_candidate_phase0_probe.cpp
)
target_link_libraries(ef_gpu_visual_candidate_phase0_probe PRIVATE
    ef_gpu_experiments
)

# --- Testing ---
# 5. doctest (C++ unit test framework)
include(CTest)
if (BUILD_TESTING)
# P3-A focused native target. It intentionally links only the public contracts
# target; a passing build proves the identity DTO shell has no engine, facade,
# Flecs, binding-runtime, JSON, or Cordis compile/link dependency.
add_executable(ef_runtime_contracts_compile_test
    src/tests/test_runtime_identity_contracts.cpp
)

add_executable(ef_runtime_authority_contract_test
    src/tests/test_main.cpp
    src/tests/test_runtime_authority_contract.cpp
)
target_link_libraries(ef_runtime_authority_contract_test PRIVATE
    ef_runtime_authority_contracts
    doctest::doctest
    nlohmann_json::nlohmann_json
)
target_include_directories(ef_runtime_authority_contract_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_definitions(ef_runtime_authority_contract_test PRIVATE
    EF_SOURCE_ROOT="${CMAKE_CURRENT_SOURCE_DIR}"
)

add_executable(ef_runtime_run_recorder_test
    src/tests/test_main.cpp
    src/tests/test_runtime_run_recorder.cpp
)
target_link_libraries(ef_runtime_run_recorder_test PRIVATE
    ef_runtime_run_recorder
    ef_runtime_authority_contracts
    nlohmann_json::nlohmann_json
    doctest::doctest
)
target_include_directories(ef_runtime_run_recorder_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/host
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_definitions(ef_runtime_run_recorder_test PRIVATE
    EF_RUN_RECEIPT_VECTOR_PATH="${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/run_receipt.v1.json"
    EF_RELEASE_AUTHORITY_VECTOR_PATH="${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/authority_cross_language_vector.v1.json"
    EF_ROLLOUT_AUTHORITY_VECTOR_PATH="${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/authority_rollout_decision.v1.json"
    EF_RESOLVED_EXECUTION_PLAN_PATH="${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/default_resolved_execution_plan.v1.json"
    EF_RUNTIME_COMPOSITION_REQUEST_PATH="${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/default_runtime_composition_request.v1.json"
    EF_CANDIDATE_RELEASE_PACKAGE_PATH="${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/candidate_release_package.v1.bin"
)

# Build-tree-only, single-world current-attempt recording qualification. This
# owns an actual maintained facade without any candidate host/publication path.
# Neither target is installed or linked into an application/Python wheel.
add_library(ef_runtime_facade_run_qualification STATIC
    src/tests/runtime_facade_run_qualification.h
    src/tests/runtime_facade_run_qualification.cpp
)
target_include_directories(ef_runtime_facade_run_qualification PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)
target_compile_features(ef_runtime_facade_run_qualification PUBLIC cxx_std_20)
target_link_libraries(ef_runtime_facade_run_qualification PRIVATE
    ef_facade
    ef_runtime_run_recorder
    ef_runtime_authority_contracts
    nlohmann_json::nlohmann_json
)
add_executable(ef_runtime_facade_run_qualification_test
    src/tests/test_main.cpp
    src/tests/test_runtime_facade_run_qualification.cpp
)
target_include_directories(ef_runtime_facade_run_qualification_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)
target_link_libraries(ef_runtime_facade_run_qualification_test PRIVATE
    ef_runtime_facade_run_qualification
    ef_facade
    ef_runtime_run_recorder
    ef_runtime_authority_contracts
    doctest::doctest
    nlohmann_json::nlohmann_json
)
target_compile_definitions(ef_runtime_facade_run_qualification_test PRIVATE
    EF_SOURCE_ROOT="${CMAKE_CURRENT_SOURCE_DIR}"
)
if (EF_ENABLE_TRAINING_RUN_RECORDER)
    target_compile_definitions(ef_runtime_facade_run_qualification_test PRIVATE
        EF_ENABLE_TRAINING_RUN_RECORDER=1
    )
endif()
add_test(NAME runtime_facade_run_qualification COMMAND ef_runtime_facade_run_qualification_test)

target_link_libraries(ef_runtime_contracts_compile_test PRIVATE
    ef_runtime_contracts
)

add_executable(ef_runtime_host_candidate_test
    src/tests/test_main.cpp
    src/tests/test_runtime_branch_contract.cpp
    src/tests/test_runtime_host_candidate.cpp
    src/tests/test_runtime_state_transfer_candidate.cpp
    src/tests/test_simulation_kernel_state_owner_adapters.cpp
)
target_link_libraries(ef_runtime_host_candidate_test PRIVATE
    ef_runtime_host_candidate
    ef_runtime_state_owner_adapters_candidate
    ef_core
    doctest::doctest
)
target_include_directories(ef_runtime_host_candidate_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
    ${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/host
)

add_executable(ef_runtime_kernel_candidate_test
    src/tests/test_main.cpp
    src/tests/test_runtime_kernel_candidate.cpp
)
target_link_libraries(ef_runtime_kernel_candidate_test PRIVATE
    ef_runtime_kernel_candidate
    ef_runtime_state_owner_adapters_candidate
    ef_core
    doctest::doctest
)
target_include_directories(ef_runtime_kernel_candidate_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
    ${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/host
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)
target_compile_definitions(ef_runtime_kernel_candidate_test PRIVATE
    EF_STATE_CHECKPOINT_VECTOR_PATH="${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/authority_state_checkpoint.v1.json"
    EF_RUN_RECEIPT_VECTOR_PATH="${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/run_receipt.v1.json"
    EF_RELEASE_AUTHORITY_VECTOR_PATH="${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/authority_cross_language_vector.v1.json"
    EF_ROLLOUT_AUTHORITY_VECTOR_PATH="${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/authority_rollout_decision.v1.json"
    EF_RESOLVED_EXECUTION_PLAN_PATH="${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/default_resolved_execution_plan.v1.json"
    EF_RUNTIME_COMPOSITION_REQUEST_PATH="${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/default_runtime_composition_request.v1.json"
    EF_CANDIDATE_RELEASE_PACKAGE_PATH="${CMAKE_CURRENT_SOURCE_DIR}/tests/architecture/composition/fixtures/candidate_release_package.v1.bin"
)

add_executable(ef_runtime_kernel_candidate_parity_test
    src/tests/test_main.cpp
    src/tests/test_runtime_kernel_candidate_parity.cpp
)
target_link_libraries(ef_runtime_kernel_candidate_parity_test PRIVATE
    $<$<PLATFORM_ID:Linux>:-Wl,--start-group>
    ef_runtime_kernel_candidate
    ef_facade
    ef_runtime_state_owner_adapters_candidate
    ef_gpu_experiments
    ef_core
    $<$<PLATFORM_ID:Linux>:-Wl,--end-group>
    doctest::doctest
)
target_include_directories(ef_runtime_kernel_candidate_parity_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
    ${CMAKE_CURRENT_SOURCE_DIR}/src/runtime/host
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)

FetchContent_Declare(
    doctest
    GIT_REPOSITORY https://github.com/doctest/doctest.git
    GIT_TAG        1da23a3e8119ec5cce4f9388e91b065e20bf06f5 # v2.4.12
    ${EF_FETCHCONTENT_PIN_MODE}
)
FetchContent_MakeAvailable(doctest)

# The terrain point candidate is tested against the actual provider without
# pulling in kernel, Ground systems, bindings or the GPU compatibility provider.
add_executable(ef_environment_terrain_point_test
    src/tests/test_main.cpp
    src/tests/test_environment_terrain_point.cpp
    src/models/environment/default_environment_model.cpp
)
target_link_libraries(ef_environment_terrain_point_test PRIVATE
    doctest::doctest
    nlohmann_json::nlohmann_json
)
target_include_directories(ef_environment_terrain_point_test PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
add_test(NAME environment_terrain_point COMMAND ef_environment_terrain_point_test)
set_tests_properties(environment_terrain_point PROPERTIES LABELS "fast;native")

set(EF_TEST_SOURCES
    src/tests/test_main.cpp
    src/core/engine/testing/simulation_kernel_composition_test_access.cpp
    src/tests/test_simulation_kernel_smoke.cpp
    src/tests/test_components_basic.cpp
    src/tests/test_content_compile_passes.cpp
    src/tests/test_aero_physics_common.cpp
    src/tests/test_submarine_bathymetry.cpp
    src/tests/test_acoustic_active_mode.cpp
    src/tests/test_geodesy.cpp
    src/tests/test_ground_contact_solver.cpp
    src/tests/test_ground_movement.cpp
    src/tests/test_sha256.cpp
    src/tests/test_ground_damage_system.cpp
    src/tests/test_timestep_contract.cpp
    src/tests/test_ship_maneuvering.cpp
    src/tests/test_world_cv_alpha_beta_tracker.cpp
    src/tests/test_air_perception_qualification.cpp
    src/tests/test_track_manager_system.cpp
    src/tests/test_kalman_seeker.cpp
    src/tests/test_structural_failure_system.cpp
    src/tests/test_control_surface_damage_coupling.cpp
    src/tests/test_acoustic_model.cpp
    src/tests/test_force_system.cpp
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
    src/tests/test_cuda_resident_flight_dynamics_cpu_reference.cpp
    src/tests/test_world_batch_runtime.cpp
    src/tests/test_default_effects_model.cpp
    src/tests/test_stable_entity_identity.cpp
    src/tests/test_air_ew_decoy.cpp
    src/tests/test_air_ew_jamming.cpp
    src/tests/test_air_ew_rf_contract.cpp
    src/tests/test_air_ew_esm.cpp
    src/tests/test_air_ew_native.cpp
    src/tests/test_simulation_kernel_rng_stream.cpp
)

add_executable(ef_test ${EF_TEST_SOURCES})
# Compile the private rollback implementation only into test-enabled ef_core.
# The public provider header and SimulationKernel API expose no callable seam.
set_property(
    SOURCE
        src/core/engine/testing/simulation_kernel_composition_test_access.cpp
        src/runtime/providers/default_simulation_provider_catalog.cpp
    APPEND PROPERTY COMPILE_DEFINITIONS EF_RUNTIME_COMPOSITION_TESTING
)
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
# Faults inside a running Flecs callback must be exercised in a disposable
# process. This probe is a test executable, never a runtime provider or binding.
add_executable(ef_native_system_fault_probe src/tests/native_system_fault_probe.cpp)
target_link_libraries(ef_native_system_fault_probe PRIVATE ef_facade)
target_include_directories(ef_native_system_fault_probe PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
if (MSVC)
    target_compile_definitions(ef_test PRIVATE _USE_MATH_DEFINES)
    target_compile_definitions(ef_native_system_fault_probe PRIVATE _USE_MATH_DEFINES)
endif()

# P2-A is intentionally a focused native target. It links only the isolated
# lifecycle library and doctest, so passing this target cannot be mistaken for
# constructor, system, backend, binding, or Cordis integration.
add_executable(ef_composition_lifecycle_test
    src/tests/test_main.cpp
    src/tests/test_composition_lifecycle.cpp
)
target_link_libraries(ef_composition_lifecycle_test PRIVATE
    ef_composition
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

# P2-C1/P3-B conformance seam: Cordis-produced request, lock, manifest, and
# profile-projection artifacts must survive native revalidation, then exercise
# the production default provider composition for one native step.
add_executable(ef_cordis_runtime_conformance_test
    src/tests/test_cordis_runtime_conformance.cpp
)
target_link_libraries(ef_cordis_runtime_conformance_test PRIVATE
    ef_core
    ef_composition
    ef_runtime_authority_contracts
    nlohmann_json::nlohmann_json
)
target_include_directories(ef_cordis_runtime_conformance_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)

# P4-A focused target: the generated default backend request must be admitted
# by the native provider catalog, while diagnostics-only, candidate, unknown,
# or capability-mismatched requests fail before any backend factory runs.
add_executable(ef_backend_provider_migration_test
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
endif()
target_include_directories(ef_backend_provider_migration_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_compile_definitions(ef_backend_provider_migration_test PRIVATE
    EF_SOURCE_ROOT="${CMAKE_CURRENT_SOURCE_DIR}"
)

# P5-A focused target: the facade must export owner-joined composition evidence
# from the realized backend/worlds and reject strict identity mismatches without
# inventing a fallback profile.
add_executable(ef_composition_evidence_test
    src/tests/test_main.cpp
    src/tests/test_composition_evidence.cpp
)
if (UNIX AND NOT APPLE)
    target_link_libraries(ef_composition_evidence_test PRIVATE
        -Wl,--start-group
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
)
target_include_directories(ef_cuda_resident_full_window_test PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)

# CTest entries for all doctest suites plus focused structural-failure lanes.
add_test(NAME ef_test_all COMMAND ef_test)
set_tests_properties(ef_test_all PROPERTIES WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME structural_failure_state COMMAND ef_test --test-suite=structural_failure_state)
add_test(NAME structural_failure_events COMMAND ef_test --test-suite=structural_failure_events)
add_test(NAME structural_failure_break_modes COMMAND ef_test --test-suite=structural_failure_break_modes)
add_test(NAME structural_consequence COMMAND ef_test --test-suite=structural_consequence)
add_test(NAME aircraft_damage_lifecycle COMMAND ef_test --test-suite=aircraft_damage_lifecycle)
add_test(NAME world_batch_runtime COMMAND ef_test --test-suite=world_batch_runtime)
add_test(NAME cuda_resident_lifecycle COMMAND ef_cuda_resident_lifecycle_test)
add_test(NAME cuda_resident_replay COMMAND ef_cuda_resident_replay_test)
add_test(NAME cuda_resident_full_window COMMAND ef_cuda_resident_full_window_test)
add_test(NAME default_effects_model COMMAND ef_test --test-suite=default_effects_model)
set_tests_properties(default_effects_model PROPERTIES WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME composition_lifecycle COMMAND ef_composition_lifecycle_test)
add_test(NAME backend_provider_migration COMMAND ef_backend_provider_migration_test)
add_test(NAME composition_evidence COMMAND ef_composition_evidence_test)
add_test(NAME runtime_contracts_compile COMMAND ef_runtime_contracts_compile_test)
add_test(NAME runtime_host_candidate COMMAND ef_runtime_host_candidate_test)
set_tests_properties(runtime_host_candidate PROPERTIES
    WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME runtime_kernel_candidate COMMAND ef_runtime_kernel_candidate_test)
set_tests_properties(runtime_kernel_candidate PROPERTIES
    WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(NAME runtime_kernel_candidate_parity COMMAND ef_runtime_kernel_candidate_parity_test)
set_tests_properties(runtime_kernel_candidate_parity PROPERTIES
    WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
add_test(
    NAME runtime_host_candidate_boundary
    COMMAND ${CMAKE_COMMAND}
        -DMANIFEST=${CMAKE_CURRENT_BINARY_DIR}/ef_runtime_host_candidate_boundary_manifest.txt
        -DINSTALL_SCRIPT=${CMAKE_CURRENT_BINARY_DIR}/cmake_install.cmake
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_runtime_host_candidate_boundary.cmake
)
add_test(NAME runtime_authority_contract COMMAND ef_runtime_authority_contract_test)
add_test(NAME runtime_run_recorder COMMAND ef_runtime_run_recorder_test)
add_test(
    NAME runtime_run_recorder_boundary
    COMMAND ${CMAKE_COMMAND}
        -DMANIFEST=${CMAKE_CURRENT_BINARY_DIR}/ef_runtime_run_recorder_boundary_manifest.txt
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_runtime_run_recorder_boundary.cmake
)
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
    NAME cordis_runtime_conformance
    COMMAND ef_cordis_runtime_conformance_test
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
    runtime_authority_contract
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
    runtime_host_candidate
    cordis_runtime_conformance
    PROPERTIES LABELS "qualification;native;release"
)
set_tests_properties(
    runtime_kernel_candidate
    runtime_run_recorder
    PROPERTIES LABELS "qualification;native;release;p5b"
)
set_tests_properties(
    runtime_kernel_candidate_parity
    PROPERTIES LABELS "qualification;native;p5b"
)
set_tests_properties(
    runtime_host_candidate_boundary
    runtime_authority_boundary
    runtime_contracts_boundary
    PROPERTIES LABELS "qualification;native;boundary;release"
)
set_tests_properties(
    runtime_run_recorder_boundary
    PROPERTIES LABELS "qualification;native;boundary;release;p5b"
)
endif()

set(EF_PROJECT_WARNING_TARGETS
    ef_runtime_contracts
    ef_runtime_host_candidate
    ef_runtime_run_recorder
    ef_composition
    ef_core
    ef_content
    ef_facade
    ef_app
    ef_py
    ef_cuda_resident_backend
    ef_cuda_resident_full_window_runner
    ef_gpu_experiments
    ef_gpu_visual_phase0_probe
    ef_gpu_execution_observation_phase0_probe
    ef_gpu_flight_shaping_phase0_probe
    ef_gpu_interaction_broadphase_phase0_probe
    ef_gpu_sensor_candidate_phase0_probe
    ef_gpu_comm_candidate_phase0_probe
    ef_gpu_visual_candidate_phase0_probe
    ef_test
    ef_environment_terrain_point_test
    ef_runtime_contracts_compile_test
    ef_runtime_host_candidate_test
    ef_runtime_run_recorder_test
    ef_composition_lifecycle_test
    ef_backend_provider_migration_test
    ef_composition_evidence_test
    ef_cuda_resident_lifecycle_test
    ef_cuda_resident_replay_test
    ef_cuda_resident_full_window_test
)

foreach(target_name IN LISTS EF_PROJECT_WARNING_TARGETS)
    if (TARGET ${target_name})
        ef_enable_project_warnings(${target_name})
    endif()
endforeach()

# Install the extension module
install(TARGETS ef_py DESTINATION .)
set_target_properties(ef_py PROPERTIES INSTALL_RPATH "$ORIGIN/lib")

# Keep runtime-relative resource lookup working in installed wheels.  The
# Python runtime resolves these paths from the wheel root, matching the source
# checkout layout.
install(DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/examples/config" DESTINATION examples)
install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/examples/__init__.py" DESTINATION examples)
install(DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/examples/agents" DESTINATION examples
    PATTERN "__pycache__" EXCLUDE
    PATTERN "*.pyc" EXCLUDE
)
install(DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/scenarios" DESTINATION .)

# P3-A temporary no-caller gate. P4-A/P4-B replace it only with the explicit
# dark/shadow host/authority candidate; production facade/binding consumers
# remain forbidden until the unique P5-D cutover. Keeping this at the end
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

function(ef_assert_p3a_runtime_contract_boundary)
    get_target_property(contract_links ef_runtime_contracts LINK_LIBRARIES)
    get_target_property(contract_interface_links ef_runtime_contracts INTERFACE_LINK_LIBRARIES)
    get_target_property(contract_includes ef_runtime_contracts INCLUDE_DIRECTORIES)
    get_target_property(contract_interface_includes ef_runtime_contracts INTERFACE_INCLUDE_DIRECTORIES)
    get_target_property(contract_sources ef_runtime_contracts SOURCES)

    if (contract_links OR contract_interface_links)
        message(FATAL_ERROR "P3-A ef_runtime_contracts must not link another target")
    endif()

    set(expected_include "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>")
    if (NOT "${contract_includes}" STREQUAL "${expected_include}" OR
        NOT "${contract_interface_includes}" STREQUAL "${expected_include}")
        message(FATAL_ERROR "P3-A ef_runtime_contracts must expose only the public include root")
    endif()

    if (NOT "${contract_sources}" STREQUAL "${EF_RUNTIME_CONTRACTS_SOURCES}")
        message(FATAL_ERROR "P3-A ef_runtime_contracts source ownership drifted")
    endif()

    set(allowed_consumers ef_runtime_contracts_compile_test ef_runtime_host_candidate)
    set(allowed_host_consumers ef_runtime_host_candidate_test
        ef_runtime_state_owner_adapters_candidate
        ef_runtime_kernel_candidate
        ef_runtime_kernel_candidate_test)
    ef_collect_directory_targets("${CMAKE_CURRENT_SOURCE_DIR}" all_targets)
    foreach(candidate IN LISTS all_targets)
        if (candidate STREQUAL ef_runtime_contracts)
            continue()
        endif()
        get_target_property(candidate_links ${candidate} LINK_LIBRARIES)
        get_target_property(candidate_interface_links ${candidate} INTERFACE_LINK_LIBRARIES)
        set(candidate_edges "${candidate_links};${candidate_interface_links}")
        string(FIND "${candidate_edges}" "ef_runtime_contracts" contract_edge)
        if (NOT contract_edge EQUAL -1 AND NOT candidate IN_LIST allowed_consumers)
            message(FATAL_ERROR
                "P3-A target ${candidate} consumes ef_runtime_contracts before its phase gate")
        endif()
        string(FIND "${candidate_edges}" "ef_runtime_host_candidate" host_edge)
        if (NOT host_edge EQUAL -1 AND NOT candidate IN_LIST allowed_host_consumers)
            message(FATAL_ERROR
                "P4-B target ${candidate} consumes the dark/shadow host candidate before P4-C/P5-D")
        endif()
    endforeach()
endfunction()

ef_assert_p3a_runtime_contract_boundary()
