#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <flecs.h>
#include <numbers>
#include <vector>

#include "components/basic/common.h"
#include "components/systems/ew.h"
#include "core/interfaces/environment_model.h"

namespace comm_link_quality {

struct ActiveCommJammer {
    std::uint64_t entity_id = 0;
    Transform transform{};
    double effective_power_watts = 0.0;
    double effective_angle = 0.0;
    bool has_side = false;
    Side side = Side::Unknown;
};

inline bool jammer_illuminates_point(const ActiveCommJammer &jammer,
                                     const Transform &receiver_t) noexcept {
    if (!std::isfinite(jammer.effective_angle) || jammer.effective_angle <= 0.0) {
        return true;
    }
    const double dx = receiver_t.x - jammer.transform.x;
    const double dy = receiver_t.y - jammer.transform.y;
    const double bearing_math_deg = std::atan2(dy, dx) * 180.0 / std::numbers::pi_v<double>;
    double bearing_nav_deg = 90.0 - bearing_math_deg;
    while (bearing_nav_deg < 0.0)
        bearing_nav_deg += 360.0;
    while (bearing_nav_deg >= 360.0)
        bearing_nav_deg -= 360.0;
    double rel = bearing_nav_deg - jammer.transform.heading;
    while (rel > 180.0)
        rel -= 360.0;
    while (rel < -180.0)
        rel += 360.0;
    return std::abs(rel) <= std::clamp(jammer.effective_angle, 0.0, 360.0) * 0.5;
}

inline std::vector<ActiveCommJammer> collect_active_comm_jammers(flecs::world world,
                                                                 double current_time) {
    std::vector<ActiveCommJammer> out;
    auto q = world.query<const Jammer, const Transform>();
    q.each([&](flecs::entity e, const Jammer &jammer, const Transform &t) {
        if (!jammer_transmitting_at(jammer, current_time)) {
            return;
        }
        if (jammer.type != JammingType::NoiseBarrage && jammer.type != JammingType::NoiseSpot) {
            return;
        }
        const Alliance *alliance = e.get<Alliance>();
        ActiveCommJammer entry{};
        entry.entity_id = e.id();
        entry.transform = t;
        entry.effective_power_watts = jammer_effective_power_watts(jammer);
        entry.effective_angle = jammer.effective_angle;
        entry.has_side = alliance != nullptr;
        entry.side = alliance ? alliance->side : Side::Unknown;
        out.push_back(entry);
    });
    std::sort(out.begin(), out.end(), [](const ActiveCommJammer &a, const ActiveCommJammer &b) {
        return a.entity_id < b.entity_id;
    });
    return out;
}

inline double compute_link_sinr_db(const Transform &sender_t, const Transform &receiver_t,
                                   const Alliance *receiver_alliance, double tx_power_watts,
                                   double noise_floor_watts,
                                   const std::vector<ActiveCommJammer> &jammers,
                                   IEnvironmentModel *env) noexcept {
    constexpr double kFourPi = 4.0 * std::numbers::pi_v<double>;
    const double sdx = sender_t.x - receiver_t.x;
    const double sdy = sender_t.y - receiver_t.y;
    const double sdz = sender_t.z - receiver_t.z;
    const double link_dist_sq = std::max(1.0, sdx * sdx + sdy * sdy + sdz * sdz);
    const double signal_w = std::max(1.0e-12, tx_power_watts) / (kFourPi * link_dist_sq);

    double interference_w = 0.0;
    for (const auto &jammer : jammers) {
        if (receiver_alliance && jammer.has_side && jammer.side == receiver_alliance->side) {
            continue;
        }
        if (!jammer_illuminates_point(jammer, receiver_t)) {
            continue;
        }
        if (env != nullptr &&
            !env->check_line_of_sight(jammer.transform.x, jammer.transform.y, jammer.transform.z,
                                      receiver_t.x, receiver_t.y, receiver_t.z)) {
            continue;
        }
        const double jdx = jammer.transform.x - receiver_t.x;
        const double jdy = jammer.transform.y - receiver_t.y;
        const double jdz = jammer.transform.z - receiver_t.z;
        const double j_dist_sq = std::max(1.0, jdx * jdx + jdy * jdy + jdz * jdz);
        interference_w += jammer.effective_power_watts / (kFourPi * j_dist_sq);
    }

    const double denom = std::max(1.0e-18, std::max(0.0, noise_floor_watts) + interference_w);
    return 10.0 * std::log10(signal_w / denom);
}

inline bool link_passes_los_and_sinr(const Transform &sender_t, const Transform &receiver_t,
                                     const Alliance *receiver_alliance, bool check_terrain_los,
                                     bool check_jamming_sinr, double tx_power_watts,
                                     double sinr_threshold_db, double noise_floor_watts,
                                     const std::vector<ActiveCommJammer> &jammers,
                                     IEnvironmentModel *env) noexcept {
    if (check_terrain_los && env != nullptr) {
        if (!env->check_line_of_sight(sender_t.x, sender_t.y, sender_t.z, receiver_t.x,
                                      receiver_t.y, receiver_t.z)) {
            return false;
        }
    }
    if (check_jamming_sinr) {
        const double sinr_db =
            compute_link_sinr_db(sender_t, receiver_t, receiver_alliance, tx_power_watts,
                                 noise_floor_watts, jammers, env);
        if (sinr_db < sinr_threshold_db) {
            return false;
        }
    }
    return true;
}

} // namespace comm_link_quality
