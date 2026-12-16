cmake_minimum_required(VERSION 3.20)

if (NOT DEFINED MANIFEST OR NOT EXISTS "${MANIFEST}")
    message(FATAL_ERROR "runtime authority boundary manifest is missing: ${MANIFEST}")
endif()
file(READ "${MANIFEST}" manifest_text)
string(REPLACE "\r\n" "\n" manifest_text "${manifest_text}")
foreach(field IN ITEMS type links interface_links includes interface_includes sources definitions
        composition_contract_type composition_contract_links
        composition_contract_interface_links composition_contract_sources)
    string(REGEX MATCH "(^|\n)${field}=([^\n]*)" field_match "${manifest_text}")
    if (NOT field_match)
        message(FATAL_ERROR "runtime authority manifest field is missing: ${field}")
    endif()
    set(${field} "${CMAKE_MATCH_2}")
endforeach()
if (NOT type STREQUAL "STATIC_LIBRARY")
    message(FATAL_ERROR "authority contract target is not static: ${type}")
endif()
if (NOT composition_contract_type STREQUAL "STATIC_LIBRARY")
    message(FATAL_ERROR
        "read-only composition contract target is not static: ${composition_contract_type}")
endif()
if (definitions MATCHES "EF_RUNTIME_AUTHORITY_QUALIFICATION")
    message(FATAL_ERROR "production authority target enables legacy qualification")
endif()
set(authority_graph
    "${links}|${interface_links}|${sources}|${composition_contract_links}|${composition_contract_interface_links}|${composition_contract_sources}")
foreach(forbidden IN ITEMS ef_core ef_facade ef_composition
        ef_runtime_composition_adapter ef_runtime_authority_qualification_contracts flecs nanobind Cordis
        runtime_factory.cpp lifecycle_adapter.cpp provider_catalog.cpp composition_runtime.cpp)
    string(FIND "${authority_graph}" "${forbidden}" position)
    if (NOT position EQUAL -1)
        message(FATAL_ERROR "authority contract target contains forbidden dependency: ${forbidden}")
    endif()
endforeach()
string(REPLACE "|" ";" authority_links "${links}")
if (NOT "ef_runtime_composition_contracts" IN_LIST authority_links)
    message(FATAL_ERROR "authority must consume the read-only composition contract target")
endif()

# Check both direct and static-library interface edges. A new lifecycle route
# must not be hidden behind the nominally read-only dependency.
foreach(field IN ITEMS links interface_links)
    string(REPLACE "|" ";" edges "${${field}}")
    foreach(edge IN LISTS edges)
        string(REGEX REPLACE "^\\$<LINK_ONLY:([^>]+)>$" "\\1" target "${edge}")
        if (NOT target STREQUAL "" AND
            NOT target STREQUAL "EchelonForge::kernel" AND
            NOT target STREQUAL "EchelonForge::kernel_json" AND
            NOT target STREQUAL "ef_runtime_composition_contracts" AND
            NOT target STREQUAL "nlohmann_json::nlohmann_json")
            message(FATAL_ERROR "authority contract target gained an unadmitted link: ${edge}")
        endif()
    endforeach()
endforeach()
string(REPLACE "|" ";" contract_sources "${composition_contract_sources}")
set(expected_contract_sources
    src/runtime/contracts/composition/canonical_configuration.cpp
    src/runtime/contracts/composition/composition_identity.cpp
    src/runtime/contracts/composition/composition_json.cpp
    src/runtime/contracts/composition/composition_validation.cpp
    src/runtime/contracts/composition/runtime_composition_projection_contract.cpp
    src/runtime/contracts/composition/runtime_composition_evidence_contract.cpp)
if (NOT "${contract_sources}" STREQUAL "${expected_contract_sources}")
    message(FATAL_ERROR
        "read-only composition contract source ownership drifted: ${composition_contract_sources}")
endif()
foreach(field IN ITEMS composition_contract_links composition_contract_interface_links)
    string(REPLACE "|" ";" edges "${${field}}")
    foreach(edge IN LISTS edges)
        string(REGEX REPLACE "^\\$<LINK_ONLY:([^>]+)>$" "\\1" target "${edge}")
        if (NOT target STREQUAL "" AND
            NOT target STREQUAL "EchelonForge::kernel" AND
            NOT target STREQUAL "EchelonForge::kernel_json" AND
            NOT target STREQUAL "nlohmann_json::nlohmann_json")
            message(FATAL_ERROR "read-only composition contract target gained a link: ${edge}")
        endif()
    endforeach()
endforeach()
