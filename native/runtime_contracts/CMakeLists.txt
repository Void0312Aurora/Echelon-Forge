cmake_minimum_required(VERSION 3.20)

# One source/target definition for the integrated Runtime and an independent
# value-contract distribution. Configuring the standalone directory is the
# explicit distribution opt-in; an ordinary EF build still installs no SDK.
if (CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    project(EchelonForgeRuntimeContracts VERSION 0.2.0 LANGUAGES CXX)
    set(_ef_runtime_contracts_standalone ON)
else()
    set(_ef_runtime_contracts_standalone OFF)
endif()

get_filename_component(_ef_source_root "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)
set(_ef_public_root "${_ef_source_root}/include")
set(_ef_contract_include_dir "echelon_forge/runtime_contracts")

# This explicit public inventory controls both the target sources and the
# standalone install. The generated field tables are part of the header's
# transitive include closure; they must ship, but private owner DTOs must not.
set(_ef_contract_headers
    runtime_identity.h
    detail/runtime_identity_128_fields.inc
    detail/runtime_host_identity_fields.inc
    detail/runtime_incarnation_ref_fields.inc
    detail/runtime_world_ref_fields.inc
    detail/runtime_entity_ref_fields.inc
    detail/runtime_episode_ref_fields.inc
    detail/runtime_request_ref_fields.inc
    detail/runtime_result_ref_fields.inc
)
set(EF_RUNTIME_CONTRACTS_SOURCES ${_ef_contract_headers})
list(TRANSFORM EF_RUNTIME_CONTRACTS_SOURCES PREPEND "${_ef_public_root}/${_ef_contract_include_dir}/")
list(APPEND EF_RUNTIME_CONTRACTS_SOURCES
    "${_ef_source_root}/src/runtime/contracts/public/runtime_identity.cpp"
)

add_library(ef_runtime_contracts STATIC ${EF_RUNTIME_CONTRACTS_SOURCES})
add_library(EchelonForge::runtime_contracts ALIAS ef_runtime_contracts)
target_include_directories(ef_runtime_contracts PUBLIC
    $<BUILD_INTERFACE:${_ef_public_root}>
)
target_compile_features(ef_runtime_contracts PUBLIC cxx_std_20)

if (NOT _ef_runtime_contracts_standalone)
    # The final integrated boundary checks must still see the exact source
    # inventory and all consumers after the rest of the project is configured.
    set(EF_RUNTIME_CONTRACTS_SOURCES "${EF_RUNTIME_CONTRACTS_SOURCES}" PARENT_SCOPE)
else()
    option(EF_ENABLE_PROJECT_WARNINGS "Enable warning flags for maintained project targets" ON)
    include("${_ef_source_root}/cmake/project_warnings.cmake")
    ef_enable_project_warnings(ef_runtime_contracts)

    set_target_properties(ef_runtime_contracts PROPERTIES
        EXPORT_NAME runtime_contracts
        CXX_EXTENSIONS OFF
        POSITION_INDEPENDENT_CODE ON
    )
    target_include_directories(ef_runtime_contracts PUBLIC $<INSTALL_INTERFACE:include>)
    install(TARGETS ef_runtime_contracts EXPORT EchelonForgeRuntimeContractsTargets
        ARCHIVE DESTINATION lib
    )
    # Explicit opt-in: the default standalone C++ package and integrated CMO
    # build do not acquire a shared C artifact or an ABI commitment.
    option(EF_BUILD_RUNTIME_IDENTITY_C_API "Build the candidate detached C identity value API" OFF)
    if (EF_BUILD_RUNTIME_IDENTITY_C_API)
        # Avoid exporting unrelated C++ symbols from the shared wrapper.
        set_target_properties(ef_runtime_contracts PROPERTIES CXX_VISIBILITY_PRESET hidden)
        add_library(ef_runtime_identity_c SHARED runtime_identity_c.cpp)
        add_library(EchelonForge::runtime_identity_c ALIAS ef_runtime_identity_c)
        target_link_libraries(ef_runtime_identity_c PRIVATE ef_runtime_contracts)
        target_compile_definitions(ef_runtime_identity_c PRIVATE EF_RUNTIME_IDENTITY_C_BUILD)
        target_include_directories(ef_runtime_identity_c PUBLIC
            $<BUILD_INTERFACE:${_ef_public_root}>
            $<INSTALL_INTERFACE:include>)
        target_compile_features(ef_runtime_identity_c PRIVATE cxx_std_20)
        set_target_properties(ef_runtime_identity_c PROPERTIES
            EXPORT_NAME runtime_identity_c
            OUTPUT_NAME ef_runtime_identity_c_v1
            CXX_EXTENSIONS OFF
            CXX_VISIBILITY_PRESET hidden
            VISIBILITY_INLINES_HIDDEN ON
        )
        ef_enable_project_warnings(ef_runtime_identity_c)
        install(TARGETS ef_runtime_identity_c EXPORT EchelonForgeRuntimeContractsTargets
            RUNTIME DESTINATION bin LIBRARY DESTINATION lib ARCHIVE DESTINATION lib)
        list(APPEND _ef_contract_headers runtime_identity_c.h)
    endif()

    foreach(header IN LISTS _ef_contract_headers)
        get_filename_component(header_dir "${header}" DIRECTORY)
        install(FILES "${_ef_public_root}/${_ef_contract_include_dir}/${header}"
            DESTINATION "include/${_ef_contract_include_dir}/${header_dir}"
        )
    endforeach()
    install(FILES "${_ef_source_root}/LICENSE" "${_ef_source_root}/THIRD_PARTY_NOTICES.md"
        DESTINATION share/licenses/EchelonForgeRuntimeContracts
    )

    include(CMakePackageConfigHelpers)
    set(_ef_package EchelonForgeRuntimeContracts)
    set(_ef_package_dir "lib/cmake/${_ef_package}")
    configure_package_config_file(
        "${CMAKE_CURRENT_SOURCE_DIR}/Config.cmake.in"
        "${CMAKE_CURRENT_BINARY_DIR}/${_ef_package}Config.cmake"
        INSTALL_DESTINATION "${_ef_package_dir}"
    )
    # Exact package-version matching does not promise compatibility between
    # independently built C++ archives, even at the same version.
    write_basic_package_version_file(
        "${CMAKE_CURRENT_BINARY_DIR}/${_ef_package}ConfigVersion.cmake"
        COMPATIBILITY ExactVersion
    )
    install(FILES
        "${CMAKE_CURRENT_BINARY_DIR}/${_ef_package}Config.cmake"
        "${CMAKE_CURRENT_BINARY_DIR}/${_ef_package}ConfigVersion.cmake"
        DESTINATION "${_ef_package_dir}"
    )
    install(EXPORT EchelonForgeRuntimeContractsTargets
        NAMESPACE EchelonForge::
        DESTINATION "${_ef_package_dir}"
    )
endif()
