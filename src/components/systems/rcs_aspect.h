#pragma once

#include <algorithm>
#include <cmath>
#include <numbers>

#include "components/basic/common.h"
#include "components/systems/ew.h"

namespace rcs_aspect {

inline double wrap_angle_360(double angle_deg) noexcept {
    while (angle_deg < 0.0) {
        angle_deg += 360.0;
    }
    while (angle_deg >= 360.0) {
        angle_deg -= 360.0;
    }
    return angle_deg;
}

inline double normalize_angle_180(double angle_deg) noexcept {
    while (angle_deg > 180.0) {
        angle_deg -= 360.0;
    }
    while (angle_deg < -180.0) {
        angle_deg += 360.0;
    }
    return angle_deg;
}

// Unified geometric RCS helper shared by sensor detection and proximity-fuze
// evaluation (#388). Smooth cosine azimuth interpolation anchors exactly at
// 0 deg (frontal), 90 deg (side), and 180 deg (rear) while eliminating 45/135
// deg step discontinuities, and smoothly blends elevation toward dorsal/ventral
// aspect when observer and target differ in altitude.
inline double compute_aspect_rcs_m2(const RCSProfile *rcs, const Transform &target_transform,
                                    const Transform &observer_transform) noexcept {
    constexpr double kDefaultRcsM2 = 5.0;
    constexpr double kMinRcsM2 = 1.0e-6;
    if (!rcs) {
        return kDefaultRcsM2;
    }

    const double dx = observer_transform.x - target_transform.x;
    const double dy = observer_transform.y - target_transform.y;
    const double dz = observer_transform.z - target_transform.z;
    const double horiz_dist = std::hypot(dx, dy);

    double aspect_abs = 0.0;
    if (horiz_dist > 1.0e-9) {
        const double los_math_deg = std::atan2(dy, dx) * 180.0 / std::numbers::pi_v<double>;
        const double los_nav_deg = wrap_angle_360(90.0 - los_math_deg);
        aspect_abs = std::abs(normalize_angle_180(los_nav_deg - target_transform.heading));
    }

    const double frontal = std::max(kMinRcsM2, rcs->frontal_rcs);
    const double side = std::max(kMinRcsM2, rcs->side_rcs);
    const double rear = std::max(kMinRcsM2, rcs->rear_rcs);

    if (rcs->use_legacy_step_bands) {
        if (aspect_abs <= 45.0) {
            return frontal;
        }
        if (aspect_abs >= 135.0) {
            return rear;
        }
        return side;
    }

    double az_rcs = side;
    if (aspect_abs <= 90.0) {
        const double w = 0.5 * (1.0 - std::cos(std::numbers::pi_v<double> * (aspect_abs / 90.0)));
        az_rcs = frontal * (1.0 - w) + side * w;
    } else {
        const double w =
            0.5 * (1.0 - std::cos(std::numbers::pi_v<double> * ((aspect_abs - 90.0) / 90.0)));
        az_rcs = side * (1.0 - w) + rear * w;
    }

    const double dist = std::hypot(horiz_dist, dz);
    if (dist <= 1.0e-9) {
        return std::max(kMinRcsM2, az_rcs);
    }
    const double sin_elev = std::clamp(std::abs(dz) / dist, 0.0, 1.0);
    const double elev_weight = sin_elev * sin_elev;
    if (elev_weight <= 1.0e-12) {
        return std::max(kMinRcsM2, az_rcs);
    }

    const double authored_pole = dz >= 0.0 ? rcs->dorsal_rcs : rcs->ventral_rcs;
    const double pole_rcs = (std::isfinite(authored_pole) && authored_pole > 0.0)
                                ? authored_pole
                                : std::max(side, 0.5 * (frontal + rear));
    const double blended = az_rcs * (1.0 - elev_weight) + pole_rcs * elev_weight;
    return std::max(kMinRcsM2, blended);
}

} // namespace rcs_aspect
