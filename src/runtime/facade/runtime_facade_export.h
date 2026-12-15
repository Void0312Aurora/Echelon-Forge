#pragma once

// Private same-build DLL boundary shared by the facade and its owned branch.
#if defined(_WIN32)
#if defined(EF_FACADE_BACKEND_BUILD)
#define EF_RUNTIME_FACADE_API __declspec(dllexport)
#elif defined(EF_FACADE_BACKEND_CONSUMER)
#define EF_RUNTIME_FACADE_API __declspec(dllimport)
#else
#define EF_RUNTIME_FACADE_API
#endif
#elif defined(__GNUC__) || defined(__clang__)
#define EF_RUNTIME_FACADE_API __attribute__((visibility("default")))
#else
#define EF_RUNTIME_FACADE_API
#endif
