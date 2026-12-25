#pragma once

#include "echelon_forge/kernel/result.h"

#include <cstddef>
#include <cstdint>
#include <initializer_list>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace echelon_forge::kernel {

enum class JsonKind {
    null,
    boolean,
    signed_integer,
    unsigned_integer,
    floating,
    string,
    array,
    object,
};

// A last-wins reader is not part of this structural ingress contract.
enum class DuplicateKeyPolicy { reject };

struct ParseOptions {
    DuplicateKeyPolicy duplicate_keys = DuplicateKeyPolicy::reject;
    // Unset budgets do not impose a default input ceiling.
    std::optional<std::size_t> max_bytes;
    // Root value has depth zero; each object-member/array-element value adds one.
    // Empty root containers therefore fit a zero depth budget. Keys add no depth.
    std::optional<std::size_t> max_depth;
};

class JsonCursor;
struct JsonMember;

// Immutable ownership. Moving transfers the storage without invalidating source
// cursors; destroying or replacing that storage ends every borrow into it.
// A moved-from document may only be destroyed or assigned another document.
class JsonDocument {
  public:
    ~JsonDocument();
    JsonDocument(JsonDocument &&) noexcept;
    JsonDocument &operator=(JsonDocument &&) noexcept;
    JsonDocument(const JsonDocument &) = delete;
    JsonDocument &operator=(const JsonDocument &) = delete;

    [[nodiscard]] JsonCursor root() const &;
    JsonCursor root() const && = delete;

  private:
    struct Impl;
    explicit JsonDocument(std::unique_ptr<const Impl> impl) noexcept;
    std::unique_ptr<const Impl> impl_;

    friend Result<JsonDocument> parse_json(std::string_view bytes, ParseOptions options);
};

// A read-only synchronous borrow, never an owning/shared lifetime extension.
// Keep its document alive and unchanged for the entire use, including copies of
// cursors returned by members(). Paths use $.identifier and [index]; other names
// use JSON-quoted brackets, e.g. $["a.b"], preserving decoded names unambiguously.
class JsonCursor {
  public:
    [[nodiscard]] std::string_view path() const noexcept;
    [[nodiscard]] JsonKind kind() const noexcept;
    // Child count for arrays/objects; zero for scalar values (including strings).
    [[nodiscard]] std::size_t size() const noexcept;
    // name is valid UTF-8 encoding Unicode scalar values; empty and NUL are
    // permitted. Malformed byte strings violate this lookup precondition.
    [[nodiscard]] Result<JsonCursor> member(std::string_view name) const;
    [[nodiscard]] Result<JsonCursor> element(std::size_t index) const;
    [[nodiscard]] Result<std::vector<JsonMember>> members() const;

  private:
    JsonCursor(const void *value, std::string path);
    const void *value_;
    std::string path_;

    friend class JsonDocument;
    friend Result<std::string> read_string(const JsonCursor &cursor);
    friend Result<bool> read_bool(const JsonCursor &cursor);
    friend Result<std::int64_t> read_int64(const JsonCursor &cursor);
    friend Result<std::uint64_t> read_uint64(const JsonCursor &cursor);
};

struct JsonMember {
    std::string name;
    JsonCursor value;
};

// No default byte/depth budget, coercion, normalization, or domain number profile.
// Syntax/UTF-8 and decoded-name duplicates are checked before building the DOM.
[[nodiscard]] Result<JsonDocument> parse_json(std::string_view bytes, ParseOptions options = {});

[[nodiscard]] Result<std::string> read_string(const JsonCursor &cursor);
[[nodiscard]] Result<bool> read_bool(const JsonCursor &cursor);
// Accepts signed integers and representable unsigned integers, never floating
// values (including lexical 1.0/1e0/-0.0). Out-of-range unsigned values fail.
[[nodiscard]] Result<std::int64_t> read_int64(const JsonCursor &cursor);
// Exact nonnegative integer, including the full uint64 range. No coercion
// from floating values, strings, or booleans; lexical integer -0 is zero.
[[nodiscard]] Result<std::uint64_t> read_uint64(const JsonCursor &cursor);
[[nodiscard]] Result<std::vector<std::string>> read_string_array(const JsonCursor &cursor);

enum class MissingFieldOrder { unsigned_utf8, declared };

// Required names use the same valid-scalar-UTF-8 precondition as member(); empty
// and NUL are permitted. Extras always precede missing fields in unsigned UTF-8
// byte order. Missing fields use that order by default; declared preserves an
// owner's field order.
// A non-object produces one type issue. Repeated required names count once.
[[nodiscard]] std::vector<Diagnostic>
exact_object(const JsonCursor &cursor, std::span<const std::string_view> required_fields,
             MissingFieldOrder missing_order = MissingFieldOrder::unsigned_utf8);

[[nodiscard]] inline std::vector<Diagnostic>
exact_object(const JsonCursor &cursor, std::initializer_list<std::string_view> required_fields,
             MissingFieldOrder missing_order = MissingFieldOrder::unsigned_utf8) {
    return exact_object(
        cursor, std::span<const std::string_view>(required_fields.begin(), required_fields.size()),
        missing_order);
}

} // namespace echelon_forge::kernel
