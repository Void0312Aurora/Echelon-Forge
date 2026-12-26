#include <ostream>

#include "runtime/contracts/composition/composition_json.h"
#include "runtime/contracts/composition/composition_identity.h"
#include "runtime/composition/lifecycle_adapter.h"
#include "runtime/composition/runtime_factory.h"
#include "echelon_forge/kernel/lifecycle.h"
#include "runtime/contracts/runtime_composition_projection_contract.h"

#include <doctest/doctest.h>

#include <nlohmann/json.hpp>

#include <algorithm>
#include <chrono>
#include <condition_variable>
#include <fstream>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <new>
#include <optional>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <typeinfo>
#include <utility>
#include <vector>

namespace {

namespace composition = runtime::composition;
namespace contracts = runtime::composition_contracts;
namespace projection_contracts = runtime::projection_contracts;
namespace kernel = echelon_forge::kernel;

struct Trace {
    std::vector<std::string> entries;

    void push(std::string entry) { entries.push_back(std::move(entry)); }

    [[nodiscard]] std::vector<std::string> matching(std::string_view prefix) const {
        std::vector<std::string> result;
        for (const auto &entry : entries) {
            if (entry.starts_with(prefix)) {
                result.push_back(entry);
            }
        }
        return result;
    }
};

class TraceEffect final : public kernel::LifecycleEffect {
  public:
    TraceEffect(Trace &trace, std::string provider_id, bool fail_commit, bool handover_safe = true,
                std::function<void()> dispose_callback = {},
                std::function<void()> commit_callback = {})
        : trace_(trace), provider_id_(std::move(provider_id)), fail_commit_(fail_commit),
          handover_safe_(handover_safe), dispose_callback_(std::move(dispose_callback)),
          commit_callback_(std::move(commit_callback)) {}

    ~TraceEffect() override { trace_.push("effect.destroy:" + provider_id_); }

    kernel::Status commit() override {
        trace_.push("effect.commit:" + provider_id_);
        if (commit_callback_) {
            commit_callback_();
        }
        if (fail_commit_) {
            return kernel::Status::failure(
                composition::runtime_error(composition::kErrorLifecycleEffectCommitFailed,
                                           provider_id_, "injected commit failure"));
        }
        committed_ = true;
        return kernel::Status::success();
    }

    void rollback() noexcept override {
        if (!terminal_) {
            trace_.push("effect.rollback:" + provider_id_);
            terminal_ = true;
        }
    }

    void dispose() noexcept override {
        if (!terminal_) {
            trace_.push("effect.dispose:" + provider_id_);
            terminal_ = true;
            if (dispose_callback_) {
                dispose_callback_();
            }
        }
    }

    [[nodiscard]] bool supports_replacement_handover() const noexcept override {
        return handover_safe_;
    }

  private:
    Trace &trace_;
    std::string provider_id_;
    bool fail_commit_ = false;
    bool handover_safe_ = true;
    bool committed_ = false;
    bool terminal_ = false;
    std::function<void()> dispose_callback_;
    std::function<void()> commit_callback_;
};

class IntProviderInstance final : public kernel::ProviderInstance {
  public:
    IntProviderInstance(Trace &trace, std::string provider_id, std::string service_key, int value)
        : trace_(trace), provider_id_(std::move(provider_id)), service_key_(std::move(service_key)),
          value_(value) {}

    ~IntProviderInstance() override { trace_.push("instance.destroy:" + provider_id_); }

    void *query_service(std::string_view service_key,
                        const std::type_info &requested_type) noexcept override {
        return service_key == service_key_ && requested_type == typeid(int) ? &value_ : nullptr;
    }

  private:
    Trace &trace_;
    std::string provider_id_;
    std::string service_key_;
    int value_ = 0;
};

contracts::CompositionPluginDescriptor builtin_plugin_descriptor() {
    return {
        "builtin.core",
        "builtin.core",
        "1.0.0",
        ">=1.0.0 <2.0.0",
        {"native"},
        "truth_affecting_deterministic",
        {"repository_builtin", "test", std::nullopt},
        {},
        {},
        "{}",
    };
}

class IntProviderFactory final : public composition::RuntimeFactory {
  public:
    IntProviderFactory(Trace &trace, std::string provider_id, std::string offered_service,
                       contracts::CompositionScope scope, int base_value,
                       std::vector<std::string> required_services = {},
                       std::string implementation_version = "1.0.0",
                       std::string canonical_configuration_json = "{}", bool handover_safe = true)
        : trace_(trace), provider_id_(std::move(provider_id)),
          offered_service_(std::move(offered_service)), scope_(scope),
          implementation_version_(std::move(implementation_version)),
          canonical_configuration_json_(std::move(canonical_configuration_json)),
          base_value_(base_value), required_services_(std::move(required_services)),
          handover_safe_(handover_safe) {}

    composition::RuntimeFactoryMetadata metadata() const override {
        if (throw_metadata_on_access_) {
            throw std::bad_alloc{};
        }
        return {provider_id_,
                "builtin.core",
                implementation_version_,
                scope_,
                canonical_configuration_json_,
                plugin_descriptor_};
    }

    std::vector<kernel::ServiceDeclaration> services() const override {
        std::vector<kernel::ServiceDeclaration> offers{
            {offered_service_, report_double_service_ ? &typeid(double) : &typeid(int)}};
        if (extra_offer_) {
            offers.push_back(
                {"test.unselected.service", extra_offer_double_ ? &typeid(double) : &typeid(int)});
        }
        return offers;
    }

    kernel::Result<std::unique_ptr<kernel::ProviderInstance>>
    construct(kernel::ConstructionContext &context) override {
        ++construction_count_;
        trace_.push("construct:" + provider_id_);
        const bool fail_effect_commit = fail_effect_commit_next_;
        fail_effect_commit_next_ = false;
        auto dispose_callback = std::move(dispose_callback_next_);
        auto commit_callback = std::move(commit_callback_next_);
        static_cast<void>(context.adopt_effect(std::make_unique<TraceEffect>(
            trace_, provider_id_, fail_effect_commit, handover_safe_, std::move(dispose_callback),
            std::move(commit_callback))));
        if (invalid_context_sequence_next_) {
            const bool null_first = *invalid_context_sequence_next_;
            invalid_context_sequence_next_.reset();
            const auto null_effect = [&] { static_cast<void>(context.adopt_effect(nullptr)); };
            const auto wrong_type = [&] {
                static_cast<void>(context.service<double>(contracts::kServiceEnvironmentModel));
            };
            if (null_first) {
                null_effect();
                wrong_type();
            } else {
                wrong_type();
                null_effect();
            }
        }
        if (fail_next_) {
            fail_next_ = false;
            return kernel::Result<std::unique_ptr<kernel::ProviderInstance>>::failure(
                composition::runtime_error(composition::kErrorProviderConstructionFailed,
                                           provider_id_, "injected construction failure"));
        }

        if (ignore_lookup_error_next_) {
            ignore_lookup_error_next_ = false;
            static_cast<void>(context.service<int>(contracts::kServiceCompositionEvidenceSink));
        }

        int value = base_value_ + construction_count_;
        for (const auto &service_key : required_services_) {
            const auto dependency = context.service<int>(service_key);
            if (const int *pointer = dependency.try_get()) {
                value += *pointer;
            } else {
                return kernel::Result<std::unique_ptr<kernel::ProviderInstance>>::failure(
                    composition::runtime_error(composition::kErrorServiceUnavailable, provider_id_,
                                               service_key));
            }
        }
        if (mutate_identity_during_construct_next_) {
            mutate_identity_during_construct_next_ = false;
            implementation_version_ = "9.9.9";
        }
        if (mutate_extra_during_construct_next_) {
            mutate_extra_during_construct_next_ = false;
            extra_offer_double_ = true;
        }
        return kernel::Result<std::unique_ptr<kernel::ProviderInstance>>::success(
            std::make_unique<IntProviderInstance>(trace_, provider_id_, offered_service_, value));
    }

    void fail_next_construction() noexcept { fail_next_ = true; }

    void fail_next_effect_commit() noexcept { fail_effect_commit_next_ = true; }

    void ignore_lookup_error_next() noexcept { ignore_lookup_error_next_ = true; }

    void invalid_context_sequence_next(bool null_first) noexcept {
        invalid_context_sequence_next_ = null_first;
    }

    void offer_extra_service() noexcept { extra_offer_ = true; }

    void mutate_extra_service() noexcept { extra_offer_double_ = true; }

    void mutate_extra_during_next_construction() noexcept {
        mutate_extra_during_construct_next_ = true;
    }

    void set_dispose_callback(std::function<void()> callback) {
        dispose_callback_next_ = std::move(callback);
    }

    void set_commit_callback(std::function<void()> callback) {
        commit_callback_next_ = std::move(callback);
    }

    void mutate_identity_version(std::string version) {
        implementation_version_ = std::move(version);
    }

    void mutate_identity_during_next_construction() noexcept {
        mutate_identity_during_construct_next_ = true;
    }

    void set_plugin_version(std::string version) {
        plugin_descriptor_.plugin_version = std::move(version);
    }

    void mutate_service_type() noexcept { report_double_service_ = true; }

    void throw_metadata_on_access() noexcept { throw_metadata_on_access_ = true; }

  private:
    Trace &trace_;
    std::string provider_id_;
    std::string offered_service_;
    contracts::CompositionScope scope_ = contracts::CompositionScope::world;
    std::string implementation_version_ = "1.0.0";
    std::string canonical_configuration_json_ = "{}";
    contracts::CompositionPluginDescriptor plugin_descriptor_ = builtin_plugin_descriptor();
    int base_value_ = 0;
    std::vector<std::string> required_services_;
    int construction_count_ = 0;
    bool fail_next_ = false;
    bool fail_effect_commit_next_ = false;
    bool ignore_lookup_error_next_ = false;
    bool handover_safe_ = true;
    bool report_double_service_ = false;
    bool throw_metadata_on_access_ = false;
    bool mutate_identity_during_construct_next_ = false;
    bool extra_offer_ = false;
    bool extra_offer_double_ = false;
    bool mutate_extra_during_construct_next_ = false;
    std::optional<bool> invalid_context_sequence_next_;
    std::function<void()> dispose_callback_next_;
    std::function<void()> commit_callback_next_;
};

class MetadataOnlyFactory final : public composition::RuntimeFactory {
  public:
    MetadataOnlyFactory(contracts::CompositionProviderDescriptor descriptor,
                        contracts::CompositionPluginDescriptor plugin)
        : metadata_{descriptor.provider_id,
                    descriptor.plugin_id,
                    descriptor.implementation_version,
                    descriptor.scope,
                    descriptor.canonical_configuration_json,
                    std::move(plugin)},
          offered_services_(descriptor.offered_services.begin(),
                            descriptor.offered_services.end()) {}

    composition::RuntimeFactoryMetadata metadata() const override { return metadata_; }

    std::vector<kernel::ServiceDeclaration> services() const override {
        std::vector<kernel::ServiceDeclaration> offers;
        for (const auto &service_key : offered_services_) {
            offers.push_back({service_key, &typeid(int)});
        }
        return offers;
    }

    kernel::Result<std::unique_ptr<kernel::ProviderInstance>>
    construct(kernel::ConstructionContext &) override {
        return kernel::Result<std::unique_ptr<kernel::ProviderInstance>>::failure(
            composition::runtime_error(composition::kErrorProviderConstructionFailed,
                                       metadata_.provider_id,
                                       "metadata-only factory must not be realized"));
    }

  private:
    composition::RuntimeFactoryMetadata metadata_;
    std::set<std::string, std::less<>> offered_services_;
};

std::string read_text_file(const std::string &path) {
    std::ifstream stream(path, std::ios::binary);
    REQUIRE(stream.good());
    std::ostringstream buffer;
    buffer << stream.rdbuf();
    return buffer.str();
}

contracts::CompositionProviderDescriptor provider(std::string provider_id,
                                                  contracts::CompositionScope scope,
                                                  std::string offered_service,
                                                  std::vector<std::string> required_services = {}) {
    contracts::CompositionProviderDescriptor result;
    result.provider_id = std::move(provider_id);
    result.plugin_id = "builtin.core";
    result.implementation_version = "1.0.0";
    result.scope = scope;
    result.cardinality = "one_per_scope";
    result.offered_services = {std::move(offered_service)};
    result.required_services = std::move(required_services);
    result.restart_policy = "rebuild_scope_generation";
    result.teardown_policy = "reverse_dependency_order";
    result.canonical_configuration_json = "{}";
    return result;
}

void refresh_identity(contracts::ResolvedSimulationComposition &resolved) {
    const auto identity = composition::compute_composition_identity(resolved);
    if (!identity) {
        throw std::runtime_error(identity.error().detail);
    }
    resolved.requested_manifest_sha256 = identity.value().requested_manifest_sha256;
    resolved.resolved_manifest_sha256 = identity.value().resolved_manifest_sha256;
}

contracts::ResolvedSimulationComposition make_resolved() {
    contracts::ResolvedSimulationComposition resolved;
    resolved.schema_version = std::string(contracts::kResolvedManifestSchemaVersion);
    resolved.resolver_contract_version = std::string(contracts::kResolverContractVersion);
    resolved.provider_construction_order = {
        "provider.application",
        "provider.backend",
        "provider.world",
        "provider.episode",
    };
    resolved.system_registration_order = {"system.test"};

    auto &manifest = resolved.manifest;
    manifest.schema_version = std::string(contracts::kManifestSchemaVersion);
    manifest.composition_id = "test.lifecycle";
    manifest.contract_versions = {"1.0.0", "1.0.0", "1.0.0", "1.0.0"};
    manifest.requested_profile = {"test.profile", "1.0.0"};
    manifest.plugins.push_back(builtin_plugin_descriptor());
    manifest.providers = {
        provider("provider.application", contracts::CompositionScope::application,
                 std::string(contracts::kServiceEnvironmentModel)),
        provider("provider.backend", contracts::CompositionScope::backend,
                 std::string(contracts::kServiceWorldBatchBackend)),
        provider("provider.world", contracts::CompositionScope::world,
                 std::string(contracts::kServiceEffectsModel),
                 {std::string(contracts::kServiceEnvironmentModel)}),
        provider("provider.episode", contracts::CompositionScope::episode,
                 std::string(contracts::kServiceSensorModel),
                 {std::string(contracts::kServiceEffectsModel)}),
    };
    manifest.service_bindings = {
        {
            "provider",
            "provider.world",
            std::string(contracts::kServiceEnvironmentModel),
            "provider.application",
        },
        {
            "provider",
            "provider.episode",
            std::string(contracts::kServiceEffectsModel),
            "provider.world",
        },
        {
            "system",
            "system.test",
            std::string(contracts::kServiceSensorModel),
            "provider.episode",
        },
    };
    manifest.component_contributions = {{"TestComponent", "builtin.core", "component.test"}};
    contracts::CompositionSystemContribution system;
    system.contribution_id = "system.test";
    system.plugin_id = "builtin.core";
    system.registration_factory_id = "system.register_test";
    system.domain = "common";
    system.required_services = {std::string(contracts::kServiceSensorModel)};
    system.required_components = {"TestComponent"};
    manifest.system_contributions = {std::move(system)};
    manifest.backend_request = {
        "cpu.test",
        "provider.backend",
        {},
    };
    manifest.scope_policies = {
        {
            contracts::CompositionScope::application,
            std::nullopt,
            "singleton",
            "host_reconfiguration_or_shutdown",
        },
        {
            contracts::CompositionScope::backend,
            contracts::CompositionScope::application,
            "singleton",
            "backend_switch_or_failure",
        },
        {
            contracts::CompositionScope::batch,
            contracts::CompositionScope::backend,
            "one_per_parent",
            "batch_resize_or_reconfiguration",
        },
        {
            contracts::CompositionScope::world,
            contracts::CompositionScope::batch,
            "one_per_parent",
            "world_replacement_or_composition_change",
        },
        {
            contracts::CompositionScope::episode,
            contracts::CompositionScope::world,
            "one_per_parent",
            "reset_or_episode_completion",
        },
    };
    manifest.reconfiguration_policy = {
        "rebuild_scope_generation",
        "forbidden",
        {"episode_end", "pre_run", "world_rebuild"},
    };
    manifest.evidence_policy = {
        std::string(contracts::kCanonicalizationId),
        std::string(contracts::kCanonicalHashAlgorithm),
        true,
        true,
        true,
    };
    manifest.compatibility_claims = {"test.lifecycle"};
    refresh_identity(resolved);
    return resolved;
}

struct CatalogBundle {
    explicit CatalogBundle(Trace &trace, std::string world_version = "1.0.0",
                           std::string world_configuration = "{}", int world_base = 20,
                           bool world_handover_safe = true, bool world_reports_double = false,
                           std::string plugin_version = "1.0.0", bool extra_world_offer = false) {
        factories.emplace(
            "provider.application",
            std::make_shared<IntProviderFactory>(trace, "provider.application",
                                                 std::string(contracts::kServiceEnvironmentModel),
                                                 contracts::CompositionScope::application, 10));
        factories.emplace("provider.backend", std::make_shared<IntProviderFactory>(
                                                  trace, "provider.backend",
                                                  std::string(contracts::kServiceWorldBatchBackend),
                                                  contracts::CompositionScope::backend, 100));
        factories.emplace("provider.world",
                          std::make_shared<IntProviderFactory>(
                              trace, "provider.world", std::string(contracts::kServiceEffectsModel),
                              contracts::CompositionScope::world, world_base,
                              std::vector<std::string>{
                                  std::string(contracts::kServiceEnvironmentModel),
                              },
                              std::move(world_version), std::move(world_configuration),
                              world_handover_safe));
        factories.emplace("provider.episode", std::make_shared<IntProviderFactory>(
                                                  trace, "provider.episode",
                                                  std::string(contracts::kServiceSensorModel),
                                                  contracts::CompositionScope::episode, 30,
                                                  std::vector<std::string>{
                                                      std::string(contracts::kServiceEffectsModel),
                                                  }));
        if (world_reports_double) {
            factories.at("provider.world")->mutate_service_type();
        }
        if (extra_world_offer) {
            factories.at("provider.world")->offer_extra_service();
        }
        for (const auto &[_, factory] : factories) {
            factory->set_plugin_version(plugin_version);
            REQUIRE(catalog.register_factory(factory).ok());
        }
        REQUIRE(catalog.freeze().ok());
    }

    [[nodiscard]] std::shared_ptr<IntProviderFactory> factory(std::string_view provider_id) {
        return factories.at(std::string(provider_id));
    }

    kernel::FactoryCatalog catalog;
    std::map<std::string, std::shared_ptr<IntProviderFactory>> factories;
};

composition::RuntimeComposition realize(contracts::ResolvedSimulationComposition resolved,
                                        const kernel::FactoryCatalog &catalog) {
    auto result = composition::realize_runtime_composition(std::move(resolved), catalog);
    REQUIRE(result.ok());
    return std::move(result).value();
}

} // namespace

TEST_SUITE("composition_lifecycle") {

    TEST_CASE("native projection revalidation reproduces request lock and authority fixtures") {
        const std::string request_path = std::string(EF_SOURCE_ROOT) +
                                         "/tests/architecture/composition/fixtures/"
                                         "default_runtime_composition_request.v1.json";
        const std::string lock_path = std::string(EF_SOURCE_ROOT) +
                                      "/tests/architecture/composition/fixtures/"
                                      "default_admitted_catalog_lock.v1.json";
        const std::string authority_path = std::string(EF_SOURCE_ROOT) +
                                           "/tests/architecture/composition/fixtures/"
                                           "owner_authority_registry.v1.json";
        const auto request = read_text_file(request_path);
        const auto lock = read_text_file(lock_path);
        const auto authority = read_text_file(authority_path);
        const auto valid = projection_contracts::validate_runtime_composition_projection_json(
            request, lock, authority);
        CHECK(valid.valid);
        CHECK(valid.issues.empty());

        auto forged_lock = nlohmann::json::parse(lock);
        forged_lock["entries"][0]["provenance"]["artifact_kind"] = "native_package";
        forged_lock["entries"][0]["provenance"]["artifact_sha256"] = nullptr;
        const auto rejected_provenance =
            projection_contracts::validate_runtime_composition_projection_json(
                request, forged_lock.dump(), authority);
        CHECK_FALSE(rejected_provenance.valid);
        CHECK(std::any_of(
            rejected_provenance.issues.begin(), rejected_provenance.issues.end(),
            [](const auto &issue) { return issue.code == "projection.provenance_hash_required"; }));

        auto partial_lock = nlohmann::json::parse(lock);
        partial_lock["entries"].erase(partial_lock["entries"].begin());
        const auto rejected_partial =
            projection_contracts::validate_runtime_composition_projection_json(
                request, partial_lock.dump(), authority);
        CHECK_FALSE(rejected_partial.valid);
        CHECK(std::any_of(rejected_partial.issues.begin(), rejected_partial.issues.end(),
                          [](const auto &issue) {
                              return issue.code == "projection.identity_mismatch" ||
                                     issue.code == "projection.unmet_capability";
                          }));

        auto malformed_request = nlohmann::json::parse(request);
        malformed_request["intent"]["extra"] = true;
        const auto rejected_request =
            projection_contracts::validate_runtime_composition_projection_json(
                malformed_request.dump(), lock, authority);
        CHECK_FALSE(rejected_request.valid);
        CHECK(std::any_of(
            rejected_request.issues.begin(), rejected_request.issues.end(),
            [](const auto &issue) { return issue.code == "projection.unexpected_field"; }));

        auto forged_authority = nlohmann::json::parse(authority);
        forged_authority["categories"][0]["owner_id"] = "owner.attacker";
        const auto rejected_authority =
            projection_contracts::validate_runtime_composition_projection_json(
                request, lock, forged_authority.dump());
        CHECK_FALSE(rejected_authority.valid);
        CHECK(std::any_of(rejected_authority.issues.begin(), rejected_authority.issues.end(),
                          [](const auto &issue) {
                              return issue.code == "projection.invalid_authority" ||
                                     issue.code == "projection.identity_mismatch";
                          }));

        auto invalid_contract_version = nlohmann::json::parse(lock);
        invalid_contract_version["contract_version"] =
            "echelon_forge.admitted_catalog_lock_contract.v0";
        const auto rejected_contract_version =
            projection_contracts::validate_runtime_composition_projection_json(
                request, invalid_contract_version.dump(), authority);
        CHECK_FALSE(rejected_contract_version.valid);
        CHECK(std::any_of(rejected_contract_version.issues.begin(),
                          rejected_contract_version.issues.end(), [](const auto &issue) {
                              return issue.code == "projection.unsupported_contract_version";
                          }));

        auto invalid_lock_id = nlohmann::json::parse(lock);
        invalid_lock_id["lock_id"] = "Invalid Lock Id";
        const auto rejected_lock_id =
            projection_contracts::validate_runtime_composition_projection_json(
                request, invalid_lock_id.dump(), authority);
        CHECK_FALSE(rejected_lock_id.valid);
        CHECK(std::any_of(
            rejected_lock_id.issues.begin(), rejected_lock_id.issues.end(),
            [](const auto &issue) { return issue.code == "projection.invalid_identifier"; }));

        auto invalid_lock_version = nlohmann::json::parse(lock);
        invalid_lock_version["lock_version"] = "v1";
        const auto rejected_lock_version =
            projection_contracts::validate_runtime_composition_projection_json(
                request, invalid_lock_version.dump(), authority);
        CHECK_FALSE(rejected_lock_version.valid);
        CHECK(std::any_of(
            rejected_lock_version.issues.begin(), rejected_lock_version.issues.end(),
            [](const auto &issue) { return issue.code == "projection.invalid_version"; }));
    }

    TEST_CASE("native JSON ingestion reproduces the frozen resolved composition fixture") {
        const std::string requested_fixture_path = std::string(EF_SOURCE_ROOT) +
                                                   "/tests/architecture/composition/fixtures/"
                                                   "default_compatibility_manifest.requested.json";
        const std::string requested_fixture = read_text_file(requested_fixture_path);
        const auto requested =
            composition::parse_simulation_composition_manifest_json(requested_fixture);
        REQUIRE(requested.ok());
        CHECK(requested.value().providers.size() == 11);
        CHECK(requested.value().component_contributions.size() == 94);
        CHECK(requested.value().system_contributions.size() == 37);

        std::string requested_with_extra_field = requested_fixture;
        const std::string schema_version = "\"schema_version\":";
        const auto schema_version_position = requested_with_extra_field.find(schema_version);
        REQUIRE(schema_version_position != std::string::npos);
        requested_with_extra_field.insert(schema_version_position, "\"unexpected\": true, ");
        const auto rejected_requested =
            composition::parse_simulation_composition_manifest_json(requested_with_extra_field);
        CHECK_FALSE(rejected_requested.ok());
        CHECK(rejected_requested.error().code == contracts::kErrorUnexpectedField);
        CHECK(rejected_requested.error().subject == "$.unexpected");

        const std::string fixture_path = std::string(EF_SOURCE_ROOT) +
                                         "/tests/architecture/composition/fixtures/"
                                         "default_compatibility_manifest.resolved.json";
        const std::string fixture = read_text_file(fixture_path);
        auto parsed = composition::parse_resolved_composition_json(fixture);
        REQUIRE(parsed.ok());
        auto resolved = std::move(parsed).value();
        CHECK(resolved.manifest.providers.size() == 11);
        CHECK(resolved.manifest.component_contributions.size() == 94);
        CHECK(resolved.manifest.system_contributions.size() == 37);
        CHECK(resolved.provider_construction_order.size() == 11);
        CHECK(resolved.system_registration_order.size() == 37);

        kernel::FactoryCatalog catalog;
        for (const auto &provider_descriptor : resolved.manifest.providers) {
            const auto plugin =
                std::find_if(resolved.manifest.plugins.begin(), resolved.manifest.plugins.end(),
                             [&](const auto &candidate) {
                                 return candidate.plugin_id == provider_descriptor.plugin_id;
                             });
            REQUIRE(plugin != resolved.manifest.plugins.end());
            REQUIRE(catalog
                        .register_factory(
                            std::make_shared<MetadataOnlyFactory>(provider_descriptor, *plugin))
                        .ok());
        }
        REQUIRE(catalog.freeze().ok());
        const auto validation = composition::validate_resolved_composition(resolved, catalog);
        CHECK(validation.valid);

        std::string floating = fixture;
        const std::string configuration = "\"configuration\": {}";
        const auto configuration_position = floating.find(configuration);
        REQUIRE(configuration_position != std::string::npos);
        floating.replace(configuration_position, configuration.size(),
                         "\"configuration\": {\"forbidden_float\": 1.5}");
        const auto rejected = composition::parse_resolved_composition_json(floating);
        CHECK_FALSE(rejected.ok());
        CHECK(rejected.error().code == contracts::kErrorNoncanonicalNumber);
    }

    TEST_CASE("Runtime ingestion rejects nested decoded duplicate names before DTO parsing") {
        const std::string fixture_path = std::string(EF_SOURCE_ROOT) +
                                         "/tests/architecture/composition/fixtures/"
                                         "default_compatibility_manifest.resolved.json";
        const auto fixture = read_text_file(fixture_path);
        const std::string marker = "\"configuration\": {}";
        const auto position = fixture.find(marker);
        REQUIRE(position != std::string::npos);
        for (const auto configuration : {
                 R"("configuration": {"outer":{"value":1,"value":2}})",
                 R"("configuration": {"outer":{"value":1,"\u0076alue":2}})",
             }) {
            auto duplicate = fixture;
            duplicate.replace(position, marker.size(), configuration);
            const auto rejected = composition::parse_resolved_composition_json(duplicate);
            CHECK_FALSE(rejected.ok());
            CHECK(rejected.error().code == contracts::kErrorInvalidJsonType);
            CHECK(rejected.error().path.starts_with("$.manifest."));
            CHECK(rejected.error().path.ends_with(".configuration.outer.value"));
            CHECK(rejected.error().subject == rejected.error().path);
        }
        const auto escaped_manifest =
            composition::parse_resolved_composition_json(R"({"manifest":{},"\u006danifest":{}})");
        CHECK_FALSE(escaped_manifest.ok());
        CHECK(escaped_manifest.error().code == contracts::kErrorInvalidJsonType);
        CHECK(escaped_manifest.error().path == "$.manifest");
        // Duplicate rejection precedes closed-envelope missing-field admission;
        // a last-key-wins DOM would have lost this second spelling entirely.
        CHECK(escaped_manifest.error().subject == "$.manifest");
    }

    TEST_CASE("typed Runtime admission reports malformed UTF-8 instead of throwing") {
        Trace trace;
        CatalogBundle bundle(trace);
        auto resolved = make_resolved();
        auto &provider = resolved.manifest.providers.front();
        provider.canonical_configuration_json =
            std::string("{\"text\":\"") + static_cast<char>(0xff) + "\"}";
        contracts::CompositionValidationResult validation;
        CHECK_NOTHROW(validation =
                          composition::validate_resolved_composition(resolved, bundle.catalog));
        CHECK_FALSE(validation.valid);
        CHECK(
            std::any_of(validation.issues.begin(), validation.issues.end(), [](const auto &issue) {
                return issue.code == contracts::kErrorInvalidJsonType;
            }));
    }

    TEST_CASE("provider catalog freezes deterministically and rejects duplicate mutation") {
        Trace trace;
        kernel::FactoryCatalog catalog;
        auto factory = std::make_shared<IntProviderFactory>(
            trace, "provider.application", std::string(contracts::kServiceEnvironmentModel),
            contracts::CompositionScope::application, 10);
        CHECK(catalog.register_factory(factory).ok());
        const auto duplicate = catalog.register_factory(factory);
        CHECK_FALSE(duplicate.ok());
        CHECK(duplicate.error().code == "kernel.declaration.duplicate");
        CHECK(catalog.freeze().ok());
        CHECK(catalog.frozen());
        const auto frozen = catalog.register_factory(std::move(factory));
        CHECK_FALSE(frozen.ok());
        CHECK(frozen.error().code == "kernel.catalog.frozen");
        CHECK(catalog.keys() == std::vector<kernel::DeclarationKey>{
                                    composition::runtime_factory_key("provider.application")});
    }

    TEST_CASE("native validation rejects catalog and resolved-order mismatch before construction") {
        Trace trace;
        CatalogBundle bundle(trace);
        auto resolved = make_resolved();
        CHECK(composition::validate_resolved_composition(resolved, bundle.catalog).valid);

        std::swap(resolved.provider_construction_order[0], resolved.provider_construction_order[1]);
        const auto validation =
            composition::validate_resolved_composition(resolved, bundle.catalog);
        CHECK_FALSE(validation.valid);
        CHECK(
            std::any_of(validation.issues.begin(), validation.issues.end(), [](const auto &issue) {
                return issue.code == composition::kErrorResolvedOrderMismatch;
            }));
        const auto realized =
            composition::realize_runtime_composition(std::move(resolved), bundle.catalog);
        CHECK_FALSE(realized.ok());
        CHECK(trace.matching("construct:").empty());
    }

    TEST_CASE("typed manifests cannot bypass canonical configuration validation") {
        Trace trace;
        CatalogBundle bundle(trace);

        auto unsorted = make_resolved();
        unsorted.manifest.plugins.front().canonical_configuration_json = "{\"z\":0,\"a\":1}";
        const auto unsorted_validation =
            composition::validate_resolved_composition(unsorted, bundle.catalog);
        CHECK_FALSE(unsorted_validation.valid);
        CHECK(std::any_of(unsorted_validation.issues.begin(), unsorted_validation.issues.end(),
                          [](const auto &issue) {
                              return issue.code == contracts::kErrorInvalidJsonType &&
                                     issue.path == "$.manifest.plugins.configuration";
                          }));

        auto floating = make_resolved();
        floating.manifest.providers.front().canonical_configuration_json = "{\"value\":1.5}";
        const auto floating_validation =
            composition::validate_resolved_composition(floating, bundle.catalog);
        CHECK_FALSE(floating_validation.valid);
        CHECK(std::any_of(floating_validation.issues.begin(), floating_validation.issues.end(),
                          [](const auto &issue) {
                              return issue.code == contracts::kErrorNoncanonicalNumber &&
                                     issue.path == "$.manifest.providers.configuration";
                          }));

        auto invalid_schema_values = make_resolved();
        invalid_schema_values.manifest.plugins.front().host_support = {"browser"};
        invalid_schema_values.manifest.plugins.front().artifact.sha256 = "short";
        invalid_schema_values.manifest.providers.front().teardown_policy = "unordered";
        invalid_schema_values.manifest.system_contributions.front().domain = "space";
        const auto schema_validation =
            composition::validate_resolved_composition(invalid_schema_values, bundle.catalog);
        CHECK_FALSE(schema_validation.valid);
        const auto has_path = [&](std::string_view path) {
            return std::any_of(schema_validation.issues.begin(), schema_validation.issues.end(),
                               [&](const auto &issue) { return issue.path == path; });
        };
        CHECK(has_path("$.manifest.plugins.host_support"));
        CHECK(has_path("$.manifest.plugins.artifact.sha256"));
        CHECK(has_path("$.manifest.providers.teardown_policy"));
        CHECK(has_path("$.manifest.system_contributions.domain"));
    }

    TEST_CASE("realization freezes typed services and disposes in reverse dependency order") {
        Trace trace;
        CatalogBundle bundle(trace);
        auto runtime = realize(make_resolved(), bundle.catalog);

        CHECK(runtime.frozen());
        CHECK(runtime.provider_count() == 4);
        CHECK(runtime.scope_generation(contracts::CompositionScope::application) == 1);
        const auto sensor =
            runtime.service_for<int>("system", "system.test", contracts::kServiceSensorModel);
        REQUIRE(sensor.valid());
        CHECK(sensor.provider_id() == "provider.episode");
        CHECK(sensor.scope_key() == contracts::kScopeEpisode);
        CHECK(sensor.generation() == 1);
        CHECK_FALSE(
            runtime.service_for<double>("system", "system.test", contracts::kServiceSensorModel)
                .valid());
        CHECK(trace.matching("construct:") == std::vector<std::string>{
                                                  "construct:provider.application",
                                                  "construct:provider.backend",
                                                  "construct:provider.world",
                                                  "construct:provider.episode",
                                              });
        CHECK(trace.matching("effect.commit:") == std::vector<std::string>{
                                                      "effect.commit:provider.application",
                                                      "effect.commit:provider.backend",
                                                      "effect.commit:provider.world",
                                                      "effect.commit:provider.episode",
                                                  });

        const auto before_stop = trace.entries.size();
        runtime.stop();
        CHECK(runtime.shutdown());
        CHECK_FALSE(sensor.valid());
        const std::vector<std::string> teardown_entries(
            trace.entries.begin() +
                static_cast<std::vector<std::string>::difference_type>(before_stop),
            trace.entries.end());
        CHECK(teardown_entries == std::vector<std::string>{
                                      "effect.dispose:provider.episode",
                                      "effect.destroy:provider.episode",
                                      "instance.destroy:provider.episode",
                                      "effect.dispose:provider.world",
                                      "effect.destroy:provider.world",
                                      "instance.destroy:provider.world",
                                      "effect.dispose:provider.backend",
                                      "effect.destroy:provider.backend",
                                      "instance.destroy:provider.backend",
                                      "effect.dispose:provider.application",
                                      "effect.destroy:provider.application",
                                      "instance.destroy:provider.application",
                                  });
        CHECK(trace.matching("instance.destroy:") == std::vector<std::string>{
                                                         "instance.destroy:provider.episode",
                                                         "instance.destroy:provider.world",
                                                         "instance.destroy:provider.backend",
                                                         "instance.destroy:provider.application",
                                                     });
        CHECK(trace.matching("effect.dispose:") == std::vector<std::string>{
                                                       "effect.dispose:provider.episode",
                                                       "effect.dispose:provider.world",
                                                       "effect.dispose:provider.backend",
                                                       "effect.dispose:provider.application",
                                                   });
    }

    TEST_CASE("composition roots can acquire only admitted provider services") {
        Trace trace;
        CatalogBundle bundle(trace);
        auto runtime = realize(make_resolved(), bundle.catalog);

        const auto environment =
            runtime.root_service<int>("provider.application", contracts::kServiceEnvironmentModel);
        CHECK(environment.valid());
        CHECK(environment.provider_id() == "provider.application");
        CHECK_FALSE(
            runtime
                .root_service<double>("provider.application", contracts::kServiceEnvironmentModel)
                .valid());
        CHECK_FALSE(
            runtime.root_service<int>("provider.application", contracts::kServiceEffectsModel)
                .valid());
        CHECK_FALSE(
            runtime.root_service<int>("provider.missing", contracts::kServiceEnvironmentModel)
                .valid());

        const auto required = runtime.require_root_service<int>(
            "provider.application", contracts::kServiceEnvironmentModel);
        REQUIRE(required);
        CHECK(required.value().try_get() == environment.try_get());
        const auto mistyped = runtime.require_root_service<double>(
            "provider.application", contracts::kServiceEnvironmentModel);
        REQUIRE_FALSE(mistyped);
        CHECK(mistyped.error().code == composition::kErrorServiceTypeMismatch);
        CHECK(mistyped.error().subject == "provider.application");
        const auto unselected = runtime.require_root_service<int>("provider.application",
                                                                  contracts::kServiceEffectsModel);
        REQUIRE_FALSE(unselected);
        CHECK(unselected.error().code == composition::kErrorFactoryServiceTypeMissing);
        CHECK(unselected.error().detail == contracts::kServiceEffectsModel);

        runtime.stop();
        CHECK_FALSE(environment.valid());
        const auto stopped = runtime.require_root_service<int>("provider.application",
                                                               contracts::kServiceEnvironmentModel);
        REQUIRE_FALSE(stopped);
        CHECK(stopped.error().code == composition::kErrorRuntimeShutdown);
        CHECK_FALSE(
            runtime.root_service<int>("provider.application", contracts::kServiceEnvironmentModel)
                .valid());
    }

    TEST_CASE("construction and effect failures roll back all staged providers") {
        SUBCASE("provider construction failure") {
            Trace trace;
            CatalogBundle bundle(trace);
            bundle.factory("provider.episode")->fail_next_construction();
            auto result = composition::realize_runtime_composition(make_resolved(), bundle.catalog);
            CHECK_FALSE(result.ok());
            CHECK(result.error().code == composition::kErrorProviderConstructionFailed);
            CHECK(trace.matching("effect.rollback:") == std::vector<std::string>{
                                                            "effect.rollback:provider.episode",
                                                            "effect.rollback:provider.world",
                                                            "effect.rollback:provider.backend",
                                                            "effect.rollback:provider.application",
                                                        });
            CHECK(trace.matching("effect.dispose:").empty());
        }

        SUBCASE("effect commit failure") {
            Trace trace;
            CatalogBundle bundle(trace);
            bundle.factory("provider.world")->fail_next_effect_commit();
            auto result = composition::realize_runtime_composition(make_resolved(), bundle.catalog);
            CHECK_FALSE(result.ok());
            CHECK(result.error().code == composition::kErrorLifecycleEffectCommitFailed);
            CHECK(trace.matching("effect.rollback:") == std::vector<std::string>{
                                                            "effect.rollback:provider.episode",
                                                            "effect.rollback:provider.world",
                                                            "effect.rollback:provider.backend",
                                                            "effect.rollback:provider.application",
                                                        });
            CHECK(trace.matching("effect.dispose:").empty());
        }
    }

    TEST_CASE("scope rebuild is failure atomic and invalidates only replaced generations") {
        Trace trace;
        CatalogBundle bundle(trace);
        auto runtime = realize(make_resolved(), bundle.catalog);
        const auto application = runtime.service_for<int>("provider", "provider.world",
                                                          contracts::kServiceEnvironmentModel);
        const auto world = runtime.service_for<int>("provider", "provider.episode",
                                                    contracts::kServiceEffectsModel);
        const auto episode =
            runtime.service_for<int>("system", "system.test", contracts::kServiceSensorModel);
        REQUIRE(application.valid());
        REQUIRE(world.valid());
        REQUIRE(episode.valid());

        const auto rejected = runtime.rebuild_scope(contracts::CompositionScope::world, "mid_step");
        CHECK_FALSE(rejected.ok());
        CHECK(rejected.error().code == composition::kErrorRebuildBarrierRejected);

        bundle.factory("provider.episode")->fail_next_construction();
        const auto failed =
            runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild");
        CHECK_FALSE(failed.ok());
        CHECK(application.valid());
        CHECK(world.valid());
        CHECK(episode.valid());
        CHECK(runtime.scope_generation(contracts::CompositionScope::world) == 1);
        CHECK(runtime.scope_generation(contracts::CompositionScope::episode) == 1);

        REQUIRE(runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild").ok());
        CHECK(application.valid());
        CHECK_FALSE(world.valid());
        CHECK_FALSE(episode.valid());
        CHECK(runtime.scope_generation(contracts::CompositionScope::batch) == 1);
        CHECK(runtime.scope_generation(contracts::CompositionScope::world) == 2);
        CHECK(runtime.scope_generation(contracts::CompositionScope::episode) == 2);
        const auto rebuilt_world = runtime.service_for<int>("provider", "provider.episode",
                                                            contracts::kServiceEffectsModel);
        const auto rebuilt_episode =
            runtime.service_for<int>("system", "system.test", contracts::kServiceSensorModel);
        CHECK(rebuilt_world.valid());
        CHECK(rebuilt_episode.valid());
        CHECK(rebuilt_world.generation() == 2);
        CHECK(rebuilt_episode.generation() == 2);

        REQUIRE(runtime.rebuild_scope(contracts::CompositionScope::episode, "episode_end").ok());
        CHECK(rebuilt_world.valid());
        CHECK_FALSE(rebuilt_episode.valid());
        CHECK(runtime.scope_generation(contracts::CompositionScope::world) == 2);
        CHECK(runtime.scope_generation(contracts::CompositionScope::episode) == 3);
    }

    TEST_CASE("live scope expectations guard the actual owner rebuild transaction") {
        Trace trace;
        CatalogBundle bundle(trace);
        auto runtime = realize(make_resolved(), bundle.catalog);
        auto other = realize(make_resolved(), bundle.catalog);
        using Scope = contracts::CompositionScope;
        const auto application = runtime.capture_scope(Scope::application);
        const auto world = runtime.capture_scope(Scope::world);
        const auto episode = runtime.capture_scope(Scope::episode);
        REQUIRE(application);
        REQUIRE(world);
        REQUIRE(episode);
        CHECK(world->scope() == Scope::world);
        CHECK(world->generation() == runtime.scope_generation(Scope::world));
        CHECK_FALSE(runtime.capture_scope(static_cast<Scope>(255)));
        CHECK(other.scope_generation(Scope::world) == world->generation());
        const auto wrong = other.validate_scope(*world);
        REQUIRE_FALSE(wrong.ok());
        CHECK(wrong.error().code == composition::kErrorScopeOwnerMismatch);
        const auto wrong_rebuild = other.rebuild_scope(*world, "world_rebuild");
        REQUIRE_FALSE(wrong_rebuild.ok());
        CHECK(wrong_rebuild.error().code == composition::kErrorScopeOwnerMismatch);
        CHECK(other.scope_generation(Scope::world) == world->generation());

        // A rejected barrier or failed construction does not consume a current
        // expectation, even if the failure occurred after staging started.
        CHECK_FALSE(runtime.rebuild_scope(*world, "mid_step").ok());
        REQUIRE(runtime.validate_scope(*world).ok());
        bundle.factory("provider.episode")->fail_next_construction();
        CHECK_FALSE(runtime.rebuild_scope(*world, "world_rebuild").ok());
        REQUIRE(runtime.validate_scope(*world).ok());
        REQUIRE(runtime.validate_scope(*episode).ok());

        auto moved = std::move(runtime);
        CHECK_FALSE(runtime.capture_scope(Scope::world));
        REQUIRE_FALSE(runtime.validate_scope(*world).ok());
        REQUIRE(moved.validate_scope(*world).ok());
        REQUIRE(moved.rebuild_scope(*world, "world_rebuild").ok());
        CHECK(moved.validate_scope(*application).ok());
        const auto stale = moved.validate_scope(*world);
        REQUIRE_FALSE(stale.ok());
        CHECK(stale.error().code == composition::kErrorScopeGenerationStale);
        const auto stale_child = moved.validate_scope(*episode);
        REQUIRE_FALSE(stale_child.ok());
        CHECK(stale_child.error().code == composition::kErrorScopeGenerationStale);

        // Stale replacement authorization fails before a candidate is lowered
        // and before generation, identity or the current borrow are changed.
        const auto new_world = moved.capture_scope(Scope::world);
        const auto new_episode = moved.capture_scope(Scope::episode);
        REQUIRE(new_world);
        REQUIRE(new_episode);
        const auto resolved_hash = moved.resolved_manifest_sha256();
        CatalogBundle replacement_bundle(trace);
        const auto rejected = moved.rebuild_scope(*world, "world_rebuild", make_resolved(),
                                                  replacement_bundle.catalog);
        REQUIRE_FALSE(rejected.ok());
        CHECK(rejected.error().code == composition::kErrorScopeGenerationStale);
        CHECK(moved.resolved_manifest_sha256() == resolved_hash);
        REQUIRE(moved.validate_scope(*new_world).ok());
        REQUIRE(moved.validate_scope(*new_episode).ok());

        REQUIRE(moved
                    .rebuild_scope(*new_episode, "episode_end", make_resolved(),
                                   replacement_bundle.catalog)
                    .ok());
        CHECK(moved.validate_scope(*new_world).ok());
        CHECK_FALSE(moved.validate_scope(*new_episode).ok());
        moved.stop();
        CHECK_FALSE(moved.capture_scope(Scope::application));
        const auto stopped = moved.validate_scope(*application);
        REQUIRE_FALSE(stopped.ok());
        CHECK(stopped.error().code == composition::kErrorRuntimeShutdown);
        const auto stopped_rebuild = moved.rebuild_scope(*application, "world_rebuild");
        REQUIRE_FALSE(stopped_rebuild.ok());
        CHECK(stopped_rebuild.error().code == composition::kErrorRuntimeShutdown);
    }

    TEST_CASE(
        "scope expectations reject reentrant lifecycle callbacks without reporting shutdown") {
        Trace trace;
        CatalogBundle bundle(trace);
        using Scope = contracts::CompositionScope;
        composition::RuntimeComposition *owner = nullptr;
        std::optional<composition::RuntimeComposition::ScopeExpectation> expected;
        bool commit_seen = false;
        bool retirement_seen = false;
        std::string commit_error;
        std::string retirement_error;
        bundle.factory("provider.world")->set_dispose_callback([&] {
            if (!owner || retirement_seen) return;
            retirement_seen = true;
            CHECK_FALSE(owner->capture_scope(Scope::world));
            const auto status = owner->validate_scope(*expected);
            retirement_error = status.ok() ? "unexpected_success" : status.error().code;
        });
        auto runtime = realize(make_resolved(), bundle.catalog);
        owner = &runtime;
        expected = runtime.capture_scope(Scope::world);
        REQUIRE(expected);
        bundle.factory("provider.world")->set_commit_callback([&] {
            commit_seen = true;
            CHECK_FALSE(owner->capture_scope(Scope::world));
            const auto status = owner->validate_scope(*expected);
            commit_error = status.ok() ? "unexpected_success" : status.error().code;
        });
        REQUIRE(runtime.rebuild_scope(*expected, "world_rebuild").ok());
        CHECK(commit_seen);
        CHECK(retirement_seen);
        CHECK(commit_error == composition::kErrorLifecycleOperationInProgress);
        CHECK(retirement_error == composition::kErrorLifecycleOperationInProgress);
        REQUIRE(runtime.capture_scope(Scope::world));
        const auto status = runtime.validate_scope(*expected);
        REQUIRE_FALSE(status.ok());
        CHECK(status.error().code == composition::kErrorScopeGenerationStale);
        owner = nullptr;
        runtime.stop();
    }

    TEST_CASE("one scope expectation cannot authorize two serialized rebuilds") {
        Trace trace;
        CatalogBundle bundle(trace);
        auto runtime = realize(make_resolved(), bundle.catalog);
        const auto expected = runtime.capture_scope(contracts::CompositionScope::world);
        REQUIRE(expected);
        std::optional<kernel::Status> first_status;
        std::optional<kernel::Status> second_status;
        std::thread first(
            [&] { first_status = runtime.rebuild_scope(*expected, "world_rebuild"); });
        std::thread second(
            [&] { second_status = runtime.rebuild_scope(*expected, "world_rebuild"); });
        first.join();
        second.join();
        REQUIRE(first_status);
        REQUIRE(second_status);
        CHECK(first_status->ok() != second_status->ok());
        const auto &failure = first_status->ok() ? *second_status : *first_status;
        REQUIRE_FALSE(failure.ok());
        CHECK(failure.error().code == composition::kErrorScopeGenerationStale);
        CHECK(runtime.scope_generation(contracts::CompositionScope::world) ==
              expected->generation() + 1);
    }

    TEST_CASE("scope rebuild fails closed for providers requiring process restart") {
        Trace trace;
        CatalogBundle bundle(trace);
        auto resolved = make_resolved();
        auto world_descriptor = std::find_if(
            resolved.manifest.providers.begin(), resolved.manifest.providers.end(),
            [](const auto &descriptor) { return descriptor.provider_id == "provider.world"; });
        REQUIRE(world_descriptor != resolved.manifest.providers.end());
        world_descriptor->restart_policy = "process_restart";
        refresh_identity(resolved);
        auto runtime = realize(std::move(resolved), bundle.catalog);
        const auto world = runtime.service_for<int>("provider", "provider.episode",
                                                    contracts::kServiceEffectsModel);
        REQUIRE(world.valid());

        const auto rejected =
            runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild");
        CHECK_FALSE(rejected.ok());
        CHECK(rejected.error().code == composition::kErrorRebuildBarrierRejected);
        CHECK(rejected.error().subject == "provider.world");
        CHECK(world.valid());
        CHECK(runtime.scope_generation(contracts::CompositionScope::world) == 1);
    }

    TEST_CASE("replacement rebuild applies current and candidate provider restart policies") {
        Trace trace;
        CatalogBundle bundle(trace);
        auto current = make_resolved();
        auto candidate = make_resolved();
        bool allowed = false;
        std::string rejected_provider = "provider.world";
        const auto set_policy = [](auto &resolved, std::string_view id, std::string policy) {
            auto found =
                std::find_if(resolved.manifest.providers.begin(), resolved.manifest.providers.end(),
                             [&](const auto &item) { return item.provider_id == id; });
            REQUIRE(found != resolved.manifest.providers.end());
            found->restart_policy = std::move(policy);
            refresh_identity(resolved);
        };
        SUBCASE("current provider requires process restart") {
            set_policy(current, "provider.world", "process_restart");
        }
        SUBCASE("candidate provider requires process restart") {
            set_policy(candidate, "provider.world", "process_restart");
        }
        SUBCASE("both providers require process restart") {
            set_policy(current, "provider.world", "process_restart");
            set_policy(candidate, "provider.world", "process_restart");
        }
        SUBCASE("current descendant requires process restart") {
            set_policy(current, "provider.episode", "process_restart");
            rejected_provider = "provider.episode";
        }
        SUBCASE("candidate descendant requires process restart") {
            set_policy(candidate, "provider.episode", "process_restart");
            rejected_provider = "provider.episode";
        }
        SUBCASE("unaffected ancestor requires process restart") {
            set_policy(current, "provider.application", "process_restart");
            set_policy(candidate, "provider.application", "process_restart");
            allowed = true;
        }
        SUBCASE("both affected policies permit rebuilding") {
            allowed = true;
        }
        const auto requested = current.requested_manifest_sha256;
        const auto resolved = current.resolved_manifest_sha256;
        auto runtime = realize(std::move(current), bundle.catalog);
        const auto old_world = runtime.service_for<int>("provider", "provider.episode",
                                                        contracts::kServiceEffectsModel);
        REQUIRE(old_world);
        const auto *old_pointer = old_world.try_get();
        const auto old_value = *old_pointer;
        trace.entries.clear();
        const auto status = runtime.rebuild_scope(contracts::CompositionScope::world,
                                                  "world_rebuild", candidate, bundle.catalog);
        if (allowed) {
            REQUIRE(status);
            CHECK_FALSE(old_world);
            CHECK(runtime.scope_generation(contracts::CompositionScope::world) == 2);
            CHECK(runtime.resolved_manifest_sha256() == candidate.resolved_manifest_sha256);
            CHECK(runtime.service_for<int>("provider", "provider.episode",
                                           contracts::kServiceEffectsModel));
        } else {
            REQUIRE_FALSE(status);
            CHECK(status.error().code == composition::kErrorRebuildBarrierRejected);
            CHECK(status.error().subject == rejected_provider);
            CHECK(status.error().detail == "provider restart policy requires process_restart");
            CHECK(trace.entries.empty());
            CHECK(runtime.frozen());
            CHECK(runtime.provider_count() == 4);
            CHECK(runtime.requested_manifest_sha256() == requested);
            CHECK(runtime.resolved_manifest_sha256() == resolved);
            CHECK(runtime.scope_generation(contracts::CompositionScope::world) == 1);
            CHECK(runtime.scope_generation(contracts::CompositionScope::episode) == 1);
            REQUIRE(old_world);
            CHECK(old_world.try_get() == old_pointer);
            CHECK(*old_world.try_get() == old_value);
        }
        CHECK(runtime.scope_generation(contracts::CompositionScope::application) == 1);
    }

    TEST_CASE("typed validation rejects stale identity invalid scopes and explicit self cycles") {
        Trace trace;
        CatalogBundle bundle(trace);

        SUBCASE("stale hash") {
            auto resolved = make_resolved();
            resolved.manifest.composition_id = "test.lifecycle.tampered";
            const auto validation =
                composition::validate_resolved_composition(resolved, bundle.catalog);
            CHECK_FALSE(validation.valid);
            CHECK(std::any_of(validation.issues.begin(), validation.issues.end(),
                              [](const auto &issue) {
                                  return issue.code == composition::kErrorManifestHashMismatch;
                              }));
        }

        SUBCASE("invalid typed scope") {
            auto resolved = make_resolved();
            resolved.manifest.providers.front().scope =
                static_cast<contracts::CompositionScope>(255);
            const auto validation =
                composition::validate_resolved_composition(resolved, bundle.catalog);
            CHECK_FALSE(validation.valid);
            CHECK(std::any_of(validation.issues.begin(), validation.issues.end(),
                              [](const auto &issue) {
                                  return issue.code == contracts::kErrorInvalidScopePolicy;
                              }));

            auto runtime = realize(make_resolved(), bundle.catalog);
            const auto invalid_scope = static_cast<contracts::CompositionScope>(255);
            CHECK(runtime.scope_generation(invalid_scope) == 0);
            const auto rejected = runtime.rebuild_scope(invalid_scope, "world_rebuild");
            CHECK_FALSE(rejected.ok());
            CHECK(rejected.error().code == contracts::kErrorInvalidScopePolicy);
        }

        SUBCASE("provider self dependency") {
            auto resolved = make_resolved();
            resolved.manifest.providers.front().after_provider_ids = {"provider.application"};
            refresh_identity(resolved);
            const auto validation =
                composition::validate_resolved_composition(resolved, bundle.catalog);
            CHECK_FALSE(validation.valid);
            CHECK(std::any_of(validation.issues.begin(), validation.issues.end(),
                              [](const auto &issue) {
                                  return issue.code == contracts::kErrorProviderDependencyCycle;
                              }));
        }

        SUBCASE("system self dependency") {
            auto resolved = make_resolved();
            resolved.manifest.system_contributions.front().after = {"system.test"};
            refresh_identity(resolved);
            const auto validation =
                composition::validate_resolved_composition(resolved, bundle.catalog);
            CHECK_FALSE(validation.valid);
            CHECK(std::any_of(validation.issues.begin(), validation.issues.end(),
                              [](const auto &issue) {
                                  return issue.code == contracts::kErrorSystemDependencyCycle;
                              }));
        }

        SUBCASE("native v1 admission rejects text outside the ASCII NFC subset") {
            auto resolved = make_resolved();
            resolved.manifest.compatibility_claims = {"simulation.é"};
            const auto validation =
                composition::validate_resolved_composition(resolved, bundle.catalog);
            CHECK_FALSE(validation.valid);
            CHECK(std::any_of(validation.issues.begin(), validation.issues.end(),
                              [](const auto &issue) {
                                  return issue.code == contracts::kErrorInvalidJsonType &&
                                         issue.path == "$.manifest";
                              }));
        }
    }

    TEST_CASE("failed provider cleanup destroys effects before instances") {
        Trace trace;
        CatalogBundle bundle(trace);
        bundle.factory("provider.application")->ignore_lookup_error_next();

        const auto result =
            composition::realize_runtime_composition(make_resolved(), bundle.catalog);
        CHECK_FALSE(result.ok());
        CHECK(result.error().code == composition::kErrorServiceUnavailable);
        const auto rollback = std::find(trace.entries.begin(), trace.entries.end(),
                                        "effect.rollback:provider.application");
        const auto effect_destroy = std::find(trace.entries.begin(), trace.entries.end(),
                                              "effect.destroy:provider.application");
        const auto instance_destroy = std::find(trace.entries.begin(), trace.entries.end(),
                                                "instance.destroy:provider.application");
        REQUIRE(rollback != trace.entries.end());
        REQUIRE(effect_destroy != trace.entries.end());
        REQUIRE(instance_destroy != trace.entries.end());
        CHECK(rollback < effect_destroy);
        CHECK(effect_destroy < instance_destroy);
    }

    TEST_CASE("Runtime construction retains the first ignored context failure") {
        for (const bool null_first : {true, false}) {
            Trace trace;
            CatalogBundle bundle(trace);
            bundle.factory("provider.world")->invalid_context_sequence_next(null_first);
            const auto realized =
                composition::realize_runtime_composition(make_resolved(), bundle.catalog);
            CHECK_FALSE(realized.ok());
            CHECK(realized.error().code == (null_first
                                                ? composition::kErrorProviderConstructionFailed
                                                : composition::kErrorServiceTypeMismatch));
            CHECK(realized.error().subject == "provider.world");
            CHECK(trace.matching("effect.commit:").empty());
            CHECK(trace.matching("effect.rollback:") == std::vector<std::string>{
                                                            "effect.rollback:provider.world",
                                                            "effect.rollback:provider.backend",
                                                            "effect.rollback:provider.application",
                                                        });
            CHECK(trace.matching("effect.dispose:").empty());
        }
    }

    TEST_CASE("lifecycle callbacks cannot reenter stop or rebuild") {
        Trace trace;
        CatalogBundle bundle(trace);
        composition::RuntimeComposition *runtime_pointer = nullptr;
        bool callback_called = false;
        std::string nested_error;
        bundle.factory("provider.episode")->set_dispose_callback([&] {
            callback_called = true;
            runtime_pointer->stop();
            const auto nested =
                runtime_pointer->rebuild_scope(contracts::CompositionScope::world, "world_rebuild");
            nested_error = nested.ok() ? "unexpected_success" : nested.error().code;
        });

        auto runtime = realize(make_resolved(), bundle.catalog);
        runtime_pointer = &runtime;
        runtime.stop();
        CHECK(callback_called);
        CHECK(runtime.shutdown());
        CHECK(nested_error == composition::kErrorRuntimeShutdown);
        CHECK(trace.matching("effect.dispose:provider.episode").size() == 1);
        runtime.stop();
        CHECK(trace.matching("effect.dispose:provider.episode").size() == 1);
    }

    TEST_CASE(
        "moving the public wrapper in a lifecycle callback preserves the active transaction") {
        SUBCASE("explicit stop retains the active implementation") {
            Trace trace;
            CatalogBundle bundle(trace);
            composition::RuntimeComposition *runtime_pointer = nullptr;
            bool callback_called = false;
            bundle.factory("provider.episode")->set_dispose_callback([&] {
                callback_called = true;
                composition::RuntimeComposition moved(std::move(*runtime_pointer));
            });

            auto runtime = realize(make_resolved(), bundle.catalog);
            runtime_pointer = &runtime;
            runtime.stop();
            CHECK(callback_called);
            CHECK(runtime.shutdown());
            CHECK(trace.matching("effect.dispose:").size() == 4);
            CHECK(trace.matching("instance.destroy:").size() == 4);
        }

        SUBCASE("destruction clears wrapper ownership before lifecycle callbacks") {
            Trace trace;
            CatalogBundle bundle(trace);
            composition::RuntimeComposition *runtime_pointer = nullptr;
            bool callback_called = false;
            bool moved_wrapper_was_inert = false;
            bundle.factory("provider.episode")->set_dispose_callback([&] {
                callback_called = true;
                composition::RuntimeComposition moved(std::move(*runtime_pointer));
                moved_wrapper_was_inert = moved.shutdown() && moved.provider_count() == 0;
            });

            {
                auto runtime = realize(make_resolved(), bundle.catalog);
                runtime_pointer = &runtime;
            }
            CHECK(callback_called);
            CHECK(moved_wrapper_was_inert);
            CHECK(trace.matching("effect.dispose:").size() == 4);
            CHECK(trace.matching("instance.destroy:").size() == 4);
        }
    }

    TEST_CASE("catalog snapshots identity and detects metadata mutation") {
        Trace trace;
        CatalogBundle bundle(trace);
        auto resolved = make_resolved();

        CatalogBundle mismatched(trace, "2.0.0");
        const auto validation =
            composition::validate_resolved_composition(resolved, mismatched.catalog);
        CHECK_FALSE(validation.valid);
        CHECK(
            std::any_of(validation.issues.begin(), validation.issues.end(), [](const auto &issue) {
                return issue.code == composition::kErrorFactoryMetadataMismatch;
            }));

        bundle.factory("provider.world")->mutate_identity_version("2.0.0");
        const auto result =
            composition::realize_runtime_composition(std::move(resolved), bundle.catalog);
        CHECK_FALSE(result.ok());
        CHECK(result.error().code == composition::kErrorFactoryMetadataMismatch);

        Trace construction_trace;
        CatalogBundle construction_bundle(construction_trace);
        construction_bundle.factory("provider.world")->mutate_identity_during_next_construction();
        const auto construction_result =
            composition::realize_runtime_composition(make_resolved(), construction_bundle.catalog);
        CHECK_FALSE(construction_result.ok());
        CHECK(construction_result.error().code == composition::kErrorFactoryMetadataMismatch);
        CHECK(construction_trace.matching("effect.rollback:provider.world").size() == 1);

        Trace rebuild_trace;
        CatalogBundle rebuild_bundle(rebuild_trace);
        auto rebuild_runtime = realize(make_resolved(), rebuild_bundle.catalog);
        rebuild_bundle.factory("provider.application")->mutate_identity_version("2.0.0");
        const auto rebuild_result =
            rebuild_runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild");
        CHECK_FALSE(rebuild_result.ok());
        CHECK(rebuild_result.error().code == composition::kErrorFactoryMetadataMismatch);
        CHECK(rebuild_runtime.scope_generation(contracts::CompositionScope::world) == 1);

        Trace type_trace;
        CatalogBundle type_bundle(type_trace);
        type_bundle.factory("provider.world")->mutate_service_type();
        const auto type_result =
            composition::realize_runtime_composition(make_resolved(), type_bundle.catalog);
        CHECK_FALSE(type_result.ok());
        CHECK(type_result.error().code == composition::kErrorServiceTypeMismatch);

        Trace commit_trace;
        CatalogBundle commit_bundle(commit_trace);
        auto commit_factory = commit_bundle.factory("provider.world");
        commit_factory->set_commit_callback(
            [factory = commit_factory.get()] { factory->mutate_identity_version("9.9.9"); });
        const auto commit_result =
            composition::realize_runtime_composition(make_resolved(), commit_bundle.catalog);
        CHECK_FALSE(commit_result.ok());
        CHECK(commit_result.error().code == composition::kErrorFactoryMetadataMismatch);
        CHECK(commit_trace.matching("effect.rollback:").size() == 4);

        Trace commit_type_trace;
        CatalogBundle commit_type_bundle(commit_type_trace);
        auto commit_type_factory = commit_type_bundle.factory("provider.world");
        commit_type_factory->set_commit_callback(
            [factory = commit_type_factory.get()] { factory->mutate_service_type(); });
        const auto commit_type_result =
            composition::realize_runtime_composition(make_resolved(), commit_type_bundle.catalog);
        CHECK_FALSE(commit_type_result.ok());
        CHECK(commit_type_result.error().code == composition::kErrorServiceTypeMismatch);
        CHECK(commit_type_trace.matching("effect.rollback:").size() == 4);

        Trace commit_exception_trace;
        CatalogBundle commit_exception_bundle(commit_exception_trace);
        auto commit_exception_factory = commit_exception_bundle.factory("provider.world");
        commit_exception_factory->set_commit_callback(
            [factory = commit_exception_factory.get()] { factory->throw_metadata_on_access(); });
        const auto commit_exception_result = composition::realize_runtime_composition(
            make_resolved(), commit_exception_bundle.catalog);
        CHECK_FALSE(commit_exception_result.ok());
        CHECK(commit_exception_result.error().code == composition::kErrorFactoryMetadataMismatch);
        CHECK(commit_exception_trace.matching("effect.rollback:").size() == 4);

        Trace cross_factory_trace;
        CatalogBundle current_bundle(cross_factory_trace);
        auto current_runtime = realize(make_resolved(), current_bundle.catalog);
        CatalogBundle replacement_bundle(cross_factory_trace);
        auto current_application = current_bundle.factory("provider.application");
        replacement_bundle.factory("provider.world")
            ->set_commit_callback([factory = current_application.get()] {
                factory->mutate_identity_version("9.9.9");
            });
        const auto cross_factory_result =
            current_runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild",
                                          make_resolved(), replacement_bundle.catalog);
        CHECK_FALSE(cross_factory_result.ok());
        CHECK(cross_factory_result.error().code == composition::kErrorFactoryMetadataMismatch);
        CHECK(current_runtime.scope_generation(contracts::CompositionScope::world) == 1);
        CHECK(cross_factory_trace.matching("effect.rollback:provider.world").size() == 1);
    }

    TEST_CASE("Runtime factories expose complete offers beyond the admitted service subset") {
        SUBCASE("an unselected offer remains catalog-only") {
            Trace trace;
            CatalogBundle bundle(trace, "1.0.0", "{}", 20, true, false, "1.0.0", true);
            auto runtime = realize(make_resolved(), bundle.catalog);
            CHECK(runtime.root_service<int>("provider.world", contracts::kServiceEffectsModel));
            CHECK_FALSE(runtime.root_service<int>("provider.world", "test.unselected.service"));
        }

        SUBCASE("unused offer mutation after freeze fails before construction") {
            Trace trace;
            CatalogBundle bundle(trace, "1.0.0", "{}", 20, true, false, "1.0.0", true);
            bundle.factory("provider.world")->mutate_extra_service();
            const auto rejected =
                composition::realize_runtime_composition(make_resolved(), bundle.catalog);
            CHECK_FALSE(rejected.ok());
            CHECK(rejected.error().code == composition::kErrorServiceTypeMismatch);
            CHECK(trace.matching("construct:").empty());
        }

        SUBCASE("unused offer mutation during construction rolls back the pending provider") {
            Trace trace;
            CatalogBundle bundle(trace, "1.0.0", "{}", 20, true, false, "1.0.0", true);
            bundle.factory("provider.world")->mutate_extra_during_next_construction();
            const auto rejected =
                composition::realize_runtime_composition(make_resolved(), bundle.catalog);
            CHECK_FALSE(rejected.ok());
            CHECK(rejected.error().code == composition::kErrorServiceTypeMismatch);
            CHECK(trace.matching("effect.rollback:provider.world").size() == 1);
            CHECK(trace.matching("effect.commit:").empty());
        }

        SUBCASE("unused offer mutation during commit rolls back the whole candidate") {
            Trace trace;
            CatalogBundle bundle(trace, "1.0.0", "{}", 20, true, false, "1.0.0", true);
            auto world = bundle.factory("provider.world");
            world->set_commit_callback(
                [factory = world.get()] { factory->mutate_extra_service(); });
            const auto rejected =
                composition::realize_runtime_composition(make_resolved(), bundle.catalog);
            CHECK_FALSE(rejected.ok());
            CHECK(rejected.error().code == composition::kErrorServiceTypeMismatch);
            CHECK(trace.matching("effect.commit:").size() == 4);
            CHECK(trace.matching("effect.rollback:").size() == 4);
            CHECK(trace.matching("effect.dispose:").empty());
        }
    }

    TEST_CASE("Runtime identity changes at kernel publication before retired effect callbacks") {
        Trace trace;
        CatalogBundle current_bundle(trace);
        composition::RuntimeComposition *owner = nullptr;
        std::string retired_requested;
        std::string retired_resolved;
        std::uint64_t retired_generation = 0;
        int retired_callbacks = 0;
        current_bundle.factory("provider.world")->set_dispose_callback([&] {
            ++retired_callbacks;
            retired_requested = owner->requested_manifest_sha256();
            retired_resolved = owner->resolved_manifest_sha256();
            retired_generation = owner->scope_generation(contracts::CompositionScope::world);
        });
        const auto current = make_resolved();
        auto runtime = realize(current, current_bundle.catalog);
        owner = &runtime;
        struct StopBeforeObservationsExpire {
            composition::RuntimeComposition &runtime;
            ~StopBeforeObservationsExpire() { runtime.stop(); }
        } stop_before_observations_expire{runtime};
        const auto old_world =
            runtime.root_service<int>("provider.world", contracts::kServiceEffectsModel);
        REQUIRE(old_world);

        auto replacement = make_resolved();
        const auto world = std::find_if(
            replacement.manifest.providers.begin(), replacement.manifest.providers.end(),
            [](const auto &provider) { return provider.provider_id == "provider.world"; });
        REQUIRE(world != replacement.manifest.providers.end());
        auto &world_descriptor = *world;
        world_descriptor.implementation_version = "2.0.0";
        world_descriptor.canonical_configuration_json = "{\"gain\":2}";
        replacement.manifest.composition_id = "test.lifecycle.publication";
        refresh_identity(replacement);
        CatalogBundle next_bundle(trace, "2.0.0", "{\"gain\":2}", 200);
        std::string commit_requested;
        std::string commit_resolved;
        std::uint64_t commit_generation = 0;
        int commit_callbacks = 0;
        const auto observe_commit = [&] {
            ++commit_callbacks;
            commit_requested = runtime.requested_manifest_sha256();
            commit_resolved = runtime.resolved_manifest_sha256();
            commit_generation = runtime.scope_generation(contracts::CompositionScope::world);
        };
        next_bundle.factory("provider.world")->set_commit_callback(observe_commit);

        SUBCASE("successful commit publishes the candidate before old disposal") {
            const auto rebuilt =
                runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild",
                                      replacement, next_bundle.catalog);
            REQUIRE(rebuilt.ok());
            CHECK(commit_callbacks == 1);
            CHECK(commit_requested == current.requested_manifest_sha256);
            CHECK(commit_resolved == current.resolved_manifest_sha256);
            CHECK(commit_generation == 1);
            CHECK(retired_callbacks == 1);
            CHECK(retired_requested == replacement.requested_manifest_sha256);
            CHECK(retired_resolved == replacement.resolved_manifest_sha256);
            CHECK(retired_generation == 2);
            CHECK(runtime.requested_manifest_sha256() == replacement.requested_manifest_sha256);
            CHECK(runtime.resolved_manifest_sha256() == replacement.resolved_manifest_sha256);
            CHECK_FALSE(old_world);
        }

        SUBCASE("failed commit preserves the old identity generation and borrows") {
            next_bundle.factory("provider.world")->fail_next_effect_commit();
            const auto rebuilt =
                runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild",
                                      replacement, next_bundle.catalog);
            CHECK_FALSE(rebuilt.ok());
            CHECK(rebuilt.error().code == composition::kErrorLifecycleEffectCommitFailed);
            CHECK(commit_callbacks == 1);
            CHECK(commit_requested == current.requested_manifest_sha256);
            CHECK(commit_resolved == current.resolved_manifest_sha256);
            CHECK(commit_generation == 1);
            CHECK(retired_callbacks == 0);
            CHECK(runtime.requested_manifest_sha256() == current.requested_manifest_sha256);
            CHECK(runtime.resolved_manifest_sha256() == current.resolved_manifest_sha256);
            CHECK(runtime.scope_generation(contracts::CompositionScope::world) == 1);
            CHECK(old_world);
            CHECK(trace.matching("effect.rollback:provider.world").size() == 1);
            CHECK(trace.matching("effect.rollback:provider.episode").size() == 1);
        }
        // The current-generation effect callback must not outlive its captured
        // strings/counters at scope exit, even on the failed-replacement branch.
        runtime.stop();
    }

    TEST_CASE("replacement rebuild updates identity atomically and enforces handover") {
        SUBCASE("successful replacement") {
            Trace trace;
            CatalogBundle current_bundle(trace);
            auto current = make_resolved();
            auto runtime = realize(current, current_bundle.catalog);
            const auto old_requested_snapshot = runtime.requested_manifest_sha256();
            const auto old_resolved_snapshot = runtime.resolved_manifest_sha256();
            const auto old_world = runtime.service_for<int>("provider", "provider.episode",
                                                            contracts::kServiceEffectsModel);
            REQUIRE(old_world.valid());

            auto replacement = make_resolved();
            auto world = std::find_if(
                replacement.manifest.providers.begin(), replacement.manifest.providers.end(),
                [](const auto &descriptor) { return descriptor.provider_id == "provider.world"; });
            REQUIRE(world != replacement.manifest.providers.end());
            world->implementation_version = "2.0.0";
            world->canonical_configuration_json = "{\"gain\":2}";
            replacement.manifest.composition_id = "test.lifecycle.replacement";
            refresh_identity(replacement);
            const auto expected_requested = replacement.requested_manifest_sha256;
            const auto expected_resolved = replacement.resolved_manifest_sha256;
            CatalogBundle replacement_bundle(trace, "2.0.0", "{\"gain\":2}", 200);

            const auto status =
                runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild",
                                      std::move(replacement), replacement_bundle.catalog);
            REQUIRE(status.ok());
            CHECK_FALSE(old_world.valid());
            CHECK(old_requested_snapshot == current.requested_manifest_sha256);
            CHECK(old_resolved_snapshot == current.resolved_manifest_sha256);
            CHECK(runtime.requested_manifest_sha256() == expected_requested);
            CHECK(runtime.resolved_manifest_sha256() == expected_resolved);
            CHECK(runtime.scope_generation(contracts::CompositionScope::world) == 2);
            const auto new_world = runtime.service_for<int>("provider", "provider.episode",
                                                            contracts::kServiceEffectsModel);
            REQUIRE(new_world.valid());
            CHECK(*new_world.try_get() > 200);
        }

        SUBCASE("failed replacement preserves old identity and generation") {
            Trace trace;
            CatalogBundle current_bundle(trace);
            auto current = make_resolved();
            auto runtime = realize(current, current_bundle.catalog);
            const std::string old_hash(runtime.resolved_manifest_sha256());
            const auto old_world = runtime.service_for<int>("provider", "provider.episode",
                                                            contracts::kServiceEffectsModel);
            REQUIRE(old_world.valid());

            CatalogBundle replacement_bundle(trace);
            replacement_bundle.factory("provider.episode")->fail_next_construction();
            const auto failed =
                runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild",
                                      make_resolved(), replacement_bundle.catalog);
            CHECK_FALSE(failed.ok());
            CHECK(old_world.valid());
            CHECK(runtime.resolved_manifest_sha256() == old_hash);
            CHECK(runtime.scope_generation(contracts::CompositionScope::world) == 1);
        }

        SUBCASE("unsafe effect handover is rejected before commit") {
            Trace trace;
            CatalogBundle current_bundle(trace);
            auto runtime = realize(make_resolved(), current_bundle.catalog);
            const auto old_world = runtime.service_for<int>("provider", "provider.episode",
                                                            contracts::kServiceEffectsModel);
            REQUIRE(old_world.valid());

            CatalogBundle unsafe_bundle(trace, "1.0.0", "{}", 20, false);
            const auto rejected =
                runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild",
                                      make_resolved(), unsafe_bundle.catalog);
            CHECK_FALSE(rejected.ok());
            CHECK(rejected.error().code == composition::kErrorLifecycleHandoverUnsupported);
            CHECK(old_world.valid());
            CHECK(runtime.scope_generation(contracts::CompositionScope::world) == 1);
        }

        SUBCASE("replacement cannot change a stable service key native type") {
            Trace trace;
            CatalogBundle current_bundle(trace);
            auto runtime = realize(make_resolved(), current_bundle.catalog);
            const auto old_world = runtime.service_for<int>("provider", "provider.episode",
                                                            contracts::kServiceEffectsModel);
            REQUIRE(old_world.valid());

            CatalogBundle incompatible_bundle(trace, "1.0.0", "{}", 20, true, true);
            const auto rejected =
                runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild",
                                      make_resolved(), incompatible_bundle.catalog);
            CHECK_FALSE(rejected.ok());
            CHECK(rejected.error().code == composition::kErrorReplacementBoundaryViolation);
            CHECK(old_world.valid());
            CHECK(runtime.scope_generation(contracts::CompositionScope::world) == 1);
        }

        SUBCASE("replacement boundary compares canonical set semantics") {
            Trace trace;
            CatalogBundle bundle(trace);
            auto runtime = realize(make_resolved(), bundle.catalog);
            auto replacement = make_resolved();
            std::reverse(replacement.manifest.providers.begin(),
                         replacement.manifest.providers.end());
            std::reverse(replacement.manifest.service_bindings.begin(),
                         replacement.manifest.service_bindings.end());
            std::reverse(replacement.manifest.scope_policies.begin(),
                         replacement.manifest.scope_policies.end());
            std::reverse(replacement.manifest.reconfiguration_policy.allowed_barriers.begin(),
                         replacement.manifest.reconfiguration_policy.allowed_barriers.end());
            refresh_identity(replacement);

            const auto replaced =
                runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild",
                                      std::move(replacement), bundle.catalog);
            CHECK(replaced.ok());
            CHECK(runtime.scope_generation(contracts::CompositionScope::world) == 2);
        }

        SUBCASE("plugin identity cannot change while its contributions remain registered") {
            Trace trace;
            CatalogBundle current_bundle(trace);
            auto runtime = realize(make_resolved(), current_bundle.catalog);
            auto replacement = make_resolved();
            replacement.manifest.plugins.front().plugin_version = "2.0.0";
            refresh_identity(replacement);
            CatalogBundle replacement_bundle(trace, "1.0.0", "{}", 20, true, false, "2.0.0");

            const auto rejected =
                runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild",
                                      std::move(replacement), replacement_bundle.catalog);
            CHECK_FALSE(rejected.ok());
            CHECK(rejected.error().code == composition::kErrorReplacementBoundaryViolation);
            CHECK(runtime.scope_generation(contracts::CompositionScope::world) == 1);
        }

        SUBCASE("concurrent rebuilds serialize before taking a plan snapshot") {
            Trace trace;
            CatalogBundle current_bundle(trace);
            auto runtime = realize(make_resolved(), current_bundle.catalog);

            auto replacement = make_resolved();
            auto world = std::find_if(
                replacement.manifest.providers.begin(), replacement.manifest.providers.end(),
                [](const auto &descriptor) { return descriptor.provider_id == "provider.world"; });
            REQUIRE(world != replacement.manifest.providers.end());
            world->implementation_version = "2.0.0";
            world->canonical_configuration_json = "{\"gain\":2}";
            replacement.manifest.composition_id = "test.lifecycle.concurrent";
            refresh_identity(replacement);
            const auto expected_hash = replacement.resolved_manifest_sha256;
            CatalogBundle replacement_bundle(trace, "2.0.0", "{\"gain\":2}", 200);

            std::mutex gate;
            std::condition_variable condition;
            bool commit_entered = false;
            bool release_commit = false;
            bool second_started = false;
            bool second_finished = false;
            replacement_bundle.factory("provider.world")->set_commit_callback([&] {
                std::unique_lock lock(gate);
                commit_entered = true;
                condition.notify_all();
                condition.wait(lock, [&] { return release_commit; });
            });

            std::optional<kernel::Status> first_status;
            std::optional<kernel::Status> second_status;
            std::thread first([&] {
                first_status =
                    runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild",
                                          std::move(replacement), replacement_bundle.catalog);
            });
            bool observed_commit = false;
            {
                std::unique_lock lock(gate);
                observed_commit = condition.wait_for(lock, std::chrono::seconds(2),
                                                     [&] { return commit_entered; });
                if (!observed_commit) {
                    release_commit = true;
                    condition.notify_all();
                }
            }
            if (!observed_commit) {
                first.join();
                REQUIRE(observed_commit);
            }

            std::thread second([&] {
                {
                    std::lock_guard lock(gate);
                    second_started = true;
                    condition.notify_all();
                }
                second_status =
                    runtime.rebuild_scope(contracts::CompositionScope::world, "world_rebuild");
                {
                    std::lock_guard lock(gate);
                    second_finished = true;
                    condition.notify_all();
                }
            });
            bool observed_second = false;
            {
                std::unique_lock lock(gate);
                observed_second = condition.wait_for(lock, std::chrono::seconds(2),
                                                     [&] { return second_started; });
                condition.wait_for(lock, std::chrono::milliseconds(50),
                                   [&] { return second_finished; });
                CHECK_FALSE(second_finished);
                release_commit = true;
                condition.notify_all();
            }
            first.join();
            second.join();
            REQUIRE(observed_second);
            REQUIRE(first_status.has_value());
            REQUIRE(second_status.has_value());
            CHECK(first_status->ok());
            CHECK(second_status->ok());
            CHECK(runtime.resolved_manifest_sha256() == expected_hash);
        }
    }

} // TEST_SUITE("composition_lifecycle")
