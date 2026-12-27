#include "echelon_forge/kernel/lifecycle.h"
#include "../src/lifecycle_generation.h"

#include <doctest/doctest.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdlib>
#include <functional>
#include <future>
#include <limits>
#include <memory>
#include <mutex>
#include <new>
#include <optional>
#include <ostream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <type_traits>
#include <utility>
#include <vector>

namespace allocation_fault {
// One-shot, thread-local allocation failure at a named test boundary, never a
// production allocator hook. The flag clears before throwing or reporting.
// skip_before_failure lets that many allocations pass before the failing one.
thread_local bool fail_next = false;
thread_local std::size_t skip_before_failure = 0;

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

struct OneShotFailure {
    OneShotFailure() { fail_next = true; }
    ~OneShotFailure() { fail_next = false; }
};
} // namespace allocation_fault

void *operator new(std::size_t bytes) {
    if (allocation_fault::fail_next) {
        if (allocation_fault::skip_before_failure == 0) {
            allocation_fault::fail_next = false;
            throw std::bad_alloc{};
        }
        --allocation_fault::skip_before_failure;
    }
    if (void *pointer = allocation_fault::allocate(bytes)) {
        return pointer;
    }
    throw std::bad_alloc{};
}
void operator delete(void *pointer) noexcept {
    allocation_fault::deallocate(pointer);
}
void operator delete(void *pointer, std::size_t) noexcept {
    allocation_fault::deallocate(pointer);
}
void *operator new[](std::size_t bytes) {
    return ::operator new(bytes);
}
void operator delete[](void *pointer) noexcept {
    ::operator delete(pointer);
}
void operator delete[](void *pointer, std::size_t) noexcept {
    ::operator delete(pointer);
}

namespace {
namespace k = echelon_forge::kernel;
using InstanceResult = k::Result<std::unique_ptr<k::ProviderInstance>>;

struct Number {
    int value = 0;
};
struct OtherNumber {
    int value = 0;
};
using Log = std::vector<std::string>;

struct TestEffect final : k::LifecycleEffect {
    Log &log;
    std::string name;
    bool safe = true;
    bool terminal = false;
    bool fail_commit = false;
    bool throw_commit = false;
    std::function<void()> on_commit;
    std::function<void()> on_rollback;
    std::function<void()> on_dispose;
    std::function<void()> on_destroy;

    TestEffect(Log &events, std::string label) : log(events), name(std::move(label)) {}
    ~TestEffect() override {
        log.push_back("effect-destroy:" + name);
        if (on_destroy) {
            on_destroy();
        }
    }
    k::Status commit() override {
        log.push_back("commit:" + name);
        if (on_commit) {
            on_commit();
        }
        if (throw_commit) {
            throw std::runtime_error("commit fault");
        }
        return fail_commit ? k::Status::failure({{}, "effect.path", {}, "commit fault"})
                           : k::Status::success();
    }
    void rollback() noexcept override {
        if (!terminal) {
            terminal = true;
            log.push_back("rollback:" + name);
            if (on_rollback) {
                on_rollback();
            }
        }
    }
    void dispose() noexcept override {
        if (!terminal) {
            terminal = true;
            log.push_back("dispose:" + name);
            if (on_dispose) {
                on_dispose();
            }
        }
    }
    bool supports_replacement_handover() const noexcept override { return safe; }
};

struct TestInstance final : k::ProviderInstance {
    Log &log;
    std::string id;
    Number number;
    k::BorrowedService<Number> dependency;
    std::vector<std::string> services;
    std::function<void()> on_destroy;
    std::function<void()> on_query;
    bool query_enabled = true;

    TestInstance(Log &events, std::string provider, int value, std::vector<std::string> offers)
        : log(events), id(std::move(provider)), number{value}, services(std::move(offers)) {}
    ~TestInstance() override {
        log.push_back("instance-destroy:" + id);
        if (on_destroy) {
            on_destroy();
        }
    }
    void *query_service(std::string_view key, const std::type_info &type) noexcept override {
        if (query_enabled && type == typeid(Number) &&
            std::find(services.begin(), services.end(), key) != services.end()) {
            auto *pointer = &number;
            auto callback = std::move(on_query);
            if (callback) {
                callback();
            }
            // callback may destroy this instance. No member reads after it.
            return pointer;
        }
        return nullptr;
    }
};

struct TestFactory final : k::ProviderFactory {
    Log &log;
    k::FactoryDeclaration metadata;
    int value = 1;
    int calls = 0;
    mutable int declaration_calls = 0;
    bool declaration_throws = false;
    std::function<void()> on_declaration;
    std::function<InstanceResult(k::ConstructionContext &)> build;

    TestFactory(Log &events, std::string name, std::string identity = "one")
        : log(events), metadata{{"fixtures", std::move(name), std::nullopt},
                                std::move(identity),
                                {{"number", &typeid(Number)}}} {}
    k::FactoryDeclaration declaration() const override {
        ++declaration_calls;
        if (on_declaration) {
            on_declaration();
        }
        if (declaration_throws) {
            throw std::runtime_error("declaration fault");
        }
        return metadata;
    }
    InstanceResult construct(k::ConstructionContext &context) override {
        ++calls;
        log.push_back("construct:" + std::string(context.provider_id()));
        if (build) {
            return build(context);
        }
        std::vector<std::string> offers;
        for (const auto &offer : metadata.offers) {
            offers.push_back(offer.key);
        }
        return InstanceResult::success(std::make_unique<TestInstance>(
            log, std::string(context.provider_id()), value, std::move(offers)));
    }
};

k::ProviderSpec provider(const std::shared_ptr<TestFactory> &factory, std::string id,
                         std::string scope = "root") {
    return {std::move(id),
            factory->metadata.key,
            factory->metadata.identity_bytes,
            std::move(scope),
            "config",
            {"number"},
            {}};
}
k::LifecyclePlan single_plan(const std::shared_ptr<TestFactory> &factory) {
    k::LifecyclePlan plan;
    plan.scopes.ancestor_first = {"root", "child", "empty"};
    plan.providers = {provider(factory, "a")};
    plan.external_consumers = {{{"view", "reader"}, {{"number", &typeid(Number)}}}};
    plan.bindings = {{{"view", "reader"}, "number", "a"}};
    plan.claimed_construction_order = {"a"};
    return plan;
}
void add_effects(const std::shared_ptr<TestFactory> &factory, bool safe = true,
                 bool failure = false, bool throws = false) {
    factory->build = [factory_ptr = factory.get(), safe, failure,
                      throws](k::ConstructionContext &context) {
        for (const auto &suffix : {"1", "2"}) {
            auto effect = std::make_unique<TestEffect>(factory_ptr->log,
                                                       std::string(context.provider_id()) + suffix);
            effect->safe = safe;
            effect->fail_commit = failure && std::string_view(suffix) == "2";
            effect->throw_commit = throws && std::string_view(suffix) == "2";
            REQUIRE(context.adopt_effect(std::move(effect)));
        }
        return InstanceResult::success(
            std::make_unique<TestInstance>(factory_ptr->log, std::string(context.provider_id()),
                                           factory_ptr->value, std::vector<std::string>{"number"}));
    };
}
std::size_t event(const Log &log, const std::string &name) {
    const auto found = std::find(log.begin(), log.end(), name);
    REQUIRE(found != log.end());
    return static_cast<std::size_t>(found - log.begin());
}
k::PreparedLifecyclePlan prepared(k::FactoryCatalog &catalog, k::LifecyclePlan plan) {
    auto result = k::prepare_lifecycle(std::move(plan), catalog);
    REQUIRE(result);
    return std::move(result).value();
}

TEST_CASE(
    "catalog snapshots complete offers and owns factories independently of prepared sessions") {
    static_assert(!std::is_default_constructible_v<k::PreparedLifecyclePlan>);
    static_assert(!std::is_constructible_v<k::BorrowedService<Number>, k::detail::UntypedBorrow>);
    Log log;
    auto factory = std::make_shared<TestFactory>(log, "factory");
    factory->metadata.identity_bytes = std::string("opaque\0identity", 15);
    factory->metadata.offers = {{"extra", &typeid(Number)}, {"number", &typeid(Number)}};
    std::weak_ptr<TestFactory> weak = factory;
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    CHECK_FALSE(catalog.register_factory(factory));
    CHECK(catalog.keys().size() == 1);
    CHECK(catalog.declaration(factory->metadata.key)->offers.size() == 2);
    REQUIRE(catalog.freeze());
    REQUIRE(catalog.freeze());
    CHECK_FALSE(catalog.register_factory(factory));
    auto plan = single_plan(factory);
    auto snapshot = prepared(catalog, plan);
    CHECK(factory->calls == 0);
    // Set-like order mutation is harmless; omitting even an unselected offer is
    // a mutation of the complete registration snapshot and must be detected.
    std::reverse(factory->metadata.offers.begin(), factory->metadata.offers.end());
    REQUIRE(k::prepare_lifecycle(plan, catalog));
    factory->metadata.offers.pop_back();
    auto changed = k::prepare_lifecycle(plan, catalog);
    REQUIRE_FALSE(changed);
    CHECK(changed.error().code == "kernel.lifecycle.service_type_mismatch");
    factory->metadata.offers = {{"number", &typeid(Number)}, {"extra", &typeid(Number)}};
    catalog = k::FactoryCatalog{};
    factory.reset();
    CHECK_FALSE(weak.expired());
    auto realized = k::realize(snapshot);
    REQUIRE(realized);
    auto &session = realized.value();
    CHECK(session.root_service<Number>("a", "number"));
    CHECK_FALSE(session.root_service<Number>("a", "extra"));
    session.stop();
    CHECK_FALSE(session.root_service<Number>("a", "number"));
}

TEST_CASE("catalog lookups stay exact and ordered while registration grows") {
    Log log;
    k::FactoryCatalog catalog;
    std::vector<k::DeclarationKey> expected;
    const auto check = [&] {
        CHECK(catalog.keys() == expected);
        for (const auto &key : expected) {
            const auto *declaration = catalog.declaration(key);
            REQUIRE(declaration);
            CHECK(declaration->key == key);
            CHECK(declaration->identity_bytes == "identity-" + key.local_id);
        }
        CHECK_FALSE(catalog.declaration({"fixtures", "missing", std::nullopt}));
        CHECK_FALSE(catalog.declaration({"fixtures", "f0", "1"}));
    };
    // Descending names: registration order must not become the index's order.
    for (int index = 20; index-- > 0;) {
        const auto name = "f" + std::to_string(index);
        REQUIRE(
            catalog.register_factory(std::make_shared<TestFactory>(log, name, "identity-" + name)));
        expected.push_back({"fixtures", name, std::nullopt});
        CHECK_FALSE(catalog.register_factory(std::make_shared<TestFactory>(log, name, "other")));
    }
    check();
    REQUIRE(catalog.freeze());
    check();
}

TEST_CASE("catalog rejects malformed factories without polluting the declaration index") {
    Log log;
    k::FactoryCatalog catalog;
    auto factory = std::make_shared<TestFactory>(log, "bad");
    CHECK_FALSE(catalog.register_factory(nullptr));
    factory->declaration_throws = true;
    CHECK_FALSE(catalog.register_factory(factory));
    factory->declaration_throws = false;
    factory->metadata.offers.push_back({"number", &typeid(Number)});
    CHECK_FALSE(catalog.register_factory(factory));
    factory->metadata.offers = {{"number", &typeid(void)}};
    CHECK_FALSE(catalog.register_factory(factory));
    factory->metadata.offers[0].native_type = nullptr;
    CHECK_FALSE(catalog.register_factory(factory));
    factory->metadata.offers[0].native_type = &typeid(Number);
    factory->metadata.key.local_id = std::string("bad\0name", 8);
    CHECK_FALSE(catalog.register_factory(factory));
    factory->metadata.key.local_id = "good";
    CHECK(catalog.keys().empty());
    REQUIRE(catalog.register_factory(factory));
    CHECK(catalog.keys().size() == 1);
    CHECK(catalog.declaration(factory->metadata.key));
}

TEST_CASE(
    "structural preparation validates exact slots scopes types and complete deterministic order") {
    Log log;
    auto factory = std::make_shared<TestFactory>(log, "one");
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    auto plan = single_plan(factory);
    CHECK_FALSE(k::prepare_lifecycle(plan, catalog));
    REQUIRE(catalog.freeze());
    const auto reject = [&](k::LifecyclePlan candidate, std::string code) {
        const auto result = k::prepare_lifecycle(std::move(candidate), catalog);
        REQUIRE_FALSE(result);
        CHECK(result.error().code == code);
        CHECK(factory->calls == 0);
    };
    SUBCASE("missing slot") {
        plan.bindings.clear();
        reject(plan, "kernel.lifecycle.missing_binding");
    }
    SUBCASE("duplicate slot") {
        plan.bindings.push_back(plan.bindings.front());
        reject(plan, "kernel.lifecycle.duplicate_binding");
    }
    SUBCASE("unused slot") {
        plan.bindings[0].key = "extra";
        reject(plan, "kernel.lifecycle.unused_binding");
    }
    SUBCASE("unknown consumer") {
        plan.bindings[0].consumer.id = "absent";
        reject(plan, "kernel.lifecycle.unknown_consumer");
    }
    SUBCASE("unknown provider") {
        plan.bindings[0].provider_id = "absent";
        reject(plan, "kernel.lifecycle.unknown_provider");
    }
    SUBCASE("required native type") {
        plan.external_consumers[0].requirements[0].native_type = &typeid(OtherNumber);
        reject(plan, "kernel.lifecycle.service_type_mismatch");
    }
    SUBCASE("exact version sentinel") {
        plan.providers[0].factory_key.exact_version = "1";
        reject(plan, "kernel.lifecycle.factory_not_found");
    }
    SUBCASE("wrong expected identity") {
        plan.providers[0].expected_identity_bytes = "changed";
        reject(plan, "kernel.lifecycle.factory_identity_mismatch");
    }
    SUBCASE("unknown scope") {
        plan.providers[0].scope = "elsewhere";
        reject(plan, "kernel.lifecycle.invalid_scope");
    }
    SUBCASE("duplicate scope") {
        plan.scopes.ancestor_first.push_back("root");
        reject(plan, "kernel.lifecycle.invalid_scope");
    }
    SUBCASE("duplicate provider") {
        plan.providers.push_back(plan.providers.front());
        reject(plan, "kernel.lifecycle.duplicate_provider");
    }
    SUBCASE("duplicate external consumer") {
        plan.external_consumers.push_back(plan.external_consumers.front());
        reject(plan, "kernel.lifecycle.duplicate_consumer");
    }
    SUBCASE("missing claimed order") {
        plan.claimed_construction_order.clear();
        reject(plan, "kernel.lifecycle.order_mismatch");
    }
    SUBCASE("dependency cycle") {
        plan.provider_dependencies = {{"a", "a"}};
        auto result = k::prepare_lifecycle(plan, catalog);
        REQUIRE_FALSE(result);
        CHECK(result.error().code.find("kernel.graph.") == 0);
    }
    SUBCASE("unknown dependency endpoint") {
        plan.provider_dependencies = {{"a", "missing"}};
        auto result = k::prepare_lifecycle(plan, catalog);
        REQUIRE_FALSE(result);
        CHECK(result.error().code == "kernel.graph.unknown_endpoint");
    }
    SUBCASE("binding induces dependency and forbids descendant capture") {
        auto dependent = provider(factory, "b", "child");
        dependent.required_services = {{"number", &typeid(Number)}};
        plan.providers.push_back(dependent);
        plan.bindings.push_back({{"provider", "b"}, "number", "a"});
        plan.claimed_construction_order = {"a", "b"};
        REQUIRE(k::prepare_lifecycle(plan, catalog));
        plan.providers[0].scope = "child";
        plan.providers[1].scope = "root";
        reject(plan, "kernel.lifecycle.scope_capture_violation");
    }
}

TEST_CASE("a provider may bind to an earlier supplier in its own scope") {
    Log log;
    auto factory = std::make_shared<TestFactory>(log, "one");
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    auto plan = single_plan(factory);
    plan.providers.push_back(provider(factory, "b", plan.providers[0].scope));
    plan.providers.back().required_services = {{"number", &typeid(Number)}};
    plan.bindings.push_back({{"provider", "b"}, "number", "a"});
    plan.claimed_construction_order = {"a", "b"};
    CHECK(k::prepare_lifecycle(plan, catalog));
}

TEST_CASE("a service key has one semantic native type across all selected providers") {
    Log log;
    auto first = std::make_shared<TestFactory>(log, "one");
    auto second = std::make_shared<TestFactory>(log, "two");
    second->metadata.offers[0].native_type = &typeid(OtherNumber);
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(first));
    REQUIRE(catalog.register_factory(second));
    REQUIRE(catalog.freeze());
    auto plan = single_plan(first);
    plan.providers.push_back(provider(second, "b"));
    plan.claimed_construction_order = {"a", "b"};
    auto result = k::prepare_lifecycle(plan, catalog);
    REQUIRE_FALSE(result);
    CHECK(result.error().code == "kernel.lifecycle.service_type_mismatch");
    CHECK(first->calls == 0);
    CHECK(second->calls == 0);
}

TEST_CASE(
    "all candidates exist before ordered commits and teardown reverses effects before instances") {
    Log log;
    log.reserve(80);
    auto first = std::make_shared<TestFactory>(log, "one");
    auto second = std::make_shared<TestFactory>(log, "two");
    add_effects(first);
    add_effects(second);
    auto original_build = second->build;
    k::BorrowedService<Number> captured;
    second->build = [&](k::ConstructionContext &context) {
        CHECK(context.provider_id() == "b");
        CHECK(context.scope_key() == "child");
        CHECK(context.generation() == 1);
        CHECK(context.configuration_bytes() == "config");
        captured = context.service<Number>("number");
        REQUIRE(captured);
        return original_build(context);
    };
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(first));
    REQUIRE(catalog.register_factory(second));
    REQUIRE(catalog.freeze());
    auto plan = single_plan(first);
    plan.providers.push_back(provider(second, "b", "child"));
    plan.providers.back().required_services = {{"number", &typeid(Number)}};
    plan.bindings.push_back({{"provider", "b"}, "number", "a"});
    plan.claimed_construction_order = {"a", "b"};
    auto result = k::realize(prepared(catalog, plan));
    REQUIRE(result);
    auto &session = result.value();
    CHECK(event(log, "construct:b") < event(log, "commit:a1"));
    CHECK(event(log, "commit:a2") < event(log, "commit:b1"));
    auto root = session.root_service<Number>("a", "number");
    REQUIRE(root);
    CHECK(root.provider_id() == "a");
    CHECK(root.scope_key() == "root");
    CHECK(root.generation() == 1);
    CHECK(session.service_for<Number>({"view", "reader"}, "number").try_get() == root.try_get());
    CHECK_FALSE(session.service_for<OtherNumber>({"view", "reader"}, "number"));
    CHECK_FALSE(session.root_service<OtherNumber>("a", "number"));
    CHECK_FALSE(session.root_service<Number>("a", "unselected"));
    session.stop();
    session.stop();
    CHECK_FALSE(root);
    CHECK_FALSE(captured);
    CHECK(event(log, "dispose:b2") < event(log, "effect-destroy:b2"));
    CHECK(event(log, "effect-destroy:b2") < event(log, "dispose:b1"));
    CHECK(event(log, "effect-destroy:b1") < event(log, "instance-destroy:b"));
    CHECK(event(log, "instance-destroy:b") < event(log, "dispose:a2"));
    CHECK(event(log, "effect-destroy:a1") < event(log, "instance-destroy:a"));
    CHECK(std::count(log.begin(), log.end(), "instance-destroy:a") == 1);
}

TEST_CASE("construction failure and ignored context failures roll back pending effects and every "
          "candidate") {
    Log log;
    log.reserve(80);
    auto first = std::make_shared<TestFactory>(log, "one");
    auto second = std::make_shared<TestFactory>(log, "two");
    add_effects(first);
    enum class Fault {
        result,
        exception,
        null_instance,
        sticky,
        wrong_type,
        null_effect,
        unavailable
    };
    Fault fault = Fault::result;
    SUBCASE("explicit failed result") {
        fault = Fault::result;
    }
    SUBCASE("throw after staging") {
        fault = Fault::exception;
    }
    SUBCASE("null successful instance") {
        fault = Fault::null_instance;
    }
    SUBCASE("ignored failures preserve first causal lookup") {
        fault = Fault::sticky;
    }
    SUBCASE("wrong lookup type ignored") {
        fault = Fault::wrong_type;
    }
    SUBCASE("null adoption ignored") {
        fault = Fault::null_effect;
    }
    SUBCASE("instance omits promised interface") {
        fault = Fault::unavailable;
    }
    second->build = [&](k::ConstructionContext &context) -> InstanceResult {
        REQUIRE(context.adopt_effect(std::make_unique<TestEffect>(log, "pending")));
        if (fault == Fault::result) {
            return InstanceResult::failure({{}, "factory.path", {}, "factory fault"});
        }
        if (fault == Fault::exception) {
            throw std::runtime_error("construct fault");
        }
        if (fault == Fault::null_instance) {
            return InstanceResult::success(nullptr);
        }
        if (fault == Fault::sticky) {
            CHECK_FALSE(context.service<Number>("missing-first"));
            CHECK_FALSE(context.adopt_effect(nullptr));
            CHECK_FALSE(context.service<OtherNumber>("number"));
        } else if (fault == Fault::wrong_type) {
            CHECK_FALSE(context.service<OtherNumber>("number"));
        } else if (fault == Fault::null_effect) {
            CHECK_FALSE(context.adopt_effect(nullptr));
        }
        auto instance =
            std::make_unique<TestInstance>(log, "b", 2, std::vector<std::string>{"number"});
        instance->query_enabled = fault != Fault::unavailable;
        return InstanceResult::success(std::move(instance));
    };
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(first));
    REQUIRE(catalog.register_factory(second));
    REQUIRE(catalog.freeze());
    auto plan = single_plan(first);
    plan.providers.push_back(provider(second, "b", "child"));
    plan.providers.back().required_services = {{"number", &typeid(Number)}};
    plan.bindings.push_back({{"provider", "b"}, "number", "a"});
    plan.claimed_construction_order = {"a", "b"};
    auto result = k::realize(prepared(catalog, plan));
    REQUIRE_FALSE(result);
    CHECK(std::none_of(log.begin(), log.end(),
                       [](const auto &entry) { return entry.starts_with("commit:"); }));
    CHECK(event(log, "rollback:pending") < event(log, "effect-destroy:pending"));
    CHECK(event(log, "effect-destroy:pending") < event(log, "rollback:a2"));
    CHECK(event(log, "rollback:a2") < event(log, "rollback:a1"));
    CHECK(event(log, "effect-destroy:a1") < event(log, "instance-destroy:a"));
    if (fault == Fault::sticky) {
        CHECK(result.error().code == "kernel.lifecycle.service_unavailable");
        CHECK(result.error().detail.find("missing-first") != std::string::npos);
    } else if (fault == Fault::wrong_type) {
        CHECK(result.error().code == "kernel.lifecycle.service_type_mismatch");
    } else if (fault == Fault::null_effect) {
        CHECK(result.error().code == "kernel.lifecycle.invalid_effect");
    } else if (fault == Fault::unavailable) {
        CHECK(result.error().code == "kernel.lifecycle.service_unavailable");
    } else {
        CHECK(result.error().code == "kernel.lifecycle.construction_failed");
    }
    if (fault != Fault::result && fault != Fault::exception && fault != Fault::null_instance) {
        CHECK(event(log, "effect-destroy:pending") < event(log, "instance-destroy:b"));
        CHECK(event(log, "instance-destroy:b") < event(log, "rollback:a2"));
    }
}

TEST_CASE("failed or throwing commit rolls back committed and uncommitted effects in reverse "
          "provider order") {
    Log log;
    log.reserve(80);
    bool throws = false;
    SUBCASE("failed status") {
        throws = false;
    }
    SUBCASE("throwing commit") {
        throws = true;
    }
    auto first = std::make_shared<TestFactory>(log, "one");
    auto second = std::make_shared<TestFactory>(log, "two");
    add_effects(first);
    add_effects(second, true, !throws, throws);
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(first));
    REQUIRE(catalog.register_factory(second));
    REQUIRE(catalog.freeze());
    auto plan = single_plan(first);
    plan.providers.push_back(provider(second, "b"));
    plan.claimed_construction_order = {"a", "b"};
    auto result = k::realize(prepared(catalog, plan));
    REQUIRE_FALSE(result);
    CHECK(result.error().code == "kernel.lifecycle.effect_commit_failed");
    CHECK(result.error().subject == "b");
    CHECK(event(log, "commit:b2") < event(log, "rollback:b2"));
    CHECK(event(log, "effect-destroy:b1") < event(log, "instance-destroy:b"));
    CHECK(event(log, "instance-destroy:b") < event(log, "rollback:a2"));
    CHECK(event(log, "effect-destroy:a1") < event(log, "instance-destroy:a"));
    CHECK(std::none_of(log.begin(), log.end(),
                       [](const auto &entry) { return entry.starts_with("dispose:"); }));
}

TEST_CASE("live factory mutation is checked before construction after construction and after all "
          "commits") {
    Log log;
    log.reserve(80);
    auto factory = std::make_shared<TestFactory>(log, "factory");
    add_effects(factory);
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    auto plan = single_plan(factory);
    auto snapshot = prepared(catalog, plan);
    enum class When { before, during, commit, commit_type, throwing_metadata };
    When when = When::before;
    SUBCASE("identity changed after preparation") {
        when = When::before;
    }
    SUBCASE("identity changed during construction") {
        when = When::during;
    }
    SUBCASE("identity changed by commit") {
        when = When::commit;
    }
    SUBCASE("complete unselected type changed by commit") {
        when = When::commit_type;
    }
    SUBCASE("metadata throws before construction") {
        when = When::throwing_metadata;
    }
    if (when == When::before) {
        factory->metadata.identity_bytes = "changed";
    } else if (when == When::throwing_metadata) {
        factory->declaration_throws = true;
    } else {
        auto build = factory->build;
        factory->build = [&, build](k::ConstructionContext &context) {
            if (when == When::during) {
                factory->metadata.identity_bytes = "changed";
            }
            auto effect = std::make_unique<TestEffect>(log, "mutation");
            effect->on_commit = [&] {
                if (when == When::commit) {
                    factory->metadata.identity_bytes = "changed";
                } else if (when == When::commit_type) {
                    factory->metadata.offers.push_back({"unselected", &typeid(OtherNumber)});
                }
            };
            REQUIRE(context.adopt_effect(std::move(effect)));
            return build(context);
        };
    }
    auto result = k::realize(snapshot);
    REQUIRE_FALSE(result);
    CHECK(result.error().code == (when == When::commit_type
                                      ? "kernel.lifecycle.service_type_mismatch"
                                      : "kernel.lifecycle.factory_identity_mismatch"));
    if (when == When::before || when == When::throwing_metadata) {
        CHECK(factory->calls == 0);
    } else {
        CHECK(event(log, "rollback:mutation") < event(log, "instance-destroy:a"));
    }
}

TEST_CASE(
    "pure ordering edges permit child-before-ancestor while replacement requires a closed suffix") {
    Log log;
    auto factory = std::make_shared<TestFactory>(log, "one");
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    auto plan = single_plan(factory);
    plan.providers.push_back(provider(factory, "b", "child"));
    plan.provider_dependencies = {{"b", "a"}};
    plan.claimed_construction_order = {"b", "a"};
    auto snapshot = prepared(catalog, plan);
    auto realized = k::realize(snapshot);
    REQUIRE(realized);
    auto &session = realized.value();
    auto retained = session.root_service<Number>("a", "number");
    REQUIRE(retained);
    auto rejected = session.replace_suffix("child", snapshot);
    REQUIRE_FALSE(rejected);
    CHECK(rejected.error().code == "kernel.lifecycle.replacement_boundary");
    CHECK(retained);
    CHECK(session.generation("child").value() == 1);
    CHECK(factory->calls == 2);
}

TEST_CASE("suffix replacement preserves ancestors retires affected borrows and increments empty "
          "scope slots") {
    Log log;
    log.reserve(160);
    auto root = std::make_shared<TestFactory>(log, "root-factory");
    auto child = std::make_shared<TestFactory>(log, "child-factory");
    add_effects(root);
    add_effects(child);
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(root));
    REQUIRE(catalog.register_factory(child));
    REQUIRE(catalog.freeze());
    auto plan = single_plan(root);
    plan.providers.push_back(provider(child, "b", "child"));
    plan.providers.back().required_services = {{"number", &typeid(Number)}};
    plan.bindings.push_back({{"provider", "b"}, "number", "a"});
    plan.claimed_construction_order = {"a", "b"};
    auto snapshot = prepared(catalog, plan);
    auto realized = k::realize(snapshot);
    REQUIRE(realized);
    auto &session = realized.value();
    auto ancestor = session.root_service<Number>("a", "number");
    auto previous = session.root_service<Number>("b", "number");
    REQUIRE(ancestor);
    REQUIRE(previous);
    k::BorrowedService<Number> captured;
    std::uint64_t observed_generation = 0;
    auto child_build = child->build;
    child->build = [&, child_build](k::ConstructionContext &context) {
        observed_generation = context.generation();
        captured = context.service<Number>("number");
        REQUIRE(captured);
        CHECK(captured.try_get() == ancestor.try_get());
        return child_build(context);
    };
    child->value = 7;
    log.clear();
    REQUIRE(session.replace_suffix("child", snapshot));
    CHECK(session.frozen());
    CHECK(session.provider_count() == 2);
    CHECK(root->calls == 1);
    CHECK(child->calls == 2);
    CHECK(observed_generation == 2);
    CHECK(ancestor);
    CHECK(captured);
    CHECK_FALSE(previous);
    CHECK(previous.generation() == 0);
    CHECK(previous.scope_key().empty());
    CHECK(previous.provider_id().empty());
    auto current = session.root_service<Number>("b", "number");
    REQUIRE(current);
    CHECK(current.generation() == 2);
    CHECK(current.try_get()->value == 7);
    CHECK(session.generation("root").value() == 1);
    CHECK(session.generation("child").value() == 2);
    CHECK(session.generation("empty").value() == 2);
    CHECK_FALSE(session.generation("unknown"));
    CHECK(event(log, "commit:b2") < event(log, "dispose:b2"));
    CHECK(event(log, "effect-destroy:b1") < event(log, "instance-destroy:b"));
    log.clear();
    REQUIRE(session.replace_suffix("empty", snapshot));
    CHECK(log.empty());
    CHECK(session.generation("empty").value() == 3);
    CHECK(session.generation("child").value() == 2);
    CHECK(current);
    session.stop();
    CHECK_FALSE(ancestor);
    CHECK_FALSE(current);
    CHECK_FALSE(session.replace_suffix("child", snapshot));
}

void publication_factory(const std::shared_ptr<TestFactory> &factory, Number *&publication,
                         bool fail_after_publish = false, bool safe = true) {
    factory->build = [factory_ptr = factory.get(), &publication, fail_after_publish,
                      safe](k::ConstructionContext &context) {
        auto instance =
            std::make_unique<TestInstance>(factory_ptr->log, std::string(context.provider_id()),
                                           factory_ptr->value, std::vector<std::string>{"number"});
        auto *next = &instance->number;
        auto *previous = publication;
        auto effect = std::make_unique<TestEffect>(factory_ptr->log,
                                                   std::string(context.provider_id()) + "#" +
                                                       std::to_string(context.generation()));
        effect->safe = safe;
        effect->fail_commit = fail_after_publish;
        effect->on_commit = [&publication, next] { publication = next; };
        effect->on_rollback = [&publication, previous, next] {
            if (publication == next) {
                publication = previous;
            }
        };
        effect->on_dispose = [&publication, next] {
            if (publication == next) {
                publication = nullptr;
            }
        };
        REQUIRE(context.adopt_effect(std::move(effect)));
        return InstanceResult::success(std::move(instance));
    };
}

TEST_CASE("token-owned handover restores a usable old publication on failure and keeps new "
          "publication on retirement") {
    Log log;
    log.reserve(100);
    Number *publication = nullptr;
    auto factory = std::make_shared<TestFactory>(log, "factory");
    publication_factory(factory, publication);
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    auto snapshot = prepared(catalog, single_plan(factory));
    auto realized = k::realize(snapshot);
    REQUIRE(realized);
    auto &session = realized.value();
    auto old = session.root_service<Number>("a", "number");
    REQUIRE(old);
    CHECK(publication == old.try_get());
    factory->value = 9;
    publication_factory(factory, publication, true);
    log.clear();
    auto failed = session.replace_suffix("root", snapshot);
    REQUIRE_FALSE(failed);
    CHECK(failed.error().code == "kernel.lifecycle.effect_commit_failed");
    CHECK(session.frozen());
    CHECK(old);
    CHECK(publication == old.try_get());
    CHECK(publication->value == 1);
    CHECK(session.generation("root").value() == 1);
    CHECK(session.generation("empty").value() == 1);
    CHECK(std::none_of(log.begin(), log.end(),
                       [](const auto &entry) { return entry.starts_with("dispose:"); }));
    publication_factory(factory, publication);
    REQUIRE(session.replace_suffix("root", snapshot));
    auto current = session.root_service<Number>("a", "number");
    REQUIRE(current);
    CHECK_FALSE(old);
    CHECK(publication == current.try_get());
    CHECK(publication->value == 9);
    CHECK(current.generation() == 2);
    session.stop();
    CHECK(publication == nullptr);
}

TEST_CASE("unsafe old or new overlap is rejected before any new publication commits") {
    Log log;
    log.reserve(100);
    Number *publication = nullptr;
    auto factory = std::make_shared<TestFactory>(log, "factory");
    bool old_safe = false;
    bool next_safe = true;
    SUBCASE("old effect lacks opt in") {
        old_safe = false;
        next_safe = true;
    }
    SUBCASE("candidate effect lacks opt in") {
        old_safe = true;
        next_safe = false;
    }
    publication_factory(factory, publication, false, old_safe);
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    auto snapshot = prepared(catalog, single_plan(factory));
    auto realized = k::realize(snapshot);
    REQUIRE(realized);
    auto &session = realized.value();
    auto old = session.root_service<Number>("a", "number");
    REQUIRE(old);
    publication_factory(factory, publication, false, next_safe);
    log.clear();
    auto failed = session.replace_suffix("root", snapshot);
    REQUIRE_FALSE(failed);
    CHECK(failed.error().code == "kernel.lifecycle.handover_unsupported");
    CHECK(old);
    CHECK(publication == old.try_get());
    CHECK(session.generation("root").value() == 1);
    CHECK(std::none_of(log.begin(), log.end(),
                       [](const auto &entry) { return entry.starts_with("commit:"); }));
    CHECK(event(log, "rollback:a#2") < event(log, "instance-destroy:a"));
}

TEST_CASE("effects without handover may appear or disappear because nothing overlaps") {
    Log log;
    log.reserve(100);
    Number *publication = nullptr;
    auto factory = std::make_shared<TestFactory>(log, "factory");
    const auto plain = factory->build;
    bool old_effect = true;
    SUBCASE("only the retiring side has an effect") {
        old_effect = true;
    }
    SUBCASE("only the candidate side has an effect") {
        old_effect = false;
    }
    const auto select = [&](bool with_effect) {
        if (with_effect) {
            publication_factory(factory, publication, false, false);
        } else {
            factory->build = plain;
        }
    };
    select(old_effect);
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    auto snapshot = prepared(catalog, single_plan(factory));
    auto realized = k::realize(snapshot);
    REQUIRE(realized);
    auto &session = realized.value();
    select(!old_effect);
    REQUIRE(session.replace_suffix("root", snapshot));
    CHECK(session.generation("root").value() == 2);
    CHECK((publication != nullptr) == !old_effect);
}

TEST_CASE("replacement enforces unaffected provider layout consumer and binding identities before "
          "construction") {
    Log log;
    auto root = std::make_shared<TestFactory>(log, "root");
    auto child = std::make_shared<TestFactory>(log, "child");
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(root));
    REQUIRE(catalog.register_factory(child));
    REQUIRE(catalog.freeze());
    auto plan = single_plan(root);
    plan.providers.push_back(provider(child, "b", "child"));
    plan.claimed_construction_order = {"a", "b"};
    auto snapshot = prepared(catalog, plan);
    auto realized = k::realize(snapshot);
    REQUIRE(realized);
    auto &session = realized.value();
    auto retained = session.root_service<Number>("a", "number");
    SUBCASE("layout") {
        plan.scopes.ancestor_first.push_back("another");
    }
    SUBCASE("ancestor configuration") {
        plan.providers[0].configuration_bytes = "changed";
    }
    SUBCASE("ancestor moved into the replaced scope") {
        plan.providers[0].scope = "child";
    }
    SUBCASE("ancestor removed") {
        plan.providers.erase(plan.providers.begin());
        plan.claimed_construction_order = {"b"};
        plan.bindings[0].provider_id = "b";
    }
    SUBCASE("ancestor added") {
        plan.providers.push_back(provider(root, "c"));
        plan.claimed_construction_order = {"a", "b", "c"};
    }
    SUBCASE("external interface") {
        plan.external_consumers.clear();
        plan.bindings.clear();
    }
    SUBCASE("retained consumer binding") {
        plan.bindings[0].provider_id = "b";
    }
    SUBCASE("ancestor dependency") {
        plan.provider_dependencies = {{"a", "c"}};
        plan.providers.push_back(provider(root, "c"));
        plan.claimed_construction_order = {"a", "b", "c"};
    }
    auto replacement = prepared(catalog, plan);
    auto status = session.replace_suffix("child", replacement);
    REQUIRE_FALSE(status);
    CHECK(status.error().code == "kernel.lifecycle.replacement_boundary");
    CHECK(retained);
    CHECK(root->calls == 1);
    CHECK(child->calls == 1);
    CHECK(session.generation("child").value() == 1);
    CHECK_FALSE(session.replace_suffix("missing", snapshot));
}

TEST_CASE("postcommit validation reads both prepared and actual unaffected factory objects") {
    Log log;
    log.reserve(100);
    auto old_root = std::make_shared<TestFactory>(log, "root");
    auto old_child = std::make_shared<TestFactory>(log, "child");
    auto new_root = std::make_shared<TestFactory>(log, "root");
    auto new_child = std::make_shared<TestFactory>(log, "child", "two");
    k::FactoryCatalog old_catalog;
    REQUIRE(old_catalog.register_factory(old_root));
    REQUIRE(old_catalog.register_factory(old_child));
    REQUIRE(old_catalog.freeze());
    auto plan = single_plan(old_root);
    plan.providers.push_back(provider(old_child, "b", "child"));
    plan.claimed_construction_order = {"a", "b"};
    auto current = prepared(old_catalog, plan);
    auto realized = k::realize(current);
    REQUIRE(realized);
    auto &session = realized.value();
    auto root_handle = session.root_service<Number>("a", "number");
    auto child_handle = session.root_service<Number>("b", "number");
    k::FactoryCatalog next_catalog;
    REQUIRE(next_catalog.register_factory(new_root));
    REQUIRE(next_catalog.register_factory(new_child));
    REQUIRE(next_catalog.freeze());
    plan.providers[1] = provider(new_child, "b", "child");
    auto next = prepared(next_catalog, plan);
    std::shared_ptr<TestFactory> mutated = old_root;
    bool type_mutation = false;
    bool throws = false;
    SUBCASE("actual retained identity") {
        mutated = old_root;
    }
    SUBCASE("prepared retained identity") {
        mutated = new_root;
    }
    SUBCASE("actual retained type") {
        mutated = old_root;
        type_mutation = true;
    }
    SUBCASE("prepared retained type") {
        mutated = new_root;
        type_mutation = true;
    }
    SUBCASE("actual retained declaration throws") {
        mutated = old_root;
        throws = true;
    }
    new_child->build = [&](k::ConstructionContext &context) {
        auto effect = std::make_unique<TestEffect>(log, "mutate-root");
        effect->on_commit = [&] {
            if (throws) {
                mutated->declaration_throws = true;
            } else if (type_mutation) {
                mutated->metadata.offers[0].native_type = &typeid(OtherNumber);
            } else {
                mutated->metadata.identity_bytes = "mutated";
            }
        };
        REQUIRE(context.adopt_effect(std::move(effect)));
        return InstanceResult::success(
            std::make_unique<TestInstance>(log, "b", 7, std::vector<std::string>{"number"}));
    };
    auto failed = session.replace_suffix("child", next);
    REQUIRE_FALSE(failed);
    CHECK(failed.error().code == (type_mutation ? "kernel.lifecycle.service_type_mismatch"
                                                : "kernel.lifecycle.factory_identity_mismatch"));
    CHECK(root_handle);
    CHECK(child_handle);
    CHECK(session.root_service<Number>("a", "number").try_get() == root_handle.try_get());
    CHECK(session.root_service<Number>("b", "number").try_get() == child_handle.try_get());
    CHECK(session.generation("child").value() == 1);
    CHECK(old_child->calls == 1);
    CHECK(new_root->calls == 0);
    CHECK(event(log, "rollback:mutate-root") < event(log, "instance-destroy:b"));
}

TEST_CASE(
    "effect adoption allocation failure compensates incoming ownership before its destruction") {
    Log log;
    log.reserve(80);
    auto factory = std::make_shared<TestFactory>(log, "factory");
    bool terminal_before_destructor = false;
    bool ignored_failed_adoption = false;
    factory->build = [&](k::ConstructionContext &context) {
        auto instance =
            std::make_unique<TestInstance>(log, "a", 3, std::vector<std::string>{"number"});
        auto effect = std::make_unique<TestEffect>(log, "incoming");
        bool rolled_back = false;
        effect->on_rollback = [&] { rolled_back = true; };
        effect->on_destroy = [&] { terminal_before_destructor = rolled_back; };
        auto adopted = [&] {
            allocation_fault::OneShotFailure failure;
            return context.adopt_effect(std::move(effect));
        }();
        ignored_failed_adoption = !adopted;
        // A successful factory result does not erase the sticky failed adoption.
        return InstanceResult::success(std::move(instance));
    };
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    auto realized = k::realize(prepared(catalog, single_plan(factory)));
    REQUIRE_FALSE(realized);
    CHECK(ignored_failed_adoption);
    CHECK(terminal_before_destructor);
    CHECK(realized.error().code == "kernel.lifecycle.effect_adoption_failed");
    CHECK(event(log, "rollback:incoming") < event(log, "effect-destroy:incoming"));
    CHECK(event(log, "effect-destroy:incoming") < event(log, "instance-destroy:a"));
}

TEST_CASE("allocation exceptions after effect staging and during postcommit metadata preserve "
          "rollback guards") {
    Log log;
    log.reserve(80);
    auto factory = std::make_shared<TestFactory>(log, "factory");
    bool during_construct = true;
    SUBCASE("construction bad alloc") {
        during_construct = true;
    }
    SUBCASE("postcommit declaration bad alloc") {
        during_construct = false;
    }
    factory->build = [&](k::ConstructionContext &context) -> InstanceResult {
        auto effect = std::make_unique<TestEffect>(log, "allocation");
        effect->on_commit = [&] {
            if (!during_construct) {
                factory->on_declaration = [] { throw std::bad_alloc{}; };
            }
        };
        REQUIRE(context.adopt_effect(std::move(effect)));
        if (during_construct) {
            throw std::bad_alloc{};
        }
        return InstanceResult::success(
            std::make_unique<TestInstance>(log, "a", 3, std::vector<std::string>{"number"}));
    };
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    auto realized = k::realize(prepared(catalog, single_plan(factory)));
    REQUIRE_FALSE(realized);
    CHECK(realized.error().code == (during_construct
                                        ? "kernel.lifecycle.construction_failed"
                                        : "kernel.lifecycle.factory_identity_mismatch"));
    CHECK(event(log, "rollback:allocation") < event(log, "effect-destroy:allocation"));
    if (!during_construct) {
        CHECK(event(log, "effect-destroy:allocation") < event(log, "instance-destroy:a"));
    }
}

TEST_CASE("recursive lifecycle control reports state and cleanup invalidates each retiring control "
          "before callbacks") {
    Log log;
    log.reserve(140);
    auto root = std::make_shared<TestFactory>(log, "root");
    auto child = std::make_shared<TestFactory>(log, "child");
    add_effects(root);
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(root));
    REQUIRE(catalog.register_factory(child));
    REQUIRE(catalog.freeze());
    auto plan = single_plan(root);
    plan.providers.push_back(provider(child, "b", "child"));
    plan.providers.back().required_services = {{"number", &typeid(Number)}};
    plan.bindings.push_back({{"provider", "b"}, "number", "a"});
    plan.claimed_construction_order = {"a", "b"};
    auto snapshot = prepared(catalog, plan);
    std::optional<k::CompositionSession> session;
    k::BorrowedService<Number> child_borrow;
    k::BorrowedService<Number> root_borrow;
    bool saw_construct_state = false;
    bool saw_commit_state = false;
    bool saw_dispose_state = false;
    bool saw_effect_destructor = false;
    bool saw_instance_destructor = false;
    bool stopping_requested = false;
    child->build = [&](k::ConstructionContext &context) {
        if (session && context.generation() > 1) {
            session->stop();
            auto nested = session->replace_suffix("child", snapshot);
            saw_construct_state =
                !nested && nested.error().code == "kernel.lifecycle.operation_in_progress";
        }
        auto effect = std::make_unique<TestEffect>(log, "child");
        effect->on_commit = [&] {
            if (session) {
                session->stop();
                auto nested = session->replace_suffix("child", snapshot);
                saw_commit_state =
                    !nested && nested.error().code == "kernel.lifecycle.operation_in_progress";
            }
        };
        effect->on_dispose = [&] {
            REQUIRE(session);
            // Dependencies remain alive until later reverse-order retirement;
            // only the retiring provider's own control has been invalidated.
            CHECK(root_borrow);
            if (stopping_requested) {
                CHECK_FALSE(child_borrow);
                auto nested = session->replace_suffix("child", snapshot);
                saw_dispose_state = !nested && nested.error().code == "kernel.lifecycle.stopped";
            } else {
                auto nested = session->replace_suffix("child", snapshot);
                CHECK_FALSE(nested);
                CHECK(nested.error().code == "kernel.lifecycle.operation_in_progress");
            }
            session->stop();
        };
        effect->on_destroy = [&] {
            if (saw_dispose_state) {
                CHECK(root_borrow);
                CHECK_FALSE(child_borrow);
                saw_effect_destructor = true;
            }
        };
        REQUIRE(context.adopt_effect(std::move(effect)));
        auto instance =
            std::make_unique<TestInstance>(log, "b", 2, std::vector<std::string>{"number"});
        instance->on_destroy = [&] {
            if (saw_dispose_state) {
                CHECK(root_borrow);
                CHECK_FALSE(child_borrow);
                saw_instance_destructor = true;
            }
        };
        return InstanceResult::success(std::move(instance));
    };
    auto realized = k::realize(snapshot);
    REQUIRE(realized);
    session.emplace(std::move(realized).value());
    root_borrow = session->root_service<Number>("a", "number");
    child_borrow = session->root_service<Number>("b", "number");
    REQUIRE(root_borrow);
    REQUIRE(child_borrow);
    // Retiring old child cleanup runs while state is replacing, not stopping.
    // Disable disposal assertions for that first cleanup to inspect stop below.
    REQUIRE(session->replace_suffix("child", snapshot));
    CHECK(saw_construct_state);
    CHECK(saw_commit_state);
    child_borrow = session->root_service<Number>("b", "number");
    REQUIRE(child_borrow);
    stopping_requested = true;
    session->stop();
    CHECK(saw_dispose_state);
    CHECK(saw_effect_destructor);
    CHECK(saw_instance_destructor);
    CHECK_FALSE(root_borrow);
    CHECK(session->stopped());
}

TEST_CASE("callbacks may move and destroy the wrapper during candidate construction or commit") {
    Log log;
    log.reserve(120);
    auto factory = std::make_shared<TestFactory>(log, "factory");
    add_effects(factory);
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    auto snapshot = prepared(catalog, single_plan(factory));
    auto realized = k::realize(snapshot);
    REQUIRE(realized);
    std::optional<k::CompositionSession> session;
    session.emplace(std::move(realized).value());
    auto old = session->root_service<Number>("a", "number");
    bool at_commit = false;
    SUBCASE("move and destroy during construction") {
        at_commit = false;
    }
    SUBCASE("move and destroy during commit") {
        at_commit = true;
    }
    const auto move_destroy = [&] {
        REQUIRE(session);
        auto moved = std::move(*session);
        CHECK(session->stopped());
        CHECK_FALSE(session->frozen());
        CHECK_FALSE(session->root_service<Number>("a", "number"));
        session.reset();
        // moved's destructor sees replacing state; the public operation's local
        // shared reference keeps the transaction alive until it returns.
    };
    factory->build = [&](k::ConstructionContext &context) {
        auto effect = std::make_unique<TestEffect>(log, "new");
        if (at_commit) {
            effect->on_commit = move_destroy;
        }
        REQUIRE(context.adopt_effect(std::move(effect)));
        if (!at_commit) {
            move_destroy();
        }
        return InstanceResult::success(
            std::make_unique<TestInstance>(log, "new-a", 5, std::vector<std::string>{"number"}));
    };
    log.clear();
    auto status = session->replace_suffix("root", snapshot);
    REQUIRE(status);
    CHECK_FALSE(session);
    CHECK_FALSE(old);
    CHECK(event(log, "commit:new") < event(log, "dispose:a2"));
    CHECK(event(log, "dispose:a1") < event(log, "dispose:new"));
    CHECK(event(log, "effect-destroy:new") < event(log, "instance-destroy:new-a"));
    CHECK(std::count(log.begin(), log.end(), "instance-destroy:a") == 1);
    CHECK(std::count(log.begin(), log.end(), "instance-destroy:new-a") == 1);
}

TEST_CASE("stopping a session needs no allocation and hides retiring records") {
    // TestInstance logs its destruction, which would allocate while measured.
    struct SilentInstance final : k::ProviderInstance {
        Number number;
        std::optional<k::CompositionSession> *session = nullptr;
        std::size_t *observed = nullptr;
        ~SilentInstance() override { *observed = (*session)->provider_count(); }
        void *query_service(std::string_view, const std::type_info &type) noexcept override {
            return k::typed_service(number, type);
        }
    };
    Log log;
    auto factory = std::make_shared<TestFactory>(log, "factory");
    std::optional<k::CompositionSession> session;
    std::size_t observed_count = 99;
    factory->build = [&](k::ConstructionContext &) {
        auto instance = std::make_unique<SilentInstance>();
        instance->session = &session;
        instance->observed = &observed_count;
        return InstanceResult::success(std::move(instance));
    };
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    auto plan = single_plan(factory);
    auto realized = k::realize(prepared(catalog, plan));
    REQUIRE(realized);
    session.emplace(std::move(realized).value());
    CHECK(session->provider_count() == 1);
    {
        // An escaping bad_alloc would terminate instead of failing a check.
        allocation_fault::OneShotFailure failure;
        session->stop();
        CHECK(allocation_fault::fail_next);
    }
    CHECK(session->stopped());
    CHECK(observed_count == 0);
    CHECK(session->provider_count() == 0);
}

TEST_CASE("wrapper destruction exposes an inert wrapper to recursive cleanup") {
    Log log;
    log.reserve(50);
    auto factory = std::make_shared<TestFactory>(log, "factory");
    std::optional<k::CompositionSession> session;
    k::CompositionSession *wrapper = nullptr;
    bool inert = false;
    factory->build = [&](k::ConstructionContext &context) {
        auto effect = std::make_unique<TestEffect>(log, "destruction");
        effect->on_dispose = [&] {
            REQUIRE(wrapper);
            inert = wrapper->stopped() && !wrapper->frozen() && wrapper->provider_count() == 0;
            auto moved = std::move(*wrapper);
            CHECK(moved.stopped());
            moved.stop();
        };
        REQUIRE(context.adopt_effect(std::move(effect)));
        return InstanceResult::success(
            std::make_unique<TestInstance>(log, "a", 2, std::vector<std::string>{"number"}));
    };
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    auto realized = k::realize(prepared(catalog, single_plan(factory)));
    REQUIRE(realized);
    session.emplace(std::move(realized).value());
    wrapper = &*session;
    session.reset();
    CHECK(inert);
    CHECK(std::count(log.begin(), log.end(), "dispose:destruction") == 1);
}

TEST_CASE("a required root service lookup names why it failed") {
    Log log;
    log.reserve(80);
    auto factory = std::make_shared<TestFactory>(log, "factory");
    TestInstance *instance = nullptr;
    std::optional<k::CompositionSession> session;
    const auto require_code = [&](std::string_view id, std::string_view key) {
        const auto found = session->require_root_service<Number>(id, key);
        REQUIRE_FALSE(found);
        CHECK(found.error().subject == id);
        CHECK_FALSE(session->root_service<Number>(id, key));
        return found.error().code;
    };
    std::string code_during_replacement;
    factory->build = [&](k::ConstructionContext &) {
        if (session) {
            code_during_replacement = require_code("a", "number");
        }
        auto created =
            std::make_unique<TestInstance>(log, "a", 4, std::vector<std::string>{"number"});
        instance = created.get();
        return InstanceResult::success(std::move(created));
    };
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    const auto snapshot = prepared(catalog, single_plan(factory));
    auto realized = k::realize(snapshot);
    REQUIRE(realized);
    session.emplace(std::move(realized).value());

    const auto found = session->require_root_service<Number>("a", "number");
    REQUIRE(found);
    CHECK(found.value().try_get() == &instance->number);
    CHECK(require_code("missing", "number") == "kernel.lifecycle.unknown_provider");
    CHECK(require_code("a", "unselected") == "kernel.lifecycle.service_not_offered");
    const auto mistyped = session->require_root_service<OtherNumber>("a", "number");
    REQUIRE_FALSE(mistyped);
    CHECK(mistyped.error().code == "kernel.lifecycle.service_type_mismatch");
    CHECK(mistyped.error().detail == "number");
    instance->query_enabled = false;
    CHECK(require_code("a", "number") == "kernel.lifecycle.service_unavailable");

    REQUIRE(session->replace_suffix("root", snapshot));
    CHECK(code_during_replacement == "kernel.lifecycle.operation_in_progress");
    CHECK_FALSE(found.value());

    SUBCASE("stopped session") {
        session->stop();
    }
    SUBCASE("query callback stops the session it is answering for") {
        instance->on_query = [&] { session->stop(); };
    }
    SUBCASE("moved-from session") {
        const auto moved = std::move(*session);
    }
    CHECK(require_code("a", "number") == "kernel.lifecycle.stopped");
}

TEST_CASE("root and bound query callbacks retain instances until the outermost lookup returns") {
    Log log;
    log.reserve(80);
    auto factory = std::make_shared<TestFactory>(log, "factory");
    TestInstance *instance = nullptr;
    factory->build = [&](k::ConstructionContext &) {
        auto created =
            std::make_unique<TestInstance>(log, "a", 4, std::vector<std::string>{"number"});
        instance = created.get();
        return InstanceResult::success(std::move(created));
    };
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    auto snapshot = prepared(catalog, single_plan(factory));
    auto realized = k::realize(snapshot);
    REQUIRE(realized);
    std::optional<k::CompositionSession> session;
    session.emplace(std::move(realized).value());
    auto previous = session->root_service<Number>("a", "number");
    REQUIRE(previous);
    bool instance_destroyed = false;
    instance->on_destroy = [&] { instance_destroyed = true; };
    bool bound = false;
    bool destroy = false;
    bool replace = false;
    bool nested = false;
    SUBCASE("root stop") {
        bound = false;
        destroy = false;
    }
    SUBCASE("bound stop") {
        bound = true;
        destroy = false;
    }
    SUBCASE("root move and destroy") {
        bound = false;
        destroy = true;
    }
    SUBCASE("bound move and destroy") {
        bound = true;
        destroy = true;
    }
    SUBCASE("root replaces its own generation") {
        bound = false;
        replace = true;
    }
    SUBCASE("bound replaces its own generation") {
        bound = true;
        replace = true;
    }
    SUBCASE("root nested lookup requests stop") {
        nested = true;
    }
    SUBCASE("bound nested lookup requests stop") {
        bound = true;
        nested = true;
    }
    instance->on_query = [&] {
        if (replace) {
            const auto rejected = session->replace_suffix("root", snapshot);
            CHECK_FALSE(rejected);
            if (!rejected) {
                CHECK(rejected.error().code == "kernel.lifecycle.operation_in_progress");
            }
            CHECK(session->generation("root").value() == 1);
        } else if (destroy) {
            auto moved = std::move(*session);
            CHECK(session->stopped());
            session.reset();
        } else if (nested) {
            instance->on_query = [&] {
                session->stop();
                CHECK_FALSE(instance_destroyed);
            };
            const auto inner = bound ? session->root_service<Number>("a", "number")
                                     : session->service_for<Number>({"view", "reader"}, "number");
            CHECK(inner.valid());
        } else {
            session->stop();
        }
        // Observe lifetime independently before reading a member: the old
        // implementation destroyed the instance inside the callback.
        CHECK_FALSE(instance_destroyed);
        if (!instance_destroyed) {
            CHECK(instance->number.value == 4);
        }
    };
    auto queried = bound ? session->service_for<Number>({"view", "reader"}, "number")
                         : session->root_service<Number>("a", "number");
    if (replace) {
        CHECK(queried.valid());
        CHECK(previous.valid());
        CHECK_FALSE(instance_destroyed);
        CHECK(session->frozen());
        CHECK(session->generation("root").value() == 1);
        // The same operation succeeds after query_service has unwound.
        REQUIRE(session->replace_suffix("root", snapshot));
        CHECK(instance_destroyed);
        CHECK_FALSE(queried);
        CHECK_FALSE(previous);
        CHECK(session->root_service<Number>("a", "number"));
        CHECK(session->generation("root").value() == 2);
    } else {
        CHECK_FALSE(queried);
        CHECK_FALSE(previous);
        CHECK(instance_destroyed);
        CHECK((destroy ? !session : session->stopped()));
    }
    CHECK(std::count(log.begin(), log.end(), "instance-destroy:a") == 1);
}

TEST_CASE(
    "cross-thread lifecycle transactions serialize without claiming concurrent borrow safety") {
    Log log;
    log.reserve(120);
    auto factory = std::make_shared<TestFactory>(log, "factory");
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    auto snapshot = prepared(catalog, single_plan(factory));
    auto realized = k::realize(snapshot);
    REQUIRE(realized);
    auto &session = realized.value();
    std::mutex gate;
    std::condition_variable condition;
    bool first_inside = false;
    bool release_first = false;
    std::atomic<bool> second_entered{false};
    std::atomic<int> active_constructors{0};
    std::atomic<int> peak_constructors{0};
    std::vector<std::uint64_t> observed;
    factory->build = [&](k::ConstructionContext &context) {
        const auto active = ++active_constructors;
        peak_constructors.store(std::max(peak_constructors.load(), active));
        observed.push_back(context.generation());
        if (context.generation() == 2) {
            std::unique_lock lock(gate);
            first_inside = true;
            condition.notify_all();
            condition.wait(lock, [&] { return release_first; });
        } else {
            second_entered = true;
        }
        --active_constructors;
        return InstanceResult::success(
            std::make_unique<TestInstance>(log, "a", 2, std::vector<std::string>{"number"}));
    };
    auto first =
        std::async(std::launch::async, [&] { return session.replace_suffix("root", snapshot); });
    {
        std::unique_lock lock(gate);
        const bool entered =
            condition.wait_for(lock, std::chrono::seconds(5), [&] { return first_inside; });
        if (!entered) {
            release_first = true;
        }
        CHECK(entered);
    }
    std::promise<void> second_started;
    auto started = second_started.get_future();
    auto second = std::async(std::launch::async, [&] {
        second_started.set_value();
        return session.replace_suffix("root", snapshot);
    });
    started.wait();
    CHECK_FALSE(second_entered.load());
    CHECK(second.wait_for(std::chrono::milliseconds(25)) == std::future_status::timeout);
    {
        std::lock_guard lock(gate);
        release_first = true;
    }
    condition.notify_all();
    REQUIRE(first.get());
    REQUIRE(second.get());
    CHECK(peak_constructors == 1);
    CHECK(observed == std::vector<std::uint64_t>{2, 3});
    CHECK(session.generation("root").value() == 3);
}

struct Label {
    virtual ~Label() = default;
    virtual int label() const = 0;
};
struct Weight {
    virtual ~Weight() = default;
    virtual int weight() const = 0;
};
// Neither service base shares the ProviderInstance address.
struct SelfServingInstance final : k::ProviderInstance, Label, Weight {
    int label() const override { return 11; }
    int weight() const override { return 22; }
    void *query_service(std::string_view key, const std::type_info &type) noexcept override {
        if (key == "label") {
            return k::typed_service<Label>(*this, type);
        }
        if (key == "weight") {
            return k::typed_service<Weight>(*this, type);
        }
        // The declared type is Label, but T is deduced as the concrete class.
        return key == "deduced" ? k::typed_service(*this, type) : nullptr;
    }
};

TEST_CASE("typed service results convert to the exact base and refuse every other type") {
    Log log;
    auto factory = std::make_shared<TestFactory>(log, "self-serving");
    factory->build = [](k::ConstructionContext &) {
        return InstanceResult::success(std::make_unique<SelfServingInstance>());
    };
    factory->metadata.offers = {
        {"label", &typeid(Label)}, {"weight", &typeid(Weight)}, {"deduced", &typeid(Label)}};
    k::FactoryCatalog catalog;
    REQUIRE(catalog.register_factory(factory));
    REQUIRE(catalog.freeze());
    k::LifecyclePlan plan;
    plan.scopes.ancestor_first = {"root"};
    plan.providers = {provider(factory, "a")};
    plan.claimed_construction_order = {"a"};
    SUBCASE("converted bases are callable") {
        plan.providers[0].offered_services = {"label", "weight"};
        auto realized = k::realize(prepared(catalog, plan));
        REQUIRE(realized);
        const auto label = realized.value().root_service<Label>("a", "label");
        const auto weight = realized.value().root_service<Weight>("a", "weight");
        REQUIRE(label);
        REQUIRE(weight);
        CHECK(label.try_get()->label() == 11);
        CHECK(weight.try_get()->weight() == 22);
    }
    SUBCASE("a type other than the declared one fails realization instead of a call") {
        plan.providers[0].offered_services = {"deduced"};
        auto realized = k::realize(prepared(catalog, plan));
        REQUIRE_FALSE(realized);
        CHECK(realized.error().code == "kernel.lifecycle.service_unavailable");
        CHECK(realized.error().detail == "deduced");
    }
}

TEST_CASE("replacement generation staging checks the full uint64 suffix before any increment") {
    const auto maximum = std::numeric_limits<std::uint64_t>::max();
    std::vector<std::uint64_t> staged{maximum, 1, maximum - 1};
    REQUIRE(k::detail::advance_scope_generations(staged, 1));
    CHECK(staged == std::vector<std::uint64_t>{maximum, 2, maximum});
    const auto previous = staged;
    CHECK_FALSE(k::detail::advance_scope_generations(staged, 1));
    CHECK(staged == previous);
    CHECK_FALSE(k::detail::advance_scope_generations(staged, 0));
    CHECK(staged == previous);
    CHECK(k::detail::advance_scope_generations(staged, staged.size()));
    CHECK(staged == previous);
    CHECK_FALSE(k::detail::advance_scope_generations(staged, staged.size() + 1));
    std::vector<std::uint64_t> above_signed{
        static_cast<std::uint64_t>(std::numeric_limits<std::int64_t>::max())};
    REQUIRE(k::detail::advance_scope_generations(above_signed, 0));
    CHECK(above_signed[0] == (std::uint64_t{1} << 63));
}

} // namespace
