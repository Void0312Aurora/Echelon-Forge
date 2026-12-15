#include "runtime/contracts/composition/canonical_configuration.h"

#include "echelon_forge/kernel/json.h"
#include "runtime/contracts/composition/composition_error.h"
#include "runtime/contracts/simulation_composition_contract.h"

#include <nlohmann/json.hpp>

#include <exception>
#include <utility>

namespace runtime::composition {
namespace {

namespace contracts = composition_contracts;
namespace kernel = echelon_forge::kernel;
using Json = nlohmann::json;

[[nodiscard]] kernel::Diagnostic configuration_error(std::string_view code,
                                                     const kernel::Diagnostic &issue) {
    return runtime_error(code, issue.path, issue.detail, issue.path);
}

// This single Runtime-owned traversal applies its configuration profile to all
// ingestion/typed-value callers. nlohmann is used only to encode the owned DTO
// value after the kernel cursor and primitive readers have supplied its data.
[[nodiscard]] kernel::Result<Json> configuration_value(const kernel::JsonCursor &value) {
    switch (value.kind()) {
    case kernel::JsonKind::null:
        return kernel::Result<Json>::success(nullptr);
    case kernel::JsonKind::boolean: {
        auto result = kernel::read_bool(value);
        if (!result) {
            return kernel::Result<Json>::failure(
                configuration_error(contracts::kErrorInvalidJsonType, result.error()));
        }
        return kernel::Result<Json>::success(Json(result.value()));
    }
    case kernel::JsonKind::signed_integer:
    case kernel::JsonKind::unsigned_integer: {
        auto result = kernel::read_int64(value);
        if (!result) {
            return kernel::Result<Json>::failure(
                configuration_error(contracts::kErrorNoncanonicalNumber, result.error()));
        }
        return kernel::Result<Json>::success(Json(result.value()));
    }
    case kernel::JsonKind::floating:
        return kernel::Result<Json>::failure(
            runtime_error(contracts::kErrorNoncanonicalNumber, std::string(value.path()),
                          "floating-point numbers are forbidden", std::string(value.path())));
    case kernel::JsonKind::string: {
        auto result = kernel::read_string(value);
        if (!result) {
            return kernel::Result<Json>::failure(
                configuration_error(contracts::kErrorInvalidJsonType, result.error()));
        }
        return kernel::Result<Json>::success(Json(std::move(result).value()));
    }
    case kernel::JsonKind::array: {
        Json result = Json::array();
        for (std::size_t index = 0; index < value.size(); ++index) {
            auto nested = configuration_value(value.element(index).value());
            if (!nested) {
                return kernel::Result<Json>::failure(nested.error());
            }
            result.push_back(std::move(nested).value());
        }
        return kernel::Result<Json>::success(std::move(result));
    }
    case kernel::JsonKind::object: {
        Json result = Json::object();
        auto members = value.members();
        if (!members) {
            return kernel::Result<Json>::failure(
                configuration_error(contracts::kErrorInvalidJsonType, members.error()));
        }
        for (const auto &member : members.value()) {
            auto nested = configuration_value(member.value);
            if (!nested) {
                return kernel::Result<Json>::failure(nested.error());
            }
            result[member.name] = std::move(nested).value();
        }
        return kernel::Result<Json>::success(std::move(result));
    }
    }
    std::terminate();
}

} // namespace

kernel::Result<std::string> canonical_runtime_configuration(const kernel::JsonCursor &value) {
    auto result = configuration_value(value);
    if (!result) {
        return kernel::Result<std::string>::failure(result.error());
    }
    return kernel::Result<std::string>::success(result.value().dump());
}

} // namespace runtime::composition
