#include "core/engine/simulation_kernel.h"
#include "core/engine/simulation_kernel_provider_access.h"
#include "core/interfaces/control_model.h"
#include "core/engine/default_executable_composition_graph.h"
#include "runtime/contracts/composition/composition_identity.h"
#include "runtime/contracts/composition/composition_json.h"
#include "runtime/composition/runtime_factory.h"
#include "runtime/contracts/runtime_composition_projection_contract.h"
#include "runtime/contracts/authority/runtime_authority_contract.h"
#include "echelon_forge/kernel/hash.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <limits>
#include <sstream>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

namespace {

using Json = nlohmann::json;
namespace composition = runtime::composition;
namespace contracts = runtime::composition_contracts;
namespace kernel = echelon_forge::kernel;

constexpr std::string_view kAlternateControlProviderId = "test.control.alternate";
constexpr std::string_view kControlServiceKey = "simulation.control.model";
constexpr std::string_view kTestPluginId = "test.mechanism.provider";

class AlternateControlModel final : public IControlModel {
  public:
    void update(flecs::world, flecs::entity, Velocity &, Transform &, const FlightModel &, double,
                IEnvironmentModel *) override {}
};

class AlternateControlProviderInstance final : public kernel::ProviderInstance {
  public:
    void *query_service(std::string_view service_key,
                        const std::type_info &requested_type) noexcept override {
        if (service_key != kControlServiceKey || requested_type != typeid(IControlModel)) {
            return nullptr;
        }
        return &model_;
    }

  private:
    AlternateControlModel model_;
};

contracts::CompositionPluginDescriptor alternate_control_plugin_descriptor() {
    return {
        std::string(kTestPluginId),
        "echelon_forge.test_provider",
        "1.0.0",
        ">=1.0.0 <2.0.0",
        {"native"},
        "truth_affecting_deterministic",
        {"repository_builtin", "echelon-forge-test-provider", std::nullopt},
        {},
        {},
        "{}",
    };
}

class AlternateControlProviderFactory final : public composition::RuntimeFactory {
  public:
    explicit AlternateControlProviderFactory(
        std::string provider_id = std::string(kAlternateControlProviderId),
        int *construction_count = nullptr, bool invalid_metadata = false)
        : provider_id_(std::move(provider_id)), construction_count_(construction_count),
          invalid_metadata_(invalid_metadata) {}

    composition::RuntimeFactoryMetadata metadata() const override {
        composition::RuntimeFactoryMetadata value;
        value.provider_id = provider_id_;
        value.plugin_id = std::string(kTestPluginId);
        value.implementation_version = invalid_metadata_ ? "" : "1.0.0";
        value.scope = contracts::CompositionScope::world;
        value.canonical_configuration_json = "{}";
        value.plugin = alternate_control_plugin_descriptor();
        return value;
    }

    std::vector<kernel::ServiceDeclaration> services() const override {
        return {{std::string(kControlServiceKey), &typeid(IControlModel)}};
    }

    kernel::Result<std::unique_ptr<kernel::ProviderInstance>>
    construct(kernel::ConstructionContext &) override {
        if (construction_count_) ++*construction_count_;
        return kernel::Result<std::unique_ptr<kernel::ProviderInstance>>::success(
            std::make_unique<AlternateControlProviderInstance>());
    }

  private:
    std::string provider_id_;
    int *construction_count_;
    bool invalid_metadata_;
};

std::string resolved_manifest_with_alternate_control_provider(std::string_view baseline) {
    Json document = Json::parse(baseline);
    document.at("manifest")
        .at("plugins")
        .push_back({
            {"artifact",
             {{"identity", "echelon-forge-test-provider"},
              {"kind", "repository_builtin"},
              {"sha256", nullptr}}},
            {"composition_contract_range", ">=1.0.0 <2.0.0"},
            {"configuration", Json::object()},
            {"conflicts", Json::array()},
            {"determinism_class", "truth_affecting_deterministic"},
            {"host_support", Json::array({"native"})},
            {"implementation_id", "echelon_forge.test_provider"},
            {"plugin_id", kTestPluginId},
            {"plugin_version", "1.0.0"},
            {"required_capabilities", Json::array()},
        });
    document.at("manifest")
        .at("providers")
        .push_back({
            {"after_provider_ids", Json::array()},
            {"cardinality", "one_per_scope"},
            {"configuration", Json::object()},
            {"conflicts", Json::array()},
            {"implementation_version", "1.0.0"},
            {"offered_services", Json::array({kControlServiceKey})},
            {"plugin_id", kTestPluginId},
            {"provider_id", kAlternateControlProviderId},
            {"required_capabilities", Json::array()},
            {"required_services", Json::array()},
            {"restart_policy", "rebuild_scope_generation"},
            {"scope", "world"},
            {"teardown_policy", "reverse_dependency_order"},
        });
    document.at("provider_construction_order").push_back(kAlternateControlProviderId);

    auto parsed = composition::parse_resolved_composition_json(document.dump());
    if (!parsed) {
        throw std::runtime_error("alternate provider manifest did not parse: " +
                                 parsed.error().code + ": " + parsed.error().detail);
    }
    const auto identity = composition::compute_composition_identity(parsed.value());
    if (!identity) {
        throw std::runtime_error("alternate provider manifest identity failed: " +
                                 identity.error().code + ": " + identity.error().detail);
    }
    document["requested_manifest_sha256"] = identity.value().requested_manifest_sha256;
    document["resolved_manifest_sha256"] = identity.value().resolved_manifest_sha256;
    return document.dump();
}

std::string read_file(const char *path) {
    std::ifstream stream(path, std::ios::binary);
    if (!stream) {
        throw std::runtime_error(std::string("cannot open ") + path);
    }
    std::ostringstream contents;
    contents << stream.rdbuf();
    return contents.str();
}

bool exact_lock_entry(const Json &lock, std::string_view category, std::string_view descriptor_id,
                      std::string_view owner_id, const Json &capabilities) {
    const auto same_capabilities = [](const Json &actual, const Json &expected) {
        if (!actual.is_array() || !expected.is_array() || actual.size() != expected.size()) {
            return false;
        }
        std::vector<std::string> actual_values;
        std::vector<std::string> expected_values;
        for (const auto &value : actual) {
            if (!value.is_string()) return false;
            actual_values.push_back(value.get<std::string>());
        }
        for (const auto &value : expected) {
            if (!value.is_string()) return false;
            expected_values.push_back(value.get<std::string>());
        }
        std::sort(actual_values.begin(), actual_values.end());
        std::sort(expected_values.begin(), expected_values.end());
        return actual_values == expected_values;
    };
    for (const auto &entry : lock.at("entries")) {
        if (entry.at("category") == std::string(category) &&
            entry.at("descriptor_id") == std::string(descriptor_id) &&
            entry.at("owner_id") == std::string(owner_id) &&
            entry.at("implementation_id") == "echelon_forge.native_builtin" &&
            entry.at("implementation_version") == "1.0.0" &&
            entry.at("trust_decision") == "admitted" &&
            same_capabilities(entry.at("capabilities"), capabilities) &&
            entry.at("provenance") == Json({
                                          {"artifact_identity", "echelon-forge-source-tree"},
                                          {"artifact_kind", "repository_builtin"},
                                          {"artifact_sha256", nullptr},
                                      })) {
            return true;
        }
    }
    return false;
}

bool registry_matches_resolved(const auto &resolved, std::string *error) {
    return runtime::engine::validate_default_executable_composition_graph(resolved, error);
}

std::string mutated_resolved_graph_json(const auto &resolved, Json document) {
    auto mutated = resolved;
    const std::string removed_id = "builtin.system.naval_logistics";
    std::erase_if(mutated.manifest.system_contributions,
                  [&](const auto &row) { return row.contribution_id == removed_id; });
    std::erase(mutated.system_registration_order, removed_id);
    const auto identity = runtime::composition::compute_composition_identity(mutated);
    if (!identity) {
        throw std::runtime_error("cannot recompute mutated composition identity");
    }
    mutated.requested_manifest_sha256 = identity.value().requested_manifest_sha256;
    mutated.resolved_manifest_sha256 = identity.value().resolved_manifest_sha256;

    auto &systems = document.at("manifest").at("system_contributions");
    systems.erase(
        std::remove_if(systems.begin(), systems.end(),
                       [&](const Json &row) { return row.at("contribution_id") == removed_id; }),
        systems.end());
    auto &order = document.at("system_registration_order");
    order.erase(std::remove(order.begin(), order.end(), removed_id), order.end());
    document.at("requested_manifest_sha256") = mutated.requested_manifest_sha256;
    document.at("resolved_manifest_sha256") = mutated.resolved_manifest_sha256;
    const auto json = document.dump();
    const auto reparsed = runtime::composition::parse_resolved_composition_json(json);
    if (!reparsed) {
        throw std::runtime_error("rehashed mutated composition cannot be parsed");
    }
    const auto reparsed_identity =
        runtime::composition::compute_composition_identity(reparsed.value());
    if (!reparsed_identity ||
        reparsed_identity.value().requested_manifest_sha256 !=
            reparsed.value().requested_manifest_sha256 ||
        reparsed_identity.value().resolved_manifest_sha256 !=
            reparsed.value().resolved_manifest_sha256) {
        throw std::runtime_error("mutated composition identity was not correctly rehashed");
    }
    return json;
}

bool profile_projection_matches_artifacts(const Json &projection, const Json &request,
                                          const Json &lock, const auto &resolved,
                                          std::string *error) {
    const auto string_field = [](const Json &object, const char *key) {
        return object.contains(key) && object.at(key).is_string()
                   ? object.at(key).get<std::string>()
                   : std::string{};
    };
    const auto fail = [error](std::string message) {
        if (error != nullptr) *error = std::move(message);
        return false;
    };
    static constexpr std::array<std::string_view, 17> fields = {
        "schema_version",
        "projection_id",
        "projection_version",
        "requested_profile",
        "request_sha256",
        "lock_sha256",
        "authority_registry_sha256",
        "required_capabilities",
        "required_policies",
        "catalog_entries",
        "component_contributions",
        "system_contributions",
        "compatibility_claims",
        "canonicalization",
        "hash_algorithm",
        "canonical_json",
        "projection_sha256",
    };
    if (!projection.is_object() || projection.size() != fields.size() ||
        std::any_of(fields.begin(), fields.end(),
                    [&projection](std::string_view field) {
                        return !projection.contains(std::string(field));
                    }) ||
        !request.at("requested_profile").is_object() ||
        string_field(request.at("requested_profile"), "profile_id") !=
            "builtin.default_compatibility" ||
        string_field(request.at("requested_profile"), "profile_version") != "1.0.0" ||
        string_field(projection, "schema_version") !=
            "echelon_forge.runtime_profile_projection.v1" ||
        string_field(projection, "projection_id") != "builtin.default_compatibility.projection" ||
        string_field(projection, "projection_version") != "1.0.0" ||
        projection.at("requested_profile") != request.at("requested_profile") ||
        string_field(projection, "request_sha256") != string_field(lock, "request_sha256") ||
        string_field(projection, "lock_sha256") != string_field(lock, "lock_sha256") ||
        string_field(projection, "authority_registry_sha256") !=
            string_field(lock, "authority_registry_sha256") ||
        string_field(projection, "canonicalization") !=
            std::string(runtime::projection_contracts::kCanonicalizationId) ||
        string_field(projection, "hash_algorithm") !=
            std::string(runtime::projection_contracts::kHashAlgorithm)) {
        return fail("profile projection request/lock identity mismatch");
    }

    const auto sorted_string_array = [](const Json &values) {
        std::vector<std::string> sorted;
        sorted.reserve(values.size());
        for (const auto &value : values)
            sorted.push_back(value.get<std::string>());
        std::sort(sorted.begin(), sorted.end());
        return Json(sorted);
    };
    const auto expected_capabilities = sorted_string_array(request.at("required_capabilities"));
    const auto expected_policies = sorted_string_array(request.at("required_policies"));
    if (projection.at("required_capabilities") != expected_capabilities ||
        projection.at("required_policies") != expected_policies) {
        return fail("profile projection capability/policy mismatch");
    }

    Json expected_catalog = Json::array();
    for (const auto &entry : lock.at("entries")) {
        expected_catalog.push_back({
            {"category", entry.at("category")},
            {"owner_id", entry.at("owner_id")},
            {"descriptor_id", entry.at("descriptor_id")},
            {"capabilities", sorted_string_array(entry.at("capabilities"))},
        });
    }
    std::sort(expected_catalog.begin(), expected_catalog.end(),
              [](const Json &left, const Json &right) {
                  return std::tie(left.at("category").get_ref<const std::string &>(),
                                  left.at("descriptor_id").get_ref<const std::string &>()) <
                         std::tie(right.at("category").get_ref<const std::string &>(),
                                  right.at("descriptor_id").get_ref<const std::string &>());
              });
    if (projection.at("catalog_entries") != expected_catalog) {
        return fail("profile projection catalog admission mismatch");
    }

    const auto &components = resolved.manifest.component_contributions;
    Json expected_components = Json::array();
    for (const auto &row : components) {
        expected_components.push_back({
            {"component_id", row.component_id},
            {"registration_id", row.registration_id},
        });
    }
    std::sort(expected_components.begin(), expected_components.end(),
              [](const Json &left, const Json &right) {
                  return left.at("component_id").get<std::string>() <
                         right.at("component_id").get<std::string>();
              });
    if (projection.at("component_contributions") != expected_components) {
        return fail("profile projection component identity mismatch");
    }

    Json expected_systems = Json::array();
    for (std::size_t index = 0; index < resolved.system_registration_order.size(); ++index) {
        expected_systems.push_back({
            {"contribution_id", resolved.system_registration_order[index]},
            {"stage_order", index},
        });
    }
    if (projection.at("system_contributions") != expected_systems) {
        return fail("profile projection system order mismatch");
    }

    auto expected_claim_values = resolved.manifest.compatibility_claims;
    std::sort(expected_claim_values.begin(), expected_claim_values.end());
    const Json expected_claims = expected_claim_values;
    if (projection.at("compatibility_claims") != expected_claims) {
        return fail("profile projection compatibility claims mismatch");
    }

    const Json identity_payload = {
        {"schema_version", "echelon_forge.runtime_profile_projection.v1"},
        {"projection_id", "builtin.default_compatibility.projection"},
        {"projection_version", "1.0.0"},
        {"requested_profile", request.at("requested_profile")},
        {"request_sha256", lock.at("request_sha256")},
        {"lock_sha256", lock.at("lock_sha256")},
        {"authority_registry_sha256", lock.at("authority_registry_sha256")},
        {"required_capabilities", expected_capabilities},
        {"required_policies", expected_policies},
        {"catalog_entries", expected_catalog},
        {"component_contributions", expected_components},
        {"system_contributions", expected_systems},
        {"compatibility_claims", expected_claims},
        {"canonicalization", std::string(runtime::projection_contracts::kCanonicalizationId)},
        {"hash_algorithm", std::string(runtime::projection_contracts::kHashAlgorithm)},
    };
    const auto canonical_json = identity_payload.dump();
    if (!projection.at("canonical_json").is_string() ||
        projection.at("canonical_json").get<std::string>() != canonical_json) {
        return fail("profile projection canonical bytes mismatch");
    }
    if (!projection.at("projection_sha256").is_string() ||
        projection.at("projection_sha256").get<std::string>() !=
            kernel::sha256_hex(canonical_json)) {
        return fail("profile projection identity mismatch");
    }
    return true;
}

} // namespace

int main(int argc, char **argv) {
    if (argc != 6 && argc != 7 && argc != 8) {
        std::cerr << "usage: ef_runtime_composition_conformance_test <request> <lock> <authority> "
                     "<requested_manifest> <resolved_manifest> [profile_projection] "
                     "[resolved_execution_plan]\n";
        return 2;
    }
    try {
        const auto request = read_file(argv[1]);
        const auto lock = read_file(argv[2]);
        const auto authority = read_file(argv[3]);
        const auto requested_manifest = read_file(argv[4]);
        const auto resolved_manifest = read_file(argv[5]);
        const auto request_doc = Json::parse(request);
        const auto lock_doc = Json::parse(lock);
        const auto requested_doc = Json::parse(requested_manifest);
        const auto profile_projection = argc >= 7 ? Json::parse(read_file(argv[6])) : Json{};
        std::string execution_plan = argc == 8 ? read_file(argv[7]) : std::string{};
        if (!execution_plan.empty()) {
            const auto plan_result =
                runtime::authority_contracts::validate_resolved_execution_plan_json(execution_plan);
            if (!plan_result.valid) {
                std::cerr << plan_result.code << ": " << plan_result.detail << '\n';
                return 1;
            }
            const auto plan_doc = Json::parse(execution_plan);
            if (plan_doc.at("owner_inputs").at("request") != request_doc ||
                plan_doc.at("owner_inputs").at("catalog_lock") != lock_doc ||
                plan_doc.at("owner_inputs").at("requested_manifest") != requested_doc ||
                plan_doc.at("authority_payload_bytes").at("resolved_manifest") !=
                    Json::parse(resolved_manifest) ||
                (argc >= 7 &&
                 plan_doc.at("owner_inputs").at("profile_projection") != profile_projection)) {
                std::cerr
                    << "closed execution plan owner inputs differ from supplied owner artifacts\n";
                return 1;
            }
        }

        const auto projection =
            runtime::projection_contracts::validate_runtime_composition_projection_json(
                request, lock, authority);
        if (!projection.valid) {
            for (const auto &issue : projection.issues) {
                std::cerr << issue.code << '@' << issue.path << ": " << issue.detail << '\n';
            }
            return 1;
        }
        const auto requested =
            runtime::composition::parse_simulation_composition_manifest_json(requested_manifest);
        if (!requested.ok()) {
            std::cerr << requested.error().code << '@' << requested.error().subject << ": "
                      << requested.error().detail << '\n';
            return 1;
        }
        const auto resolved =
            runtime::composition::parse_resolved_composition_json(resolved_manifest);
        if (!resolved.ok()) {
            std::cerr << resolved.error().code << '@' << resolved.error().subject << ": "
                      << resolved.error().detail << '\n';
            return 1;
        }
        if (requested.value().requested_profile.profile_id != "builtin.default_compatibility" ||
            requested.value().requested_profile.profile_version != "1.0.0" ||
            resolved.value().manifest.requested_profile.profile_id !=
                "builtin.default_compatibility" ||
            resolved.value().manifest.requested_profile.profile_version != "1.0.0") {
            std::cerr << "native profile identity mismatch\n";
            return 1;
        }
        if (!(requested.value() == resolved.value().manifest)) {
            std::cerr << "requested and resolved manifest payloads differ\n";
            return 1;
        }
        std::string registry_error;
        if (!registry_matches_resolved(resolved.value(), &registry_error)) {
            std::cerr << "native contribution registry does not match resolved artifact: "
                      << registry_error << '\n';
            return 1;
        }
        const auto mutated_graph =
            mutated_resolved_graph_json(resolved.value(), Json::parse(resolved_manifest));
        try {
            SimulationKernel invalid_kernel(mutated_graph);
            std::cerr << "production kernel admitted a resolved graph that omits a native system\n";
            return 1;
        } catch (const std::runtime_error &error) {
            if (std::string(error.what())
                    .find(std::string(runtime::composition::kErrorExecutableGraphMismatch)) ==
                std::string::npos) {
                throw;
            }
        }
        if (argc == 7 &&
            !profile_projection_matches_artifacts(profile_projection, request_doc, lock_doc,
                                                  resolved.value(), &registry_error)) {
            std::cerr << "native profile projection does not match admitted artifacts: "
                      << registry_error << '\n';
            return 1;
        }
        if (request_doc.at("requested_profile") != requested_doc.at("requested_profile") ||
            request_doc.at("contract_versions") != requested_doc.at("contract_versions") ||
            request_doc.at("intent") != Json({
                                            {"evaluation_id", "default.evaluation"},
                                            {"policy_id", "default.policy"},
                                            {"simulation_id", "default.simulation"},
                                        }) ||
            request_doc.at("required_capabilities") != Json({
                                                           "deterministic.step",
                                                           "runtime.world_batch.cpu",
                                                       }) ||
            request_doc.at("required_policies") != Json({
                                                       "native_step_authority",
                                                       "no_mid_episode_truth_reconfiguration",
                                                   })) {
            std::cerr
                << "default request projection does not match the low-level manifest contract\n";
            return 1;
        }
        const auto &configuration = request_doc.at("configuration");
        if (!configuration.is_object() || !configuration.at("seed").is_number_integer() ||
            !configuration.at("time_step_ns").is_number_integer() || configuration.at("seed") < 0 ||
            configuration.at("time_step_ns") <= 0 || lock_doc.at("entries").size() != 6 ||
            !exact_lock_entry(lock_doc, "backend", "builtin.backend.flecs_cpu", "owner.backend",
                              Json({"runtime.world_batch.cpu"})) ||
            !exact_lock_entry(lock_doc, "domain", "builtin.domain.combined", "owner.domain",
                              Json({"domain.combined"})) ||
            !exact_lock_entry(lock_doc, "evidence", "builtin.composition.evidence",
                              "owner.evidence", Json({"runtime.composition.evidence"})) ||
            !exact_lock_entry(lock_doc, "model", "builtin.default.models", "owner.model",
                              Json({"simulation.model.default"})) ||
            !exact_lock_entry(lock_doc, "security", "builtin.repository.admission",
                              "owner.security", Json({"runtime.repository_builtin"})) ||
            !exact_lock_entry(lock_doc, "system", "builtin.default.system_graph", "owner.scheduler",
                              Json({"deterministic.step", "simulation.system.default"}))) {
            std::cerr << "default request configuration or lock-to-manifest admission failed\n";
            return 1;
        }
        const auto seed = configuration.at("seed").get<std::uint64_t>();
        const auto time_step_ns = configuration.at("time_step_ns").get<std::uint64_t>();
        if (seed != 42 || time_step_ns != 16'666'667 ||
            seed > static_cast<std::uint64_t>(std::numeric_limits<unsigned int>::max())) {
            std::cerr << "default request seed exceeds native range\n";
            return 1;
        }
        SimulationKernel kernel(execution_plan.empty() ? resolved_manifest : execution_plan);
        kernel.set_time_step(static_cast<double>(time_step_ns) / 1'000'000'000.0);
        kernel.reset(static_cast<unsigned int>(seed));
        if (std::abs(kernel.get_time_step() - static_cast<double>(time_step_ns) / 1'000'000'000.0) >
            1e-12) {
            std::cerr << "native kernel did not apply requested time step\n";
            return 1;
        }
        if (kernel.world_composition_generation() != 1 ||
            kernel.requested_composition_sha256().empty() ||
            kernel.resolved_composition_sha256().empty()) {
            std::cerr << "native default production composition did not initialize\n";
            return 1;
        }
        if (kernel.requested_composition_sha256() != resolved.value().requested_manifest_sha256 ||
            kernel.resolved_composition_sha256() != resolved.value().resolved_manifest_sha256) {
            std::cerr << "native realized identity differs from supplied resolved artifact\n";
            return 1;
        }
        kernel.step();

        // P1 bounded extension proof: one additional native owner factory may
        // coexist with the frozen default executable graph. Its service is
        // available by the admitted provider/service pair, without creating a
        // second registry or changing the default FlightControl binding.
        const auto extended_manifest =
            resolved_manifest_with_alternate_control_provider(resolved_manifest);
        bool missing_factory_rejected = false;
        try {
            SimulationKernel missing_factory_kernel(extended_manifest);
        } catch (const std::runtime_error &error) {
            const std::string_view message(error.what());
            missing_factory_rejected =
                message.find(composition::kErrorFactoryNotFound) != std::string_view::npos &&
                message.find(kAlternateControlProviderId) != std::string_view::npos;
        }
        if (!missing_factory_rejected) {
            std::cerr << "manifest requiring a missing provider factory was not rejected\n";
            return 1;
        }
        // Runtime errors expose logical provider IDs, not a neutral catalog's
        // formatted declaration key. Exercise the actual production builder and
        // prove rejection precedes any extension construction/publication.
        for (const auto &provider_id :
             {std::string("builtin.control.default"), std::string(kAlternateControlProviderId)}) {
            int constructions = 0;
            auto first =
                std::make_shared<AlternateControlProviderFactory>(provider_id, &constructions);
            const auto additional =
                provider_id == kAlternateControlProviderId
                    ? std::vector<std::shared_ptr<composition::RuntimeFactory>>{first, first}
                    : std::vector<std::shared_ptr<composition::RuntimeFactory>>{first};
            bool rejected = false;
            try {
                SimulationKernel duplicate_factory_kernel(resolved_manifest, additional);
            } catch (const std::runtime_error &error) {
                const std::string prefix = "default simulation composition failed: " +
                                           std::string(composition::kErrorDuplicateFactory) + ":" +
                                           provider_id + ":";
                rejected = std::string_view(error.what()).starts_with(prefix);
            }
            if (!rejected || constructions != 0) {
                std::cerr
                    << "duplicate factory lost its Runtime subject or constructed a provider\n";
                return 1;
            }
        }
        {
            int constructions = 0;
            bool rejected = false;
            try {
                SimulationKernel invalid_factory_kernel(
                    resolved_manifest,
                    {std::make_shared<AlternateControlProviderFactory>(
                        std::string(kAlternateControlProviderId), &constructions, true)});
            } catch (const std::runtime_error &error) {
                const std::string prefix = "default simulation composition failed: " +
                                           std::string(composition::kErrorInvalidFactory) + ":" +
                                           std::string(kAlternateControlProviderId) + ":";
                rejected = std::string_view(error.what()).starts_with(prefix);
            }
            if (!rejected || constructions != 0) {
                std::cerr << "invalid factory metadata lost its Runtime subject or constructed a "
                             "provider\n";
                return 1;
            }
        }
        {
            SimulationKernel unlisted_kernel(resolved_manifest,
                                             {std::make_shared<AlternateControlProviderFactory>()});
            if (unlisted_kernel.provider_service<IControlModel>(kAlternateControlProviderId,
                                                                kControlServiceKey)) {
                std::cerr << "unlisted provider factory exposed an admitted service\n";
                return 1;
            }
        }
        SimulationKernel extended_kernel(extended_manifest,
                                         {std::make_shared<AlternateControlProviderFactory>()});
        auto alternate_control = extended_kernel.provider_service<IControlModel>(
            kAlternateControlProviderId, kControlServiceKey);
        if (!alternate_control || alternate_control.provider_id() != kAlternateControlProviderId ||
            alternate_control.scope_key() != contracts::kScopeWorld) {
            std::cerr << "admitted alternate control provider service is unavailable\n";
            return 1;
        }
        extended_kernel.step();
        extended_kernel.shutdown();
        if (alternate_control.valid()) {
            std::cerr << "alternate provider service handle survived provider shutdown\n";
            return 1;
        }

        std::cout << "native projection and low-level manifest conformance passed; providers="
                  << resolved.value().manifest.providers.size()
                  << "; production_generation=" << kernel.world_composition_generation()
                  << "; request_sha256=" << lock_doc.at("request_sha256").get<std::string>()
                  << "; lock_sha256=" << lock_doc.at("lock_sha256").get<std::string>() << '\n';
        return 0;
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
