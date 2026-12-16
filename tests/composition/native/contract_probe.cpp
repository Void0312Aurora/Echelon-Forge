#include <echelon_forge/kernel/declarations.h>
#include <echelon_forge/kernel/graph.h>

#include <charconv>
#include <cstddef>
#include <exception>
#include <iostream>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>
#include <vector>

namespace kernel = echelon_forge::kernel;

namespace {

// ASCII whitespace separates tokens. Text is exact UTF-8 octets in hex; "_"
// means an empty string and "-" is an absent optional, never a text spelling.
std::string token() {
    std::string value;
    if (!(std::cin >> value)) {
        throw std::runtime_error("truncated probe command");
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
        throw std::runtime_error("invalid size ordinal");
    }
    return result;
}

kernel::DeclarationKey read_key() {
    auto namespace_name = unhex(token());
    auto local_id = unhex(token());
    auto version = token();
    return {std::move(namespace_name), std::move(local_id),
            version == "-" ? std::nullopt : std::optional{unhex(version)}};
}

std::optional<kernel::ContentPin> read_pin() {
    auto profile = token();
    auto digest = token();
    if (profile == "-" && digest == "-") {
        return std::nullopt;
    }
    return kernel::ContentPin{unhex(profile), unhex(digest)};
}

kernel::DeclarationRecord read_record() {
    auto key = read_key();
    auto kind = unhex(token());
    auto owner = unhex(token());
    const auto ordinal = size(token());
    auto pin = read_pin();
    return {std::move(key), std::move(kind), std::move(owner), std::move(pin), ordinal};
}

kernel::ExplicitReference read_reference() {
    auto consumer = read_key();
    auto slot = unhex(token());
    auto target = read_key();
    auto kind = unhex(token());
    auto pin = read_pin();
    return {std::move(consumer), std::move(slot), std::move(target), std::move(kind),
            std::move(pin)};
}

struct Requests {
    std::vector<kernel::ExplicitReference> references;
    std::optional<std::vector<kernel::RequiredSlots>> required;

    std::optional<std::span<const kernel::RequiredSlots>> slots() const {
        if (required) {
            return std::span<const kernel::RequiredSlots>{*required};
        }
        return std::nullopt;
    }
};

Requests read_requests() {
    const auto reference_count = size(token());
    const auto required_count = token();
    Requests result;
    for (std::size_t index = 0; index < reference_count; ++index) {
        result.references.push_back(read_reference());
    }
    if (required_count != "-") {
        result.required.emplace();
        for (std::size_t index = 0; index < size(required_count); ++index) {
            auto consumer = read_key();
            const auto slot_count = size(token());
            std::vector<std::string> slots;
            for (std::size_t slot = 0; slot < slot_count; ++slot) {
                slots.push_back(unhex(token()));
            }
            result.required->push_back({std::move(consumer), std::move(slots)});
        }
    }
    return result;
}

void key_fields(const kernel::DeclarationKey &key) {
    std::cout << ' ' << hex(key.namespace_name) << ' ' << hex(key.local_id) << ' '
              << (key.exact_version ? hex(*key.exact_version) : "-");
}

void record_fields(const kernel::DeclarationRecord &record) {
    key_fields(record.key);
    std::cout << ' ' << hex(record.kind) << ' ' << hex(record.owner_ref) << ' '
              << record.payload_index;
    if (record.content_pin) {
        std::cout << ' ' << hex(record.content_pin->profile) << ' '
                  << hex(record.content_pin->digest);
    } else {
        std::cout << " - -";
    }
}

void diagnostic_fields(const kernel::Diagnostic &diagnostic) {
    std::cout << ' ' << hex(diagnostic.code) << ' ' << hex(diagnostic.path) << ' '
              << hex(diagnostic.subject) << ' ' << hex(diagnostic.detail);
}

void status(std::string_view operation, const kernel::Status &result) {
    std::cout << "status " << operation << ' ' << (result.ok() ? "ok" : "error");
    if (!result.ok()) {
        diagnostic_fields(result.error());
    }
    std::cout << '\n';
}

void records(std::string_view operation, std::span<const kernel::DeclarationRecord> entries) {
    std::cout << operation << ' ' << entries.size() << '\n';
    for (const auto &record : entries) {
        std::cout << "record";
        record_fields(record);
        std::cout << '\n';
    }
}

void found(std::string_view operation, const kernel::DeclarationRecord *record) {
    std::cout << operation << ' ' << (record ? "1" : "0");
    if (record) {
        record_fields(*record);
    }
    std::cout << '\n';
}

void bound_fields(const kernel::BoundReference &reference) {
    key_fields(reference.consumer);
    std::cout << ' ' << hex(reference.slot) << ' ' << reference.source_ordinal;
    record_fields(reference.target);
}

void report(const kernel::BindingReport &binding) {
    const auto count = binding.bindings ? binding.bindings->references().size() : 0;
    std::cout << "binding " << (binding.valid() ? "1" : "0") << ' '
              << (binding.bindings ? "present" : "absent") << ' ' << count << ' '
              << binding.issues.size() << '\n';
    if (binding.bindings) {
        for (const auto &reference : binding.bindings->references()) {
            std::cout << "bound";
            bound_fields(reference);
            std::cout << '\n';
        }
    }
    for (const auto &issue : binding.issues) {
        std::cout << "issue";
        diagnostic_fields(issue.diagnostic);
        key_fields(issue.consumer);
        std::cout << ' ' << hex(issue.slot);
        if (issue.target) {
            key_fields(*issue.target);
        } else {
            std::cout << " - - -";
        }
        std::cout << ' '
                  << (issue.source == kernel::BindingSource::reference ? "reference"
                                                                       : "required_slots")
                  << ' ' << issue.source_ordinal << ' '
                  << (issue.slot_ordinal ? std::to_string(*issue.slot_ordinal) : "-") << '\n';
    }
}

void graph() {
    const auto node_count = size(token());
    const auto edge_count = size(token());
    std::vector<std::string> nodes;
    std::vector<kernel::DependencyEdge> edges;
    for (std::size_t index = 0; index < node_count; ++index) {
        nodes.push_back(unhex(token()));
    }
    for (std::size_t index = 0; index < edge_count; ++index) {
        auto prerequisite = unhex(token());
        auto dependent = unhex(token());
        edges.push_back({std::move(prerequisite), std::move(dependent)});
    }
    const auto result = kernel::order_dependencies(nodes, edges);
    std::cout << "graph " << (result.valid() ? "1" : "0") << ' ' << result.order.size() << ' '
              << result.residual.size() << ' ' << result.issues.size() << '\n';
    for (const auto &node : result.order) {
        std::cout << "order " << hex(node) << '\n';
    }
    for (const auto &node : result.residual) {
        std::cout << "residual " << hex(node) << '\n';
    }
    for (const auto &issue : result.issues) {
        std::cout << "graph_issue";
        diagnostic_fields(issue);
        std::cout << '\n';
    }
}

} // namespace

int main() {
    try {
        kernel::DeclarationIndex index;
        std::optional<kernel::FrozenDeclarations> snapshot;
        std::optional<kernel::BindingReport> binding;
        std::string operation;
        while (std::cin >> operation) {
            if (operation == "reset") {
                // Deliberately retain the old snapshot/report while destroying
                // their builder so ownership is observable across commands.
                index = kernel::DeclarationIndex{};
                std::cout << "reset\n";
            } else if (operation == "register") {
                status(operation, index.register_raw(read_record()));
            } else if (operation == "immediate") {
                const auto record = read_record();
                const auto requests = read_requests();
                status(operation,
                       index.register_bound(record, requests.references, requests.slots()));
            } else if (operation == "records") {
                records(operation, index.records());
            } else if (operation == "snapshot") {
                auto result = index.freeze();
                if (!result.ok()) {
                    throw std::runtime_error("unexpected snapshot failure");
                }
                snapshot = std::move(result).value();
                records(operation, snapshot->records());
            } else if (operation == "find") {
                found(operation, index.find(read_key()));
            } else if (operation == "snapshot_find") {
                if (!snapshot) {
                    throw std::runtime_error("snapshot_find needs a snapshot");
                }
                found(operation, snapshot->find(read_key()));
            } else if (operation == "bind") {
                if (!snapshot) {
                    throw std::runtime_error("bind needs a snapshot");
                }
                const auto requests = read_requests();
                binding = kernel::bind_explicit(*snapshot, requests.references, requests.slots());
                report(*binding);
            } else if (operation == "binding_find") {
                const auto consumer = read_key();
                const auto slot = unhex(token());
                if (!binding) {
                    throw std::runtime_error("binding_find needs a report");
                }
                const auto *reference =
                    binding->bindings ? binding->bindings->find(consumer, slot) : nullptr;
                std::cout << "binding_find " << (reference ? "1" : "0");
                if (reference) {
                    bound_fields(*reference);
                }
                std::cout << '\n';
            } else if (operation == "graph") {
                graph();
            } else {
                throw std::runtime_error("unknown probe operation: " + operation);
            }
        }
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "composition contract probe: " << error.what() << '\n';
        return 2;
    }
}
