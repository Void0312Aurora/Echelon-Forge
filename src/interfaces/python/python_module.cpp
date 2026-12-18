#include "interfaces/python/binding_utils.h"

#include <exception>
#include <string>

#include <spdlog/spdlog.h>

#ifdef EF_GROUND_TERRAIN_PYTHON_TESTING
void bind_ground_terrain_for_testing(nb::module_ &module);
#endif

#ifdef EF_PYTHON_DIAGNOSTICS_MODULE
#define EF_PYTHON_MODULE_NAME ef_py_diagnostics
#else
#define EF_PYTHON_MODULE_NAME ef_py
#endif

namespace {

void register_bindings(nb::module_ &m) {
    m.def(
        "set_log_level",
        [](const std::string &level) {
            if (level == "trace")
                spdlog::set_level(spdlog::level::trace);
            else if (level == "debug")
                spdlog::set_level(spdlog::level::debug);
            else if (level == "info")
                spdlog::set_level(spdlog::level::info);
            else if (level == "warn")
                spdlog::set_level(spdlog::level::warn);
            else if (level == "error")
                spdlog::set_level(spdlog::level::err);
            else if (level == "critical")
                spdlog::set_level(spdlog::level::critical);
            else if (level == "off")
                spdlog::set_level(spdlog::level::off);
        },
        "Set global log level (trace/debug/info/warn/error/critical/off)", nb::arg("level"));

#ifdef EF_PRODUCTION_FACADE_ONLY
    bind_command(m);
    bind_core_enums(m);
    bind_core_instruments(m);
    bind_core_unit_data(m);
    bind_core_observation(m);
    bind_episode(m);
    bind_gpu_facade_only(m);
    bind_runtime_facade_only(m);
#else
    bind_command(m);
    bind_core(m);
    bind_episode(m);
    bind_runtime(m);
    bind_gpu(m);
#ifdef EF_GROUND_TERRAIN_PYTHON_TESTING
    bind_ground_terrain_for_testing(m);
#endif
#endif
}

// nanobind 1.9.2's NB_MODULE uses a single-phase module with m_size=-1.
// CPython can recreate that module from its cached dictionary, *without*
// calling PyInit or the registration body. A guard inside NB_MODULE would
// therefore miss the unsupported forced re-import entirely. Use a multi-phase
// CPython entry point so every new module object reaches this execution slot.
static_assert(NB_VERSION_MAJOR == 1 && NB_VERSION_MINOR == 9 && NB_VERSION_PATCH == 2,
              "Review the native module lifecycle when changing the nanobind pin");

int execute_module(PyObject *module) {
    if (PyInterpreterState_Get() != PyInterpreterState_Main()) {
        PyErr_SetString(
            PyExc_ImportError,
            NB_TOSTRING(EF_PYTHON_MODULE_NAME) " supports only the main Python interpreter");
        return -1;
    }

    // This slot runs under the main interpreter's GIL. Set the process-lifetime
    // flag before touching nanobind state; even if registration fails halfway,
    // retrying on partially registered types is not safe. No Python references
    // are held by the guard, and there is no reset at interpreter shutdown.
    static bool attempted = false;
    if (attempted) {
        PyErr_SetString(
            PyExc_ImportError,
            NB_TOSTRING(
                EF_PYTHON_MODULE_NAME) " does not support reinitialization in the same process");
        return -1;
    }
    attempted = true;

    try {
        // Same pinned nanobind internals initialization and exception mapping as
        // NB_MODULE, but CPython owns the module object created from its spec.
        nb::detail::init(NB_DOMAIN_STR);
        auto m = nb::borrow<nb::module_>(module);
        register_bindings(m);
        return 0;
    } catch (const std::exception &e) {
        PyErr_SetString(PyExc_ImportError, e.what());
        return -1;
    }
}

PyModuleDef_Slot module_slots[] = {
    {Py_mod_exec, reinterpret_cast<void *>(execute_module)},
#if PY_VERSION_HEX >= 0x030C0000
    {Py_mod_multiple_interpreters, Py_MOD_MULTIPLE_INTERPRETERS_NOT_SUPPORTED},
#endif
    {0, nullptr},
};

PyModuleDef module_def = {
    PyModuleDef_HEAD_INIT,
    NB_TOSTRING(EF_PYTHON_MODULE_NAME),
    nullptr,
    0,
    nullptr,
    module_slots,
    nullptr,
    nullptr,
    nullptr,
};

} // namespace

// Expand the selected module name before nanobind's single-level token paste.
#define EF_PYTHON_INIT_SYMBOL(name) NB_CONCAT(PyInit_, name)

PyMODINIT_FUNC EF_PYTHON_INIT_SYMBOL(EF_PYTHON_MODULE_NAME)() {
    return PyModuleDef_Init(&module_def);
}
