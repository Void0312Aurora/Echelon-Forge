#include "core/interfaces/effects_model.h"
#include "core/interfaces/stochastic_draw.h"

#include <algorithm>
#include <array>
#include <cstdint>
#include <cmath>
#include <cstdio>
#include <limits>
#include <numbers>
#include <string>
#include <unordered_set>
#include <vector>
#include <spdlog/spdlog.h>

#include "components/combat/health.h"
#include "components/physics/performance.h"
#include "components/combat/scoring.h"
#include "components/systems/sensor.h"
#include "components/domains/air/combat/damage_air.h"
#include "components/combat/common/damage_common.h"
#include "components/combat/common/weapon_common.h"
#include "components/physics/dynamics.h"
#include "components/basic/common.h"

namespace {

// Private implementation fragments included inside this translation unit to
// keep helper linkage local while making the default effects model navigable.
// They carry no include guard and are only valid expanded here, inside this
// anonymous namespace; no other translation unit may include them.
#include "models/weapons/detail/default_effects_geometry_detail.h"
#include "models/weapons/detail/default_effects_component_damage_detail.h"
#include "models/weapons/detail/default_effects_warhead_detail.h"
#include "models/weapons/detail/default_effects_state_detail.h"
#include "models/weapons/detail/default_effects_system_effect_detail.h"
#include "models/weapons/detail/default_effects_direct_hit_detail.h"
#include "models/weapons/detail/default_effects_spatial_projection_detail.h"
#include "models/weapons/detail/default_effects_result_detail.h"
#include "models/weapons/detail/default_effects_legacy_detail.h"
#include "models/weapons/detail/default_effects_domain_routing_detail.h"

// Dimensionless engineering fallback for the legacy damage scalar, not a
// calibrated mass/yield equivalence or probability of kill. Authored mechanism
// loads and vulnerability evidence remain in their existing domain-owned paths.
// Preserve the old floor/linear range through damage=117 (severity=0.65), then
// spend the remaining 0.35 headroom with a rational tail approaching 1. Its
// scale 63 = 180 * 0.35 matches the linear slope (1/180) at the join. Downstream
// per-hit/system/domain bounds still apply independently.
double resolve_default_effects_base_severity(double damage) {
    if (std::isnan(damage)) {
        return 0.15;
    }
    if (damage <= 117.0) {
        // Zero, negative and -infinity retain the legacy minimum-hit semantics.
        return std::max(damage / 180.0, 0.15);
    }
    // Divide before adding to avoid overflow for finite damage near DBL_MAX;
    // +infinity takes the bounded limiting value, 1.0.
    return 1.0 - 0.35 / (1.0 + (damage - 117.0) / 63.0);
}

class DefaultEffectsModel : public IEffectsModel {
  public:
    explicit DefaultEffectsModel(flecs::id_t ground_damage_component)
        : ground_damage_component_(ground_damage_component) {}

    EffectsResult on_proximity_hit(flecs::world world, flecs::entity missile_entity,
                                   const Missile &missile, flecs::entity target_entity) override {
        EffectsResult result;

        Score *score = nullptr;
        auto attacker = world.entity(missile.attacker_id);
        if (attacker.is_valid()) {
            score = attacker.get_mut<Score>();
        }

        const DefaultEffectsDomainTargetSelection domain_target =
            route_default_effects_target_domain(target_entity, ground_damage_component_);
        // Two distinct questions, and conflating them was a defect:
        //
        // - `structured_domain_target` asks whether the target carries a full
        //   geometric damage model, so the legacy one-shot HP path may not
        //   short-circuit it. That is true for every structured domain, air and
        //   ground alike.
        // - `structured_air_target` asks whether the AIR component and warhead
        //   machinery applies. The air warhead/spatial-projection profiles and
        //   the air consequence path must stay gated on an actual air target;
        //   handing a ground target the air warhead machinery changes component
        //   failure sampling for non-air damage events.
        const bool structured_domain_target = domain_target.structured_damage_target;
        const bool structured_air_target = domain_target.is_air_target;

        Health *hp = target_entity.get_mut<Health>();
        if (hp && !structured_domain_target &&
            apply_legacy_health_damage(target_entity, missile, score, *hp)) {
            return result;
        }

        // --- 2. Geometric Damage Logic (New) ---
        const HitboxConfig *hitboxes = resolve_hitbox_config(target_entity);
        SystemHealth *sys_health = target_entity.get_mut<SystemHealth>();
        PlatformDamageState *platform_damage = target_entity.get_mut<PlatformDamageState>();
        AircraftDamageState *aircraft_damage = domain_target.aircraft_damage;
        ComponentDamageState *component_damage = target_entity.get_mut<ComponentDamageState>();
        const AircraftVulnerabilityProfile *aircraft_vulnerability =
            domain_target.aircraft_vulnerability;
        const Transform *t_tgt = target_entity.get<Transform>();
        const Transform *t_msl = missile_entity.get<Transform>();

        if (hitboxes && sys_health && t_tgt && t_msl) {
            // Transform Missile Pos to Target Body Frame
            Vec3 local_imp = world_to_body(*t_tgt, t_msl->x, t_msl->y, t_msl->z);
            const double closure_mps = resolve_closure_mps(missile_entity, target_entity);
            const Vec3 missile_axis_body =
                missile_velocity_axis_in_target_body(missile_entity, *t_tgt);
            const WarheadOrientationFrame warhead_orientation_frame =
                warhead_orientation_frame_in_target_body(*t_msl, *t_tgt);

            DefaultEffectsScratch scratch{missile.rng_state};
            const double severity = resolve_default_effects_base_severity(missile.damage);
            const WarheadEffectProfile warhead_effects =
                structured_air_target ? make_warhead_effect_profile(missile.warhead_profile())
                                      : WarheadEffectProfile{};
            const WarheadSpatialProjectionProfile warhead_projection =
                structured_air_target
                    ? make_warhead_spatial_projection_profile(missile.warhead_profile())
                    : WarheadSpatialProjectionProfile{};
            const double base_system_severity =
                structured_air_target
                    ? std::clamp(severity * warhead_effects.system_damage_scale, 0.05, 0.95)
                    : severity;
            DefaultEffectsSystemSeverityContext system_severity_context{
                .structured_air_target = structured_air_target,
                .missile = missile,
                .aircraft_vulnerability = aircraft_vulnerability,
                .local_imp = local_imp,
                .closure_mps = closure_mps,
                .base_system_severity = base_system_severity,
            };
            DefaultEffectsSystemSeverityResolver resolve_system_severity{system_severity_context};
            DefaultEffectsSystemEffectContext system_effect_context{
                .scratch = scratch,
                .target_entity = target_entity,
                .structured_air_target = structured_air_target,
                .missile = missile,
                .aircraft_vulnerability = aircraft_vulnerability,
                .component_damage = component_damage,
                .aircraft_damage = aircraft_damage,
                .platform_damage = platform_damage,
                .sys_health = *sys_health,
                .local_imp = local_imp,
                .closure_mps = closure_mps,
                .severity = severity,
            };
            DefaultEffectsSystemEffectApplicator apply_system_effect{system_effect_context};
            const auto populate_result = [&]() {
                populate_default_effects_result(result, scratch, warhead_orientation_frame.forward);
            };
            apply_default_effects_direct_hitboxes(scratch, *hitboxes, structured_air_target,
                                                  missile, local_imp, warhead_orientation_frame,
                                                  missile_axis_body, closure_mps, sys_health,
                                                  resolve_system_severity, apply_system_effect);
            apply_default_effects_spatial_projection(
                scratch, *hitboxes, structured_air_target, missile, warhead_projection, local_imp,
                missile_axis_body, warhead_orientation_frame, closure_mps, sys_health,
                resolve_system_severity, apply_system_effect);
            if (component_damage && !component_damage->subsystem_aggregates.valid) {
                recompute_component_damage_aggregates(*component_damage);
            }
            if (resolve_default_effects_domain_platform_consequences(
                    domain_target, scratch, target_entity, missile, hitboxes, local_imp,
                    closure_mps, severity, warhead_effects, platform_damage,
                    domain_target.ground_damage, component_damage, hp)) {
                populate_result();
                return result;
            }
            if (!scratch.structure_hit) {
                spdlog::info("PROXIMITY HIT BUT NO STRUCTURAL IMPACT (Near Miss or Gap)");
            }
            populate_result();
        }
        // --- 3. Fallback to Randomized Effects (Legacy) ---
        else {
            apply_legacy_randomized_fallback_effects(missile_entity, target_entity, missile, hp);
        }

        return result;
    }

  private:
    // Resolved once per world by the composition path and passed down. This model holds it
    // only so the route can address the component the spawn path wrote; it does not resolve
    // component identity itself.
    flecs::id_t ground_damage_component_ = 0;
};

} // namespace

std::unique_ptr<IEffectsModel> make_default_effects_model(flecs::id_t ground_damage_component) {
    return std::make_unique<DefaultEffectsModel>(ground_damage_component);
}
