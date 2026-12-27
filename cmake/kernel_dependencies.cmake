include_guard(GLOBAL)

option(EF_KERNEL_SHALLOW_FETCH "Acquire only the exact pinned Git commits for kernel dependencies (experimental)" OFF)

# Including this module performs no dependency discovery or acquisition. Root
# and standalone builds call the same declarations instead of copying pins.
function(ef_declare_kernel_dependencies)
    get_property(_declared GLOBAL PROPERTY EF_KERNEL_DEPENDENCIES_DECLARED)
    if (_declared)
        return()
    endif()

    include(FetchContent)
    if (DEFINED EF_FETCHCONTENT_REVALIDATE_PINS
        AND NOT EF_FETCHCONTENT_REVALIDATE_PINS)
        if (CMAKE_VERSION VERSION_LESS 3.27)
            message(FATAL_ERROR
                "EF_FETCHCONTENT_REVALIDATE_PINS=OFF requires CMake 3.27 or newer; "
                "older CMake versions can retain stale FetchContent revisions")
        endif()
        set(_pin_mode UPDATE_DISCONNECTED TRUE)
    endif()

    set(_json_repository https://github.com/nlohmann/json.git)
    set(_doctest_repository https://github.com/doctest/doctest.git)
    set(_json_revision 9cca280a4d0ccf0c08f47a99aa71d1b0e52f8d03)
    set(_doctest_revision 1da23a3e8119ec5cce4f9388e91b065e20bf06f5)
    FetchContent_Declare(nlohmann_json
        GIT_REPOSITORY "${_json_repository}"
        GIT_TAG "${_json_revision}"
        SOURCE_SUBDIR __ef_no_upstream_cmake_project__
        ${_pin_mode}
    )
    FetchContent_Declare(doctest
        GIT_REPOSITORY "${_doctest_repository}"
        GIT_TAG "${_doctest_revision}"
        SOURCE_SUBDIR __ef_no_upstream_cmake_project__
        ${_pin_mode}
    )
    set_property(GLOBAL PROPERTY EF_KERNEL_NLOHMANN_JSON_REPOSITORY "${_json_repository}")
    set_property(GLOBAL PROPERTY EF_KERNEL_DOCTEST_REPOSITORY "${_doctest_repository}")
    set_property(GLOBAL PROPERTY EF_KERNEL_NLOHMANN_JSON_REVISION "${_json_revision}")
    set_property(GLOBAL PROPERTY EF_KERNEL_DOCTEST_REVISION "${_doctest_revision}")
    set_property(GLOBAL PROPERTY EF_KERNEL_DEPENDENCIES_DECLARED TRUE)
endfunction()

function(_ef_verify_kernel_dependency_source dependency_name source_dir revision)
    file(REAL_PATH "${source_dir}" _source_dir)
    find_package(Git REQUIRED)

    # Command-local trust permits a shared read-only cache owned by another
    # account without modifying the user's Git configuration. Still require the
    # exact repository root, commit and unmodified source contents below.
    execute_process(
        COMMAND "${GIT_EXECUTABLE}" -c "safe.directory=${_source_dir}"
            -C "${_source_dir}" rev-parse --show-toplevel
        RESULT_VARIABLE _root_result OUTPUT_VARIABLE _git_root
        ERROR_VARIABLE _git_error OUTPUT_STRIP_TRAILING_WHITESPACE
    )
    if (NOT _root_result EQUAL 0)
        message(FATAL_ERROR
            "${dependency_name}: source must be a verifiable Git checkout at "
            "${revision}: ${_source_dir}\n${_git_error}")
    endif()
    file(REAL_PATH "${_git_root}" _git_root)
    if (NOT _git_root STREQUAL _source_dir)
        message(FATAL_ERROR
            "${dependency_name}: source override is not its Git repository root: ${_source_dir}")
    endif()

    execute_process(
        COMMAND "${GIT_EXECUTABLE}" -c "safe.directory=${_source_dir}"
            -C "${_source_dir}" rev-parse --verify "HEAD^{commit}"
        RESULT_VARIABLE _head_result OUTPUT_VARIABLE _head
        ERROR_VARIABLE _git_error OUTPUT_STRIP_TRAILING_WHITESPACE
    )
    if (NOT _head_result EQUAL 0 OR NOT _head STREQUAL revision)
        message(FATAL_ERROR
            "${dependency_name}: expected ${revision}, found '${_head}' in ${_source_dir}. "
            "Use a clean exact-pin checkout; a source override skips FetchContent updates.\n${_git_error}")
    endif()

    execute_process(
        COMMAND "${GIT_EXECUTABLE}" -c "safe.directory=${_source_dir}"
            -C "${_source_dir}" status --porcelain=v1 --untracked-files=all
        RESULT_VARIABLE _status_result OUTPUT_VARIABLE _changes
        ERROR_VARIABLE _git_error OUTPUT_STRIP_TRAILING_WHITESPACE
    )
    if (NOT _status_result EQUAL 0 OR NOT _changes STREQUAL "")
        message(FATAL_ERROR
            "${dependency_name}: exact-pin source has local changes: ${_source_dir}\n"
            "${_changes}\n${_git_error}")
    endif()
    message(STATUS "Verified ${dependency_name}: ${revision} (${_source_dir})")
endfunction()

# Acquire the exact commit directly; CMake GIT_SHALLOW with a branch or tag
# is not a substitute for a pinned commit. Use the normal FetchContent source
# directory so existing evidence collectors observe the same source location.
function(_ef_kernel_git_step directory label attempts)
    foreach(_attempt RANGE 1 ${attempts})
        execute_process(
            COMMAND "${GIT_EXECUTABLE}" -C "${directory}" ${ARGN}
            RESULT_VARIABLE _result OUTPUT_VARIABLE _output ERROR_VARIABLE _error
            TIMEOUT 180
        )
        if (_result STREQUAL "0")
            return()
        endif()
        message(STATUS "${label}: attempt ${_attempt} of ${attempts} failed (${_result})")
    endforeach()
    message(FATAL_ERROR "${label} failed (${_result}):
${_output}
${_error}")
endfunction()

function(_ef_acquire_kernel_exact_checkout name repository revision out)
    if (NOT revision MATCHES "^[0-9a-f]+$")
        message(FATAL_ERROR "${name}: invalid exact Git revision")
    endif()
    string(LENGTH "${revision}" _revision_length)
    if (NOT _revision_length EQUAL 40)
        message(FATAL_ERROR "${name}: expected a full 40-character Git revision")
    endif()
    set(_source "${FETCHCONTENT_BASE_DIR}/${name}-src")
    if (IS_SYMLINK "${_source}")
        message(FATAL_ERROR "${name}: exact checkout cannot be a symlink")
    endif()
    if (EXISTS "${_source}")
        # The owning caller verifies the existing root, clean tree and pin.
        # Do not repair/overwrite a wrong or dirty checkout silently.
        set(${out} "${_source}" PARENT_SCOPE)
        return()
    endif()
    if (FETCHCONTENT_FULLY_DISCONNECTED)
        message(FATAL_ERROR "${name}: exact checkout absent in fully disconnected configuration")
    endif()
    find_package(Git REQUIRED)
    set(_stage "${_source}.ef-exact-partial")
    if (IS_SYMLINK "${_stage}")
        message(FATAL_ERROR "${name}: partial checkout cannot be a symlink")
    endif()
    if (EXISTS "${_stage}")
        file(REMOVE_RECURSE "${_stage}")
    endif()
    file(MAKE_DIRECTORY "${_stage}")
    message(STATUS "Acquiring ${name}: exact shallow Git commit ${revision}")
    _ef_kernel_git_step("${_stage}" "${name} initialize" 1 init --quiet)
    _ef_kernel_git_step("${_stage}" "${name} remote" 1 remote add origin "${repository}")
    _ef_kernel_git_step("${_stage}" "${name} exact fetch" 3 fetch --no-tags --depth=1 origin "${revision}")
    _ef_kernel_git_step("${_stage}" "${name} exact checkout" 1 checkout --detach "${revision}")
    execute_process(
        COMMAND "${GIT_EXECUTABLE}" -C "${_stage}" ls-tree -r HEAD
        RESULT_VARIABLE _tree_result OUTPUT_VARIABLE _tree ERROR_VARIABLE _tree_error
        TIMEOUT 30
    )
    if (NOT _tree_result STREQUAL "0" OR _tree MATCHES "(^|\n)160000 ")
        message(FATAL_ERROR "${name}: exact shallow acquisition cannot omit submodules: ${_tree_error}")
    endif()
    _ef_verify_kernel_dependency_source("${name}" "${_stage}" "${revision}")
    file(RENAME "${_stage}" "${_source}")
    set(${out} "${_source}" PARENT_SCOPE)
endfunction()

# Only the requested dependency is populated. SOURCE_SUBDIR avoids upstream
# install/test graphs; these two dependencies are header-only in this project.
# No arbitrary installed-package fallback or unverified pre-existing target is
# accepted. Source overrides are intentionally limited to clean Git checkouts.
function(ef_make_kernel_dependency_available dependency_name)
    ef_declare_kernel_dependencies()
    if (dependency_name STREQUAL "nlohmann_json")
        get_property(_revision GLOBAL PROPERTY EF_KERNEL_NLOHMANN_JSON_REVISION)
        get_property(_repository GLOBAL PROPERTY EF_KERNEL_NLOHMANN_JSON_REPOSITORY)
        set(_target nlohmann_json)
        set(_alias nlohmann_json::nlohmann_json)
        set(_header include/nlohmann/json.hpp)
        set(_include_suffix include)
    elseif (dependency_name STREQUAL "doctest")
        get_property(_revision GLOBAL PROPERTY EF_KERNEL_DOCTEST_REVISION)
        get_property(_repository GLOBAL PROPERTY EF_KERNEL_DOCTEST_REPOSITORY)
        set(_target doctest)
        set(_alias doctest::doctest)
        set(_header doctest/doctest.h)
        set(_include_suffix "")
    else()
        message(FATAL_ERROR "Unknown native kernel dependency: ${dependency_name}")
    endif()

    get_property(_verified_source GLOBAL PROPERTY "EF_KERNEL_${dependency_name}_SOURCE_DIR")
    if (TARGET ${_alias} OR TARGET ${_target})
        if (NOT _verified_source)
            message(FATAL_ERROR
                "${dependency_name}: target already exists without shared exact-pin verification; "
                "acquire it with ef_make_kernel_dependency_available(${dependency_name})")
        endif()
        set(_source_dir "${_verified_source}")
    else()
        string(TOUPPER "${dependency_name}" _upper)
        if (EF_KERNEL_SHALLOW_FETCH AND NOT FETCHCONTENT_SOURCE_DIR_${_upper})
            # Both dependencies use a dummy SOURCE_SUBDIR; no upstream project
            # is added. Direct acquisition avoids persisting an internal
            # FETCHCONTENT_SOURCE_DIR override when this trial is turned off.
            _ef_acquire_kernel_exact_checkout("${dependency_name}" "${_repository}" "${_revision}" _source_dir)
        else()
            FetchContent_MakeAvailable(${dependency_name})
            FetchContent_GetProperties(${dependency_name} SOURCE_DIR _source_dir)
        endif()
    endif()
    _ef_verify_kernel_dependency_source("${dependency_name}" "${_source_dir}" "${_revision}")
    if (NOT EXISTS "${_source_dir}/${_header}")
        message(FATAL_ERROR "${dependency_name}: missing pinned public header ${_source_dir}/${_header}")
    endif()

    if (NOT TARGET ${_alias})
        add_library(${_target} INTERFACE)
        add_library(${_alias} ALIAS ${_target})
        target_include_directories(${_target} SYSTEM INTERFACE "${_source_dir}/${_include_suffix}")
        set_property(GLOBAL PROPERTY "EF_KERNEL_${dependency_name}_SOURCE_DIR" "${_source_dir}")
    endif()
    set(${dependency_name}_SOURCE_DIR "${_source_dir}" PARENT_SCOPE)
endfunction()
