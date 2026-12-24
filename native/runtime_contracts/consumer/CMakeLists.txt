cmake_minimum_required(VERSION 3.20)
project(EchelonForgeRuntimeContractsConsumer LANGUAGES CXX)

# Copy this file and the existing native identity contract test source outside
# EF. Configure against an installed (and possibly relocated) package only.
set(EF_CONTRACTS_INSTALL_PREFIX "" CACHE PATH "Absolute installed contracts prefix")
if (NOT IS_ABSOLUTE "${EF_CONTRACTS_INSTALL_PREFIX}")
    message(FATAL_ERROR "Set EF_CONTRACTS_INSTALL_PREFIX to the absolute installation prefix")
endif()
# This maintained external consumer pins the supported public package version
# independently of discovery. Review that choice when releasing a new version.
set(EF_CONTRACTS_REQUIRED_VERSION "0.2.0" CACHE STRING "Required public package version")
option(EF_CONTRACTS_TEST_COMPATIBLE_VERSION_REQUEST "Exercise non-EXACT version rejection" OFF)
set(_ef_exact EXACT)
if (EF_CONTRACTS_TEST_COMPATIBLE_VERSION_REQUEST)
    unset(_ef_exact)
endif()
find_package(EchelonForgeRuntimeContracts ${EF_CONTRACTS_REQUIRED_VERSION} ${_ef_exact} CONFIG REQUIRED
    PATHS "${EF_CONTRACTS_INSTALL_PREFIX}" NO_DEFAULT_PATH)

get_target_property(target_type EchelonForge::runtime_contracts TYPE)
get_target_property(target_includes EchelonForge::runtime_contracts INTERFACE_INCLUDE_DIRECTORIES)
get_target_property(target_links EchelonForge::runtime_contracts INTERFACE_LINK_LIBRARIES)
get_target_property(target_features EchelonForge::runtime_contracts INTERFACE_COMPILE_FEATURES)
get_target_property(target_compile_options EchelonForge::runtime_contracts INTERFACE_COMPILE_OPTIONS)
get_target_property(target_compile_definitions EchelonForge::runtime_contracts INTERFACE_COMPILE_DEFINITIONS)
get_target_property(target_link_options EchelonForge::runtime_contracts INTERFACE_LINK_OPTIONS)
file(TO_CMAKE_PATH "${EF_CONTRACTS_INSTALL_PREFIX}/include" expected_include)
if (NOT target_type STREQUAL STATIC_LIBRARY
    OR NOT target_includes STREQUAL expected_include
    OR target_links OR target_compile_options OR target_compile_definitions OR target_link_options
    OR NOT target_features STREQUAL cxx_std_20)
    message(FATAL_ERROR "Unexpected public contracts package boundary")
endif()

add_executable(ef_runtime_contracts_consumer main.cpp)
target_link_libraries(ef_runtime_contracts_consumer PRIVATE EchelonForge::runtime_contracts)
set_target_properties(ef_runtime_contracts_consumer PROPERTIES CXX_EXTENSIONS OFF)

enable_testing()
add_test(NAME installed_runtime_contracts_consumer COMMAND ef_runtime_contracts_consumer)

file(GENERATE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/package-$<CONFIG>.txt" CONTENT
"${EchelonForgeRuntimeContracts_VERSION}\n$<TARGET_FILE:EchelonForge::runtime_contracts>\n${CMAKE_VERSION}\n${CMAKE_CXX_COMPILER_ID}\n${CMAKE_CXX_COMPILER_VERSION}\n${CMAKE_SYSTEM_NAME}\n${CMAKE_SYSTEM_PROCESSOR}\n${CMAKE_SIZEOF_VOID_P}\n")

# A real C11 translation unit against the opt-in shared installed candidate,
# not a C++ compiler accepting a C-shaped header.
option(EF_CONTRACTS_TEST_C_API "Exercise the installed candidate C API" OFF)
if (EF_CONTRACTS_TEST_C_API)
    enable_language(C)
    get_target_property(c_type EchelonForge::runtime_identity_c TYPE)
    get_target_property(c_includes EchelonForge::runtime_identity_c INTERFACE_INCLUDE_DIRECTORIES)
    get_target_property(c_links EchelonForge::runtime_identity_c INTERFACE_LINK_LIBRARIES)
    get_target_property(c_definitions EchelonForge::runtime_identity_c INTERFACE_COMPILE_DEFINITIONS)
    if (NOT c_type STREQUAL SHARED_LIBRARY OR NOT c_includes STREQUAL expected_include
            OR c_links OR c_definitions)
        message(FATAL_ERROR "Unexpected C identity package boundary")
    endif()
    add_executable(ef_runtime_identity_c_consumer identity_c.c)
    target_link_libraries(ef_runtime_identity_c_consumer PRIVATE EchelonForge::runtime_identity_c)
    set_target_properties(ef_runtime_identity_c_consumer PROPERTIES
        C_STANDARD 11 C_STANDARD_REQUIRED ON C_EXTENSIONS OFF)
    add_test(NAME installed_runtime_identity_c_consumer COMMAND ef_runtime_identity_c_consumer)
    file(GENERATE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/c-package-$<CONFIG>.txt" CONTENT
"$<TARGET_FILE:EchelonForge::runtime_identity_c>\n$<TARGET_LINKER_FILE:EchelonForge::runtime_identity_c>\n${CMAKE_C_COMPILER_ID}\n${CMAKE_C_COMPILER_VERSION}\n")
elseif (TARGET EchelonForge::runtime_identity_c)
    message(FATAL_ERROR "Unexpected candidate C API in default package")
endif()
