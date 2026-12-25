#include "runtime/composition/lifecycle_adapter.h"

#include "runtime/contracts/composition/composition_error.h"
#include "runtime/contracts/composition/composition_identity.h"
#include "runtime/contracts/composition/value_primitives.h"
#include "echelon_forge/kernel/text.h"

#include <algorithm>
#include <exception>
#include <map>
#include <optional>
#include <set>
#include <tuple>
#include <utility>
#include <vector>

namespace runtime::composition {
namespace {

namespace kernel = echelon_forge::kernel;
namespace contracts = composition_contracts;

using composition_detail::canonical_plugin;
using composition_detail::sort_strings;
using echelon_forge::kernel::Utf8Less;

[[nodiscard]] constexpr std::size_t scope_index(contracts::CompositionScope scope) noexcept {
    return static_cast<std::size_t>(scope);
}

[[nodiscard]] bool affected(contracts::CompositionScope provider,
                            contracts::CompositionScope rebuilt) noexcept {
    return scope_index(provider) >= scope_index(rebuilt);
}

[[nodiscard]] kernel::Status fail(std::string_view code, std::string subject, std::string detail) {
    return kernel::Status::failure({std::string(code), {}, std::move(subject), std::move(detail)});
}

[[nodiscard]] contracts::CompositionProviderDescriptor
canonical_provider(contracts::CompositionProviderDescriptor value) {
    sort_strings(value.offered_services);
    sort_strings(value.required_services);
    sort_strings(value.required_capabilities);
    sort_strings(value.conflicts);
    sort_strings(value.after_provider_ids);
    return value;
}

[[nodiscard]] std::vector<contracts::CompositionComponentContribution>
canonical_components(std::vector<contracts::CompositionComponentContribution> values) {
    std::sort(values.begin(), values.end(), [](const auto &left, const auto &right) {
        return Utf8Less{}(left.component_id, right.component_id);
    });
    return values;
}

[[nodiscard]] std::vector<contracts::CompositionSystemContribution>
canonical_systems(std::vector<contracts::CompositionSystemContribution> values) {
    for (auto &value : values) {
        sort_strings(value.required_services);
        sort_strings(value.required_components);
        sort_strings(value.provided_components);
        sort_strings(value.semantic_stage_ids);
        sort_strings(value.executable_node_ids);
        sort_strings(value.read_state_shards);
        sort_strings(value.write_state_shards);
        sort_strings(value.required_barriers);
        sort_strings(value.required_capabilities);
        sort_strings(value.conflicts);
        sort_strings(value.after);
        sort_strings(value.before);
    }
    std::sort(values.begin(), values.end(), [](const auto &left, const auto &right) {
        return Utf8Less{}(left.contribution_id, right.contribution_id);
    });
    return values;
}

[[nodiscard]] std::vector<contracts::CompositionServiceBinding>
canonical_bindings(std::vector<contracts::CompositionServiceBinding> values) {
    std::sort(values.begin(), values.end(), [](const auto &left, const auto &right) {
        return std::tie(left.consumer_kind, left.consumer_id, left.service_key, left.provider_id) <
               std::tie(right.consumer_kind, right.consumer_id, right.service_key,
                        right.provider_id);
    });
    return values;
}

[[nodiscard]] std::vector<contracts::CompositionScopePolicy>
canonical_scopes(std::vector<contracts::CompositionScopePolicy> values) {
    std::sort(values.begin(), values.end(), [](const auto &left, const auto &right) {
        return scope_index(left.scope) < scope_index(right.scope);
    });
    return values;
}

[[nodiscard]] contracts::CompositionReconfigurationPolicy
canonical_reconfiguration(contracts::CompositionReconfigurationPolicy value) {
    sort_strings(value.allowed_barriers);
    return value;
}

[[nodiscard]] contracts::CompositionBackendRequest
canonical_backend(contracts::CompositionBackendRequest value) {
    sort_strings(value.required_capabilities);
    return value;
}

using ServiceKey = std::pair<std::string, std::string>;

// Only immutable Runtime policy/identity evidence lives here. Provider ownership,
// service controls, rollback records and generation counters live in the kernel.
struct RuntimeSnapshot {
    contracts::ResolvedSimulationComposition resolved;
    kernel::PreparedLifecyclePlan prepared;
    std::map<ServiceKey, const std::type_info *> service_types;
};

[[nodiscard]] const contracts::CompositionProviderDescriptor *
provider_for(const RuntimeSnapshot &snapshot, std::string_view id) {
    const auto &providers = snapshot.resolved.manifest.providers;
    const auto found = std::find_if(providers.begin(), providers.end(), [&](const auto &provider) {
        return provider.provider_id == id;
    });
    return found == providers.end() ? nullptr : &*found;
}

[[nodiscard]] const contracts::CompositionPluginDescriptor *
plugin_for(const contracts::SimulationCompositionManifest &manifest, std::string_view id) {
    const auto found = std::find_if(manifest.plugins.begin(), manifest.plugins.end(),
                                    [&](const auto &plugin) { return plugin.plugin_id == id; });
    return found == manifest.plugins.end() ? nullptr : &*found;
}

[[nodiscard]] kernel::Result<RuntimeSnapshot>
lower_runtime(contracts::ResolvedSimulationComposition resolved,
              const kernel::FactoryCatalog &catalog) {
    const auto validation = validate_resolved_composition(resolved, catalog);
    if (!validation.valid) {
        const auto &issue = validation.issues.front();
        return kernel::Result<RuntimeSnapshot>::failure(
            {issue.code, issue.path, issue.path, issue.detail});
    }

    kernel::LifecyclePlan plan;
    plan.scopes.ancestor_first = {
        std::string(contracts::kScopeApplication), std::string(contracts::kScopeBackend),
        std::string(contracts::kScopeBatch), std::string(contracts::kScopeWorld),
        std::string(contracts::kScopeEpisode)};
    std::map<ServiceKey, const std::type_info *> types;
    for (const auto &provider : resolved.manifest.providers) {
        const auto *factory = catalog.declaration(runtime_factory_key(provider.provider_id));
        for (const auto &key : provider.offered_services) {
            const auto offer = std::find_if(factory->offers.begin(), factory->offers.end(),
                                            [&](const auto &item) { return item.key == key; });
            types.emplace(ServiceKey{provider.provider_id, key}, offer->native_type);
        }
    }
    const auto requirements = [&](std::string_view kind, std::string_view id,
                                  const std::vector<std::string> &required) {
        std::vector<kernel::ServiceRequirement> result;
        result.reserve(required.size());
        for (const auto &key : required) {
            const auto binding =
                std::find_if(resolved.manifest.service_bindings.begin(),
                             resolved.manifest.service_bindings.end(), [&](const auto &item) {
                                 return item.consumer_kind == kind && item.consumer_id == id &&
                                        item.service_key == key;
                             });
            result.push_back({key, types.at({binding->provider_id, key})});
        }
        return result;
    };
    for (const auto &provider : resolved.manifest.providers) {
        plan.providers.push_back(
            {provider.provider_id, runtime_factory_key(provider.provider_id),
             runtime_factory_identity(provider, *plugin_for(resolved.manifest, provider.plugin_id)),
             std::string(contracts::to_string(provider.scope)),
             provider.canonical_configuration_json, provider.offered_services,
             requirements("provider", provider.provider_id, provider.required_services)});
        for (const auto &prerequisite : provider.after_provider_ids) {
            plan.provider_dependencies.push_back({prerequisite, provider.provider_id});
        }
    }
    for (const auto &system : resolved.manifest.system_contributions) {
        plan.external_consumers.push_back(
            {{"system", system.contribution_id},
             requirements("system", system.contribution_id, system.required_services)});
    }
    for (const auto &binding : resolved.manifest.service_bindings) {
        plan.bindings.push_back({{binding.consumer_kind, binding.consumer_id},
                                 binding.service_key,
                                 binding.provider_id});
    }
    plan.claimed_construction_order = resolved.provider_construction_order;
    auto prepared = kernel::prepare_lifecycle(std::move(plan), catalog);
    if (!prepared) {
        return kernel::Result<RuntimeSnapshot>::failure(runtime_lifecycle_error(prepared.error()));
    }
    return kernel::Result<RuntimeSnapshot>::success(
        {std::move(resolved), std::move(prepared).value(), std::move(types)});
}

// These are Runtime-v1 replacement restrictions, not lifecycle transaction
// mechanics. The kernel independently validates live factory snapshots, suffix
// boundaries, typed bindings, effect handover and failure atomicity.
[[nodiscard]] kernel::Status validate_runtime_replacement(const RuntimeSnapshot &current,
                                                          const RuntimeSnapshot &next,
                                                          contracts::CompositionScope scope,
                                                          std::string_view barrier) {
    const auto &old_manifest = current.resolved.manifest;
    const auto &new_manifest = next.resolved.manifest;
    for (const auto *manifest : {&old_manifest, &new_manifest}) {
        const auto &allowed = manifest->reconfiguration_policy.allowed_barriers;
        if (std::find(allowed.begin(), allowed.end(), barrier) == allowed.end()) {
            return fail(kErrorRebuildBarrierRejected, std::string(contracts::to_string(scope)),
                        std::string(barrier));
        }
    }
    if (canonical_components(old_manifest.component_contributions) !=
            canonical_components(new_manifest.component_contributions) ||
        canonical_systems(old_manifest.system_contributions) !=
            canonical_systems(new_manifest.system_contributions) ||
        current.resolved.system_registration_order != next.resolved.system_registration_order) {
        return fail(kErrorReplacementBoundaryViolation, std::string(contracts::to_string(scope)),
                    "provider replacement cannot mutate component or system contributions");
    }
    if (canonical_scopes(old_manifest.scope_policies) !=
            canonical_scopes(new_manifest.scope_policies) ||
        canonical_reconfiguration(old_manifest.reconfiguration_policy) !=
            canonical_reconfiguration(new_manifest.reconfiguration_policy) ||
        old_manifest.evidence_policy != new_manifest.evidence_policy ||
        canonical_bindings(old_manifest.service_bindings) !=
            canonical_bindings(new_manifest.service_bindings)) {
        return fail(kErrorReplacementBoundaryViolation, std::string(contracts::to_string(scope)),
                    "scope, reconfiguration, and evidence policies are immutable during rebuild");
    }
    if (scope_index(scope) > scope_index(contracts::CompositionScope::backend) &&
        canonical_backend(old_manifest.backend_request) !=
            canonical_backend(new_manifest.backend_request)) {
        return fail(kErrorReplacementBoundaryViolation, std::string(contracts::to_string(scope)),
                    "backend selection can change only at application/backend rebuild scope");
    }

    std::set<std::string, Utf8Less> changed_plugins;
    std::set<std::string, Utf8Less> contribution_plugins;
    for (const auto &component : old_manifest.component_contributions) {
        contribution_plugins.emplace(component.plugin_id);
    }
    for (const auto &system : old_manifest.system_contributions) {
        contribution_plugins.emplace(system.plugin_id);
    }
    for (const auto *snapshot : {&current, &next}) {
        const auto &other = snapshot == &current ? next : current;
        for (const auto &provider : snapshot->resolved.manifest.providers) {
            if (affected(provider.scope, scope)) {
                changed_plugins.emplace(provider.plugin_id);
                continue;
            }
            const auto *other_provider = provider_for(other, provider.provider_id);
            if (!other_provider ||
                canonical_provider(provider) != canonical_provider(*other_provider)) {
                return fail(kErrorReplacementBoundaryViolation, provider.provider_id,
                            "provider outside the rebuilt scope changed");
            }
            const auto *old_plugin = plugin_for(old_manifest, provider.plugin_id);
            const auto *new_plugin = plugin_for(new_manifest, provider.plugin_id);
            if (!old_plugin || !new_plugin ||
                canonical_plugin(*old_plugin) != canonical_plugin(*new_plugin)) {
                return fail(kErrorReplacementBoundaryViolation, provider.provider_id,
                            "plugin identity used by an unaffected provider changed");
            }
        }
    }
    for (const auto *manifest : {&old_manifest, &new_manifest}) {
        const auto &other = manifest == &old_manifest ? new_manifest : old_manifest;
        for (const auto &plugin : manifest->plugins) {
            if (changed_plugins.contains(plugin.plugin_id) &&
                !contribution_plugins.contains(plugin.plugin_id)) {
                continue;
            }
            const auto *other_plugin = plugin_for(other, plugin.plugin_id);
            if (!other_plugin || canonical_plugin(plugin) != canonical_plugin(*other_plugin)) {
                return fail(kErrorReplacementBoundaryViolation, plugin.plugin_id,
                            "plugin identity outside the rebuilt scope changed");
            }
        }
    }
    // Runtime v1 keeps all admitted provider/service native types stable, not
    // only the unaffected bindings covered by the neutral suffix operation.
    for (const auto *snapshot : {&current, &next}) {
        const auto &other = snapshot == &current ? next : current;
        for (const auto &[key, type] : snapshot->service_types) {
            const auto counterpart = other.service_types.find(key);
            if (counterpart == other.service_types.end() || !type || !counterpart->second ||
                *type != *counterpart->second) {
                return fail(kErrorReplacementBoundaryViolation, key.first + ":" + key.second,
                            "service type changed across replacement");
            }
        }
    }
    for (const auto *manifest : {&old_manifest, &new_manifest}) {
        for (const auto &provider : manifest->providers) {
            if (affected(provider.scope, scope) &&
                provider.restart_policy != "rebuild_scope_generation") {
                return fail(kErrorRebuildBarrierRejected, provider.provider_id,
                            "provider restart policy requires " + provider.restart_policy);
            }
        }
    }
    return kernel::Status::success();
}

} // namespace

struct RuntimeComposition::Impl {
    explicit Impl(RuntimeSnapshot value)
        : active(std::make_shared<RuntimeSnapshot>(std::move(value))) {}
    // A moved/destroyed public wrapper may leave only an in-flight operation's
    // owner reference. Stop before member destruction so disposal callbacks see
    // intact snapshots and the operation mutex, not partially destroyed fields.
    ~Impl() { stop(); }

    mutable std::recursive_mutex mutex;
    std::shared_ptr<RuntimeSnapshot> active;
    std::shared_ptr<RuntimeSnapshot> pending;
    std::shared_ptr<kernel::CompositionSession> session;
    // A selector into owner DTOs, not an independently advanced generation.
    // Only the kernel's published generation determines which DTO is visible.
    std::string publication_scope;
    std::uint64_t previous_generation = 0;
    bool operation = false;

    [[nodiscard]] const RuntimeSnapshot &visible_snapshot() const {
        if (pending) {
            const auto generation = session->generation(publication_scope);
            if (generation && generation.value() != previous_generation) {
                return *pending;
            }
        }
        return *active;
    }

    // Caller holds mutex. The kernel's published generation remains the sole
    // source of freshness; no separate counter survives or races publication.
    [[nodiscard]] kernel::Status validate_expectation(const ScopeExpectation &expected) const {
        if (!session || session->stopped()) {
            return fail(kErrorRuntimeShutdown, {}, "composition runtime is stopped");
        }
        if (operation) {
            return fail(kErrorLifecycleOperationInProgress,
                        std::string(contracts::to_string(expected.scope_)),
                        "scope expectation requires a stable owner operation boundary");
        }
        if (!session->frozen()) {
            return fail(kErrorRuntimeShutdown, {}, "composition runtime is stopping");
        }
        if (expected.owner_.lock().get() != this) {
            return fail(kErrorScopeOwnerMismatch,
                        std::string(contracts::to_string(expected.scope_)),
                        "scope expectation was not issued by this runtime owner");
        }
        const auto generation = session->generation(contracts::to_string(expected.scope_));
        if (!generation) {
            return kernel::Status::failure(runtime_lifecycle_error(generation.error()));
        }
        if (generation.value() != expected.generation_) {
            return fail(kErrorScopeGenerationStale,
                        std::string(contracts::to_string(expected.scope_)),
                        "scope generation has changed");
        }
        return kernel::Status::success();
    }

    [[nodiscard]] kernel::Status
    rebuild(contracts::CompositionScope scope, std::string_view barrier,
            std::optional<contracts::ResolvedSimulationComposition> replacement,
            const kernel::FactoryCatalog *catalog, const ScopeExpectation *expected) {
        std::lock_guard lock(mutex);
        if (!session || session->stopped()) {
            return fail(kErrorRuntimeShutdown, {}, "composition runtime is stopped");
        }
        if (operation) {
            return fail(kErrorLifecycleOperationInProgress,
                        std::string(contracts::to_string(scope)),
                        "a lifecycle rebuild is already in progress");
        }
        if (!session->frozen()) {
            // Realization completes before this owner is published. With no
            // owner rebuild active, the only observable non-frozen phase is a
            // stop callback; it retains the existing stopped-owner category.
            return fail(kErrorRuntimeShutdown, {}, "composition runtime is stopping");
        }
        if (!contracts::is_valid_scope(scope)) {
            return fail(contracts::kErrorInvalidScopePolicy, "$.scope",
                        "scope is outside the v1 scope domain");
        }
        if (expected) {
            auto validity = validate_expectation(*expected);
            if (!validity) {
                return validity;
            }
        }
        operation = true;
        struct ClearOperation {
            Impl &owner;
            ~ClearOperation() {
                owner.pending.reset();
                owner.operation = false;
            }
        } clear{*this};
        std::shared_ptr<RuntimeSnapshot> next = active;
        if (replacement) {
            // Preparation invokes live factory declarations. Establish the
            // owner operation guard before those callbacks, not just before
            // construction, so they cannot recursively replace/stop this owner.
            auto lowered = lower_runtime(std::move(*replacement), *catalog);
            if (!lowered) {
                return kernel::Status::failure(lowered.error());
            }
            next = std::make_shared<RuntimeSnapshot>(std::move(lowered).value());
        }
        auto admitted = validate_runtime_replacement(*active, *next, scope, barrier);
        if (!admitted) {
            return admitted;
        }
        auto generation = session->generation(contracts::to_string(scope));
        if (!generation) {
            return kernel::Status::failure(runtime_lifecycle_error(generation.error()));
        }
        publication_scope = std::string(contracts::to_string(scope));
        previous_generation = generation.value();
        pending = std::move(next);
        // All owner state used by queries is prepared before calling the kernel.
        // While candidate callbacks run, its generation is old and queries see
        // active. After the kernel's final swap, retiring callbacks see pending
        // alongside the newly published generations, even before this call returns.
        auto replaced = session->replace_suffix(publication_scope, pending->prepared);
        if (!replaced) {
            return kernel::Status::failure(runtime_lifecycle_error(replaced.error()));
        }
        // Moving first empties pending before the retired owner snapshot is
        // destroyed, so callbacks in a factory destructor also see active's new
        // DTO rather than selecting the retired pending value.
        active = std::move(pending);
        return kernel::Status::success();
    }

    void stop() noexcept {
        std::lock_guard lock(mutex);
        if (!operation && session) {
            session->stop();
        }
    }
};

RuntimeComposition::RuntimeComposition(std::shared_ptr<Impl> impl) noexcept
    : impl_(std::move(impl)) {}
RuntimeComposition::RuntimeComposition(RuntimeComposition &&) noexcept = default;
RuntimeComposition::~RuntimeComposition() {
    auto owner = std::move(impl_);
    if (owner) {
        owner->stop();
    }
}

std::unique_lock<std::recursive_mutex>
RuntimeComposition::lock_operation(const std::shared_ptr<Impl> &owner) {
    return owner ? std::unique_lock(owner->mutex) : std::unique_lock<std::recursive_mutex>{};
}

std::shared_ptr<kernel::CompositionSession> RuntimeComposition::borrow_session() const {
    const auto owner = impl_;
    auto lock = lock_operation(owner);
    return owner ? owner->session : nullptr;
}

bool RuntimeComposition::frozen() const noexcept {
    const auto owner = impl_;
    auto lock = lock_operation(owner);
    return owner && owner->session && owner->session->frozen();
}
bool RuntimeComposition::shutdown() const noexcept {
    const auto owner = impl_;
    auto lock = lock_operation(owner);
    return !owner || !owner->session || owner->session->stopped();
}
std::size_t RuntimeComposition::provider_count() const noexcept {
    const auto owner = impl_;
    auto lock = lock_operation(owner);
    return owner && owner->session ? owner->session->provider_count() : 0;
}
std::uint64_t
RuntimeComposition::scope_generation(contracts::CompositionScope scope) const noexcept {
    const auto owner = impl_;
    auto lock = lock_operation(owner);
    if (!owner || !owner->session || !contracts::is_valid_scope(scope)) {
        return 0;
    }
    const auto generation = owner->session->generation(contracts::to_string(scope));
    return generation ? generation.value() : 0;
}
std::optional<RuntimeComposition::ScopeExpectation>
RuntimeComposition::capture_scope(contracts::CompositionScope scope) const {
    const auto owner = impl_;
    auto lock = lock_operation(owner);
    if (!owner || !owner->session || owner->operation || !owner->session->frozen() ||
        !contracts::is_valid_scope(scope)) {
        return std::nullopt;
    }
    const auto generation = owner->session->generation(contracts::to_string(scope));
    if (!generation) {
        return std::nullopt;
    }
    return ScopeExpectation(owner, scope, generation.value());
}

kernel::Status RuntimeComposition::validate_scope(const ScopeExpectation &expected) const {
    const auto owner = impl_;
    auto lock = lock_operation(owner);
    return owner ? owner->validate_expectation(expected)
                 : fail(kErrorRuntimeShutdown, {}, "composition runtime is stopped");
}

std::string RuntimeComposition::requested_manifest_sha256() const {
    const auto owner = impl_;
    auto lock = lock_operation(owner);
    return owner ? owner->visible_snapshot().resolved.requested_manifest_sha256 : std::string{};
}
std::string RuntimeComposition::resolved_manifest_sha256() const {
    const auto owner = impl_;
    auto lock = lock_operation(owner);
    return owner ? owner->visible_snapshot().resolved.resolved_manifest_sha256 : std::string{};
}

kernel::Status RuntimeComposition::rebuild_owned(
    const std::shared_ptr<Impl> &owner, contracts::CompositionScope scope, std::string_view barrier,
    std::optional<contracts::ResolvedSimulationComposition> replacement,
    const kernel::FactoryCatalog *catalog, const ScopeExpectation *expected) {
    if (!owner) {
        return fail(kErrorRuntimeShutdown, {}, "composition runtime is stopped");
    }
    try {
        return owner->rebuild(scope, barrier, std::move(replacement), catalog, expected);
    } catch (const std::exception &exception) {
        return fail(kErrorProviderConstructionFailed, std::string(contracts::to_string(scope)),
                    exception.what());
    } catch (...) {
        return fail(kErrorProviderConstructionFailed, std::string(contracts::to_string(scope)),
                    "unknown exception");
    }
}

kernel::Status RuntimeComposition::rebuild_scope(contracts::CompositionScope scope,
                                                 std::string_view barrier) {
    const auto owner = impl_;
    return rebuild_owned(owner, scope, barrier, std::nullopt, nullptr, nullptr);
}

kernel::Status
RuntimeComposition::rebuild_scope(contracts::CompositionScope scope, std::string_view barrier,
                                  contracts::ResolvedSimulationComposition replacement,
                                  const kernel::FactoryCatalog &catalog) {
    const auto owner = impl_;
    return rebuild_owned(owner, scope, barrier, std::move(replacement), &catalog, nullptr);
}

kernel::Status RuntimeComposition::rebuild_scope(const ScopeExpectation &expected,
                                                 std::string_view barrier) {
    const auto owner = impl_;
    return rebuild_owned(owner, expected.scope_, barrier, std::nullopt, nullptr, &expected);
}

kernel::Status
RuntimeComposition::rebuild_scope(const ScopeExpectation &expected, std::string_view barrier,
                                  contracts::ResolvedSimulationComposition replacement,
                                  const kernel::FactoryCatalog &catalog) {
    const auto owner = impl_;
    return rebuild_owned(owner, expected.scope_, barrier, std::move(replacement), &catalog,
                         &expected);
}
void RuntimeComposition::stop() noexcept {
    const auto owner = impl_;
    if (owner) {
        owner->stop();
    }
}

kernel::Result<RuntimeComposition>
realize_runtime_composition(contracts::ResolvedSimulationComposition resolved,
                            const kernel::FactoryCatalog &catalog) {
    try {
        auto lowered = lower_runtime(std::move(resolved), catalog);
        if (!lowered) {
            return kernel::Result<RuntimeComposition>::failure(lowered.error());
        }
        auto owner = std::make_shared<RuntimeComposition::Impl>(std::move(lowered).value());
        auto realized = kernel::realize(owner->active->prepared);
        if (!realized) {
            return kernel::Result<RuntimeComposition>::failure(
                runtime_lifecycle_error(realized.error()));
        }
        owner->session = std::make_shared<kernel::CompositionSession>(std::move(realized).value());
        return kernel::Result<RuntimeComposition>::success(RuntimeComposition(std::move(owner)));
    } catch (const std::exception &exception) {
        return kernel::Result<RuntimeComposition>::failure(
            {std::string(kErrorProviderConstructionFailed), {}, "realize", exception.what()});
    } catch (...) {
        return kernel::Result<RuntimeComposition>::failure(
            {std::string(kErrorProviderConstructionFailed), {}, "realize", "unknown exception"});
    }
}

} // namespace runtime::composition
