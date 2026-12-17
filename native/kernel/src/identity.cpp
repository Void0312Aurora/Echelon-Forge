#include "echelon_forge/kernel/identity.h"

#include "echelon_forge/kernel/json.h"
#include "echelon_forge/kernel/text.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <cstdint>
#include <exception>
#include <utility>
#include <vector>

namespace echelon_forge::kernel {
namespace {

constexpr std::int64_t max_exact_integer = 9'007'199'254'740'991;

// Reuse the pinned backend's scalar string escaping, not its object container:
// that container's UTF-8 ordering is a different identity profile.
void append_string(std::string &output, std::string_view value) {
    output += nlohmann::json(std::string(value)).dump();
}

[[nodiscard]] Status append_value(std::string &output, const JsonCursor &value) {
    switch (value.kind()) {
    case JsonKind::null:
        output += "null";
        return Status::success();
    case JsonKind::boolean:
        output += read_bool(value).value() ? "true" : "false";
        return Status::success();
    case JsonKind::signed_integer:
    case JsonKind::unsigned_integer: {
        auto number = read_int64(value);
        if (!number || number.value() < -max_exact_integer || number.value() > max_exact_integer) {
            return Status::failure({"kernel.identity.number_out_of_range",
                                    std::string(value.path()),
                                    {},
                                    "integer exceeds exact cross-language range"});
        }
        output += std::to_string(number.value());
        return Status::success();
    }
    case JsonKind::floating:
        return Status::failure(
            {"kernel.identity.noninteger_number",
             std::string(value.path()),
             {},
             "floating-point numbers are outside the integer admission profile"});
    case JsonKind::string:
        append_string(output, read_string(value).value());
        return Status::success();
    case JsonKind::array: {
        output.push_back('[');
        for (std::size_t index = 0; index < value.size(); ++index) {
            if (index != 0) {
                output.push_back(',');
            }
            auto nested = append_value(output, value.element(index).value());
            if (!nested) {
                return nested;
            }
        }
        output.push_back(']');
        return Status::success();
    }
    case JsonKind::object: {
        struct OrderedMember {
            std::u16string key;
            JsonMember member;
        };
        auto members = value.members();
        std::vector<OrderedMember> ordered;
        ordered.reserve(members.value().size());
        for (auto &member : members.value()) {
            auto key = utf16_sort_key(member.name);
            if (!key) {
                auto issue = key.error();
                issue.path = member.value.path();
                return Status::failure(std::move(issue));
            }
            ordered.push_back({std::move(key).value(), std::move(member)});
        }
        std::sort(ordered.begin(), ordered.end(),
                  [](const auto &left, const auto &right) { return left.key < right.key; });
        output.push_back('{');
        bool first = true;
        for (const auto &entry : ordered) {
            if (!first) {
                output.push_back(',');
            }
            first = false;
            append_string(output, entry.member.name);
            output.push_back(':');
            auto nested = append_value(output, entry.member.value);
            if (!nested) {
                return nested;
            }
        }
        output.push_back('}');
        return Status::success();
    }
    }
    std::terminate();
}

} // namespace

Result<std::string> canonical_json_integer_utf16(const JsonCursor &value) {
    std::string output;
    auto result = append_value(output, value);
    if (!result) {
        return Result<std::string>::failure(result.error());
    }
    return Result<std::string>::success(std::move(output));
}

} // namespace echelon_forge::kernel
