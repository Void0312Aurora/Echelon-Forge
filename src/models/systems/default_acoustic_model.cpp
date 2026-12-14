#include "core/interfaces/acoustic_model.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <memory>
#include <mutex>
#include <numbers>
#include <unordered_map>

#include "components/domains/naval/platform/ship_platform.h"
#include "components/domains/naval/platform/submarine_platform.h"
#include "components/systems/ew.h"
#include "core/interfaces/environment_model.h"
#include "core/interfaces/stochastic_draw.h"

namespace {

double wrap_angle_deg(double angle) {
    while (angle > 180.0)
        angle -= 360.0;
    while (angle < -180.0)
        angle += 360.0;
    return angle;
}

double nav_bearing_rel_deg(const Transform &owner, const Transform &target) {
    const double dx = target.x - owner.x;
    const double dy = target.y - owner.y;
    const double bearing_math_deg = std::atan2(dy, dx) * 180.0 / std::numbers::pi_v<double>;
    const double bearing_nav_deg = Math::normalize_heading_deg(90.0 - bearing_math_deg);
    return wrap_angle_deg(bearing_nav_deg - owner.heading);
}

double rand_normal(double u1, double u2) {
    const double safe_u1 = std::max(1.0e-12, u1);
    return std::sqrt(-2.0 * std::log(safe_u1)) * std::cos(2.0 * std::numbers::pi_v<double> * u2);
}

double platform_self_noise_bias_db(const flecs::entity &entity, double speed_mps) {
    if (const SubmarinePlatform *sub = entity.get<SubmarinePlatform>()) {
        return std::max(0.0, speed_mps - std::max(0.0, sub->quiet_speed_mps)) *
               std::max(0.0, sub->self_noise_per_speed_db);
    }
    if (const ShipPlatform *ship = entity.get<ShipPlatform>()) {
        const double econ = ship->economical_speed_mps > 0.0 ? ship->economical_speed_mps : 5.0;
        return std::max(0.0, speed_mps - econ) * 0.8;
    }
    return std::max(0.0, speed_mps - 5.0) * 0.6;
}

double target_source_level_db(const flecs::entity &target, double speed_mps) {
    // This bounded MVP fallback belongs to the emitting platform, not the observing receiver.
    // A future admitted AcousticSignature component can replace these platform defaults without
    // changing the receiver contract.  Keeping the fallback here makes the ownership explicit
    // and prevents a receiver-only sonar edit from rewriting a target's emission.
    // Engineering proxy passive_target_source_proxy.v1. These values are not
    // calibrated frequency-dependent signatures or a deployment baseline.
    constexpr double kFallbackReferenceDb = 118.0;
    constexpr double kFallbackSpeedFactorDbPerMps = 1.6;
    double source_level =
        kFallbackReferenceDb + std::max(0.0, speed_mps) * kFallbackSpeedFactorDbPerMps;
    if (const SubmarinePlatform *sub = target.get<SubmarinePlatform>()) {
        source_level += sub->acoustic_stealth_bias_db + 10.0;
    } else if (target.get<ShipPlatform>() != nullptr) {
        source_level += 16.0;
    }
    return source_level;
}

double transmission_loss_db(double range_m, const Sonar &sonar, double cross_layer_loss_db = 0.0) {
    const double safe_range = std::max(1.0, range_m);
    const double spreading_db = 20.0 * std::log10(safe_range);
    const double absorption_db =
        std::max(0.0, sonar.transmission_loss_alpha_db_per_km) * (safe_range / 1000.0);
    return spreading_db + absorption_db + std::max(0.0, cross_layer_loss_db);
}

double thermocline_cross_layer_loss_db(const IEnvironmentModel::MaritimeState &maritime,
                                       const Transform &owner_transform,
                                       const Transform &target_transform, const Sonar &sonar) {
    if (maritime.thermocline_configured && std::isfinite(maritime.sonic_layer_depth_m) &&
        maritime.sonic_layer_depth_m > 0.0) {
        const double owner_depth_m = std::max(0.0, -owner_transform.z);
        const double target_depth_m = std::max(0.0, -target_transform.z);
        const bool crosses_layer = (owner_depth_m < maritime.sonic_layer_depth_m &&
                                    target_depth_m > maritime.sonic_layer_depth_m) ||
                                   (owner_depth_m > maritime.sonic_layer_depth_m &&
                                    target_depth_m < maritime.sonic_layer_depth_m);
        if (!crosses_layer) {
            return 0.0;
        }
        if (std::isfinite(maritime.thermocline_loss_db) && maritime.thermocline_loss_db > 0.0) {
            return maritime.thermocline_loss_db;
        }
        return std::max(0.0, sonar.layer_break_penalty_db);
    }
    const double dz = target_transform.z - owner_transform.z;
    return std::abs(dz) > 45.0 ? std::max(0.0, sonar.layer_break_penalty_db) : 0.0;
}

// Model-owned cached target query keyed by ecs_world_t* with ecs_atfini
// cleanup so no extra Flecs component id is allocated and no dangling handle
// survives kernel reset or teardown (#399).
struct AcousticQueryCacheState {
    std::mutex mutex;
    std::unordered_map<const ecs_world_t *, flecs::query<const KeyEntity, const Transform>> queries;
};

void evict_acoustic_query_cache_on_world_fini(ecs_world_t *world, void *ctx) {
    std::unique_ptr<std::weak_ptr<AcousticQueryCacheState>> weak_owner(
        static_cast<std::weak_ptr<AcousticQueryCacheState> *>(ctx));
    if (auto state = weak_owner->lock()) {
        std::lock_guard<std::mutex> lock(state->mutex);
        state->queries.erase(world);
    }
}

IEnvironmentModel::MaritimeState maritime_state_for(const EnvironmentModelRef *env_ref,
                                                    const flecs::entity &owner) {
    IEnvironmentModel::MaritimeState env_state{};
    if (env_ref && env_ref->model) {
        env_state = env_ref->model->get_maritime_state();
    }

    // Sea-state and thermocline flags are orthogonal:
    // - configured=true overrides sea_state / wave_heading_deg / wave_period_s;
    //   otherwise ShipPlatform defaults apply.
    // - thermocline_configured=true applies explicit sonic_layer_depth_m / thermocline_loss_db
    //   even when sea-state remains on platform defaults.
    IEnvironmentModel::MaritimeState merged{};
    if (env_state.configured) {
        merged.configured = true;
        merged.sea_state = env_state.sea_state;
        merged.wave_heading_deg = env_state.wave_heading_deg;
        merged.wave_period_s = env_state.wave_period_s;
    } else if (const ShipPlatform *ship = owner.get<ShipPlatform>()) {
        merged.configured = true;
        merged.sea_state = std::max(0.0, ship->sea_state);
        merged.wave_heading_deg = ship->wave_heading_deg;
        merged.wave_period_s = std::max(2.0, ship->wave_period_s);
    }

    if (env_state.thermocline_configured) {
        merged.thermocline_configured = true;
        merged.sonic_layer_depth_m = env_state.sonic_layer_depth_m;
        merged.thermocline_loss_db = env_state.thermocline_loss_db;
    }
    return merged;
}

double maritime_ambient_noise_bias_db(const IEnvironmentModel::MaritimeState &state,
                                      const Sonar &sonar) {
    if (!state.configured || state.sea_state <= 0.0) {
        return 0.0;
    }

    // Engineering calibration: rougher seas raise broadband ambient noise and
    // make passive contacts less stable without implying authoritative sonar data.
    const double wave_period_factor =
        std::clamp(8.0 / std::max(4.0, state.wave_period_s), 0.75, 1.35);
    const double sea_state_factor = std::min(4.5, state.sea_state * 0.9);
    const double sonar_sensitivity = sonar.passive_only ? 1.0 : 0.75;
    return sea_state_factor * wave_period_factor * sonar_sensitivity;
}

class DefaultAcousticModel : public IAcousticModel {
  public:
    AcousticScanStatus scan(flecs::world world, flecs::entity owner,
                            const Transform &owner_transform, const Sonar &sonar,
                            ContactList &out_contacts, double current_time) override {
        // The passive model has no active-ping propagation, echo return, or
        // active-mode detection threshold.  Fail closed until an active model
        // is admitted instead of silently treating an Active sonar as passive.
        if (sonar.mode != static_cast<int>(SonarMode::Passive)) {
            return AcousticScanStatus::UnsupportedMode;
        }
        const Alliance *owner_alliance = owner.get<Alliance>();
        const Velocity *owner_velocity = owner.get<Velocity>();
        const EnvironmentModelRef *env_ref = world.get<EnvironmentModelRef>();
        const double own_speed_mps = owner_velocity
                                         ? std::sqrt(owner_velocity->vx * owner_velocity->vx +
                                                     owner_velocity->vy * owner_velocity->vy +
                                                     owner_velocity->vz * owner_velocity->vz)
                                         : 0.0;
        const auto maritime_state = maritime_state_for(env_ref, owner);
        const double maritime_noise_bias_db = maritime_ambient_noise_bias_db(maritime_state, sonar);

        auto process_target = [&](flecs::entity target, const KeyEntity &key,
                                  const Transform &target_transform) {
            if (target == owner) return;
            if (key.type != UnitType::Ship && key.type != UnitType::Submarine) return;
            if (owner_alliance) {
                if (const Alliance *target_alliance = target.get<Alliance>()) {
                    if (target_alliance->side == owner_alliance->side) return;
                }
            }

            const double dx = target_transform.x - owner_transform.x;
            const double dy = target_transform.y - owner_transform.y;
            const double dz = target_transform.z - owner_transform.z;
            const double range_m = std::sqrt(dx * dx + dy * dy + dz * dz);
            if (range_m <= 1.0 || range_m > sonar.max_range_m) return;

            const double rel_bearing_deg = nav_bearing_rel_deg(owner_transform, target_transform);
            const double aft_abs = std::abs(std::abs(rel_bearing_deg) - 180.0);
            if (aft_abs < std::max(0.0, sonar.baffle_exclusion_deg)) {
                return;
            }

            const Velocity *target_velocity = target.get<Velocity>();
            const double target_speed_mps =
                target_velocity ? std::sqrt(target_velocity->vx * target_velocity->vx +
                                            target_velocity->vy * target_velocity->vy +
                                            target_velocity->vz * target_velocity->vz)
                                : 0.0;

            const double cross_layer_loss_db = thermocline_cross_layer_loss_db(
                maritime_state, owner_transform, target_transform, sonar);
            double snr_db = target_source_level_db(target, target_speed_mps);
            snr_db -= transmission_loss_db(range_m, sonar, cross_layer_loss_db);
            snr_db += sonar.directivity_gain_db;
            snr_db -= ((sonar.ambient_noise_db + maritime_noise_bias_db) - 50.0);
            snr_db -= platform_self_noise_bias_db(owner, own_speed_mps);

            const double margin_db = snr_db - sonar.detection_threshold_db;
            if (margin_db < 0.0) return;
            const double pd = std::clamp(0.55 + margin_db / 18.0, 0.0, 1.0);
            const uint64_t seed =
                stochastic_draw::draw_seed(world, stochastic_draw::DrawSite::acoustic_detection,
                                           current_time, {owner, target});
            if (stochastic_draw::uniform01(seed) > pd) return;

            double noisy_bearing = rel_bearing_deg;
            if (sonar.bearing_noise_std_deg > 0.0) {
                noisy_bearing +=
                    rand_normal(stochastic_draw::uniform01(stochastic_draw::lane(seed, 1)),
                                stochastic_draw::uniform01(stochastic_draw::lane(seed, 2))) *
                    sonar.bearing_noise_std_deg;
            }
            double noisy_range = range_m;
            if (!sonar.bearing_only && sonar.range_noise_std_m > 0.0) {
                noisy_range +=
                    rand_normal(stochastic_draw::uniform01(stochastic_draw::lane(seed, 3)),
                                stochastic_draw::uniform01(stochastic_draw::lane(seed, 4))) *
                    sonar.range_noise_std_m;
                noisy_range = std::max(1.0, noisy_range);
            }

            double closing_speed = 0.0;
            if (owner_velocity && target_velocity && range_m > 1.0) {
                const double rx = dx / range_m;
                const double ry = dy / range_m;
                const double rz = dz / range_m;
                closing_speed = -((target_velocity->vx - owner_velocity->vx) * rx +
                                  (target_velocity->vy - owner_velocity->vy) * ry +
                                  (target_velocity->vz - owner_velocity->vz) * rz);
            }

            const double horiz_m = std::sqrt(std::max(0.0, dx * dx + dy * dy));
            const double elevation_deg =
                horiz_m > 1.0e-6 ? std::atan2(dz, horiz_m) * 180.0 / std::numbers::pi_v<double>
                                 : 0.0;

            Detection detection{};
            detection.target_id = target.id();
            detection.range = sonar.bearing_only ? 0.0 : noisy_range;
            detection.bearing = wrap_angle_deg(noisy_bearing);
            detection.elevation = elevation_deg;
            detection.closing_speed = closing_speed;
            detection.signal_strength = std::max(0.0, margin_db);
            detection.snr_db = snr_db;
            detection.detection_prob_used = pd;
            detection.measured_vr = closing_speed;
            detection.sensor_type = static_cast<int>(SensorType::Sonar);
            detection.local_sensor_hit = true;
            detection.timestamp = current_time;
            out_contacts.contacts.push_back(detection);
        };

        const ecs_world_t *world_key = world.c_ptr();
        if (!world.is_deferred() && world_key != nullptr) {
            std::lock_guard<std::mutex> lock(query_cache_->mutex);
            auto it = query_cache_->queries.find(world_key);
            if (it == query_cache_->queries.end()) {
                auto [inserted, did_insert] = query_cache_->queries.emplace(
                    world_key, world.query<const KeyEntity, const Transform>());
                if (did_insert) {
                    ecs_atfini(world.c_ptr(), &evict_acoustic_query_cache_on_world_fini,
                               new std::weak_ptr<AcousticQueryCacheState>(query_cache_));
                }
                it = inserted;
            }
            it->second.each(process_target);
        } else {
            auto fallback_query = world.query<const KeyEntity, const Transform>();
            fallback_query.each(process_target);
        }
        return AcousticScanStatus::Completed;
    }

  private:
    std::shared_ptr<AcousticQueryCacheState> query_cache_ =
        std::make_shared<AcousticQueryCacheState>();
};

} // namespace

std::unique_ptr<IAcousticModel> make_default_acoustic_model() {
    return std::make_unique<DefaultAcousticModel>();
}
