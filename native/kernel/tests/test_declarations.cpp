#include "echelon_forge/kernel/declarations.h"
#include "echelon_forge/kernel/text.h"

#include <doctest/doctest.h>

#include <algorithm>
#include <array>
#include <cstddef>
#include <limits>
#include <new>
#include <optional>
#include <span>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

namespace allocation_fault {
// Reuse the core test executable's one-shot allocator from test_lifecycle.cpp.
extern thread_local bool fail_next;
extern thread_local std::size_t skip_before_failure;
} // namespace allocation_fault

namespace {

namespace kernel = echelon_forge::kernel;
using kernel::ContentPin;
using kernel::DeclarationKey;
using kernel::DeclarationRecord;
using kernel::ExplicitReference;
using kernel::RequiredSlots;

DeclarationKey key(std::string id, std::optional<std::string> version = std::nullopt,
                   std::string namespace_name = "assets") {
    return {std::move(namespace_name), std::move(id), std::move(version)};
}

DeclarationRecord record(DeclarationKey identity, std::string kind = "texture",
                         std::size_t token = 0, std::optional<ContentPin> pin = std::nullopt) {
    return {std::move(identity), std::move(kind), "owner/source", std::move(pin), token};
}

ExplicitReference reference(DeclarationKey consumer, std::string slot, DeclarationKey target,
                            std::string kind = "texture",
                            std::optional<ContentPin> pin = std::nullopt) {
    return {std::move(consumer), std::move(slot), std::move(target), std::move(kind),
            std::move(pin)};
}

kernel::FrozenDeclarations snapshot(std::span<const DeclarationRecord> records) {
    kernel::DeclarationIndex index;
    for (const auto &entry : records) {
        REQUIRE(index.register_raw(entry).ok());
    }
    auto frozen = index.freeze();
    REQUIRE(frozen.ok());
    return std::move(frozen).value();
}

std::vector<std::string> issue_codes(const kernel::BindingReport &report) {
    std::vector<std::string> codes;
    for (const auto &issue : report.issues) {
        codes.push_back(issue.diagnostic.code);
    }
    return codes;
}

TEST_SUITE("kernel declarations") {

    TEST_CASE("registration copies metadata in insertion order and closes on freeze") {
        kernel::DeclarationIndex index;
        const auto original = record(key("zebra"), "texture", 91, ContentPin{"raw", "digest"});
        auto input = original;
        REQUIRE(index.register_raw(input).ok());
        input.key.local_id = "mutated";
        input.kind = "mesh";
        input.owner_ref = "changed/source";
        input.content_pin->digest = "changed";
        input.payload_index = 1;
        const auto second =
            record(key("alpha", "opaque-version"), "mesh", std::numeric_limits<std::size_t>::max());
        REQUIRE(index.register_raw(second).ok());
        REQUIRE(index.records().size() == 2);
        CHECK(index.records()[0] == original);
        CHECK(index.records()[1] == second);
        CHECK(index.find(input.key) == nullptr);

        auto frozen_result = index.freeze();
        REQUIRE(frozen_result.ok());
        auto frozen = std::move(frozen_result).value();
        CHECK(index.frozen());
        REQUIRE(frozen.records().size() == 2);
        CHECK(frozen.records()[0] == original);
        CHECK(frozen.records()[1] == second);
        REQUIRE(frozen.find(original.key) != nullptr);
        CHECK(*frozen.find(original.key) == original);
        CHECK(frozen.find(key("missing")) == nullptr);

        auto repeated = index.freeze();
        REQUIRE(repeated.ok());
        CHECK(repeated.value().records().data() != frozen.records().data());
        auto detached = frozen;
        REQUIRE(detached.find(second.key) != nullptr);
        CHECK(detached.find(second.key) != frozen.find(second.key));
        CHECK(*detached.find(second.key) == second);

        const auto denied = index.register_raw(record(key("third")));
        CHECK_FALSE(denied.ok());
        CHECK(denied.error().code == "kernel.declaration.frozen");
        CHECK(index.records().size() == 2);
        CHECK(frozen.records()[0] == original);
    }

    TEST_CASE("registration is unchanged when any one of its allocations fails") {
        kernel::DeclarationIndex original;
        for (const auto *id : {"a", "b", "c"}) {
            REQUIRE(original.register_raw(record(key(id))).ok());
        }
        // Long enough to own heap storage wherever a small string would not.
        const auto added = record(key(std::string(64, 'd')));
        std::size_t failures = 0;
        for (bool registered = false; !registered; ++failures) {
            REQUIRE(failures < 64);
            auto index = original;
            bool caught = false;
            allocation_fault::skip_before_failure = failures;
            allocation_fault::fail_next = true;
            try {
                registered = index.register_raw(added).ok();
            } catch (const std::bad_alloc &) {
                caught = true;
            }
            allocation_fault::fail_next = false;
            allocation_fault::skip_before_failure = 0;
            CAPTURE(failures);
            CHECK(caught == !registered);
            CHECK(index.records().size() == (registered ? 4 : 3));
            CHECK((index.find(added.key) != nullptr) == registered);
        }
        CHECK(failures > 1);
    }

    TEST_CASE("equal keys are duplicate even across kind owner pin and payload") {
        kernel::DeclarationIndex index;
        const auto original = record(key("item", "1"), "texture", 30, ContentPin{"raw", "a"});
        REQUIRE(index.register_raw(original).ok());
        const auto equal = index.register_raw(original);
        REQUIRE_FALSE(equal.ok());
        CHECK(equal.error().code == "kernel.declaration.duplicate");

        auto changed = original;
        changed.kind = "mesh";
        changed.owner_ref = "another/source";
        changed.content_pin = ContentPin{"canonical", "b"};
        changed.payload_index = 500;
        const auto conflict = index.register_raw(changed);
        REQUIRE_FALSE(conflict.ok());
        CHECK(conflict.error().code == "kernel.declaration.duplicate");
        CHECK(conflict.error().path == "$.declaration.key");
        CHECK(conflict.error().detail.find(original.owner_ref) != std::string::npos);
        CHECK(conflict.error().detail.find(changed.owner_ref) != std::string::npos);
        REQUIRE(index.records().size() == 1);
        CHECK(index.records().front() == original);

        REQUIRE(index.register_raw(record(key("item"), "mesh", 10)).ok());
        REQUIRE(index.register_raw(record(key("item", "2"), "mesh", 20)).ok());
        REQUIRE(index.register_raw(record(key("item", "1", "other"), "mesh", 40)).ok());
        CHECK(index.records().size() == 4);
        CHECK(index.find(key("item"))->payload_index == 10);
        CHECK(index.find(key("item", "2"))->payload_index == 20);
        CHECK(index.find(key("item", "1", "other"))->payload_index == 40);
    }

    TEST_CASE("UTF8 names retain exact spelling without normalization or domain grammar") {
        const std::vector<std::string> valid_names{"A / path:@",
                                                   " ",
                                                   "\x7f",
                                                   "\xc2\x80",
                                                   "\xdf\xbf",
                                                   "\xe0\xa0\x80",
                                                   "\xed\x9f\xbf",
                                                   "\xee\x80\x80",
                                                   "\xef\xbf\xbf",
                                                   "\xf0\x90\x80\x80",
                                                   "\xf4\x8f\xbf\xbf",
                                                   "\xc3\xa9",
                                                   "e\xcc\x81"};
        for (const auto &name : valid_names) {
            CAPTURE(name);
            CHECK(kernel::valid_utf8_name(name));
            kernel::DeclarationIndex index;
            CHECK(index.register_raw(record({name, name, name})).ok());
        }

        // Distinct byte spellings stay distinct, including canonically equivalent
        // Unicode strings and case/path spellings interpreted only by an owner.
        kernel::DeclarationIndex exact;
        REQUIRE(exact.register_raw(record(key("\xc3\xa9"))).ok());
        REQUIRE(exact.register_raw(record(key("e\xcc\x81"))).ok());
        REQUIRE(exact.register_raw(record(key("A/../B"))).ok());
        REQUIRE(exact.register_raw(record(key("b"))).ok());
        CHECK(exact.records().size() == 4);

        const std::vector<std::string> invalid_names{"",
                                                     std::string("a\0b", 3),
                                                     "\x80",
                                                     "\xc0\xaf",
                                                     "\xc1\xbf",
                                                     "\xc2",
                                                     "\xc2 ",
                                                     "\xe0\x80\x80",
                                                     "\xed\xa0\x80",
                                                     "\xe2\x82",
                                                     "\xf0\x80\x80\x80",
                                                     "\xf4\x90\x80\x80",
                                                     "\xf5\x80\x80\x80",
                                                     "\xff",
                                                     "\xfe",
                                                     "a\xe2\x28\xa1"};
        for (const auto &name : invalid_names) {
            CAPTURE(name);
            CHECK_FALSE(kernel::valid_utf8_name(name));
            const std::array<DeclarationKey, 3> invalid_keys{
                DeclarationKey{name, "item", std::nullopt},
                DeclarationKey{"assets", name, std::nullopt},
                DeclarationKey{"assets", "item", name}};
            const std::array<std::string, 3> paths{"$.declaration.key.namespace_name",
                                                   "$.declaration.key.local_id",
                                                   "$.declaration.key.exact_version"};
            for (std::size_t field = 0; field < invalid_keys.size(); ++field) {
                kernel::DeclarationIndex index;
                const auto rejected = index.register_raw(record(invalid_keys[field]));
                REQUIRE_FALSE(rejected.ok());
                CHECK(rejected.error().code == "kernel.declaration.invalid_key");
                CHECK(rejected.error().path == paths[field]);
                CHECK(index.records().empty());
            }
        }
    }

    TEST_CASE("structural copies isolate builder state and frozen snapshots") {
        static_assert(std::is_nothrow_move_constructible_v<kernel::DeclarationIndex>);
        static_assert(std::is_nothrow_move_assignable_v<kernel::DeclarationIndex>);
        static_assert(std::is_nothrow_move_constructible_v<kernel::FrozenDeclarations>);
        static_assert(std::is_nothrow_move_assignable_v<kernel::FrozenDeclarations>);
        kernel::DeclarationIndex original;
        REQUIRE(original.register_raw(record(key("first"), "texture", 12)).ok());
        auto staged = original;
        REQUIRE(staged.register_raw(record(key("second"), "texture", 13)).ok());
        REQUIRE(staged.freeze().ok());
        CHECK(staged.frozen());
        CHECK_FALSE(original.frozen());
        REQUIRE(original.records().size() == 1);
        CHECK(original.find(key("second")) == nullptr);
        REQUIRE(original.register_raw(record(key("third"), "texture", 14)).ok());
        auto original_snapshot = original.freeze();
        REQUIRE(original_snapshot.ok());
        CHECK(original_snapshot.value().find(key("second")) == nullptr);
        CHECK(staged.find(key("third")) == nullptr);

        kernel::DeclarationIndex assigned;
        REQUIRE(assigned.register_raw(record(key("discarded"))).ok());
        assigned = staged;
        CHECK(assigned.frozen());
        CHECK(assigned.find(key("discarded")) == nullptr);
        REQUIRE(assigned.find(key("second")) != nullptr);
        CHECK(assigned.find(key("second"))->payload_index == 13);
        const auto &assigned_alias = assigned;
        assigned = assigned_alias;
        CHECK(assigned.records().size() == 2);

        auto assigned_snapshot = assigned.freeze();
        REQUIRE(assigned_snapshot.ok());
        auto frozen = std::move(assigned_snapshot).value();
        frozen = original_snapshot.value();
        REQUIRE(frozen.records().size() == 2);
        CHECK(frozen.find(key("second")) == nullptr);
        REQUIRE(frozen.find(key("third")) != nullptr);
        CHECK(frozen.find(key("third"))->payload_index == 14);
        const auto &frozen_alias = frozen;
        frozen = frozen_alias;
        CHECK(frozen.records().size() == 2);
    }

    TEST_CASE("raw registration allows forward refs while immediate registration is atomic") {
        const auto consumer = record(key("scene"), "scene", 100);
        const auto target = record(key("texture"), "texture", 200);
        const std::array refs{reference(consumer.key, "albedo", target.key)};
        const std::array slots{RequiredSlots{consumer.key, {"albedo"}}};

        kernel::DeclarationIndex immediate;
        const auto missing = immediate.register_bound(consumer, refs, std::span{slots});
        REQUIRE_FALSE(missing.ok());
        CHECK(missing.error().code == "kernel.binding.missing_reference");
        CHECK(immediate.records().empty());
        CHECK(immediate.find(consumer.key) == nullptr);
        CHECK_FALSE(immediate.frozen());
        REQUIRE(immediate.register_raw(target).ok());
        REQUIRE(immediate.register_bound(consumer, refs, std::span{slots}).ok());
        REQUIRE(immediate.records().size() == 2);
        CHECK(immediate.records()[0].key == target.key);
        CHECK(immediate.records()[1].key == consumer.key);

        auto dangling = refs;
        dangling[0].target = key("never-declared");
        const auto duplicate = immediate.register_bound(consumer, dangling);
        REQUIRE_FALSE(duplicate.ok());
        CHECK(duplicate.error().code == "kernel.declaration.duplicate");
        CHECK(immediate.records().size() == 2);

        kernel::DeclarationIndex raw;
        REQUIRE(raw.register_raw(consumer).ok());
        REQUIRE(raw.register_raw(target).ok());
        auto frozen = raw.freeze();
        REQUIRE(frozen.ok());
        const auto bound = kernel::bind_explicit(frozen.value(), refs, std::span{slots});
        REQUIRE(bound.valid());
        REQUIRE(bound.bindings->references().size() == 1);
        CHECK(bound.bindings->references()[0].target.payload_index == 200);
        CHECK(bound.bindings->references()[0].source_ordinal == 0);
    }

    TEST_CASE("immediate self and foreign consumers fail before append") {
        const auto pending = record(key("pending"), "texture", 7);
        kernel::DeclarationIndex index;
        const std::array self{reference(pending.key, "self", pending.key)};
        const auto self_result = index.register_bound(pending, self);
        REQUIRE_FALSE(self_result.ok());
        CHECK(self_result.error().code == "kernel.binding.missing_reference");
        CHECK(index.records().empty());

        const auto target = record(key("target"));
        REQUIRE(index.register_raw(target).ok());
        const std::array foreign{reference(target.key, "ref", target.key)};
        const auto wrong_consumer = index.register_bound(pending, foreign);
        REQUIRE_FALSE(wrong_consumer.ok());
        CHECK(wrong_consumer.error().code == "kernel.binding.consumer_mismatch");
        CHECK(index.find(pending.key) == nullptr);
        const std::array foreign_slots{RequiredSlots{target.key, {}}};
        const auto wrong_slots = index.register_bound(pending, {}, std::span{foreign_slots});
        REQUIRE_FALSE(wrong_slots.ok());
        CHECK(wrong_slots.error().code == "kernel.binding.consumer_mismatch");
        CHECK(index.records().size() == 1);

        // The full-index batch lane, in contrast, can bind an explicit self ref.
        REQUIRE(index.register_raw(pending).ok());
        auto frozen = index.freeze();
        REQUIRE(frozen.ok());
        CHECK(kernel::bind_explicit(frozen.value(), self).valid());
    }

    TEST_CASE("exact address kind version and pin precedence is deterministic") {
        const auto consumer = record(key("consumer"), "scene", 10);
        const std::vector<DeclarationRecord> entries{
            consumer,
            record(key("mixed", "1"), "mesh", 11, ContentPin{"raw", "one"}),
            record(key("mixed", "2"), "texture", 12, ContentPin{"raw", "two"}),
            record(key("only-other-kind", "2"), "mesh", 13),
            record(key("versioned-only", "1"), "texture", 14),
            record(key("unversioned-only"), "texture", 15),
            record(key("not-pinned"), "texture", 16),
            record(key("pinned"), "texture", 17, ContentPin{"raw", "same"}),
            record(key("versioned-only", "1", "elsewhere"), "texture", 18)};
        auto frozen = snapshot(entries);
        struct Case {
            DeclarationKey target;
            std::optional<ContentPin> pin;
            std::string expected_code;
        };
        const std::vector<Case> cases{
            {key("missing"), ContentPin{"raw", "wanted"}, "kernel.binding.missing_reference"},
            {key("versioned-only", "1", "other"), std::nullopt, "kernel.binding.missing_reference"},
            {key("mixed", "1"), ContentPin{"raw", "wanted"}, "kernel.binding.kind_mismatch"},
            {key("only-other-kind", "1"), std::nullopt, "kernel.binding.kind_mismatch"},
            {key("mixed", "3"), ContentPin{"raw", "wanted"}, "kernel.binding.version_mismatch"},
            {key("versioned-only"), std::nullopt, "kernel.binding.version_mismatch"},
            {key("unversioned-only", "1"), std::nullopt, "kernel.binding.version_mismatch"},
            {key("not-pinned"), ContentPin{"raw", "wanted"}, "kernel.binding.content_unavailable"},
            {key("pinned"), ContentPin{"different-profile", "same"},
             "kernel.binding.content_mismatch"},
            {key("pinned"), ContentPin{"raw", "different-digest"},
             "kernel.binding.content_mismatch"},
            {key("pinned"), ContentPin{"raw", "same"}, ""},
            {key("not-pinned"), std::nullopt, ""},
            {key("mixed", "2"), std::nullopt, ""},
            {key("unversioned-only"), std::nullopt, ""}};
        for (const auto &test : cases) {
            CAPTURE(test.target.local_id);
            CAPTURE(test.expected_code);
            const std::array refs{
                reference(consumer.key, "slot", test.target, "texture", test.pin)};
            const auto report = kernel::bind_explicit(frozen, refs);
            if (test.expected_code.empty()) {
                REQUIRE(report.valid());
                REQUIRE(report.bindings->find(consumer.key, "slot") != nullptr);
                CHECK(report.bindings->find(consumer.key, "slot")->target.key == test.target);
            } else {
                CHECK_FALSE(report.valid());
                CHECK_FALSE(report.bindings.has_value());
                REQUIRE(report.issues.size() == 1);
                CHECK(report.issues[0].diagnostic.code == test.expected_code);
                CHECK(report.issues[0].consumer == consumer.key);
                CHECK(report.issues[0].slot == "slot");
                CHECK(report.issues[0].target == test.target);
                CHECK(report.issues[0].source_ordinal == 0);
                CHECK(report.issues[0].source == kernel::BindingSource::reference);
            }
        }
    }

    TEST_CASE("successful bindings own metadata retain request order and permit repeated targets") {
        const auto consumer = record(key("consumer"), "scene", 20);
        const auto target = record(key("target"), "texture", 21, ContentPin{"raw", "digest"});
        const std::array entries{consumer, target};
        auto frozen = snapshot(entries);
        std::vector refs{reference(consumer.key, "second", target.key),
                         reference(consumer.key, "first", target.key)};
        const std::array slots{RequiredSlots{consumer.key, {"first", "second"}}};
        auto report = kernel::bind_explicit(frozen, refs, std::span{slots});
        REQUIRE(report.valid());
        REQUIRE(report.bindings->references().size() == 2);
        CHECK(report.bindings->references()[0].slot == "second");
        CHECK(report.bindings->references()[1].slot == "first");
        CHECK(report.bindings->references()[0].source_ordinal == 0);
        CHECK(report.bindings->references()[1].source_ordinal == 1);
        CHECK(report.bindings->references()[0].target == target);
        CHECK(report.bindings->references()[1].target == target);
        CHECK(&report.bindings->references()[0].target != frozen.find(target.key));
        refs.clear();
        frozen = snapshot(std::array{record(key("replacement"))});
        const auto *bound = report.bindings->find(consumer.key, "first");
        REQUIRE(bound != nullptr);
        CHECK(bound->target == target);
        CHECK(report.bindings->find(consumer.key, "missing") == nullptr);
        CHECK(report.bindings->find(key("another-consumer"), "first") == nullptr);
    }

    TEST_CASE("failed binding snapshot assignment preserves unique slots and detached metadata") {
        static_assert(std::is_nothrow_move_assignable_v<kernel::FrozenBindings>);
        const auto consumer = record(key("c", std::nullopt, "n"), "scene");
        const auto target = record(key("t", std::nullopt, "n"));
        const auto long_target = record(key("t", std::nullopt, std::string(4096, 'n')));
        const auto declarations = snapshot(std::array{consumer, target, long_target});
        auto destination = kernel::bind_explicit(
            declarations, std::array{reference(consumer.key, "a", target.key),
                                     reference(consumer.key, "b", target.key)});
        const auto source = kernel::bind_explicit(
            declarations, std::array{reference(consumer.key, "b", long_target.key),
                                     reference(consumer.key, "a", long_target.key)});
        REQUIRE(destination.valid());
        REQUIRE(source.valid());
        const auto saved = *destination.bindings;
        bool assign_report = false;
        SUBCASE("snapshot assignment") {}
        SUBCASE("engaged report assignment") {
            assign_report = true;
        }
        bool caught = false;
        try {
            allocation_fault::fail_next = true;
            if (assign_report) {
                destination = source;
            } else {
                *destination.bindings = *source.bindings;
            }
            allocation_fault::fail_next = false;
        } catch (const std::bad_alloc &) {
            allocation_fault::fail_next = false;
            caught = true;
        } catch (...) {
            allocation_fault::fail_next = false;
            throw;
        }
        REQUIRE(caught);
        REQUIRE(destination.valid());
        REQUIRE(destination.bindings->references().size() == saved.references().size());
        for (std::size_t i = 0; i < saved.references().size(); ++i) {
            const auto &actual = destination.bindings->references()[i];
            const auto &expected = saved.references()[i];
            CHECK(actual.consumer == expected.consumer);
            CHECK(actual.slot == expected.slot);
            CHECK(actual.target == expected.target);
            CHECK(actual.source_ordinal == expected.source_ordinal);
        }
        REQUIRE(destination.bindings->find(consumer.key, "a") != nullptr);
        REQUIRE(destination.bindings->find(consumer.key, "b") != nullptr);
        CHECK(destination.bindings->find(consumer.key, "a")->source_ordinal == 0);
        CHECK(destination.bindings->find(consumer.key, "b")->source_ordinal == 1);

        *destination.bindings = *source.bindings;
        CHECK(destination.bindings->references()[0].slot == "b");
        CHECK(destination.bindings->references()[1].slot == "a");
        CHECK(destination.bindings->references()[0].target == long_target);
        const auto &alias = *destination.bindings;
        *destination.bindings = alias;
        CHECK(destination.bindings->find(consumer.key, "a")->source_ordinal == 1);
    }

    TEST_CASE("issues follow original request ordinals and suppress every usable binding") {
        const auto consumer = record(key("consumer"), "scene");
        const auto target = record(key("target"));
        const auto wrong_kind = record(key("wrong-kind"), "mesh");
        const std::array entries{consumer, target, wrong_kind};
        const auto frozen = snapshot(entries);
        const std::vector refs{reference(consumer.key, "valid", target.key),
                               reference(consumer.key, "missing", key("missing")),
                               reference(key("unknown-consumer"), "also-valid-target", target.key),
                               reference(consumer.key, "wrong-kind", wrong_kind.key),
                               reference(consumer.key, "last-valid", target.key)};
        const auto report = kernel::bind_explicit(frozen, refs);
        CHECK_FALSE(report.valid());
        CHECK_FALSE(report.bindings.has_value());
        CHECK(issue_codes(report) == std::vector<std::string>{"kernel.binding.missing_reference",
                                                              "kernel.binding.unknown_consumer",
                                                              "kernel.binding.kind_mismatch"});
        REQUIRE(report.issues.size() == 3);
        CHECK(report.issues[0].source_ordinal == 1);
        CHECK(report.issues[1].source_ordinal == 2);
        CHECK(report.issues[2].source_ordinal == 3);
        CHECK(report.issues[0].diagnostic.path == "$.references[1].target");
        CHECK(report.issues[1].diagnostic.path == "$.references[2].consumer");
        CHECK(report.issues[2].diagnostic.path == "$.references[3].target");
        CHECK(report.issues[0].diagnostic.subject == "assets:consumer@<unversioned>");

        const std::array independent{
            reference(key("unknown-consumer"), "slot", key("unknown-target"))};
        const auto both = kernel::bind_explicit(frozen, independent);
        CHECK(issue_codes(both) == std::vector<std::string>{"kernel.binding.unknown_consumer",
                                                            "kernel.binding.missing_reference"});
        CHECK_FALSE(both.bindings.has_value());
    }

    TEST_CASE("optional required slots enforce only explicitly covered consumers") {
        const auto consumer = record(key("consumer"), "scene");
        const auto other = record(key("other"), "scene");
        const auto target = record(key("target"));
        const auto frozen = snapshot(std::array{consumer, other, target});
        const std::array refs{reference(consumer.key, "provided", target.key),
                              reference(other.key, "uncovered", target.key)};
        CHECK(kernel::bind_explicit(frozen, refs).valid());
        const std::array<RequiredSlots, 0> empty_coverage{};
        CHECK(kernel::bind_explicit(frozen, refs, std::span{empty_coverage}).valid());
        const std::array exact{RequiredSlots{consumer.key, {"provided"}}};
        CHECK(kernel::bind_explicit(frozen, refs, std::span{exact}).valid());

        const std::array incomplete{RequiredSlots{consumer.key, {"provided", "required"}}};
        const auto missing = kernel::bind_explicit(frozen, refs, std::span{incomplete});
        REQUIRE(missing.issues.size() == 1);
        CHECK(missing.issues[0].diagnostic.code == "kernel.binding.missing_slot");
        CHECK(missing.issues[0].source == kernel::BindingSource::required_slots);
        CHECK(missing.issues[0].source_ordinal == 0);
        CHECK(missing.issues[0].slot_ordinal == 1);
        CHECK(missing.issues[0].slot == "required");
        CHECK(missing.issues[0].diagnostic.path == "$.required_slots[0].slots[1]");
        CHECK_FALSE(missing.bindings.has_value());

        const std::array empty_contract{RequiredSlots{consumer.key, {}}};
        const auto extra = kernel::bind_explicit(frozen, refs, std::span{empty_contract});
        REQUIRE(extra.issues.size() == 1);
        CHECK(extra.issues[0].diagnostic.code == "kernel.binding.extra_slot");
        CHECK(extra.issues[0].source_ordinal == 0);
        CHECK(extra.issues[0].slot == "provided");
        CHECK_FALSE(extra.bindings.has_value());
    }

    TEST_CASE("missing extra and duplicate slot failures remain distinct and source stable") {
        const auto consumer = record(key("consumer"), "scene");
        const auto target = record(key("target"));
        const auto frozen = snapshot(std::array{consumer, target});
        const std::array refs{reference(consumer.key, "present", target.key),
                              reference(consumer.key, "present", target.key),
                              reference(consumer.key, "extra", target.key)};
        const std::array slots{RequiredSlots{consumer.key, {"present", "missing", "present"}}};
        const auto report = kernel::bind_explicit(frozen, refs, std::span{slots});
        CHECK(issue_codes(report) == std::vector<std::string>{"kernel.binding.duplicate_slot",
                                                              "kernel.binding.extra_slot",
                                                              "kernel.binding.missing_slot",
                                                              "kernel.binding.duplicate_slot"});
        REQUIRE(report.issues.size() == 4);
        CHECK(report.issues[0].source_ordinal == 1);
        CHECK(report.issues[1].source_ordinal == 2);
        CHECK(report.issues[2].source_ordinal == 0);
        CHECK(report.issues[2].slot_ordinal == 1);
        CHECK(report.issues[3].slot_ordinal == 2);
        CHECK_FALSE(report.bindings.has_value());

        const auto without_contract = kernel::bind_explicit(frozen, refs);
        CHECK(issue_codes(without_contract) ==
              std::vector<std::string>{"kernel.binding.duplicate_slot"});
        const std::array repeated_contract{RequiredSlots{consumer.key, {}},
                                           RequiredSlots{consumer.key, {}}};
        const auto duplicate = kernel::bind_explicit(frozen, {}, std::span{repeated_contract});
        CHECK(issue_codes(duplicate) ==
              std::vector<std::string>{"kernel.binding.duplicate_required_slots"});
        REQUIRE(duplicate.issues.size() == 1);
        CHECK(duplicate.issues[0].source_ordinal == 1);
    }

    TEST_CASE("invalid typed reference ingress never publishes bindings") {
        const auto consumer = record(key("consumer"), "scene");
        const auto target = record(key("target"));
        const auto frozen = snapshot(std::array{consumer, target});
        const std::vector refs{reference(consumer.key, "", target.key),
                               reference(consumer.key, "bad-target", key("target", "")),
                               reference(consumer.key, "bad-kind", target.key, ""),
                               reference(key(""), "bad-consumer", target.key)};
        const auto report = kernel::bind_explicit(frozen, refs);
        CHECK(issue_codes(report) == std::vector<std::string>{"kernel.binding.invalid_slot",
                                                              "kernel.declaration.invalid_key",
                                                              "kernel.binding.invalid_kind",
                                                              "kernel.declaration.invalid_key"});
        CHECK_FALSE(report.bindings.has_value());

        const std::array slots{RequiredSlots{key("unknown"), {"needed"}},
                               RequiredSlots{consumer.key, {""}}};
        const auto missing_consumer = kernel::bind_explicit(frozen, {}, std::span{slots});
        CHECK(issue_codes(missing_consumer) ==
              std::vector<std::string>{"kernel.binding.unknown_consumer",
                                       "kernel.binding.missing_slot",
                                       "kernel.binding.invalid_slot"});
        CHECK_FALSE(missing_consumer.bindings.has_value());
    }
}

} // namespace
