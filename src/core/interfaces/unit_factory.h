#pragma once

#include <algorithm>
#include <cstdint>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>

#include <flecs.h>

#include "components/basic/common.h"
#include "content/unit_definition.h"
#include "content/unit_catalog.h"
#include "runtime/contracts/platform_capability_contracts.h"

struct SpawnParams {
    Side side;
    double x, y, z;
    double heading, pitch, roll;
    double vx, vy, vz;
};

namespace runtime::mechanisms::reference_physics {
struct ReferencePhysicsSpawnPlan;
}

class IUnitFactory {
  public:
    // Narrow content publication prepared by the selected factory. All parsing,
    // allocation and domain admission precede this no-throw commit operation.
    class PreparedUnitCatalog {
      public:
        virtual ~PreparedUnitCatalog() = default;
        virtual void commit() noexcept = 0;
    };

    [[nodiscard]] virtual std::unique_ptr<PreparedUnitCatalog>
    prepare_unit_catalog(std::shared_ptr<const content::UnitCatalogSnapshot>) {
        throw std::invalid_argument("unit_catalog.factory_unsupported");
    }

    class AdmittedSpawnPlan {
      public:
        [[nodiscard]] const runtime::platform_capabilities::ResolvedPlatformSpawnPlan &
        plan() const noexcept {
            return plan_;
        }

        [[nodiscard]] const runtime::mechanisms::reference_physics::ReferencePhysicsSpawnPlan *
        reference_physics() const noexcept {
            return reference_physics_.get();
        }

      private:
        friend class IUnitFactory;
        AdmittedSpawnPlan(
            const IUnitFactory *owner,
            runtime::platform_capabilities::ResolvedPlatformSpawnPlan plan,
            std::shared_ptr<const runtime::mechanisms::reference_physics::ReferencePhysicsSpawnPlan>
                reference_physics = {})
            : owner_(owner), plan_(std::move(plan)),
              reference_physics_(std::move(reference_physics)) {}
        const IUnitFactory *owner_;
        runtime::platform_capabilities::ResolvedPlatformSpawnPlan plan_;
        std::shared_ptr<const runtime::mechanisms::reference_physics::ReferencePhysicsSpawnPlan>
            reference_physics_;
    };

    virtual ~IUnitFactory() = default;

    virtual const UnitDefinition *get_definition(const std::string &name) const = 0;

    // Single-owner read-only lookup for catalog-backed immutable combat profile
    // handles (#427). Used by both normal spawn and snapshot restore so restored
    // entities bind the exact same shared immutable instance as spawned ones.
    virtual std::shared_ptr<const HitboxConfig>
    resolve_catalog_hitbox_config(const std::string & /*unit_name*/) const {
        return nullptr;
    }
    virtual std::shared_ptr<const AircraftVulnerabilityProfile>
    resolve_catalog_aircraft_vulnerability(const std::string & /*unit_name*/) const {
        return nullptr;
    }
    virtual std::shared_ptr<const WarheadProfile>
    resolve_catalog_warhead_profile(const std::string & /*unit_name*/) const {
        return nullptr;
    }
    virtual std::shared_ptr<const FuzeProfile>
    resolve_catalog_fuze_profile(const std::string & /*unit_name*/) const {
        return nullptr;
    }

    // Read-only owner projection used by qualification and diagnostics. The
    // factory remains authoritative; this seam does not grant a spawn bypass.
    virtual runtime::platform_capabilities::ResolvedPlatformSpawnPlan
    resolve_platform_spawn_plan_for_type_name(std::string_view type_name) const {
        runtime::platform_capabilities::ResolvedPlatformSpawnPlan plan{};
        plan.source_request_kind = std::string(
            runtime::platform_capabilities::kPlatformSpawnRequestKindTypeNameProjection);
        plan.source_type_name = std::string(type_name);
        plan.type_name_projection_preserved = true;
        plan.admitted = false;
        plan.rejection_reason = "resolved_platform_spawn_plan_owner_projection_unavailable";
        plan.diagnostics_reason = plan.rejection_reason;
        return plan;
    }
    virtual flecs::entity spawn(flecs::world &ecs, const std::string &unit_name,
                                const SpawnParams &params) = 0;

    // The wire `admitted` flag is a claim, not an owner-issued admission.
    // Resolve against this factory while the caller holds its operation lock;
    // the result must be consumed synchronously, not cached across lifecycle or
    // definition changes. This base gate admits no mechanism execution; a
    // selected native owner must explicitly lower supported bindings.
    [[nodiscard]] virtual AdmittedSpawnPlan
    admit_spawn_plan(const runtime::platform_capabilities::ResolvedPlatformSpawnPlan &plan) const {
        namespace platform = runtime::platform_capabilities;
        const auto validation = platform::validate_resolved_platform_spawn_plan(plan);
        if (!validation.valid || !plan.admitted) {
            throw platform::PlatformSpawnAdmissionError(
                !validation.valid ? validation.rejection_reason : plan.rejection_reason);
        }
        require_factory_plan_semantics(plan);
        return mint_admitted_spawn_plan(plan);
    }

    // No type-name fallback: providers must explicitly consume supplied plans.
    virtual flecs::entity spawn(flecs::world &, const AdmittedSpawnPlan &, const SpawnParams &) {
        throw std::logic_error("unit factory does not consume admitted entity plans");
    }

    virtual bool load_definitions(const std::string & /*path*/, std::string *error) {
        if (error) *error = "UnitFactory does not support loading definitions.";
        return false;
    }

    // Process-local immutable resources may be shared by independent factory
    // receivers. Only Content can issue this snapshot; legacy mutable loads
    // have no retained closure and must not acquire one from a path or digest.
    [[nodiscard]] virtual std::shared_ptr<const content::UnitCatalogSnapshot>
    retained_unit_catalog() const noexcept {
        return {};
    }

    // A provider must explicitly attest that reconstructing its profile's built-in
    // factory reproduces its definition state without a retained selected catalog.
    [[nodiscard]] virtual bool has_only_builtin_definitions() const noexcept { return false; }

  protected:
    void require_factory_plan_semantics(
        const runtime::platform_capabilities::ResolvedPlatformSpawnPlan &plan) const {
        namespace platform = runtime::platform_capabilities;
        const auto expected = resolve_platform_spawn_plan_for_type_name(plan.source_type_name);
        if (!expected.admitted) {
            throw platform::PlatformSpawnAdmissionError(expected.rejection_reason);
        }
        // The current native factory does not resolve capability dependencies.
        // An authored edge must not be silently dropped during materialization.
        for (const auto &capability : plan.resolved_capabilities) {
            if (!capability.requires_capability_ids.empty()) {
                throw platform::PlatformSpawnAdmissionError(
                    "resolved_spawn_plan_factory_capability_dependencies_not_admitted");
            }
        }
        // Content may use different capability IDs, evidence refs, and a
        // content-owner definition digest. This checks the P2 adapter's complete
        // native capability mapping, not equivalence of that content digest to
        // the loaded UnitDefinition. Definition selection remains factory-owned.
        const auto semantics = [](const std::vector<platform::Capability> &capabilities) {
            std::vector<std::tuple<std::string, std::string, std::string, bool, bool>> result;
            for (const auto &capability : capabilities) {
                result.emplace_back(capability.family, capability.capability_type,
                                    capability.implementation_ref, capability.required,
                                    capability.supported);
            }
            std::sort(result.begin(), result.end());
            return result;
        };
        if (semantics(plan.resolved_capabilities) != semantics(expected.resolved_capabilities)) {
            throw platform::PlatformSpawnAdmissionError(
                "resolved_spawn_plan_factory_semantics_mismatch");
        }
    }

    [[nodiscard]] AdmittedSpawnPlan mint_admitted_spawn_plan(
        const runtime::platform_capabilities::ResolvedPlatformSpawnPlan &plan,
        std::shared_ptr<const runtime::mechanisms::reference_physics::ReferencePhysicsSpawnPlan>
            reference_physics = {}) const {
        return AdmittedSpawnPlan(this, plan, std::move(reference_physics));
    }

    void require_admission_owner(const AdmittedSpawnPlan &admission) const {
        if (admission.owner_ != this) {
            throw runtime::platform_capabilities::PlatformSpawnAdmissionError(
                "resolved_spawn_plan_factory_owner_mismatch");
        }
    }
};
