#pragma once

#include <cmath>

namespace runtime::cuda_resident::detail {

// Private resident arithmetic, independently checked against CPU FlightControl.
#if defined(__CUDACC__)
__host__ __device__
#endif
    inline double resident_signed_aoa_pitch_limit(double alpha, double q_cmd) {
    const double magnitude = std::abs(alpha);
    if (magnitude > 10.0 && alpha * q_cmd > 0.0) {
        const double t = (magnitude - 10.0) / 8.0;
        q_cmd *= 1.0 - (t < 1.0 ? t : 1.0);
    }
    if (magnitude > 18.0) {
        if (alpha > 0.0 && q_cmd > -0.15) q_cmd = -0.15;
        if (alpha < 0.0 && q_cmd < 0.15) q_cmd = 0.15;
    }
    return q_cmd;
}

} // namespace runtime::cuda_resident::detail
