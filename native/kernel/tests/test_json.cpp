#include "echelon_forge/kernel/json.h"

#include <doctest/doctest.h>

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <limits>
#include <new>
#include <ostream>
#include <string>
#include <string_view>
#include <type_traits>
#include <utility>
#include <vector>

namespace kernel = echelon_forge::kernel;

namespace allocation_count {
// Bytes requested by this thread, for growth comparisons only. Kept out of line
// so optimizers cannot pair malloc/free with the replaced operators.
thread_local std::size_t requested = 0;

#if defined(_MSC_VER)
__declspec(noinline) void *allocate(std::size_t bytes) {
#else
[[gnu::noinline]] void *allocate(std::size_t bytes) {
#endif
    return std::malloc(bytes ? bytes : 1);
}
#if defined(_MSC_VER)
__declspec(noinline) void deallocate(void *pointer) noexcept {
#else
[[gnu::noinline]] void deallocate(void *pointer) noexcept {
#endif
    std::free(pointer);
}
} // namespace allocation_count

void *operator new(std::size_t bytes) {
    allocation_count::requested += bytes;
    if (void *pointer = allocation_count::allocate(bytes)) {
        return pointer;
    }
    throw std::bad_alloc{};
}
void operator delete(void *pointer) noexcept {
    allocation_count::deallocate(pointer);
}
void operator delete(void *pointer, std::size_t) noexcept {
    allocation_count::deallocate(pointer);
}

TEST_SUITE("kernel_json") {
    TEST_CASE("document owns input and cursors borrow immutable storage across moves") {
        static_assert(!std::is_copy_constructible_v<kernel::JsonDocument>);
        static_assert(!std::is_copy_assignable_v<kernel::JsonDocument>);
        static_assert(std::is_nothrow_move_constructible_v<kernel::JsonDocument>);
        static_assert(std::is_nothrow_move_assignable_v<kernel::JsonDocument>);
        static_assert(std::is_copy_constructible_v<kernel::JsonCursor>);

        std::string input = R"({"label":"owned","nested":{"enabled":true}})";
        auto parsed = kernel::parse_json(input);
        REQUIRE(parsed);
        input.assign("input no longer contains JSON");

        auto root = parsed.value().root();
        auto label = root.member("label");
        REQUIRE(label);
        const auto borrowed_label = label.value();
        auto document = std::move(parsed).value();
        const auto &immutable = document;
        CHECK(immutable.root().kind() == kernel::JsonKind::object);
        CHECK(kernel::read_string(borrowed_label).value() == "owned");

        auto destination_result = kernel::parse_json("null");
        REQUIRE(destination_result);
        auto destination = std::move(destination_result).value();
        destination = std::move(document);
        // Borrows into the transferred allocation remain live. No cursor into
        // destination's replaced allocation or a destroyed document is used.
        CHECK(kernel::read_string(borrowed_label).value() == "owned");
        CHECK(root.path() == "$");
        auto nested = destination.root().member("nested");
        REQUIRE(nested);
        auto enabled = nested.value().member("enabled");
        REQUIRE(enabled);
        CHECK(kernel::read_bool(enabled.value()).value());
        CHECK(enabled.value().path() == "$.nested.enabled");
    }

    TEST_CASE("checked traversal and typed reads keep the failing source path") {
        auto parsed = kernel::parse_json(
            R"({"rows":[{"name":"alpha","enabled":true},null],"count":3,"text":"true"})");
        REQUIRE(parsed);
        const auto root = parsed.value().root();
        CHECK(root.size() == 3);
        auto rows = root.member("rows");
        REQUIRE(rows);
        CHECK(rows.value().kind() == kernel::JsonKind::array);
        CHECK(rows.value().size() == 2);
        auto first = rows.value().element(0);
        REQUIRE(first);
        auto name = first.value().member("name");
        REQUIRE(name);
        CHECK(kernel::read_string(name.value()).value() == "alpha");
        CHECK(name.value().path() == "$.rows[0].name");
        CHECK(name.value().size() == 0);

        auto wrong_bool = kernel::read_bool(name.value());
        REQUIRE_FALSE(wrong_bool);
        CHECK(wrong_bool.error().code == "kernel.json.invalid_type");
        CHECK(wrong_bool.error().path == "$.rows[0].name");
        auto missing = first.value().member("missing");
        REQUIRE_FALSE(missing);
        CHECK(missing.error().code == "kernel.json.missing_field");
        CHECK(missing.error().path == "$.rows[0].missing");

        auto null = rows.value().element(1);
        REQUIRE(null);
        CHECK(null.value().kind() == kernel::JsonKind::null);
        CHECK(null.value().size() == 0);
        auto wrong_member = null.value().member("anything");
        REQUIRE_FALSE(wrong_member);
        CHECK(wrong_member.error().code == "kernel.json.invalid_type");
        CHECK(wrong_member.error().path == "$.rows[1]");
        auto wrong_members = rows.value().members();
        REQUIRE_FALSE(wrong_members);
        CHECK(wrong_members.error().path == "$.rows");
        auto wrong_element = root.element(0);
        REQUIRE_FALSE(wrong_element);
        CHECK(wrong_element.error().code == "kernel.json.invalid_type");
        CHECK(wrong_element.error().path == "$");
        auto out_of_range = rows.value().element(2);
        REQUIRE_FALSE(out_of_range);
        CHECK(out_of_range.error().code == "kernel.json.index_out_of_range");
        CHECK(out_of_range.error().path == "$.rows[2]");

        auto text = root.member("text");
        REQUIRE(text);
        CHECK_FALSE(kernel::read_bool(text.value()));
        CHECK_FALSE(kernel::read_int64(text.value()));
        auto count = root.member("count");
        REQUIRE(count);
        CHECK_FALSE(kernel::read_string(count.value()));
    }

    TEST_CASE("nonidentifier object names have unambiguous escaped paths") {
        auto parsed =
            kernel::parse_json(R"({"a.b":[{"x y":{"quote\"\\\n":false}}],"":null,"\u0000":0})");
        REQUIRE(parsed);
        const auto root = parsed.value().root();
        auto dotted = root.member("a.b");
        REQUIRE(dotted);
        const std::string dotted_path = "$[\"a.b\"]";
        CHECK(dotted.value().path() == dotted_path);
        auto row = dotted.value().element(0);
        REQUIRE(row);
        auto spaced = row.value().member("x y");
        REQUIRE(spaced);
        auto quoted = spaced.value().member("quote\"\\\n");
        REQUIRE(quoted);
        const std::string quoted_path = "$[\"a.b\"][0][\"x y\"][\"quote\\\"\\\\\\n\"]";
        CHECK(quoted.value().path() == quoted_path);
        auto wrong = kernel::read_string(quoted.value());
        REQUIRE_FALSE(wrong);
        CHECK(wrong.error().path == quoted.value().path());
        auto empty = root.member("");
        REQUIRE(empty);
        const std::string empty_path = "$[\"\"]";
        CHECK(empty.value().path() == empty_path);
        auto nul = root.member(std::string_view("\0", 1));
        REQUIRE(nul);
        const std::string nul_path = "$[\"\\u0000\"]";
        CHECK(nul.value().path() == nul_path);
    }

    TEST_CASE(
        "valid scalar lookup names retain missing-field diagnostics including empty and NUL") {
        const auto document = kernel::parse_json("{}");
        REQUIRE(document);
        const std::array<std::string_view, 4> names = {"", std::string_view("\0", 1),
                                                       "\xF0\x90\x80\x80", "\xF4\x8F\xBF\xBF"};
        const std::array<std::string, 4> paths = {
            R"($[""])", R"($["\u0000"])", "$[\"\xF0\x90\x80\x80\"]", "$[\"\xF4\x8F\xBF\xBF\"]"};
        const auto issues = kernel::exact_object(document.value().root(), names);
        REQUIRE(issues.size() == names.size());
        for (std::size_t index = 0; index < names.size(); ++index) {
            const auto missing = document.value().root().member(names[index]);
            REQUIRE_FALSE(missing);
            CHECK(missing.error().code == "kernel.json.missing_field");
            CHECK(missing.error().subject == names[index]);
            CHECK(missing.error().path == paths[index]);
            CHECK(issues[index] == missing.error());
        }
    }

    TEST_CASE("uint64 reader preserves the full unsigned range without coercion") {
        auto parsed = kernel::parse_json(
            R"([-0,0,1,9223372036854775808,18446744073709551615,-1,1.0,1e0,true,"1",18446744073709551616])");
        REQUIRE(parsed);
        const auto root = parsed.value().root();
        const std::array<std::uint64_t, 5> expected{0, 0, 1, 9223372036854775808ULL,
                                                    std::numeric_limits<std::uint64_t>::max()};
        for (std::size_t index = 0; index < expected.size(); ++index) {
            const auto value = kernel::read_uint64(root.element(index).value());
            REQUIRE(value);
            CHECK(value.value() == expected[index]);
        }
        for (std::size_t index = expected.size(); index < root.size(); ++index) {
            CAPTURE(index);
            const auto value = kernel::read_uint64(root.element(index).value());
            REQUIRE_FALSE(value);
            CHECK(value.error().path == "$[" + std::to_string(index) + "]");
            CHECK(value.error().code ==
                  (index == 5 ? "kernel.json.number_out_of_range" : "kernel.json.invalid_type"));
        }
    }

    TEST_CASE("number kinds preserve lexical floating spelling and integer signedness") {
        auto parsed = kernel::parse_json(
            R"([-0,0,-1,1,1.0,1e0,-0.0,-9223372036854775808,9223372036854775807,9223372036854775808,18446744073709551615])");
        REQUIRE(parsed);
        const auto root = parsed.value().root();
        const std::array kinds = {
            kernel::JsonKind::signed_integer,   kernel::JsonKind::unsigned_integer,
            kernel::JsonKind::signed_integer,   kernel::JsonKind::unsigned_integer,
            kernel::JsonKind::floating,         kernel::JsonKind::floating,
            kernel::JsonKind::floating,         kernel::JsonKind::signed_integer,
            kernel::JsonKind::unsigned_integer, kernel::JsonKind::unsigned_integer,
            kernel::JsonKind::unsigned_integer,
        };
        for (std::size_t index = 0; index < kinds.size(); ++index) {
            CAPTURE(index);
            auto item = root.element(index);
            REQUIRE(item);
            CHECK(item.value().kind() == kinds[index]);
            if (index >= 4 && index <= 6) {
                const auto integer = kernel::read_int64(item.value());
                REQUIRE_FALSE(integer);
                CHECK(integer.error().code == "kernel.json.invalid_type");
                CHECK(integer.error().path == "$[" + std::to_string(index) + "]");
            }
        }
        CHECK(kernel::read_int64(root.element(0).value()).value() == 0);
        CHECK(kernel::read_int64(root.element(1).value()).value() == 0);
        CHECK(kernel::read_int64(root.element(2).value()).value() == -1);
        CHECK(kernel::read_int64(root.element(3).value()).value() == 1);
        CHECK(kernel::read_int64(root.element(7).value()).value() ==
              std::numeric_limits<std::int64_t>::min());
        CHECK(kernel::read_int64(root.element(8).value()).value() ==
              std::numeric_limits<std::int64_t>::max());
        for (const std::size_t index : {9U, 10U}) {
            const auto integer = kernel::read_int64(root.element(index).value());
            REQUIRE_FALSE(integer);
            CHECK(integer.error().code == "kernel.json.number_out_of_range");
            CHECK(integer.error().path == "$[" + std::to_string(index) + "]");
        }
    }

    TEST_CASE("string arrays require every element and preserve values without normalization") {
        auto parsed = kernel::parse_json(
            R"({"valid":["", "repeat", "repeat", "e\u0301", "\u00e9", "\u0000"],"invalid":["ok",4,"later"]})");
        REQUIRE(parsed);
        auto valid = parsed.value().root().member("valid");
        REQUIRE(valid);
        auto strings = kernel::read_string_array(valid.value());
        REQUIRE(strings);
        const std::vector<std::string> expected = {"",          "repeat",   "repeat",
                                                   "e\xCC\x81", "\xC3\xA9", std::string(1, '\0')};
        CHECK(strings.value() == expected);
        auto invalid = parsed.value().root().member("invalid");
        REQUIRE(invalid);
        auto failure = kernel::read_string_array(invalid.value());
        REQUIRE_FALSE(failure);
        CHECK(failure.error().code == "kernel.json.invalid_type");
        CHECK(failure.error().path == "$.invalid[1]");
        CHECK_FALSE(kernel::read_string_array(parsed.value().root()));

        auto empty = kernel::parse_json("[]");
        REQUIRE(empty);
        auto empty_strings = kernel::read_string_array(empty.value().root());
        REQUIRE(empty_strings);
        CHECK(empty_strings.value().empty());
    }

    TEST_CASE("members and exact-object extras use unsigned UTF-8 byte order") {
        // UTF-8 byte ordering puts U+E000 before U+10000; no UTF-16/domain
        // canonical ordering or locale collation is imposed by this reader.
        auto parsed = kernel::parse_json(R"({"\ud800\udc00":4,"z":1,"\ue000":3,"\u0080":2})");
        REQUIRE(parsed);
        const auto root = parsed.value().root();
        auto members = root.members();
        REQUIRE(members);
        const std::vector<std::string> expected = {"z", "\xC2\x80", "\xEE\x80\x80",
                                                   "\xF0\x90\x80\x80"};
        REQUIRE(members.value().size() == expected.size());
        for (std::size_t index = 0; index < expected.size(); ++index) {
            CHECK(members.value()[index].name == expected[index]);
            CHECK(kernel::read_int64(members.value()[index].value).value() ==
                  static_cast<std::int64_t>(index + 1));
        }
        const auto issues = kernel::exact_object(root, {});
        REQUIRE(issues.size() == expected.size());
        for (std::size_t index = 0; index < expected.size(); ++index) {
            CHECK(issues[index].code == "kernel.json.unexpected_field");
            CHECK(issues[index].subject == expected[index]);
            CHECK(issues[index].path == members.value()[index].value.path());
        }

        auto empty = kernel::parse_json("{}");
        REQUIRE(empty);
        const auto missing = kernel::exact_object(
            empty.value().root(), {"\xF0\x90\x80\x80", "\xEE\x80\x80", "\xC2\x80", "z"});
        REQUIRE(missing.size() == expected.size());
        for (std::size_t index = 0; index < expected.size(); ++index) {
            CHECK(missing[index].code == "kernel.json.missing_field");
            CHECK(missing[index].subject == expected[index]);
        }
    }

    TEST_CASE("exact objects report extras before sorted or explicitly declared missing fields") {
        auto parsed = kernel::parse_json(R"({"obj":{"z":0,"present":0,"a":0},"not_object":[]})");
        REQUIRE(parsed);
        auto object = parsed.value().root().member("obj");
        REQUIRE(object);
        const std::array<std::string_view, 4> fields = {"missing_z", "present", "missing_a",
                                                        "missing_z"};
        auto issues = kernel::exact_object(object.value(), fields);
        REQUIRE(issues.size() == 4);
        CHECK(issues[0].code == "kernel.json.unexpected_field");
        CHECK(issues[0].path == "$.obj.a");
        CHECK(issues[1].code == "kernel.json.unexpected_field");
        CHECK(issues[1].path == "$.obj.z");
        CHECK(issues[2].code == "kernel.json.missing_field");
        CHECK(issues[2].path == "$.obj.missing_a");
        CHECK(issues[3].path == "$.obj.missing_z");

        issues = kernel::exact_object(object.value(), fields, kernel::MissingFieldOrder::declared);
        REQUIRE(issues.size() == 4);
        CHECK(issues[0].path == "$.obj.a");
        CHECK(issues[1].path == "$.obj.z");
        CHECK(issues[2].path == "$.obj.missing_z");
        CHECK(issues[3].path == "$.obj.missing_a");
        CHECK(kernel::exact_object(object.value(), {"present", "a", "z"}).empty());

        auto not_object = parsed.value().root().member("not_object");
        REQUIRE(not_object);
        issues = kernel::exact_object(not_object.value(), {"missing", "also_missing"});
        REQUIRE(issues.size() == 1);
        CHECK(issues.front().code == "kernel.json.invalid_type");
        CHECK(issues.front().path == "$.not_object");
    }

    TEST_CASE("decoded duplicate names fail at the actual nested or array member path") {
        struct DuplicateCase {
            std::string_view input;
            std::string_view path;
            std::string_view name;
        };
        const std::array cases = {
            DuplicateCase{R"({"a":1,"a":2})", "$.a", "a"},
            DuplicateCase{R"({"a":1,"\u0061":2})", "$.a", "a"},
            DuplicateCase{R"({"a.b":[{}, {"x y":0,"x\u0020y":1}]})", R"($["a.b"][1]["x y"])",
                          "x y"},
            DuplicateCase{R"([{},[false,{"outer":{"a":0,"\u0061":1}}]])", "$[1][1].outer.a", "a"},
            DuplicateCase{R"({"":"first","":"second"})", R"($[""])", ""},
            DuplicateCase{R"({"rows":[[],{"a":[],"a":{}}]})", "$.rows[1].a", "a"},
            DuplicateCase{R"({"text":"not a key", "obj":{"a":0,"\u0061":1}})", "$.obj.a", "a"},
            DuplicateCase{R"([{"quote\"\\\n":0,"quote\u0022\u005c\u000a":1}])",
                          R"($[0]["quote\"\\\n"])", "quote\"\\\n"},
            DuplicateCase{R"({"\u0000":0,"\u0000":1})", R"($["\u0000"])",
                          std::string_view("\0", 1)},
            DuplicateCase{R"({"\ud800\udc00":0,"\uD800\uDC00":1})",
                          std::string_view("$[\"\xF0\x90\x80\x80\"]"),
                          std::string_view("\xF0\x90\x80\x80")},
        };
        for (const auto &fixture : cases) {
            CAPTURE(fixture.input);
            auto parsed = kernel::parse_json(fixture.input);
            REQUIRE_FALSE(parsed);
            CHECK(parsed.error().code == "kernel.json.duplicate_key");
            CHECK(parsed.error().path == fixture.path);
            CHECK(parsed.error().subject == fixture.name);
        }
        // Closed values, nested or empty, must not leave their slot in the path.
        auto after_siblings = kernel::parse_json(
            R"({"a":[1,{"b":[[],{}]},[2]],"c":{"d":[{},[[3]],{"e":{"f":0},"g":1,"g":2}]}})");
        REQUIRE_FALSE(after_siblings);
        CHECK(after_siblings.error().path == "$.c.d[2].g");
        auto sibling_keys = kernel::parse_json(R"([{"a":1},{"a":2,"A":3},["a","a"]])");
        CHECK(sibling_keys);
        auto distinct_unicode = kernel::parse_json(R"({"e\u0301":1,"\u00e9":2})");
        CHECK(distinct_unicode);
    }

    TEST_CASE("strict syntax Unicode and malformed surrogates are parser errors") {
        const std::vector<std::string> malformed = {
            "",
            " ",
            "{",
            "[1,]",
            "{\"a\":1,}",
            "true false",
            "// comment\n1",
            "01",
            "NaN",
            "Infinity",
            "1e400",
            R"("\x20")",
            R"("\uD800")",
            R"("\uDC00")",
            R"("\uD800\u0041")",
            R"("\uD800\uD800")",
            R"({"\uDC00":0})",
            std::string("\"\xC0\xAF\""),
            std::string("\"\xED\xA0\x80\""),
            std::string("{\"\x80\":0}"),
            std::string("\"\xF4\x90\x80\x80\""),
            std::string("\"\xE2\x82\""),
            std::string("\"raw\ncontrol\""),
        };
        for (const auto &input : malformed) {
            CAPTURE(input);
            auto parsed = kernel::parse_json(input);
            REQUIRE_FALSE(parsed);
            CHECK(parsed.error().code == "kernel.json.invalid_json");
            CHECK_FALSE(parsed.error().path.empty());
            CHECK_FALSE(parsed.error().detail.empty());
        }
        auto valid = kernel::parse_json(R"("\uD800\uDC00")");
        REQUIRE(valid);
        CHECK(kernel::read_string(valid.value().root()).value() == "\xF0\x90\x80\x80");

        auto nested = kernel::parse_json(R"({"items":[{}, {"text":"\uD800"}]})");
        REQUIRE_FALSE(nested);
        CHECK(nested.error().path == "$.items[1].text");
    }

    TEST_CASE("raw NUL never turns an explicit-length input into an accepted prefix") {
        std::string text = "{}";
        text.push_back('\0');
        text += R"({"trailing":true})";
        auto parsed = kernel::parse_json(std::string_view(text.data(), text.size()));
        REQUIRE_FALSE(parsed);
        CHECK(parsed.error().code == "kernel.json.invalid_json");
        text = "null";
        text.push_back('\0');
        CHECK_FALSE(kernel::parse_json(text));
        auto escaped = kernel::parse_json(R"("\u0000")");
        REQUIRE(escaped);
        CHECK(kernel::read_string(escaped.value().root()).value() == std::string(1, '\0'));
    }

    TEST_CASE("optional byte budgets count complete UTF-8 input and never truncate") {
        const std::string input = " {\"text\":\"\xC3\xA9\"} \n";
        kernel::ParseOptions options;
        CHECK_FALSE(options.max_bytes.has_value());
        CHECK_FALSE(options.max_depth.has_value());
        CHECK(options.duplicate_keys == kernel::DuplicateKeyPolicy::reject);
        options.max_bytes = input.size();
        CHECK(kernel::parse_json(input, options));
        options.max_bytes = input.size() - 1;
        auto failure = kernel::parse_json(input, options);
        REQUIRE_FALSE(failure);
        CHECK(failure.error().code == "kernel.json.limit_exceeded");
        CHECK(failure.error().path == "$");
        CHECK(failure.error().subject == "max_bytes");
        options.max_bytes = 0;
        CHECK_FALSE(kernel::parse_json("0", options));
        options.max_bytes = 1;
        CHECK(kernel::parse_json("0", options));

        options.max_bytes = 2;
        auto prefix = kernel::parse_json("{} trailing data", options);
        REQUIRE_FALSE(prefix);
        CHECK(prefix.error().code == "kernel.json.limit_exceeded");
        options.max_bytes.reset();
        prefix = kernel::parse_json("{} trailing data", options);
        REQUIRE_FALSE(prefix);
        CHECK(prefix.error().code == "kernel.json.invalid_json");
    }

    TEST_CASE("optional depth budgets use root zero and check every scalar and container") {
        kernel::ParseOptions options;
        options.max_depth = 0;
        for (const auto input : {"null", "true", "1", R"("text")", "{}", "[]"}) {
            CAPTURE(input);
            CHECK(kernel::parse_json(input, options));
        }
        for (const auto input : {"[0]", "[[]]", R"({"a":0})", R"({"a":{}})"}) {
            CAPTURE(input);
            auto parsed = kernel::parse_json(input, options);
            REQUIRE_FALSE(parsed);
            CHECK(parsed.error().code == "kernel.json.limit_exceeded");
            CHECK(parsed.error().subject == "max_depth");
        }
        options.max_depth = 2;
        CHECK(kernel::parse_json(R"({"items":[0]})", options));
        CHECK(kernel::parse_json(R"({"items":[{}]})", options));
        auto too_deep = kernel::parse_json(R"({"items":[{"child":0}]})", options);
        REQUIRE_FALSE(too_deep);
        CHECK(too_deep.error().path == "$.items[0].child");
        options.max_depth = 3;
        CHECK(kernel::parse_json(R"({"items":[{"child":0}]})", options));

        std::string deep(65, '[');
        deep += '0';
        deep.append(65, ']');
        // The projection owner's configuration-depth rule is not imposed here.
        CHECK(kernel::parse_json(deep));
        options.max_depth = 65;
        CHECK(kernel::parse_json(deep, options));
        options.max_depth = 64;
        auto failure = kernel::parse_json(deep, options);
        REQUIRE_FALSE(failure);
        CHECK(failure.error().code == "kernel.json.limit_exceeded");
        std::string expected_path = "$";
        for (std::size_t index = 0; index < 65; ++index) {
            expected_path += "[0]";
        }
        CHECK(failure.error().path == expected_path);
    }

    TEST_CASE("parse bookkeeping grows with input size rather than with nesting depth") {
        // Doubling the depth doubles the text. Retaining a path per open value
        // would instead quadruple the bytes requested.
        const auto requested = [](std::string_view open, std::string_view close,
                                  std::size_t depth) {
            std::string text;
            for (std::size_t index = 0; index < depth; ++index) {
                text += open;
            }
            text += '0';
            for (std::size_t index = 0; index < depth; ++index) {
                text += close;
            }
            const auto before = allocation_count::requested;
            const bool parsed = kernel::parse_json(text).ok();
            const auto bytes = allocation_count::requested - before;
            REQUIRE(parsed);
            return bytes;
        };
        for (const auto &[open, close] : {std::pair{"[", "]"}, std::pair{R"({"key":)", "}"}}) {
            CAPTURE(std::string(open));
            const auto single = requested(open, close, 2'000);
            CHECK(single > 0);
            CHECK(requested(open, close, 4'000) < 3 * single);
        }
    }
}
