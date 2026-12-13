#include <doctest/doctest.h>
#include <flecs.h>

#include "components/basic/common.h"
#include "components/domains/ground/ground_capabilities.h"
#include "components/domains/naval/platform/ship_platform.h"
#include "systems/system_contribution_registry.h"

#include <string>
#include <unordered_set>
#include <utility>
#include <vector>

using runtime::systems::ComponentContribution;
using runtime::systems::ContributionDomain;
using runtime::systems::KernelSystemContribution;
using runtime::systems::SystemContribution;

namespace {
void noop_register(flecs::world &) {}
} // namespace

TEST_SUITE("modular_domain_manifests") {

    TEST_CASE("per-domain manifests partition the default joint profile without overlap") {
        const auto manifests = runtime::systems::all_domain_contribution_manifests();
        REQUIRE(manifests.size() == 5);

        std::unordered_set<std::string_view> seen_components;
        std::unordered_set<std::string_view> seen_systems;
        std::size_t total_components = 0;
        std::size_t total_systems = 0;

        for (const auto &manifest : manifests) {
            CHECK_FALSE(manifest.domain_name.empty());
            CHECK_FALSE(manifest.components.empty());
            CHECK_FALSE(manifest.systems.empty());
            for (const auto &comp : manifest.components) {
                CHECK(seen_components.insert(comp.component_id).second);
                ++total_components;
            }
            for (const auto &sys : manifest.systems) {
                CHECK(seen_systems.insert(sys.contribution_id).second);
                ++total_systems;
            }
        }

        const auto joint = runtime::systems::selected_contribution_view(
            runtime::systems::BuiltinExecutionProfile::DefaultCompatibility);
        CHECK(total_components == joint.components.size());
        CHECK(total_systems == joint.systems.size());

        for (const auto &comp : joint.components) {
            CHECK(seen_components.contains(comp.component_id));
        }
        for (const auto &sys : joint.systems) {
            CHECK(seen_systems.contains(sys.contribution_id));
        }

        const auto all_composed = runtime::systems::compose_domain_profile(ContributionDomain::All);
        REQUIRE(all_composed.components.size() == joint.components.size());
        REQUIRE(all_composed.systems.size() == joint.systems.size());
        for (std::size_t i = 0; i < joint.components.size(); ++i) {
            CHECK(all_composed.components[i].component_id == joint.components[i].component_id);
        }
        for (std::size_t i = 0; i < joint.systems.size(); ++i) {
            CHECK(all_composed.systems[i].contribution_id == joint.systems[i].contribution_id);
        }
    }

    TEST_CASE("domain-scoped profiles exclude unrelated domains and execute cleanly") {
        const auto air_profile = runtime::systems::compose_domain_profile(ContributionDomain::Core |
                                                                          ContributionDomain::Air);
        const auto ground_profile = runtime::systems::compose_domain_profile(
            ContributionDomain::Core | ContributionDomain::Ground);
        const auto naval_profile = runtime::systems::compose_domain_profile(
            ContributionDomain::Core | ContributionDomain::Naval);

        std::string err;
        CHECK(runtime::systems::validate_contribution_topology(
            air_profile.components, air_profile.systems, air_profile.kernel_systems, &err));
        CHECK(runtime::systems::validate_contribution_topology(
            ground_profile.components, ground_profile.systems, ground_profile.kernel_systems,
            &err));
        CHECK(runtime::systems::validate_contribution_topology(
            naval_profile.components, naval_profile.systems, naval_profile.kernel_systems, &err));

        auto has_system = [](const auto &profile, std::string_view id) {
            for (const auto &row : profile.systems) {
                if (row.contribution_id == id) return true;
            }
            return false;
        };

        CHECK(has_system(air_profile, "builtin.system.aerodynamics"));
        CHECK_FALSE(has_system(air_profile, "builtin.system.ship_motion"));
        CHECK_FALSE(has_system(air_profile, "builtin.system.ground_infantry_movement"));

        CHECK(has_system(ground_profile, "builtin.system.ground_infantry_movement"));
        CHECK_FALSE(has_system(ground_profile, "builtin.system.aerodynamics"));
        CHECK_FALSE(has_system(ground_profile, "builtin.system.ship_motion"));

        CHECK(has_system(naval_profile, "builtin.system.ship_motion"));
        CHECK_FALSE(has_system(naval_profile, "builtin.system.aerodynamics"));
        CHECK_FALSE(has_system(naval_profile, "builtin.system.ground_infantry_movement"));

        flecs::world ground_world;
        std::vector<std::pair<std::string, std::string>> installed;
        runtime::systems::register_domain_profile(
            ground_world, ContributionDomain::Core | ContributionDomain::Ground, &installed);
        CHECK_FALSE(installed.empty());
        CHECK(ground_world.progress(0.05f));

        flecs::world naval_world;
        runtime::systems::register_domain_profile(
            naval_world, ContributionDomain::Core | ContributionDomain::Naval, &installed);
        CHECK_FALSE(installed.empty());
        CHECK(naval_world.progress(0.05f));
    }

    TEST_CASE("structural topology validator enforces uniqueness and dependency ordering without "
              "hardcoded counts") {
        const std::vector<ComponentContribution> valid_components = {
            {"CompA", "flecs.component.comp_a", &noop_register},
            {"CompB", "flecs.component.comp_b", &noop_register},
        };
        const std::vector<SystemContribution> valid_systems = {
            {"sys.a", "reg_a", "common", "stage.0", 0, "", &noop_register},
            {"sys.b", "reg_b", "common", "stage.1", 1, "sys.a", &noop_register},
        };
        const std::vector<KernelSystemContribution> valid_kernel = {
            {"kernel.0", "kernel.pre.0", 0, &noop_register},
        };

        std::string error;
        CHECK(runtime::systems::validate_contribution_topology(valid_components, valid_systems,
                                                               valid_kernel, &error));

        // Duplicate component id rejected
        auto dup_components = valid_components;
        dup_components.push_back({"CompA", "flecs.component.comp_a_dup", &noop_register});
        CHECK_FALSE(runtime::systems::validate_contribution_topology(dup_components, valid_systems,
                                                                     valid_kernel, &error));

        // Unsatisfied forward dependency rejected
        const std::vector<SystemContribution> bad_order = {
            {"sys.a", "reg_a", "common", "stage.0", 0, "sys.b", &noop_register},
            {"sys.b", "reg_b", "common", "stage.1", 1, "", &noop_register},
        };
        CHECK_FALSE(runtime::systems::validate_contribution_topology(valid_components, bad_order,
                                                                     valid_kernel, &error));

        // Null registration factory rejected
        auto null_fn_systems = valid_systems;
        null_fn_systems[1].register_system = nullptr;
        CHECK_FALSE(runtime::systems::validate_contribution_topology(
            valid_components, null_fn_systems, valid_kernel, &error));
    }

} // TEST_SUITE("modular_domain_manifests")
