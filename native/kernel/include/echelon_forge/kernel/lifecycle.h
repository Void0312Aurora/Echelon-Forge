#pragma once

#include "echelon_forge/kernel/declarations.h"
#include "echelon_forge/kernel/graph.h"
#include "echelon_forge/kernel/result.h"

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>
#include <string_view>
#include <typeinfo>
#include <utility>
#include <vector>

namespace echelon_forge::kernel {

namespace detail {
struct ServiceHandleControl {
    std::atomic<bool> active{false};
    std::uint64_t generation = 0;
    std::string scope_key;
    std::string provider_id;
};
struct UntypedBorrow {
    std::weak_ptr<ServiceHandleControl> control;
    void *service = nullptr;
    const std::type_info *native_type = nullptr;
};
struct PreparedLifecycleData;
struct LifecycleAccess;
} // namespace detail

class ConstructionContext;
class CompositionSession;
class PreparedLifecyclePlan;
class FactoryCatalog;
struct LifecyclePlan;

// A synchronous non-owning borrow, not a reader lease. Retain this value, not
// the raw pointer across replacement/stop; the owner must first quiesce users.
template <typename T> class BorrowedService {
  public:
    BorrowedService() = default;

    [[nodiscard]] T *try_get() const noexcept {
        const auto control = control_.lock();
        if (!control || !control->active.load(std::memory_order_acquire) || !service_ ||
            !native_type_ || *native_type_ != typeid(T)) {
            return nullptr;
        }
        return static_cast<T *>(service_);
    }
    [[nodiscard]] bool valid() const noexcept { return try_get() != nullptr; }
    [[nodiscard]] explicit operator bool() const noexcept { return valid(); }
    [[nodiscard]] std::uint64_t generation() const noexcept {
        const auto control = control_.lock();
        return control ? control->generation : 0;
    }
    [[nodiscard]] std::string scope_key() const {
        const auto control = control_.lock();
        return control ? control->scope_key : std::string{};
    }
    [[nodiscard]] std::string provider_id() const {
        const auto control = control_.lock();
        return control ? control->provider_id : std::string{};
    }

  private:
    friend class ConstructionContext;
    friend class CompositionSession;
    explicit BorrowedService(detail::UntypedBorrow borrow)
        : control_(std::move(borrow.control)), service_(borrow.service),
          native_type_(borrow.native_type) {}

    std::weak_ptr<detail::ServiceHandleControl> control_;
    void *service_ = nullptr;
    const std::type_info *native_type_ = nullptr;
};

class LifecycleEffect {
  public:
    virtual ~LifecycleEffect() = default;
    [[nodiscard]] virtual Status commit() = 0;
    // Both terminal operations are idempotent. Rollback handles staged as well
    // as committed publication; dispose is normal committed teardown.
    virtual void rollback() noexcept = 0;
    virtual void dispose() noexcept = 0;
    // Opt-in promises token/generation-owned cleanup during old/new overlap.
    [[nodiscard]] virtual bool supports_replacement_handover() const noexcept { return false; }
};

class ProviderInstance {
  public:
    virtual ~ProviderInstance() = default;
    // A non-null result must point to exactly the requested type: the borrow casts
    // it back without conversion. Returning `this` for a service that is only a
    // base class yields a wrong pointer; typed_service() converts it first.
    [[nodiscard]] virtual void *query_service(std::string_view key,
                                              const std::type_info &native_type) noexcept = 0;
};

// Answers query_service() with `service` as a T, or null if another type was
// requested. Name T explicitly to offer a base class of the object passed in.
template <typename T>
[[nodiscard]] void *typed_service(T &service, const std::type_info &native_type) noexcept {
    return native_type == typeid(T) ? static_cast<void *>(std::addressof(service)) : nullptr;
}

class ConstructionContext {
  public:
    ConstructionContext(const ConstructionContext &) = delete;
    ConstructionContext &operator=(const ConstructionContext &) = delete;

    // Context and these views are valid only synchronously within construct().
    [[nodiscard]] std::string_view provider_id() const noexcept;
    [[nodiscard]] std::string_view scope_key() const noexcept;
    [[nodiscard]] std::uint64_t generation() const noexcept;
    [[nodiscard]] std::string_view configuration_bytes() const noexcept;
    template <typename T> [[nodiscard]] BorrowedService<T> service(std::string_view key) const {
        return BorrowedService<T>(lookup_service(key, typeid(T)));
    }
    // Ownership transfers immediately, even when adoption fails. Ignoring a
    // failed adoption/lookup still fails construction; the first error sticks.
    [[nodiscard]] Status adopt_effect(std::unique_ptr<LifecycleEffect> effect);

  private:
    struct Impl;
    friend struct detail::LifecycleAccess;
    explicit ConstructionContext(Impl *impl) noexcept : impl_(impl) {}
    [[nodiscard]] detail::UntypedBorrow lookup_service(std::string_view key,
                                                       const std::type_info &type) const;
    Impl *impl_;
};

struct ServiceDeclaration {
    std::string key;
    const std::type_info *native_type = nullptr;
};
struct FactoryDeclaration {
    DeclarationKey key;
    std::string identity_bytes;
    std::vector<ServiceDeclaration> offers;
};
// Plans retain the actual factory object, not a clone. Its identity and complete
// offered key/native-type set must match the registered snapshot (order ignored).
// Shared ownership does not synchronize calls: if sessions share a factory, its
// owner serializes use or the factory supports concurrent declaration()/construct()
// calls and synchronizes their shared external state.
class ProviderFactory {
  public:
    virtual ~ProviderFactory() = default;
    [[nodiscard]] virtual FactoryDeclaration declaration() const = 0;
    [[nodiscard]] virtual Result<std::unique_ptr<ProviderInstance>>
    construct(ConstructionContext &context) = 0;
};

// Registration/freeze and catalog lifetime are owner-synchronized. Freeze makes
// metadata immutable; it neither freezes nor locks the retained factory objects.
class FactoryCatalog {
  public:
    FactoryCatalog();
    ~FactoryCatalog();
    FactoryCatalog(const FactoryCatalog &) = delete;
    FactoryCatalog &operator=(const FactoryCatalog &) = delete;
    FactoryCatalog(FactoryCatalog &&) noexcept;
    FactoryCatalog &operator=(FactoryCatalog &&) noexcept;

    [[nodiscard]] Status register_factory(std::shared_ptr<ProviderFactory> factory);
    [[nodiscard]] Status freeze();
    [[nodiscard]] bool frozen() const noexcept;
    [[nodiscard]] const FactoryDeclaration *declaration(const DeclarationKey &key) const noexcept;
    [[nodiscard]] std::vector<DeclarationKey> keys() const;

  private:
    struct Impl;
    friend Result<PreparedLifecyclePlan> prepare_lifecycle(LifecyclePlan, const FactoryCatalog &);
    std::unique_ptr<Impl> impl_;
};

using ScopeKey = std::string;
struct ScopeLayout {
    std::vector<ScopeKey> ancestor_first;
};
struct ConsumerKey {
    std::string kind;
    std::string id;
    bool operator==(const ConsumerKey &) const = default;
};
struct ServiceRequirement {
    std::string key;
    const std::type_info *native_type = nullptr;
};
struct ConsumerSpec {
    ConsumerKey key;
    std::vector<ServiceRequirement> requirements;
};
struct ProviderSpec {
    std::string provider_id;
    DeclarationKey factory_key;
    std::string expected_identity_bytes;
    ScopeKey scope;
    std::string configuration_bytes;
    std::vector<std::string> offered_services;
    std::vector<ServiceRequirement> required_services;
};
struct ServiceBinding {
    // kind == "provider" identifies a provider requirement; other kinds are
    // explicit external consumers, never scheduled by this facility.
    ConsumerKey consumer;
    std::string key;
    std::string provider_id;
};
struct LifecyclePlan {
    ScopeLayout scopes;
    std::vector<ProviderSpec> providers;
    std::vector<ConsumerSpec> external_consumers;
    std::vector<ServiceBinding> bindings;
    std::vector<DependencyEdge> provider_dependencies;
    std::vector<std::string> claimed_construction_order;
};

// Only successful structural preparation can create this immutable snapshot.
// Copies share the snapshot and factory ownership, independently of the catalog.
// Distinct copies can feed independent sessions; those sessions have no common
// lock. The factory owner supplies any required cross-session synchronization.
class PreparedLifecyclePlan {
  public:
    PreparedLifecyclePlan(const PreparedLifecyclePlan &) noexcept = default;
    PreparedLifecyclePlan(PreparedLifecyclePlan &&) noexcept = default;
    PreparedLifecyclePlan &operator=(const PreparedLifecyclePlan &) noexcept = default;
    PreparedLifecyclePlan &operator=(PreparedLifecyclePlan &&) noexcept = default;
    ~PreparedLifecyclePlan() = default;

  private:
    friend struct detail::LifecycleAccess;
    friend class CompositionSession;
    friend Result<PreparedLifecyclePlan> prepare_lifecycle(LifecyclePlan, const FactoryCatalog &);
    friend Result<CompositionSession> realize(PreparedLifecyclePlan);
    explicit PreparedLifecyclePlan(std::shared_ptr<const detail::PreparedLifecycleData> data)
        : data_(std::move(data)) {}
    std::shared_ptr<const detail::PreparedLifecycleData> data_;
};

[[nodiscard]] Result<PreparedLifecyclePlan> prepare_lifecycle(LifecyclePlan plan,
                                                              const FactoryCatalog &catalog);

// Each session serializes its own control/query operations. It does not lock a
// shared factory across other sessions or protect active use of returned services.
// The caller synchronizes wrapper moves/destruction with other-thread access.
class CompositionSession {
  public:
    CompositionSession() = delete;
    ~CompositionSession();
    CompositionSession(const CompositionSession &) = delete;
    CompositionSession &operator=(const CompositionSession &) = delete;
    CompositionSession(CompositionSession &&) noexcept;
    CompositionSession &operator=(CompositionSession &&) = delete;

    [[nodiscard]] bool frozen() const noexcept;
    [[nodiscard]] bool stopped() const noexcept;
    [[nodiscard]] std::size_t provider_count() const noexcept;
    [[nodiscard]] Result<std::uint64_t> generation(std::string_view scope) const;
    template <typename T>
    [[nodiscard]] BorrowedService<T> service_for(const ConsumerKey &consumer,
                                                 std::string_view key) const {
        return BorrowedService<T>(lookup_service_for(consumer, key, typeid(T)));
    }
    template <typename T>
    [[nodiscard]] BorrowedService<T> root_service(std::string_view provider,
                                                  std::string_view key) const {
        return BorrowedService<T>(lookup_root_service(provider, key, typeid(T)));
    }
    // The same lookup for a caller that must report why it failed. Success holds a
    // borrow that was valid when the lookup returned; its lifetime rules are equal.
    template <typename T>
    [[nodiscard]] Result<BorrowedService<T>> require_root_service(std::string_view provider,
                                                                  std::string_view key) const {
        Diagnostic reason;
        BorrowedService<T> borrow(lookup_root_service(provider, key, typeid(T), &reason));
        return borrow.valid() ? Result<BorrowedService<T>>::success(std::move(borrow))
                              : Result<BorrowedService<T>>::failure(std::move(reason));
    }

    // Serializes lifecycle control, not service use. The caller first quiesces
    // all workers/borrows. Only the final prepared publication swap is no-throw
    // and allocation-free; staging, metadata and diagnostics can allocate.
    // In a published/frozen Session's public synchronous root_service()/service_for()
    // lookup, replacement re-entered from query_service fails with operation_in_progress.
    // Stop (including wrapper destruction) during those lookups is deferred until
    // the outermost nested public lookup unwinds; its borrow is then already invalid.
    // This guarantee excludes construction-context queries and transaction callbacks:
    // recursive stop during construction/replacement transactions remains a no-op.
    [[nodiscard]] Status replace_suffix(std::string_view scope, PreparedLifecyclePlan replacement);
    void stop() noexcept;

  private:
    struct Impl;
    friend struct detail::LifecycleAccess;
    friend Result<CompositionSession> realize(PreparedLifecyclePlan);
    explicit CompositionSession(std::shared_ptr<Impl> impl) noexcept : impl_(std::move(impl)) {}
    [[nodiscard]] detail::UntypedBorrow lookup_service_for(const ConsumerKey &consumer,
                                                           std::string_view key,
                                                           const std::type_info &type) const;
    // A non-null reason is filled whenever the returned borrow is not valid.
    [[nodiscard]] detail::UntypedBorrow lookup_root_service(std::string_view provider,
                                                            std::string_view key,
                                                            const std::type_info &type,
                                                            Diagnostic *reason = nullptr) const;
    // Each public operation retains a local shared reference: callbacks may
    // move/destroy the public wrapper without destroying an in-flight operation.
    std::shared_ptr<Impl> impl_;
};

[[nodiscard]] Result<CompositionSession> realize(PreparedLifecyclePlan plan);

} // namespace echelon_forge::kernel
