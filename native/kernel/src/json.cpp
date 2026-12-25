#include "echelon_forge/kernel/json.h"
#include "echelon_forge/kernel/text.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <deque>
#include <exception>
#include <limits>
#include <set>
#include <utility>

namespace echelon_forge::kernel {
namespace {

using Json = nlohmann::json;

[[nodiscard]] const Json &json_value(const void *value) noexcept {
    return *static_cast<const Json *>(value);
}

[[nodiscard]] bool identifier_start(char character) noexcept {
    return (character >= 'a' && character <= 'z') || (character >= 'A' && character <= 'Z') ||
           character == '_';
}

void append_member(std::string &path, std::string_view name) {
    const bool identifier =
        !name.empty() && identifier_start(name.front()) &&
        std::all_of(name.begin() + 1, name.end(), [](char character) {
            return identifier_start(character) || (character >= '0' && character <= '9');
        });
    if (identifier) {
        path.append(".").append(name);
        return;
    }
    // The backend quotes names only for diagnostic paths, not domain encoding.
    path.append("[").append(Json(std::string(name)).dump()).append("]");
}

void append_element(std::string &path, std::size_t index) {
    path.append("[").append(std::to_string(index)).append("]");
}

[[nodiscard]] std::string member_path(std::string_view parent, std::string_view name) {
    std::string path(parent);
    append_member(path, name);
    return path;
}

[[nodiscard]] std::string element_path(std::string_view parent, std::size_t index) {
    std::string path(parent);
    append_element(path, index);
    return path;
}

[[nodiscard]] Diagnostic type_error(std::string_view path, std::string_view expected) {
    return {"kernel.json.invalid_type", std::string(path), {}, "expected " + std::string(expected)};
}

// nlohmann does all lexical/syntax/Unicode work. This SAX preflight holds only
// the current slot and decoded object names of each open container, and stops
// before a duplicate could be collapsed by DOM materialization. Paths are built
// from those slots only for a diagnostic. No parser is reimplemented.
class StructuralPreflight final : public nlohmann::json_sax<Json> {
  public:
    explicit StructuralPreflight(const ParseOptions &options) : options_(options) {}

    bool null() override { return scalar(); }
    bool boolean(bool) override { return scalar(); }
    bool number_integer(Json::number_integer_t) override { return scalar(); }
    bool number_unsigned(Json::number_unsigned_t) override { return scalar(); }
    bool number_float(Json::number_float_t, const Json::string_t &) override { return scalar(); }
    bool string(Json::string_t &) override { return scalar(); }

    bool binary(Json::binary_t &) override {
        return fail("kernel.json.invalid_json", next_path(), {}, "binary values are not JSON text");
    }

    bool start_object(std::size_t) override { return start_container(true); }
    bool start_array(std::size_t) override { return start_container(false); }

    bool key(Json::string_t &name) override {
        auto &frame = frames_.back();
        const auto [position, inserted] = frame.names.insert(name);
        frame.key = &*position;
        if (!inserted) {
            return fail("kernel.json.duplicate_key", next_path(), name,
                        "duplicate decoded object name");
        }
        return true;
    }

    bool end_object() override { return end_container(); }
    bool end_array() override { return end_container(); }

    bool parse_error(std::size_t, const std::string &,
                     const nlohmann::detail::exception &error) override {
        return fail("kernel.json.invalid_json", next_path(), {}, error.what());
    }

    [[nodiscard]] Diagnostic take_error() { return std::move(error_.value()); }

  private:
    struct Frame {
        bool object;
        std::set<std::string, Utf8Less> names;
        // The slot being read: a node of names, or null between object members.
        const std::string *key = nullptr;
        std::size_t next_index = 0;
    };

    // Every enclosing slot stays selected until its value ends, so the open
    // frames always spell the path of the value being read.
    [[nodiscard]] std::string next_path() const {
        std::string path = "$";
        for (const auto &frame : frames_) {
            if (!frame.object) {
                append_element(path, frame.next_index);
            } else if (frame.key) {
                append_member(path, *frame.key);
            }
        }
        return path;
    }

    void consume_slot() {
        if (!frames_.empty()) {
            auto &frame = frames_.back();
            if (frame.object) {
                frame.key = nullptr;
            } else {
                ++frame.next_index;
            }
        }
    }

    [[nodiscard]] bool check_depth() {
        if (options_.max_depth && frames_.size() > *options_.max_depth) {
            return fail("kernel.json.limit_exceeded", next_path(), "max_depth",
                        "value exceeds configured parse depth");
        }
        return true;
    }

    [[nodiscard]] bool scalar() {
        if (!check_depth()) {
            return false;
        }
        consume_slot();
        return true;
    }

    [[nodiscard]] bool start_container(bool object) {
        if (!check_depth()) {
            return false;
        }
        frames_.push_back({object, {}, nullptr, 0});
        return true;
    }

    [[nodiscard]] bool end_container() {
        frames_.pop_back();
        consume_slot();
        return true;
    }

    [[nodiscard]] bool fail(std::string code, std::string path, std::string subject,
                            std::string detail) {
        error_ =
            Diagnostic{std::move(code), std::move(path), std::move(subject), std::move(detail)};
        return false;
    }

    const ParseOptions &options_;
    // Growth must not relocate a frame: its key points into its own names.
    std::deque<Frame> frames_;
    std::optional<Diagnostic> error_;
};

} // namespace

struct JsonDocument::Impl {
    explicit Impl(Json value) : root(std::move(value)) {}
    const Json root;
};

JsonDocument::JsonDocument(std::unique_ptr<const Impl> impl) noexcept : impl_(std::move(impl)) {}
JsonDocument::~JsonDocument() = default;
JsonDocument::JsonDocument(JsonDocument &&) noexcept = default;
JsonDocument &JsonDocument::operator=(JsonDocument &&) noexcept = default;

JsonCursor JsonDocument::root() const & {
    return JsonCursor(&impl_->root, "$");
}

Result<JsonDocument> parse_json(std::string_view bytes, ParseOptions options) {
    if (options.duplicate_keys != DuplicateKeyPolicy::reject) {
        return Result<JsonDocument>::failure({"kernel.json.invalid_options", "$", "duplicate_keys",
                                              "only duplicate-name rejection is supported"});
    }
    if (options.max_bytes && bytes.size() > *options.max_bytes) {
        return Result<JsonDocument>::failure({"kernel.json.limit_exceeded", "$", "max_bytes",
                                              "input exceeds configured parse byte budget"});
    }
    // The backend lexer treats raw NUL as end-of-input, even with an explicit
    // iterator end. A NUL is never valid JSON text; reject it rather than accept
    // a valid prefix and silently discard the rest. Escaped \u0000 is preserved.
    if (bytes.find('\0') != std::string_view::npos) {
        return Result<JsonDocument>::failure(
            {"kernel.json.invalid_json", "$", {}, "unescaped NUL byte in JSON text"});
    }

    StructuralPreflight preflight(options);
    if (!Json::sax_parse(bytes.begin(), bytes.end(), &preflight)) {
        return Result<JsonDocument>::failure(preflight.take_error());
    }
    // Parse again only after structural preflight succeeds. Both passes use the
    // pinned parser; default DOM typing retains signed/unsigned/floating kinds.
    auto value = Json::parse(bytes.begin(), bytes.end());
    return Result<JsonDocument>::success(
        JsonDocument(std::make_unique<const JsonDocument::Impl>(std::move(value))));
}

JsonCursor::JsonCursor(const void *value, std::string path)
    : value_(value), path_(std::move(path)) {}

std::string_view JsonCursor::path() const noexcept {
    return path_;
}

JsonKind JsonCursor::kind() const noexcept {
    switch (json_value(value_).type()) {
    case Json::value_t::null:
        return JsonKind::null;
    case Json::value_t::boolean:
        return JsonKind::boolean;
    case Json::value_t::number_integer:
        return JsonKind::signed_integer;
    case Json::value_t::number_unsigned:
        return JsonKind::unsigned_integer;
    case Json::value_t::number_float:
        return JsonKind::floating;
    case Json::value_t::string:
        return JsonKind::string;
    case Json::value_t::array:
        return JsonKind::array;
    case Json::value_t::object:
        return JsonKind::object;
    default:
        // Binary/discarded values have no path through JSON-text construction.
        std::terminate();
    }
}

std::size_t JsonCursor::size() const noexcept {
    const auto &value = json_value(value_);
    return value.is_structured() ? value.size() : 0;
}

Result<JsonCursor> JsonCursor::member(std::string_view name) const {
    const auto &value = json_value(value_);
    if (!value.is_object()) {
        return Result<JsonCursor>::failure(type_error(path_, "object"));
    }
    const auto found = value.find(std::string(name));
    if (found == value.end()) {
        return Result<JsonCursor>::failure({"kernel.json.missing_field", member_path(path_, name),
                                            std::string(name), "field is required"});
    }
    return Result<JsonCursor>::success(JsonCursor(&*found, member_path(path_, name)));
}

Result<JsonCursor> JsonCursor::element(std::size_t index) const {
    const auto &value = json_value(value_);
    if (!value.is_array()) {
        return Result<JsonCursor>::failure(type_error(path_, "array"));
    }
    const auto path = element_path(path_, index);
    if (index >= value.size()) {
        return Result<JsonCursor>::failure({"kernel.json.index_out_of_range", path,
                                            std::to_string(index),
                                            "array index is outside the document"});
    }
    return Result<JsonCursor>::success(JsonCursor(&value[index], path));
}

Result<std::vector<JsonMember>> JsonCursor::members() const {
    const auto &value = json_value(value_);
    if (!value.is_object()) {
        return Result<std::vector<JsonMember>>::failure(type_error(path_, "object"));
    }
    std::vector<JsonMember> result;
    result.reserve(value.size());
    for (const auto &[name, nested] : value.items()) {
        result.push_back({name, JsonCursor(&nested, member_path(path_, name))});
    }
    std::sort(result.begin(), result.end(), [](const JsonMember &lhs, const JsonMember &rhs) {
        return Utf8Less{}(lhs.name, rhs.name);
    });
    return Result<std::vector<JsonMember>>::success(std::move(result));
}

Result<std::string> read_string(const JsonCursor &cursor) {
    if (cursor.kind() != JsonKind::string) {
        return Result<std::string>::failure(type_error(cursor.path(), "string"));
    }
    return Result<std::string>::success(json_value(cursor.value_).get<std::string>());
}

Result<bool> read_bool(const JsonCursor &cursor) {
    if (cursor.kind() != JsonKind::boolean) {
        return Result<bool>::failure(type_error(cursor.path(), "boolean"));
    }
    return Result<bool>::success(json_value(cursor.value_).get<bool>());
}

Result<std::int64_t> read_int64(const JsonCursor &cursor) {
    const auto &value = json_value(cursor.value_);
    if (cursor.kind() == JsonKind::unsigned_integer) {
        const auto number = value.get<std::uint64_t>();
        if (number > static_cast<std::uint64_t>(std::numeric_limits<std::int64_t>::max())) {
            return Result<std::int64_t>::failure({"kernel.json.number_out_of_range",
                                                  std::string(cursor.path()),
                                                  {},
                                                  "integer exceeds signed int64"});
        }
        return Result<std::int64_t>::success(static_cast<std::int64_t>(number));
    }
    if (cursor.kind() != JsonKind::signed_integer) {
        return Result<std::int64_t>::failure(type_error(cursor.path(), "integer"));
    }
    return Result<std::int64_t>::success(value.get<std::int64_t>());
}

Result<std::uint64_t> read_uint64(const JsonCursor &cursor) {
    const auto &value = json_value(cursor.value_);
    if (cursor.kind() == JsonKind::unsigned_integer) {
        return Result<std::uint64_t>::success(value.get<std::uint64_t>());
    }
    if (cursor.kind() != JsonKind::signed_integer) {
        return Result<std::uint64_t>::failure(type_error(cursor.path(), "integer"));
    }
    const auto number = value.get<std::int64_t>();
    if (number < 0) {
        return Result<std::uint64_t>::failure({"kernel.json.number_out_of_range",
                                               std::string(cursor.path()),
                                               {},
                                               "negative integer cannot be read as uint64"});
    }
    return Result<std::uint64_t>::success(static_cast<std::uint64_t>(number));
}

Result<std::vector<std::string>> read_string_array(const JsonCursor &cursor) {
    if (cursor.kind() != JsonKind::array) {
        return Result<std::vector<std::string>>::failure(type_error(cursor.path(), "array"));
    }
    std::vector<std::string> result;
    result.reserve(cursor.size());
    for (std::size_t index = 0; index < cursor.size(); ++index) {
        auto text = read_string(cursor.element(index).value());
        if (!text) {
            return Result<std::vector<std::string>>::failure(text.error());
        }
        result.push_back(std::move(text).value());
    }
    return Result<std::vector<std::string>>::success(std::move(result));
}

std::vector<Diagnostic> exact_object(const JsonCursor &cursor,
                                     std::span<const std::string_view> required_fields,
                                     MissingFieldOrder missing_order) {
    auto members = cursor.members();
    if (!members) {
        return {members.error()};
    }
    std::set<std::string_view, Utf8Less> expected;
    std::vector<std::string_view> ordered_fields;
    for (const auto field : required_fields) {
        if (expected.insert(field).second) {
            ordered_fields.push_back(field);
        }
    }
    if (missing_order == MissingFieldOrder::unsigned_utf8) {
        std::sort(ordered_fields.begin(), ordered_fields.end(), Utf8Less{});
    }

    std::vector<Diagnostic> issues;
    for (const auto &member : members.value()) {
        if (!expected.contains(member.name)) {
            issues.push_back({"kernel.json.unexpected_field", std::string(member.value.path()),
                              member.name, "field is not allowed"});
        }
    }
    for (const auto field : ordered_fields) {
        auto member = cursor.member(field);
        if (!member) {
            issues.push_back(member.error());
        }
    }
    return issues;
}

} // namespace echelon_forge::kernel
