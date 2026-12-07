#pragma once

#include <string_view>

namespace runtime::composition_contracts {

// Native owner selection only: a caller profile name is not an admission token.
enum class BuiltinExecutionProfile { DefaultCompatibility, MechanismReferenceV1 };

inline constexpr std::string_view kDefaultCompatibilityProfileId = "builtin.default_compatibility";
inline constexpr std::string_view kMechanismReferenceProfileId = "builtin.mechanism_reference.v1";

} // namespace runtime::composition_contracts
