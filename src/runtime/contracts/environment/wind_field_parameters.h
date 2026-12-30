#pragma once

#include <cmath>

namespace runtime::environment {

// Existing world-frame m/s wind: NAV-from direction and linear altitude shear.
// A leaf value, with no engine owner/readout/writer dependency.
struct WindFieldParameters {
    double speed_mps = 0.0;
    double direction_from_deg = 0.0;
    double shear_mps_per_km = 0.0;
    [[nodiscard]] bool finite() const noexcept {
        return std::isfinite(speed_mps) && std::isfinite(direction_from_deg) &&
               std::isfinite(shear_mps_per_km);
    }
};

} // namespace runtime::environment
