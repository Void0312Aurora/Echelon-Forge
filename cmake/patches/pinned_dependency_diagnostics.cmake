# Focused compatibility repairs for the exact pinned nanobind 1.9.2 / fmt 9.1.
# No warning switches or public binding APIs change. All hunks are preflighted
# before writing any file, and a second application is byte-identical.
#
# NANOBIND_SOURCE_DIR: disambiguate dependent conversion-type-ids through a
# local non-template alias, preserving the explicit conversion-operator call;
# include CPython before standard headers, as required by the Python C API.
# SPDLOG_SOURCE_DIR: preserve fmt's exact mapped value/reference type so
# prvalue string views are stored by value and custom arguments stay references.
# Normalize sentinel checks independently of that mapped type (GCC 15.2).

if (NOT DEFINED NANOBIND_SOURCE_DIR AND NOT DEFINED SPDLOG_SOURCE_DIR)
    message(FATAL_ERROR "Define NANOBIND_SOURCE_DIR or SPDLOG_SOURCE_DIR")
endif()

function(stage_replacement path original replacement label)
    if (NOT EXISTS "${path}")
        message(FATAL_ERROR "${label}: missing pinned header ${path}")
    endif()
    string(SHA256 key "${path}")
    get_property(staged GLOBAL PROPERTY "diagnostics_${key}" SET)
    if (staged)
        get_property(contents GLOBAL PROPERTY "diagnostics_${key}")
    else()
        file(READ "${path}" contents)
    endif()
    string(REPLACE "${replacement}" "" without_replacement "${contents}")
    string(REPLACE "${original}" "" without_original "${without_replacement}")
    string(LENGTH "${contents}" size)
    string(LENGTH "${without_original}" old_size)
    string(LENGTH "${without_replacement}" new_size)
    string(LENGTH "${original}" old_length)
    string(LENGTH "${replacement}" new_length)
    math(EXPR old_count "(${new_size} - ${old_size}) / ${old_length}")
    math(EXPR new_count "(${size} - ${new_size}) / ${new_length}")
    if (old_count EQUAL 1 AND new_count EQUAL 0)
        string(REPLACE "${original}" "${replacement}" contents "${contents}")
    elseif (NOT (old_count EQUAL 0 AND new_count EQUAL 1))
        message(FATAL_ERROR "${label}: requires exactly one pinned preimage or postimage")
    endif()
    set_property(GLOBAL PROPERTY "diagnostics_${key}" "${contents}")
    set_property(GLOBAL APPEND PROPERTY diagnostics_paths "${path}")
endfunction()

if (DEFINED NANOBIND_SOURCE_DIR)
    set(nb_include "${NANOBIND_SOURCE_DIR}/include/nanobind")
    stage_replacement("${nb_include}/nanobind.h"
        "// Core C++ headers that nanobind depends on\n"
        "// CPython must precede standard headers so its feature macros are set first.\n#include \"nb_python.h\"\n\n// Core C++ headers that nanobind depends on\n"
        "nanobind CPython include order")
    stage_replacement("${nb_include}/nanobind.h"
        "// Implementation. The nb_*.h files should only be included through nanobind.h\n#include \"nb_python.h\"\n"
        "// Implementation. Include nb_*.h only through nanobind.h.\n"
        "nanobind implementation include order")
    stage_replacement("${nb_include}/nb_cast.h"
        "template <typename T> using cast_t = typename make_caster<T>::template Cast<T>;\n"
        "template <typename T> using cast_t = typename make_caster<T>::template Cast<T>;\n\n// Preserve the explicit conversion operator while avoiding an alias-template\n// name in the dependent conversion-type-id (MSVC C4864).\ntemplate <typename T, typename Caster>\nNB_INLINE cast_t<T> caster_explicit_cast(Caster &caster) {\n    using result_type = cast_t<T>;\n    return caster.operator result_type();\n}\n"
        "nanobind conversion alias helper")
    stage_replacement("${nb_include}/nb_cast.h"
        "out = caster.operator detail::cast_t<T>();"
        "out = detail::caster_explicit_cast<T>(caster);"
        "nanobind try_cast conversion")
    stage_replacement("${nb_include}/nb_cast.h"
        "return caster.operator detail::cast_t<T>();"
        "return detail::caster_explicit_cast<T>(caster);"
        "nanobind cast conversion")
    stage_replacement("${nb_include}/nb_func.h"
        "cap->func(in.template get<Is>().operator cast_t<Args>()...);"
        "cap->func(caster_explicit_cast<Args>(in.template get<Is>())...);"
        "nanobind void binding conversion")
    stage_replacement("${nb_include}/nb_func.h"
        "cap->func((in.template get<Is>())\n                                     .operator cast_t<Args>()...),"
        "cap->func(caster_explicit_cast<Args>(in.template get<Is>())...),"
        "nanobind value binding conversion")
endif()

if (DEFINED SPDLOG_SOURCE_DIR)
    set(fmt_header "${SPDLOG_SOURCE_DIR}/include/spdlog/fmt/bundled/core.h")
    stage_replacement("${fmt_header}"
        "  const auto& arg = arg_mapper<Context>().map(FMT_FORWARD(val));\n\n"
        "  decltype(arg_mapper<Context>().map(FMT_FORWARD(val))) arg =\n      arg_mapper<Context>().map(FMT_FORWARD(val));\n  using arg_type = remove_cvref_t<decltype(arg)>;\n\n"
        "fmt make_value mapped value/reference type")
    foreach(sentinel IN ITEMS unformattable_char unformattable_const unformattable_pointer unformattable)
        stage_replacement("${fmt_header}"
            "std::is_same<decltype(arg), const ${sentinel}&>::value"
            "std::is_same<arg_type, ${sentinel}>::value"
            "fmt normalized ${sentinel} check")
    endforeach()
endif()

get_property(paths GLOBAL PROPERTY diagnostics_paths)
list(REMOVE_DUPLICATES paths)
foreach(path IN LISTS paths)
    string(SHA256 key "${path}")
    get_property(contents GLOBAL PROPERTY "diagnostics_${key}")
    file(READ "${path}" original)
    if (NOT contents STREQUAL original)
        file(WRITE "${path}" "${contents}")
    endif()
endforeach()
message(STATUS "Pinned dependency diagnostic compatibility patches verified")
