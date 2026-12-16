#include <echelon_forge/kernel/json.h>
#include <echelon_forge/kernel/identity.h>

#include <charconv>
#include <cstddef>
#include <exception>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>
#include <vector>

namespace kernel = echelon_forge::kernel;

namespace {

// Test-wire protocol only: lookup JSON_HEX COUNT (M KEY_HEX | I UNSIGNED)*.
// Hex holds exact UTF-8 bytes, including decoded NUL names; "_" is empty text.
std::string token() {
    std::string value;
    if (!(std::cin >> value)) {
        throw std::runtime_error("truncated JSON path probe command");
    }
    return value;
}

unsigned int nibble(char value) {
    if (value >= '0' && value <= '9') {
        return static_cast<unsigned int>(value - '0');
    }
    if (value >= 'a' && value <= 'f') {
        return static_cast<unsigned int>(value - 'a') + 10U;
    }
    throw std::runtime_error("invalid lowercase hex token");
}

std::string unhex(const std::string &value) {
    if (value == "_") {
        return {};
    }
    if (value.empty() || value.size() % 2 != 0) {
        throw std::runtime_error("invalid hex token size");
    }
    std::string result;
    result.reserve(value.size() / 2);
    for (std::size_t index = 0; index < value.size(); index += 2) {
        result.push_back(
            static_cast<char>((nibble(value[index]) << 4U) | nibble(value[index + 1])));
    }
    return result;
}

std::string hex(std::string_view value) {
    constexpr std::string_view digits = "0123456789abcdef";
    if (value.empty()) {
        return "_";
    }
    std::string result;
    result.reserve(value.size() * 2);
    for (const char character : value) {
        const auto byte = static_cast<unsigned char>(character);
        result.push_back(digits[byte >> 4U]);
        result.push_back(digits[byte & 0x0fU]);
    }
    return result;
}

std::size_t size(const std::string &value) {
    std::size_t result = 0;
    const auto parsed = std::from_chars(value.data(), value.data() + value.size(), result);
    if (parsed.ec != std::errc{} || parsed.ptr != value.data() + value.size()) {
        throw std::runtime_error("invalid unsigned path count or index");
    }
    return result;
}

struct Step {
    bool member;
    std::string name;
    std::size_t index;
};

std::vector<Step> read_steps() {
    const auto count = size(token());
    std::vector<Step> steps;
    steps.reserve(count);
    for (std::size_t index = 0; index < count; ++index) {
        const auto kind = token();
        if (kind == "M") {
            steps.push_back({true, unhex(token()), 0});
        } else if (kind == "I") {
            steps.push_back({false, {}, size(token())});
        } else {
            throw std::runtime_error("unknown JSON path step kind");
        }
    }
    return steps;
}

std::string_view kind_name(kernel::JsonKind kind) {
    switch (kind) {
    case kernel::JsonKind::null:
        return "null";
    case kernel::JsonKind::boolean:
        return "boolean";
    case kernel::JsonKind::signed_integer:
        return "signed_integer";
    case kernel::JsonKind::unsigned_integer:
        return "unsigned_integer";
    case kernel::JsonKind::floating:
        return "floating";
    case kernel::JsonKind::string:
        return "string";
    case kernel::JsonKind::array:
        return "array";
    case kernel::JsonKind::object:
        return "object";
    }
    throw std::runtime_error("unknown JSON cursor kind");
}

void error(const kernel::Diagnostic &diagnostic) {
    std::cout << "err " << hex(diagnostic.code) << ' ' << hex(diagnostic.path) << ' '
              << hex(diagnostic.subject) << ' ' << hex(diagnostic.detail) << '\n';
}

void success(const kernel::JsonCursor &cursor) {
    std::string_view read_kind = "none";
    std::string read_value = "-";
    switch (cursor.kind()) {
    case kernel::JsonKind::null:
        read_kind = "null";
        read_value = hex("null");
        break;
    case kernel::JsonKind::boolean: {
        const auto value = kernel::read_bool(cursor);
        if (!value) {
            error(value.error());
            return;
        }
        read_kind = "boolean";
        read_value = hex(value.value() ? "true" : "false");
        break;
    }
    case kernel::JsonKind::signed_integer:
    case kernel::JsonKind::unsigned_integer: {
        const auto value = kernel::read_int64(cursor);
        if (!value) {
            error(value.error());
            return;
        }
        read_kind = "int64";
        read_value = hex(std::to_string(value.value()));
        break;
    }
    case kernel::JsonKind::string: {
        const auto value = kernel::read_string(cursor);
        if (!value) {
            error(value.error());
            return;
        }
        read_kind = "string";
        read_value = hex(value.value());
        break;
    }
    case kernel::JsonKind::floating:
    case kernel::JsonKind::array:
    case kernel::JsonKind::object:
        // The actual Kernel has no floating reader or value-export operation.
        // Observe only its kind/size/path; do not fabricate a new native API.
        break;
    }
    std::cout << "ok " << kind_name(cursor.kind()) << ' ' << hex(cursor.path()) << ' '
              << cursor.size() << ' ' << read_kind << ' ' << read_value << '\n';
}

void lookup() {
    const auto json = unhex(token());
    const auto steps = read_steps();
    const auto document = kernel::parse_json(json);
    if (!document) {
        error(document.error());
        return;
    }
    auto cursor = document.value().root();
    for (const auto &step : steps) {
        auto child = step.member ? cursor.member(step.name) : cursor.element(step.index);
        if (!child) {
            error(child.error());
            return;
        }
        cursor = std::move(child).value();
    }
    // document owns every cursor borrow until all synchronous reads finish.
    success(cursor);
}

void encode_integer_identity() {
    const auto json = unhex(token());
    const auto document = kernel::parse_json(json);
    if (!document) {
        error(document.error());
        return;
    }
    const auto encoded = kernel::canonical_json_integer_utf16(document.value().root());
    if (!encoded) {
        error(encoded.error());
        return;
    }
    std::cout << "canonical " << hex(encoded.value()) << '\n';
}

} // namespace

int main() {
    try {
        std::string command;
        while (std::cin >> command) {
            if (command == "lookup") {
                lookup();
            } else if (command == "identity") {
                encode_integer_identity();
            } else {
                throw std::runtime_error("unknown JSON path probe command");
            }
        }
    } catch (const std::exception &exception) {
        std::cerr << exception.what() << '\n';
        return 2;
    }
    return 0;
}
