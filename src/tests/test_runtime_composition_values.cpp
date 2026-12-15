#include "runtime/contracts/composition/value_primitives.h"
#include "runtime/contracts/platform_capability_contracts.h"

#include <doctest/doctest.h>

#include <algorithm>
#include <string>
#include <vector>

namespace {

namespace values = runtime::composition_detail;
namespace contracts = runtime::composition_contracts;

contracts::CompositionPluginDescriptor example_plugin() {
    contracts::CompositionPluginDescriptor plugin;
    plugin.plugin_id = "plugin.values";
    plugin.implementation_id = "implementation.values";
    plugin.plugin_version = "1.2.3";
    plugin.composition_contract_range = ">=1.0.0 <2.0.0";
    plugin.host_support = {"native.z", "native.a", "native.z"};
    plugin.determinism_class = "truth_affecting_deterministic";
    plugin.artifact = {"native_package", "package.identity", std::string(64U, 'a')};
    plugin.required_capabilities = {"cap.z", "cap.a", "cap.z"};
    plugin.conflicts = {"conflict.z", "conflict.a", "conflict.z"};
    plugin.canonical_configuration_json = R"({"a":1,"z":[2,1]})";
    return plugin;
}

} // namespace

TEST_SUITE("runtime_composition_values") {

    TEST_CASE("Runtime ASCII policy admits empty NUL and every byte through DEL") {
        CHECK(values::is_ascii(""));
        CHECK(values::is_ascii(std::string("a\0b", 3U)));
        std::string all_ascii;
        for (unsigned value = 0U; value < 128U; ++value) {
            all_ascii.push_back(static_cast<char>(value));
        }
        CHECK(values::is_ascii(all_ascii));
        for (unsigned value = 128U; value <= 255U; ++value) {
            INFO("high byte: ", value);
            CHECK_FALSE(values::is_ascii(std::string(1U, static_cast<char>(value))));
        }
        CHECK_FALSE(values::is_ascii("\xc3\xa9"));
    }

    TEST_CASE("Runtime SHA spelling is exactly sixty-four lowercase ASCII hex bytes") {
        const std::string valid =
            "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
        CHECK(values::is_sha256_hex(valid));
        CHECK(values::is_sha256_hex(std::string(64U, '0')));
        CHECK(values::is_sha256_hex(std::string(64U, 'f')));
        for (const std::size_t length : {0U, 1U, 63U, 65U, 128U}) {
            INFO("length: ", length);
            CHECK_FALSE(values::is_sha256_hex(std::string(length, 'a')));
        }
        for (const unsigned byte :
             {0U, 32U, 47U, 58U, 65U, 70U, 71U, 96U, 103U, 127U, 128U, 255U}) {
            auto malformed = valid;
            malformed[31] = static_cast<char>(byte);
            INFO("invalid byte: ", byte);
            CHECK_FALSE(values::is_sha256_hex(malformed));
            CHECK_FALSE(runtime::platform_capabilities::is_sha256_hex(malformed));
        }
        CHECK(runtime::platform_capabilities::is_sha256_hex(valid));
    }

    TEST_CASE(
        "Runtime sorting uses unsigned UTF8 order without admitting or deduplicating values") {
        std::vector<std::string> input = {"\xc3\xa9", "z", "\x80", "a", "z", ""};
        values::sort_strings(input);
        const std::vector<std::string> expected = {"", "a", "z", "z", "\x80", "\xc3\xa9"};
        CHECK(input == expected);
        values::sort_strings(input);
        CHECK(input == expected);

        std::vector<std::string> permutation = {"b", "a", "a"};
        std::sort(permutation.begin(), permutation.end());
        do {
            auto actual = permutation;
            values::sort_strings(actual);
            CHECK(actual == std::vector<std::string>{"a", "a", "b"});
        } while (std::next_permutation(permutation.begin(), permutation.end()));
    }

    TEST_CASE(
        "canonical plugin changes only three set-like fields and preserves duplicate evidence") {
        const auto original = example_plugin();
        auto expected = original;
        expected.host_support = {"native.a", "native.z", "native.z"};
        expected.required_capabilities = {"cap.a", "cap.z", "cap.z"};
        expected.conflicts = {"conflict.a", "conflict.z", "conflict.z"};
        const auto canonical = values::canonical_plugin(original);
        CHECK(canonical == expected);
        CHECK(original == example_plugin());
        CHECK(values::canonical_plugin(canonical) == expected);

        auto permuted = original;
        std::reverse(permuted.host_support.begin(), permuted.host_support.end());
        std::rotate(permuted.required_capabilities.begin(),
                    permuted.required_capabilities.begin() + 1,
                    permuted.required_capabilities.end());
        std::rotate(permuted.conflicts.begin(), permuted.conflicts.begin() + 2,
                    permuted.conflicts.end());
        CHECK(values::canonical_plugin(permuted) == canonical);
        CHECK(canonical.plugin_id == original.plugin_id);
        CHECK(canonical.implementation_id == original.implementation_id);
        CHECK(canonical.plugin_version == original.plugin_version);
        CHECK(canonical.composition_contract_range == original.composition_contract_range);
        CHECK(canonical.determinism_class == original.determinism_class);
        CHECK(canonical.artifact == original.artifact);
        CHECK(canonical.canonical_configuration_json == original.canonical_configuration_json);
    }

} // TEST_SUITE("runtime_composition_values")
