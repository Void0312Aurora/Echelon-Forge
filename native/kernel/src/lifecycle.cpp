#include "echelon_forge/kernel/lifecycle.h"
#include "echelon_forge/kernel/text.h"
#include "lifecycle_generation.h"

#include <algorithm>
#include <exception>
#include <functional>
#include <map>
#include <mutex>
#include <optional>
#include <set>
#include <tuple>
#include <utility>

namespace echelon_forge::kernel {
namespace {

using BindingKey = std::tuple<std::string, std::string, std::string>;
using ServiceKey = std::pair<std::string, std::string>;
using ServiceKeyView = std::pair<std::string_view, std::string_view>;
struct ServiceKeyLess {
    using is_transparent = void;
    [[nodiscard]] bool operator()(const ServiceKeyView &left,
                                  const ServiceKeyView &right) const noexcept {
        return left < right;
    }
};
using TypeMap = std::map<std::string, const std::type_info *, Utf8Less>;
using BindingMap = std::map<BindingKey, std::string>;

[[nodiscard]] Diagnostic error(std::string_view code, std::string subject, std::string detail,
                               std::string path = {}) {
    return {std::string(code), std::move(path), std::move(subject), std::move(detail)};
}
[[nodiscard]] Status fail(std::string_view code, std::string subject, std::string detail,
                          std::string path = {}) {
    return Status::failure(error(code, std::move(subject), std::move(detail), std::move(path)));
}
[[nodiscard]] bool valid_key(const DeclarationKey &key) noexcept {
    return valid_utf8_name(key.namespace_name) && valid_utf8_name(key.local_id) &&
           (!key.exact_version || valid_utf8_name(*key.exact_version));
}
[[nodiscard]] bool valid_type(const std::type_info *type) noexcept {
    return type && *type != typeid(void);
}
[[nodiscard]] bool same_type(const std::type_info *left, const std::type_info *right) noexcept {
    return left && right && *left == *right;
}

struct CatalogEntry {
    FactoryDeclaration declaration;
    std::shared_ptr<ProviderFactory> factory;
};

// Enumeration is complete; equality is a key/type set, not vector order or RTTI
// pointer identity. The copied snapshot is canonicalized once at registration.
[[nodiscard]] Status normalize_offers(FactoryDeclaration &declaration, std::string_view code) {
    std::sort(declaration.offers.begin(), declaration.offers.end(),
              [](const auto &left, const auto &right) { return Utf8Less{}(left.key, right.key); });
    for (std::size_t index = 0; index < declaration.offers.size(); ++index) {
        const auto &offer = declaration.offers[index];
        if (!valid_utf8_name(offer.key) || !valid_type(offer.native_type)) {
            return fail(code, declaration.key.local_id, "invalid service key or native type");
        }
        if (index && declaration.offers[index - 1].key == offer.key) {
            return fail(code, declaration.key.local_id,
                        "duplicate service declaration: " + offer.key);
        }
    }
    return Status::success();
}

[[nodiscard]] const std::type_info *offered_type(const FactoryDeclaration &declaration,
                                                 std::string_view key) noexcept {
    const auto found = std::lower_bound(declaration.offers.begin(), declaration.offers.end(), key,
                                        [](const ServiceDeclaration &offer, std::string_view name) {
                                            return Utf8Less{}(offer.key, name);
                                        });
    return found != declaration.offers.end() && found->key == key ? found->native_type : nullptr;
}

[[nodiscard]] Status check_factory(const FactoryDeclaration &snapshot,
                                   const std::shared_ptr<ProviderFactory> &factory,
                                   const std::string &provider_id) {
    if (!factory) {
        return fail("kernel.lifecycle.factory_not_found", provider_id,
                    "selected factory is absent");
    }
    try {
        auto live = factory->declaration();
        if (live.key != snapshot.key || live.identity_bytes != snapshot.identity_bytes) {
            return fail("kernel.lifecycle.factory_identity_mismatch", provider_id,
                        "factory identity changed after catalog registration");
        }
        auto normalized = normalize_offers(live, "kernel.lifecycle.service_type_mismatch");
        if (!normalized) {
            auto diagnostic = normalized.error();
            diagnostic.subject = provider_id;
            return Status::failure(std::move(diagnostic));
        }
        if (live.offers.size() != snapshot.offers.size()) {
            return fail("kernel.lifecycle.service_type_mismatch", provider_id,
                        "complete offered service set changed");
        }
        for (std::size_t index = 0; index < live.offers.size(); ++index) {
            if (live.offers[index].key != snapshot.offers[index].key ||
                !same_type(live.offers[index].native_type, snapshot.offers[index].native_type)) {
                return fail("kernel.lifecycle.service_type_mismatch", provider_id,
                            "offered native service type changed");
            }
        }
    } catch (const std::exception &exception) {
        return fail("kernel.lifecycle.factory_identity_mismatch", provider_id, exception.what());
    } catch (...) {
        return fail("kernel.lifecycle.factory_identity_mismatch", provider_id,
                    "factory declaration threw an unknown exception");
    }
    return Status::success();
}

[[nodiscard]] BindingKey binding_key(const ConsumerKey &consumer, std::string_view service) {
    return {consumer.kind, consumer.id, std::string(service)};
}

void release_effects(std::vector<std::unique_ptr<LifecycleEffect>> &effects,
                     bool rollback) noexcept {
    while (!effects.empty()) {
        auto effect = std::move(effects.back());
        effects.pop_back();
        if (rollback) {
            effect->rollback();
        } else {
            effect->dispose();
        }
        // Destroy each effect immediately in reverse adoption order, while its
        // provider instance and prerequisites are still alive.
        effect.reset();
    }
}

} // namespace

struct FactoryCatalog::Impl {
    DeclarationIndex declarations;
    std::shared_ptr<const FrozenDeclarations> frozen_declarations;
    std::vector<std::shared_ptr<const CatalogEntry>> entries;
};

FactoryCatalog::FactoryCatalog() : impl_(std::make_unique<Impl>()) {}
FactoryCatalog::~FactoryCatalog() = default;
FactoryCatalog::FactoryCatalog(FactoryCatalog &&) noexcept = default;
FactoryCatalog &FactoryCatalog::operator=(FactoryCatalog &&) noexcept = default;

Status FactoryCatalog::register_factory(std::shared_ptr<ProviderFactory> factory) {
    if (!impl_ || impl_->frozen_declarations || impl_->declarations.frozen()) {
        return fail("kernel.catalog.frozen", {}, "factory catalog is frozen or moved from");
    }
    if (!factory) {
        return fail("kernel.catalog.invalid_factory", {}, "factory must not be null");
    }
    FactoryDeclaration declaration;
    try {
        declaration = factory->declaration();
    } catch (const std::exception &exception) {
        return fail("kernel.catalog.invalid_factory", {}, exception.what());
    } catch (...) {
        return fail("kernel.catalog.invalid_factory", {},
                    "factory declaration threw an unknown exception");
    }
    if (!valid_key(declaration.key) || declaration.identity_bytes.empty()) {
        return fail("kernel.catalog.invalid_factory", declaration.key.local_id,
                    "factory key and nonempty identity bytes are required");
    }
    auto offers = normalize_offers(declaration, "kernel.catalog.invalid_factory");
    if (!offers) {
        return offers;
    }

    // All potentially allocating catalog work precedes the index append. The
    // final shared_ptr insertion cannot throw after reserve; the common index
    // provides the atomic duplicate/key admission, rather than a second index.
    auto entry =
        std::make_shared<CatalogEntry>(CatalogEntry{std::move(declaration), std::move(factory)});
    if (impl_->entries.size() == impl_->entries.capacity()) {
        impl_->entries.reserve(std::max<std::size_t>(8, impl_->entries.size() * 2));
    }
    DeclarationRecord record{entry->declaration.key, "factory",
                             entry->declaration.key.namespace_name, std::nullopt,
                             impl_->entries.size()};
    auto registered = impl_->declarations.register_raw(std::move(record));
    if (!registered) {
        return registered;
    }
    impl_->entries.push_back(std::move(entry));
    return Status::success();
}

Status FactoryCatalog::freeze() {
    if (!impl_) {
        return fail("kernel.catalog.frozen", {}, "catalog was moved from");
    }
    if (impl_->frozen_declarations) {
        return Status::success();
    }
    // Allocate the snapshot holder before the irreversible index freeze.
    auto holder = std::make_shared<std::optional<FrozenDeclarations>>();
    auto frozen = impl_->declarations.freeze();
    if (!frozen) {
        return Status::failure(frozen.error());
    }
    holder->emplace(std::move(frozen).value());
    impl_->frozen_declarations =
        std::shared_ptr<const FrozenDeclarations>(holder, &holder->value());
    return Status::success();
}

bool FactoryCatalog::frozen() const noexcept {
    return impl_ && static_cast<bool>(impl_->frozen_declarations);
}
const FactoryDeclaration *FactoryCatalog::declaration(const DeclarationKey &key) const noexcept {
    if (!impl_) {
        return nullptr;
    }
    const auto *record = impl_->declarations.find(key);
    return record ? &impl_->entries[record->payload_index]->declaration : nullptr;
}
std::vector<DeclarationKey> FactoryCatalog::keys() const {
    std::vector<DeclarationKey> result;
    if (impl_) {
        result.reserve(impl_->entries.size());
        for (const auto &entry : impl_->entries) {
            result.push_back(entry->declaration.key);
        }
    }
    return result;
}

namespace detail {
struct PreparedLifecycleData {
    LifecyclePlan plan;
    std::shared_ptr<const FrozenDeclarations> declarations;
    std::map<std::string, std::size_t, Utf8Less> provider_indices;
    std::map<std::string, std::size_t, Utf8Less> scope_indices;
    std::map<std::string, std::shared_ptr<const CatalogEntry>, Utf8Less> factories;
    std::map<ServiceKey, const std::type_info *, ServiceKeyLess> service_types;
    std::map<BindingKey, const std::type_info *> requirements;
    BindingMap bindings;
    std::vector<DependencyEdge> edges;
    std::vector<std::string> order;

    [[nodiscard]] const ProviderSpec *provider(std::string_view id) const noexcept {
        const auto found = provider_indices.find(id);
        return found == provider_indices.end() ? nullptr : &plan.providers[found->second];
    }
    [[nodiscard]] const std::type_info *service_type(std::string_view provider_id,
                                                     std::string_view key) const noexcept {
        const auto found = service_types.find(ServiceKeyView{provider_id, key});
        return found == service_types.end() ? nullptr : found->second;
    }
};
} // namespace detail

Result<PreparedLifecyclePlan> prepare_lifecycle(LifecyclePlan plan, const FactoryCatalog &catalog) {
    using PreparedResult = Result<PreparedLifecyclePlan>;
    if (!catalog.frozen()) {
        return PreparedResult::failure(
            error("kernel.catalog.not_frozen", {}, "catalog must be frozen"));
    }
    auto prepared = std::make_shared<detail::PreparedLifecycleData>();
    prepared->plan = std::move(plan);
    prepared->declarations = catalog.impl_->frozen_declarations;
    const auto reject = [](std::string_view code, std::string subject, std::string detail) {
        return PreparedResult::failure(error(code, std::move(subject), std::move(detail)));
    };
    if (prepared->plan.scopes.ancestor_first.empty()) {
        return reject("kernel.lifecycle.invalid_scope", {},
                      "a finite nonempty linear scope layout is required");
    }
    for (std::size_t index = 0; index < prepared->plan.scopes.ancestor_first.size(); ++index) {
        const auto &scope = prepared->plan.scopes.ancestor_first[index];
        if (!valid_utf8_name(scope) || !prepared->scope_indices.emplace(scope, index).second) {
            return reject("kernel.lifecycle.invalid_scope", scope,
                          "scope keys must be distinct UTF-8 names");
        }
    }

    const auto add_requirements =
        [&](const ConsumerKey &consumer,
            const std::vector<ServiceRequirement> &requirements) -> Status {
        for (const auto &requirement : requirements) {
            if (!valid_utf8_name(requirement.key) || !valid_type(requirement.native_type)) {
                return fail("kernel.lifecycle.invalid_requirement", consumer.id,
                            "service requirement needs a valid key and non-void native type");
            }
            if (!prepared->requirements
                     .emplace(binding_key(consumer, requirement.key), requirement.native_type)
                     .second) {
                return fail("kernel.lifecycle.duplicate_requirement", consumer.id, requirement.key);
            }
        }
        return Status::success();
    };

    TypeMap common_service_types;
    std::vector<std::string> nodes;
    nodes.reserve(prepared->plan.providers.size());
    for (std::size_t index = 0; index < prepared->plan.providers.size(); ++index) {
        const auto &provider = prepared->plan.providers[index];
        if (!valid_utf8_name(provider.provider_id) || !valid_key(provider.factory_key)) {
            return reject("kernel.lifecycle.invalid_provider", provider.provider_id,
                          "provider id and factory key must be valid UTF-8 names");
        }
        if (!prepared->provider_indices.emplace(provider.provider_id, index).second) {
            return reject("kernel.lifecycle.duplicate_provider", provider.provider_id,
                          "duplicate provider id");
        }
        if (!prepared->scope_indices.contains(provider.scope)) {
            return reject("kernel.lifecycle.invalid_scope", provider.provider_id, provider.scope);
        }
        const auto *declaration = prepared->declarations->find(provider.factory_key);
        if (!declaration || declaration->payload_index >= catalog.impl_->entries.size()) {
            return reject("kernel.lifecycle.factory_not_found", provider.provider_id,
                          "exact factory declaration key was not registered");
        }
        const auto &entry = catalog.impl_->entries[declaration->payload_index];
        if (entry->declaration.identity_bytes != provider.expected_identity_bytes) {
            return reject("kernel.lifecycle.factory_identity_mismatch", provider.provider_id,
                          "expected identity bytes do not match the catalog snapshot");
        }
        auto live = check_factory(entry->declaration, entry->factory, provider.provider_id);
        if (!live) {
            return PreparedResult::failure(live.error());
        }
        prepared->factories.emplace(provider.provider_id, entry);
        for (const auto &key : provider.offered_services) {
            if (!valid_utf8_name(key)) {
                return reject("kernel.lifecycle.invalid_service", provider.provider_id, key);
            }
            const auto *type = offered_type(entry->declaration, key);
            if (!type) {
                return reject("kernel.lifecycle.service_not_offered", provider.provider_id, key);
            }
            if (!prepared->service_types.emplace(ServiceKey{provider.provider_id, key}, type)
                     .second) {
                return reject("kernel.lifecycle.duplicate_service", provider.provider_id, key);
            }
            const auto [common, inserted] = common_service_types.emplace(key, type);
            if (!inserted && !same_type(common->second, type)) {
                return reject("kernel.lifecycle.service_type_mismatch", provider.provider_id, key);
            }
        }
        auto requirements =
            add_requirements({"provider", provider.provider_id}, provider.required_services);
        if (!requirements) {
            return PreparedResult::failure(requirements.error());
        }
        nodes.push_back(provider.provider_id);
    }

    std::set<std::pair<std::string, std::string>> consumers;
    for (const auto &consumer : prepared->plan.external_consumers) {
        if (!valid_utf8_name(consumer.key.kind) || !valid_utf8_name(consumer.key.id) ||
            consumer.key.kind == "provider") {
            return reject("kernel.lifecycle.invalid_consumer", consumer.key.id,
                          "external consumer kind/id must be valid; provider kind is reserved");
        }
        if (!consumers.emplace(consumer.key.kind, consumer.key.id).second) {
            return reject("kernel.lifecycle.duplicate_consumer", consumer.key.id,
                          "duplicate consumer identity");
        }
        auto requirements = add_requirements(consumer.key, consumer.requirements);
        if (!requirements) {
            return PreparedResult::failure(requirements.error());
        }
    }

    prepared->edges = prepared->plan.provider_dependencies;
    for (const auto &binding : prepared->plan.bindings) {
        const auto key = binding_key(binding.consumer, binding.key);
        const bool known_consumer =
            binding.consumer.kind == "provider"
                ? prepared->provider_indices.contains(binding.consumer.id)
                : consumers.contains({binding.consumer.kind, binding.consumer.id});
        if (!known_consumer) {
            return reject("kernel.lifecycle.unknown_consumer", binding.consumer.id,
                          binding.consumer.kind);
        }
        const auto requirement = prepared->requirements.find(key);
        if (requirement == prepared->requirements.end()) {
            return reject("kernel.lifecycle.unused_binding", binding.consumer.id, binding.key);
        }
        if (!prepared->bindings.emplace(key, binding.provider_id).second) {
            return reject("kernel.lifecycle.duplicate_binding", binding.consumer.id, binding.key);
        }
        const auto *supplier = prepared->provider(binding.provider_id);
        if (!supplier) {
            return reject("kernel.lifecycle.unknown_provider", binding.provider_id, binding.key);
        }
        const auto *type = prepared->service_type(binding.provider_id, binding.key);
        if (!type) {
            return reject("kernel.lifecycle.service_not_offered", binding.provider_id, binding.key);
        }
        if (!same_type(type, requirement->second)) {
            return reject("kernel.lifecycle.service_type_mismatch", binding.provider_id,
                          binding.key);
        }
        if (binding.consumer.kind == "provider") {
            const auto *consumer = prepared->provider(binding.consumer.id);
            if (prepared->scope_indices.at(supplier->scope) >
                prepared->scope_indices.at(consumer->scope)) {
                return reject("kernel.lifecycle.scope_capture_violation", binding.consumer.id,
                              binding.provider_id + "->" + binding.consumer.id);
            }
            prepared->edges.push_back({binding.provider_id, binding.consumer.id});
        }
    }
    for (const auto &[key, type] : prepared->requirements) {
        (void)type;
        if (!prepared->bindings.contains(key)) {
            return reject("kernel.lifecycle.missing_binding", std::get<1>(key), std::get<2>(key));
        }
    }
    auto graph = order_dependencies(nodes, prepared->edges);
    if (!graph.valid()) {
        return PreparedResult::failure(graph.issues.front());
    }
    if (graph.order != prepared->plan.claimed_construction_order) {
        return reject("kernel.lifecycle.order_mismatch", {},
                      "claimed order must equal the complete deterministic dependency order");
    }
    prepared->order = std::move(graph.order);
    return PreparedResult::success(PreparedLifecyclePlan(std::move(prepared)));
}

struct ConstructionContext::Impl {
    const ProviderSpec *provider = nullptr;
    std::uint64_t generation = 0;
    std::function<detail::UntypedBorrow(std::string_view, const std::type_info &)> lookup;
    std::vector<std::unique_ptr<LifecycleEffect>> effects;
    mutable std::optional<Diagnostic> first_error;
    mutable bool failed = false;

    void remember(std::string_view code, std::string_view subject, std::string_view detail) const {
        if (!failed) {
            failed = true;
            first_error = error(code, std::string(subject), std::string(detail));
        }
    }
};

namespace detail {
struct LifecycleAccess {
    using ContextData = ConstructionContext::Impl;
    [[nodiscard]] static ConstructionContext context(ContextData *data) noexcept {
        return ConstructionContext(data);
    }
};
} // namespace detail

std::string_view ConstructionContext::provider_id() const noexcept {
    return impl_->provider->provider_id;
}
std::string_view ConstructionContext::scope_key() const noexcept {
    return impl_->provider->scope;
}
std::uint64_t ConstructionContext::generation() const noexcept {
    return impl_->generation;
}
std::string_view ConstructionContext::configuration_bytes() const noexcept {
    return impl_->provider->configuration_bytes;
}
detail::UntypedBorrow ConstructionContext::lookup_service(std::string_view key,
                                                          const std::type_info &type) const {
    try {
        return impl_->lookup(key, type);
    } catch (...) {
        impl_->failed = true;
        throw;
    }
}
Status ConstructionContext::adopt_effect(std::unique_ptr<LifecycleEffect> effect) {
    if (!effect) {
        impl_->remember("kernel.lifecycle.invalid_effect", impl_->provider->provider_id,
                        "lifecycle effect must not be null");
        return impl_->first_error
                   ? Status::failure(*impl_->first_error)
                   : fail("kernel.lifecycle.invalid_effect", impl_->provider->provider_id,
                          "construction context previously failed");
    }
    try {
        impl_->effects.push_back(std::move(effect));
    } catch (...) {
        // Ownership transferred at ingress: compensate the incoming effect even
        // when vector growth fails, before either its destructor or the unwind.
        if (effect) {
            effect->rollback();
            effect.reset();
        }
        impl_->remember("kernel.lifecycle.effect_adoption_failed", impl_->provider->provider_id,
                        "effect adoption allocation failed");
        return impl_->first_error
                   ? Status::failure(*impl_->first_error)
                   : fail("kernel.lifecycle.effect_adoption_failed", impl_->provider->provider_id,
                          "effect adoption allocation failed");
    }
    return Status::success();
}

struct CompositionSession::Impl {
    using Prepared = detail::PreparedLifecycleData;
    struct ProviderRecord {
        std::shared_ptr<const CatalogEntry> entry;
        TypeMap service_types;
        std::unique_ptr<ProviderInstance> instance;
        std::vector<std::unique_ptr<LifecycleEffect>> effects;
        std::shared_ptr<detail::ServiceHandleControl> control;

        void release(bool rollback) noexcept {
            if (control) {
                control->active.store(false, std::memory_order_release);
            }
            release_effects(effects, rollback);
            instance.reset();
        }
        [[nodiscard]] bool handover_safe() const noexcept {
            return std::all_of(effects.begin(), effects.end(), [](const auto &effect) {
                return effect && effect->supports_replacement_handover();
            });
        }
        [[nodiscard]] detail::UntypedBorrow service(std::string_view key,
                                                    const std::type_info &type) const noexcept {
            if (!instance || !control || !control->active.load(std::memory_order_acquire)) {
                return {};
            }
            const auto declared = service_types.find(key);
            if (declared == service_types.end() || !declared->second || *declared->second != type) {
                return {};
            }
            // Session lookup guards defer stop and reject replacement until
            // query_service unwinds, including nested queries and wrapper
            // destruction. Construction queries have transaction protection.
            const auto retained_control = control;
            const auto *retained_type = declared->second;
            auto *owned_instance = instance.get();
            auto *pointer = owned_instance->query_service(key, type);
            return pointer && retained_control->active.load(std::memory_order_acquire)
                       ? detail::UntypedBorrow{retained_control, pointer, retained_type}
                       : detail::UntypedBorrow{};
        }
    };
    using RecordMap = std::map<std::string, std::unique_ptr<ProviderRecord>, Utf8Less>;
    enum class State { constructing, frozen, replacing, stopping, stopped };

    std::shared_ptr<const Prepared> plan;
    RecordMap records;
    // Empty until stop(). A member because constructing a map may allocate, which
    // the noexcept stop() must not do.
    RecordMap retiring;
    std::vector<std::uint64_t> generations;
    mutable std::recursive_mutex mutex;
    State state = State::constructing;
    std::size_t active_lookups = 0;
    bool stop_requested = false;

    ~Impl() { stop(); }

    static void release_records(RecordMap &target, const std::vector<std::string> &order,
                                bool rollback) noexcept {
        for (auto id = order.rbegin(); id != order.rend(); ++id) {
            const auto found = target.find(*id);
            if (found != target.end() && found->second) {
                found->second->release(rollback);
                found->second.reset();
            }
        }
    }
    struct CandidateGuard {
        RecordMap &records;
        const std::vector<std::string> &order;
        bool active = true;
        ~CandidateGuard() {
            if (active) {
                release_records(records, order, true);
            }
        }
    };
    struct PendingGuard {
        std::vector<std::unique_ptr<LifecycleEffect>> &effects;
        std::unique_ptr<ProviderInstance> &instance;
        bool active = true;
        ~PendingGuard() {
            if (active) {
                release_effects(effects, true);
                instance.reset();
            }
        }
    };

    void stop() noexcept {
        std::lock_guard lock(mutex);
        // Recursive stop is intentionally a no-op during replacement: candidate
        // or publication callbacks cannot invalidate an in-flight transaction.
        if (state == State::stopping || state == State::stopped || state == State::replacing) {
            return;
        }
        if (active_lookups != 0) {
            stop_requested = true;
            return;
        }
        stop_requested = false;
        state = State::stopping;
        retiring.swap(records);
        if (plan) {
            release_records(retiring, plan->order, false);
        }
        retiring.clear();
        state = State::stopped;
    }

    struct LookupGuard {
        Impl &owner;
        explicit LookupGuard(Impl &value) noexcept : owner(value) { ++owner.active_lookups; }
        ~LookupGuard() {
            if (--owner.active_lookups == 0 && owner.stop_requested) {
                owner.stop();
            }
        }
    };

    [[nodiscard]] const ProviderRecord *find_record(const RecordMap &candidates,
                                                    std::string_view id) const noexcept {
        const auto candidate = candidates.find(id);
        if (candidate != candidates.end()) {
            // A reserved-but-empty candidate is not permission to capture the
            // previous generation. All affected slots shadow active records.
            return candidate->second.get();
        }
        const auto current = records.find(id);
        return current == records.end() ? nullptr : current->second.get();
    }

    [[nodiscard]] detail::UntypedBorrow
    lookup(const Prepared &prepared, const RecordMap &candidates, const ConsumerKey &consumer,
           std::string_view key, const std::type_info &type,
           detail::LifecycleAccess::ContextData *context = nullptr) const {
        const auto reject = [&](std::string_view code, std::string subject, std::string detail) {
            if (context && !context->failed) {
                context->remember(code, subject, detail);
            }
            return detail::UntypedBorrow{};
        };
        const auto slot = binding_key(consumer, key);
        const auto binding = prepared.bindings.find(slot);
        if (binding == prepared.bindings.end()) {
            return reject("kernel.lifecycle.service_unavailable", consumer.id,
                          "no explicit binding for " + std::string(key));
        }
        const auto requirement = prepared.requirements.find(slot);
        if (requirement == prepared.requirements.end() || !requirement->second ||
            *requirement->second != type) {
            return reject("kernel.lifecycle.service_type_mismatch", consumer.id, std::string(key));
        }
        const auto *provider = find_record(candidates, binding->second);
        if (!provider) {
            return reject("kernel.lifecycle.service_unavailable", binding->second,
                          std::string(key));
        }
        const auto declared = provider->service_types.find(key);
        if (declared == provider->service_types.end() || !declared->second ||
            *declared->second != type) {
            return reject("kernel.lifecycle.service_type_mismatch", binding->second,
                          std::string(key));
        }
        auto borrow = provider->service(key, type);
        if (!borrow.service) {
            return reject("kernel.lifecycle.service_unavailable", binding->second,
                          std::string(key));
        }
        return borrow;
    }

    [[nodiscard]] Status build_candidates(const Prepared &prepared,
                                          const std::vector<std::string> &ids,
                                          const std::vector<std::uint64_t> &next_generations,
                                          RecordMap &candidates) {
        for (const auto &id : ids) {
            candidates.emplace(id, nullptr);
        }
        for (const auto &id : ids) {
            const auto &provider = *prepared.provider(id);
            const auto &entry = prepared.factories.at(id);
            auto before = check_factory(entry->declaration, entry->factory, id);
            if (!before) {
                return before;
            }

            auto record = std::make_unique<ProviderRecord>();
            record->entry = entry;
            record->control = std::make_shared<detail::ServiceHandleControl>();
            record->control->provider_id = id;
            record->control->scope_key = provider.scope;
            record->control->generation =
                next_generations[prepared.scope_indices.at(provider.scope)];
            for (const auto &key : provider.offered_services) {
                record->service_types.emplace(key, prepared.service_type(id, key));
            }
            detail::LifecycleAccess::ContextData context_data;
            context_data.provider = &provider;
            context_data.generation = record->control->generation;
            context_data.lookup = [&](std::string_view key, const std::type_info &type) {
                return lookup(prepared, candidates, {"provider", id}, key, type, &context_data);
            };
            auto context = detail::LifecycleAccess::context(&context_data);
            // The pending guard is established before invoking user code and
            // owns effects before instance on every error/exception path.
            PendingGuard pending{context_data.effects, record->instance};
            auto construction = [&]() -> Result<std::unique_ptr<ProviderInstance>> {
                try {
                    return entry->factory->construct(context);
                } catch (const std::exception &exception) {
                    return Result<std::unique_ptr<ProviderInstance>>::failure(
                        error("kernel.lifecycle.construction_failed", id, exception.what()));
                } catch (...) {
                    return Result<std::unique_ptr<ProviderInstance>>::failure(
                        error("kernel.lifecycle.construction_failed", id,
                              "factory construction threw an unknown exception"));
                }
            }();
            if (construction) {
                record->instance = std::move(construction).value();
            }
            if (context_data.first_error) {
                return Status::failure(*context_data.first_error);
            }
            if (context_data.failed) {
                return fail("kernel.lifecycle.construction_failed", id,
                            "construction context failed before its diagnostic could be retained");
            }
            if (!construction) {
                auto diagnostic = construction.error();
                if (diagnostic.code.empty()) {
                    diagnostic.code = "kernel.lifecycle.construction_failed";
                }
                if (diagnostic.subject.empty()) {
                    diagnostic.subject = id;
                }
                return Status::failure(std::move(diagnostic));
            }
            if (!record->instance) {
                return fail("kernel.lifecycle.construction_failed", id,
                            "factory returned a null instance");
            }
            // The check after commit would also catch a factory changed by its own
            // construct(), but only once effects are public and need compensation.
            auto after = check_factory(entry->declaration, entry->factory, id);
            if (!after) {
                return after;
            }
            for (const auto &[key, type] : record->service_types) {
                if (!record->instance->query_service(key, *type)) {
                    return fail("kernel.lifecycle.service_unavailable", id, key);
                }
            }
            // No allocation after effect/instance transfer to the reserved slot.
            record->effects.swap(context_data.effects);
            record->control->active.store(true, std::memory_order_release);
            candidates.find(id)->second = std::move(record);
            pending.active = false;
        }
        return Status::success();
    }

    [[nodiscard]] Status check_selected_factories(const Prepared &prepared,
                                                  const RecordMap &candidates) const {
        for (const auto &id : prepared.order) {
            const auto &entry = prepared.factories.at(id);
            auto expected = check_factory(entry->declaration, entry->factory, id);
            if (!expected) {
                return expected;
            }
            const auto *record = find_record(candidates, id);
            if (!record || !record->entry) {
                return fail("kernel.lifecycle.construction_failed", id,
                            "selected active or prepared record is absent");
            }
            // Unaffected records may retain a different (equal-identity) factory
            // object from the replacement catalog. Then read that object as well.
            if (record->entry->factory != entry->factory) {
                auto active = check_factory(entry->declaration, record->entry->factory, id);
                if (!active) {
                    return active;
                }
            }
        }
        return Status::success();
    }

    [[nodiscard]] Status commit_candidates(const Prepared &prepared, RecordMap &candidates,
                                           const std::vector<std::string> &ids) {
        for (const auto &id : ids) {
            for (auto &effect : candidates.at(id)->effects) {
                auto committed = [&]() -> Status {
                    try {
                        return effect->commit();
                    } catch (const std::exception &exception) {
                        return fail("kernel.lifecycle.effect_commit_failed", id, exception.what());
                    } catch (...) {
                        return fail("kernel.lifecycle.effect_commit_failed", id,
                                    "effect commit threw an unknown exception");
                    }
                }();
                if (!committed) {
                    auto diagnostic = committed.error();
                    if (diagnostic.code.empty()) {
                        diagnostic.code = "kernel.lifecycle.effect_commit_failed";
                    }
                    if (diagnostic.subject.empty()) {
                        diagnostic.subject = id;
                    }
                    return Status::failure(std::move(diagnostic));
                }
            }
        }
        return check_selected_factories(prepared, candidates);
    }

    [[nodiscard]] static bool same_requirements(const std::vector<ServiceRequirement> &left,
                                                const std::vector<ServiceRequirement> &right) {
        if (left.size() != right.size()) {
            return false;
        }
        return std::all_of(left.begin(), left.end(), [&](const auto &requirement) {
            const auto other = std::find_if(right.begin(), right.end(), [&](const auto &candidate) {
                return candidate.key == requirement.key;
            });
            return other != right.end() && same_type(requirement.native_type, other->native_type);
        });
    }
    [[nodiscard]] static bool same_provider(const ProviderSpec &left, const ProviderSpec &right) {
        if (left.provider_id != right.provider_id || left.factory_key != right.factory_key ||
            left.expected_identity_bytes != right.expected_identity_bytes ||
            left.scope != right.scope || left.configuration_bytes != right.configuration_bytes ||
            left.offered_services.size() != right.offered_services.size() ||
            !same_requirements(left.required_services, right.required_services)) {
            return false;
        }
        return std::all_of(
            left.offered_services.begin(), left.offered_services.end(), [&](const auto &key) {
                return std::find(right.offered_services.begin(), right.offered_services.end(),
                                 key) != right.offered_services.end();
            });
    }

    [[nodiscard]] Status validate_boundary(const Prepared &next, std::size_t first) const {
        if (plan->plan.scopes.ancestor_first != next.plan.scopes.ancestor_first) {
            return fail("kernel.lifecycle.replacement_boundary", {}, "linear scope layout changed");
        }
        const auto affected = [&](const Prepared &prepared, const ProviderSpec &provider) {
            return prepared.scope_indices.at(provider.scope) >= first;
        };
        for (const auto *pair : {plan.get(), &next}) {
            const auto &other = pair == plan.get() ? next : *plan;
            for (const auto &provider : pair->plan.providers) {
                if (!affected(*pair, provider)) {
                    const auto *replacement = other.provider(provider.provider_id);
                    if (!replacement || !same_provider(provider, *replacement)) {
                        return fail("kernel.lifecycle.replacement_boundary", provider.provider_id,
                                    "unaffected provider identity or service requirements changed");
                    }
                }
            }
        }
        // External consumers stay outside scheduling, but their interface and
        // bindings remain stable across a suffix operation.
        if (plan->plan.external_consumers.size() != next.plan.external_consumers.size()) {
            return fail("kernel.lifecycle.replacement_boundary", {}, "external consumers changed");
        }
        for (const auto &consumer : plan->plan.external_consumers) {
            const auto found = std::find_if(
                next.plan.external_consumers.begin(), next.plan.external_consumers.end(),
                [&](const auto &candidate) { return candidate.key == consumer.key; });
            if (found == next.plan.external_consumers.end() ||
                !same_requirements(consumer.requirements, found->requirements)) {
                return fail("kernel.lifecycle.replacement_boundary", consumer.key.id,
                            "external consumer requirements changed");
            }
        }
        for (const auto *pair : {plan.get(), &next}) {
            const auto &other = pair == plan.get() ? next : *plan;
            for (const auto &[key, supplier] : pair->bindings) {
                const auto *consumer =
                    std::get<0>(key) == "provider" ? pair->provider(std::get<1>(key)) : nullptr;
                if (!consumer || !affected(*pair, *consumer)) {
                    const auto binding = other.bindings.find(key);
                    if (binding == other.bindings.end() || binding->second != supplier) {
                        return fail("kernel.lifecycle.replacement_boundary", std::get<1>(key),
                                    "binding retained by an unaffected consumer changed");
                    }
                    const auto *old_type = pair->service_type(supplier, std::get<2>(key));
                    const auto *new_type = other.service_type(supplier, std::get<2>(key));
                    if (!same_type(old_type, new_type)) {
                        return fail("kernel.lifecycle.replacement_boundary", supplier,
                                    "retained binding service type changed");
                    }
                }
            }
            // Explicit ordering dependencies are also captured prerequisites.
            // A retained record may never depend on a retiring suffix record.
            for (const auto &edge : pair->edges) {
                const auto *supplier = pair->provider(edge.prerequisite);
                const auto *consumer = pair->provider(edge.dependent);
                if (supplier && consumer && affected(*pair, *supplier) &&
                    !affected(*pair, *consumer)) {
                    return fail("kernel.lifecycle.replacement_boundary", edge.dependent,
                                "replacement suffix is not closed over retained dependents");
                }
                if (consumer && !affected(*pair, *consumer)) {
                    const auto found = std::find(other.edges.begin(), other.edges.end(), edge);
                    if (found == other.edges.end()) {
                        return fail("kernel.lifecycle.replacement_boundary", edge.dependent,
                                    "unaffected dependency identity changed");
                    }
                }
            }
        }
        return Status::success();
    }

    [[nodiscard]] Status replace(std::string_view scope, std::shared_ptr<const Prepared> next) {
        std::lock_guard lock(mutex);
        if (state == State::stopped || state == State::stopping) {
            return fail("kernel.lifecycle.stopped", {}, "composition session is stopped");
        }
        if (state == State::replacing) {
            return fail("kernel.lifecycle.operation_in_progress", std::string(scope),
                        "a lifecycle replacement is already in progress");
        }
        if (active_lookups != 0) {
            return fail("kernel.lifecycle.operation_in_progress", std::string(scope),
                        "a service lookup is already in progress");
        }
        if (state != State::frozen) {
            return fail("kernel.lifecycle.not_frozen", {}, "composition session is not frozen");
        }
        const auto scope_slot = plan->scope_indices.find(scope);
        if (scope_slot == plan->scope_indices.end()) {
            return fail("kernel.lifecycle.unknown_scope", std::string(scope),
                        "scope is not in the layout");
        }
        if (!next) {
            return fail("kernel.lifecycle.invalid_plan", {}, "prepared plan was moved from");
        }
        // Establish the recursive-control state before any live factory callback.
        state = State::replacing;
        struct StateRestore {
            Impl &owner;
            ~StateRestore() { owner.state = State::frozen; }
        } restore{*this};
        const auto first = scope_slot->second;
        auto boundary = validate_boundary(*next, first);
        if (!boundary) {
            return boundary;
        }
        for (const auto &id : plan->order) {
            const auto &entry = plan->factories.at(id);
            auto valid = check_factory(entry->declaration, entry->factory, id);
            if (!valid) {
                return valid;
            }
        }
        for (const auto &id : next->order) {
            const auto &entry = next->factories.at(id);
            // Rebuilding a scope from the current plan selects the same snapshot
            // and factory object that the loop above has just read.
            const auto current = plan->factories.find(id);
            if (current != plan->factories.end() && current->second == entry) {
                continue;
            }
            auto valid = check_factory(entry->declaration, entry->factory, id);
            if (!valid) {
                return valid;
            }
        }
        auto next_generations = generations;
        if (!detail::advance_scope_generations(next_generations, first)) {
            return fail("kernel.lifecycle.generation_exhausted", std::string(scope),
                        "uint64 scope generation exhausted");
        }
        std::vector<std::string> affected;
        RecordMap next_records;
        for (const auto &id : next->order) {
            next_records.emplace(id, nullptr);
            const auto *provider = next->provider(id);
            if (next->scope_indices.at(provider->scope) >= first) {
                affected.push_back(id);
            } else if (!records.contains(id) || !records.at(id)) {
                return fail("kernel.lifecycle.replacement_boundary", id,
                            "unaffected record is absent");
            }
        }
        RecordMap candidates;
        CandidateGuard guard{candidates, affected};
        auto built = build_candidates(*next, affected, next_generations, candidates);
        if (!built) {
            return built;
        }
        bool old_effects = false;
        bool new_effects = false;
        bool safe = true;
        for (const auto &[id, record] : records) {
            const auto *provider = plan->provider(id);
            if (record && plan->scope_indices.at(provider->scope) >= first &&
                !record->effects.empty()) {
                old_effects = true;
                safe = safe && record->handover_safe();
            }
        }
        for (const auto &[id, record] : candidates) {
            (void)id;
            if (record && !record->effects.empty()) {
                new_effects = true;
                safe = safe && record->handover_safe();
            }
        }
        if (old_effects && new_effects && !safe) {
            return fail("kernel.lifecycle.handover_unsupported", std::string(scope),
                        "overlapping effects require token/generation-owned cleanup");
        }
        auto committed = commit_candidates(*next, candidates, affected);
        if (!committed) {
            return committed;
        }

        // Prepared publication: all map nodes, plan ownership and generation
        // storage already exist. Only unique/shared ownership moves and swaps
        // occur below; no user callbacks until the full state is published.
        for (auto &[id, destination] : next_records) {
            const auto candidate = candidates.find(id);
            if (candidate != candidates.end()) {
                destination = std::move(candidate->second);
            } else {
                destination = std::move(records.find(id)->second);
            }
        }
        records.swap(next_records);
        plan.swap(next);
        generations.swap(next_generations);
        guard.active = false;
        release_records(next_records, next->order, false);
        return Status::success();
    }
};

CompositionSession::~CompositionSession() {
    // Clear the wrapper before cleanup callbacks inspect/move it. In-flight
    // operations hold their own implementation reference.
    auto impl = std::move(impl_);
    if (impl) {
        impl->stop();
    }
}
CompositionSession::CompositionSession(CompositionSession &&) noexcept = default;
bool CompositionSession::frozen() const noexcept {
    const auto impl = impl_;
    if (!impl) {
        return false;
    }
    std::lock_guard lock(impl->mutex);
    return impl->state == Impl::State::frozen;
}
bool CompositionSession::stopped() const noexcept {
    const auto impl = impl_;
    if (!impl) {
        return true;
    }
    std::lock_guard lock(impl->mutex);
    return impl->state == Impl::State::stopped;
}
std::size_t CompositionSession::provider_count() const noexcept {
    const auto impl = impl_;
    if (!impl) {
        return 0;
    }
    std::lock_guard lock(impl->mutex);
    return impl->records.size();
}
Result<std::uint64_t> CompositionSession::generation(std::string_view scope) const {
    const auto impl = impl_;
    if (!impl) {
        return Result<std::uint64_t>::failure(
            error("kernel.lifecycle.stopped", {}, "session was moved from"));
    }
    std::lock_guard lock(impl->mutex);
    const auto slot = impl->plan->scope_indices.find(scope);
    if (slot == impl->plan->scope_indices.end()) {
        return Result<std::uint64_t>::failure(error(
            "kernel.lifecycle.unknown_scope", std::string(scope), "scope is not in the layout"));
    }
    return Result<std::uint64_t>::success(impl->generations[slot->second]);
}
detail::UntypedBorrow CompositionSession::lookup_service_for(const ConsumerKey &consumer,
                                                             std::string_view key,
                                                             const std::type_info &type) const {
    const auto impl = impl_;
    if (!impl) {
        return {};
    }
    std::lock_guard lock(impl->mutex);
    if (impl->state != Impl::State::frozen) {
        return {};
    }
    Impl::LookupGuard lookup_guard{*impl};
    const auto prepared = impl->plan;
    const Impl::RecordMap no_candidates;
    return impl->lookup(*prepared, no_candidates, consumer, key, type);
}
detail::UntypedBorrow CompositionSession::lookup_root_service(std::string_view provider,
                                                              std::string_view key,
                                                              const std::type_info &type,
                                                              Diagnostic *reason) const {
    const auto reject = [&](std::string_view code, std::string_view detail) {
        if (reason) {
            *reason = error(code, std::string(provider), std::string(detail));
        }
        return detail::UntypedBorrow{};
    };
    const auto impl = impl_;
    if (!impl) {
        return reject("kernel.lifecycle.stopped", "session was moved from");
    }
    std::lock_guard lock(impl->mutex);
    if (impl->state == Impl::State::stopping || impl->state == Impl::State::stopped) {
        return reject("kernel.lifecycle.stopped", "composition session is stopped");
    }
    if (impl->state != Impl::State::frozen) {
        return reject("kernel.lifecycle.operation_in_progress",
                      "a lifecycle replacement is already in progress");
    }
    const auto *declared = impl->plan->service_type(provider, key);
    if (!declared) {
        return impl->plan->provider(provider) ? reject("kernel.lifecycle.service_not_offered", key)
                                              : reject("kernel.lifecycle.unknown_provider", key);
    }
    if (*declared != type) {
        return reject("kernel.lifecycle.service_type_mismatch", key);
    }
    detail::UntypedBorrow borrow;
    {
        Impl::LookupGuard lookup_guard{*impl};
        const auto record = impl->records.find(provider);
        if (record != impl->records.end() && record->second) {
            borrow = record->second->service(key, type);
        }
    }
    // Leaving the guard runs a stop that query_service() requested, which
    // invalidates the borrow it has just answered.
    if (impl->state != Impl::State::frozen) {
        return reject("kernel.lifecycle.stopped", "query_service() stopped the session");
    }
    return borrow.service ? borrow : reject("kernel.lifecycle.service_unavailable", key);
}
Status CompositionSession::replace_suffix(std::string_view scope,
                                          PreparedLifecyclePlan replacement) {
    const auto impl = impl_;
    if (!impl) {
        return fail("kernel.lifecycle.stopped", {}, "session was moved from");
    }
    try {
        return impl->replace(scope, std::move(replacement.data_));
    } catch (const std::exception &exception) {
        return fail("kernel.lifecycle.construction_failed", std::string(scope), exception.what());
    } catch (...) {
        return fail("kernel.lifecycle.construction_failed", std::string(scope),
                    "unknown transaction exception");
    }
}
void CompositionSession::stop() noexcept {
    const auto impl = impl_;
    if (impl) {
        impl->stop();
    }
}

Result<CompositionSession> realize(PreparedLifecyclePlan prepared) {
    if (!prepared.data_) {
        return Result<CompositionSession>::failure(
            error("kernel.lifecycle.invalid_plan", {}, "prepared plan was moved from"));
    }
    // Allocating an implementation or even an OOM diagnostic may itself throw.
    auto impl = std::make_shared<CompositionSession::Impl>();
    impl->plan = std::move(prepared.data_);
    impl->generations.assign(impl->plan->plan.scopes.ancestor_first.size(), 1);
    CompositionSession::Impl::RecordMap candidates;
    CompositionSession::Impl::CandidateGuard guard{candidates, impl->plan->order};
    try {
        auto built =
            impl->build_candidates(*impl->plan, impl->plan->order, impl->generations, candidates);
        if (!built) {
            return Result<CompositionSession>::failure(built.error());
        }
        auto committed = impl->commit_candidates(*impl->plan, candidates, impl->plan->order);
        if (!committed) {
            return Result<CompositionSession>::failure(committed.error());
        }
    } catch (const std::exception &exception) {
        return Result<CompositionSession>::failure(
            error("kernel.lifecycle.construction_failed", {}, exception.what()));
    } catch (...) {
        return Result<CompositionSession>::failure(
            error("kernel.lifecycle.construction_failed", {}, "unknown realization exception"));
    }
    impl->records.swap(candidates);
    guard.active = false;
    impl->state = CompositionSession::Impl::State::frozen;
    return Result<CompositionSession>::success(CompositionSession(std::move(impl)));
}

} // namespace echelon_forge::kernel
