#pragma once

#include <cstdlib>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>

namespace process_environment {

// Return an owned copy: callers never retain a pointer into CRT environment
// storage. Preserve the distinction between an absent and an empty variable.
inline std::optional<std::string> read(const char *name) {
#if defined(_MSC_VER)
    char *buffer = nullptr;
    std::size_t length = 0U;
    const auto error = _dupenv_s(&buffer, &length, name);
    const std::unique_ptr<char, decltype(&std::free)> owned(buffer, &std::free);
    if (error != 0) {
        throw std::runtime_error("failed to read process environment");
    }
    if (!owned) {
        return std::nullopt;
    }
    return std::string(owned.get());
#else
    const char *value = std::getenv(name);
    return value != nullptr ? std::optional<std::string>(value) : std::nullopt;
#endif
}

} // namespace process_environment
