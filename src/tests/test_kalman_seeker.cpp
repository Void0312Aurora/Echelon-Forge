#include "models/weapons/kalman_seeker.h"

#include <doctest/doctest.h>

#include <algorithm>
#include <cmath>
#include <limits>
#include <ostream>
#include <string_view>

namespace {

constexpr double kPi = 3.14159265358979323846;

struct Vec3 {
    double x;
    double y;
    double z;
};

double distance(Vec3 a, Vec3 b) {
    const double dx = a.x - b.x;
    const double dy = a.y - b.y;
    const double dz = a.z - b.z;
    return std::sqrt(dx * dx + dy * dy + dz * dz);
}

Vec3 truth_state(std::string_view scenario, double t) {
    if (scenario == "weaving_target") {
        const double amp_m = 450.0;
        const double freq_hz = 0.22;
        return {8500.0 - 210.0 * t, 700.0 + amp_m * std::sin(2.0 * kPi * freq_hz * t), 120.0};
    }
    return {8000.0 - 220.0 * t, 900.0 + 18.0 * t, 120.0};
}

bool has_observation(std::string_view scenario, double t) {
    return scenario != "dropout_reacquire" || !(t >= 4.0 && t < 6.0);
}

void truth_to_measurement(Vec3 truth, double &bearing_rad, double &elevation_rad, double &range_m) {
    const double world[3] = {truth.x, truth.y, truth.z};
    const double missile_world[3] = {0.0, 0.0, 0.0};
    missile_seeker::world_to_body_rel(world, missile_world, 0.0, bearing_rad, elevation_rad,
                                      range_m);
}

Vec3 ekf_position(const missile_seeker::SeekerEkfState &ekf) {
    return {ekf.x[0], ekf.x[1], ekf.x[2]};
}

double covariance_block_trace(const missile_seeker::SeekerEkfState &ekf, int start_index) {
    return ekf.P[(start_index + 0) * 9 + start_index + 0] +
           ekf.P[(start_index + 1) * 9 + start_index + 1] +
           ekf.P[(start_index + 2) * 9 + start_index + 2];
}

struct ScenarioResult {
    double final_error_m = 0.0;
    double max_error_m = 0.0;
    double rmse_m = 0.0;
    double min_cov_trace = 0.0;
    double initial_position_cov_trace = 0.0;
    double final_position_cov_trace = 0.0;
    double max_position_cov_trace = 0.0;
    double final_velocity_cov_trace = 0.0;
    double final_accel_cov_trace = 0.0;
    double max_estimate_step_m = 0.0;
    double max_error_step_m = 0.0;
};

ScenarioResult run_observation_scenario(std::string_view scenario, double tau_s = 15.0) {
    constexpr double dt = 1.0 / 60.0;
    constexpr double duration_s = 12.0;
    constexpr int steps = static_cast<int>(duration_s / dt);

    const double missile_world[3] = {0.0, 0.0, 0.0};
    missile_seeker::SeekerEkfState ekf;
    missile_seeker::SeekerEkfParams params;
    params.maneuver_tau_s = tau_s;

    ScenarioResult result;
    result.min_cov_trace = std::numeric_limits<double>::infinity();
    double sum_sq_error_m2 = 0.0;
    int sample_count = 0;
    Vec3 previous_estimate{};
    double previous_error_m = 0.0;
    bool has_previous_estimate = false;

    for (int i = 0; i <= steps; ++i) {
        const double t = i * dt;
        const Vec3 truth = truth_state(scenario, t);

        if (has_observation(scenario, t)) {
            double bearing_rad = 0.0;
            double elevation_rad = 0.0;
            double range_m = 0.0;
            truth_to_measurement(truth, bearing_rad, elevation_rad, range_m);

            if (!ekf.initialized) {
                missile_seeker::ekf_init(ekf, params, bearing_rad, elevation_rad, range_m,
                                         missile_world, 0.0, t);
            } else {
                missile_seeker::ekf_predict(ekf, params, t - ekf.last_predict_time_s);
                missile_seeker::ekf_update(ekf, params, bearing_rad, elevation_rad, range_m,
                                           missile_world, 0.0);
            }
        } else if (ekf.initialized) {
            missile_seeker::ekf_predict(ekf, params, dt);
        }

        REQUIRE(ekf.initialized);
        const double cov_trace = missile_seeker::ekf_covariance_trace(ekf);
        REQUIRE(std::isfinite(cov_trace));
        CHECK(cov_trace >= -1.0e-6);
        result.min_cov_trace = std::min(result.min_cov_trace, cov_trace);

        const double position_cov_trace = covariance_block_trace(ekf, 0);
        const double velocity_cov_trace = covariance_block_trace(ekf, 3);
        const double accel_cov_trace = covariance_block_trace(ekf, 6);
        if (sample_count == 0) {
            result.initial_position_cov_trace = position_cov_trace;
        }
        result.final_position_cov_trace = position_cov_trace;
        result.max_position_cov_trace = std::max(result.max_position_cov_trace, position_cov_trace);
        result.final_velocity_cov_trace = velocity_cov_trace;
        result.final_accel_cov_trace = accel_cov_trace;

        const double err_m = distance(ekf_position(ekf), truth);
        REQUIRE(std::isfinite(err_m));
        result.max_error_m = std::max(result.max_error_m, err_m);
        result.final_error_m = err_m;
        sum_sq_error_m2 += err_m * err_m;

        const Vec3 estimate = ekf_position(ekf);
        if (has_previous_estimate) {
            result.max_estimate_step_m =
                std::max(result.max_estimate_step_m, distance(estimate, previous_estimate));
            result.max_error_step_m =
                std::max(result.max_error_step_m, std::abs(err_m - previous_error_m));
        }
        previous_estimate = estimate;
        previous_error_m = err_m;
        has_previous_estimate = true;
        ++sample_count;
    }

    result.rmse_m = std::sqrt(sum_sq_error_m2 / std::max(1, sample_count));
    return result;
}

// Compare relative to each entry, even when tiny dt makes Qpp far below an
// absolute epsilon. The zero case is checked separately.
void check_relative(double actual, double expected, double tolerance = 2.0e-11) {
    CHECK(std::isfinite(actual));
    if (expected == 0.0) {
        CHECK(actual == 0.0);
    } else {
        CHECK(std::abs((actual - expected) / expected) < tolerance);
    }
}

// Extract the linear transition through the actual predict path so these
// tests also run unchanged against the original header as a runtime red control.
void transition_matrix(double dt, double tau, double f[81]) {
    missile_seeker::SeekerEkfParams params;
    params.maneuver_tau_s = tau;
    params.process_noise_sigma_a = 0.0;
    for (int c = 0; c < 9; ++c) {
        missile_seeker::SeekerEkfState basis;
        basis.initialized = true;
        basis.x[c] = 1.0;
        missile_seeker::ekf_predict(basis, params, dt);
        for (int r = 0; r < 9; ++r)
            f[r * 9 + c] = basis.x[r];
    }
}

void multiply9(const double a[81], const double b[81], double product[81]) {
    for (int r = 0; r < 9; ++r) {
        for (int c = 0; c < 9; ++c) {
            product[r * 9 + c] = 0.0;
            for (int k = 0; k < 9; ++k)
                product[r * 9 + c] += a[r * 9 + k] * b[k * 9 + c];
        }
    }
}

void check_covariance_psd(const double covariance[81]) {
    for (int r = 0; r < 9; ++r) {
        for (int c = 0; c < 9; ++c) {
            CHECK(std::isfinite(covariance[r * 9 + c]));
            CHECK(covariance[r * 9 + c] == doctest::Approx(covariance[c * 9 + r]).epsilon(2.0e-12));
        }
    }
    // Normalize units before Cholesky: p/v/a variances differ by many orders
    // at extreme dt/tau. All pivots, including the full determinant, matter.
    double lower[81] = {};
    for (int r = 0; r < 9; ++r) {
        REQUIRE(covariance[r * 9 + r] > 0.0);
        for (int c = 0; c <= r; ++c) {
            double value = covariance[r * 9 + c] / std::sqrt(covariance[r * 9 + r]) /
                           std::sqrt(covariance[c * 9 + c]);
            for (int k = 0; k < c; ++k)
                value -= lower[r * 9 + k] * lower[c * 9 + k];
            if (r == c) {
                REQUIRE(value > 0.0);
                lower[r * 9 + c] = std::sqrt(value);
            } else {
                lower[r * 9 + c] = value / lower[c * 9 + c];
            }
        }
    }
}

// Independent numerical integration of Q = (2 sigma²/tau) integral gg' ds,
// g(s) = [tau(s-tau(1-e^-s/tau)), tau(1-e^-s/tau), e^-s/tau].
// Composite Simpson is used only as a test oracle at well-conditioned ratios.
void integrated_singer_covariance(double dt, double tau, double sigma, double covariance[9]) {
    std::fill_n(covariance, 9, 0.0);
    constexpr int intervals = 4096;
    const long double step = static_cast<long double>(dt) / intervals;
    long double integral[9] = {};
    for (int i = 0; i <= intervals; ++i) {
        const long double s = i * step;
        const long double u = -std::expm1(-s / tau);
        const long double g[3] = {tau * (s - tau * u), tau * u, std::exp(-s / tau)};
        const int weight = i == 0 || i == intervals ? 1 : (i % 2 == 0 ? 2 : 4);
        for (int r = 0; r < 3; ++r)
            for (int c = 0; c < 3; ++c)
                integral[r * 3 + c] += weight * g[r] * g[c];
    }
    for (int i = 0; i < 9; ++i)
        covariance[i] = static_cast<double>(2.0L * sigma * sigma / tau * step / 3.0L * integral[i]);
}

} // namespace

TEST_SUITE("kalman_seeker") {

    TEST_CASE("process_noise_covariance_is_consistent") {
        double Q[81] = {};
        missile_seeker::SeekerEkfParams params;
        missile_seeker::singer_Q(1.0 / 60.0, params.maneuver_tau_s, params.process_noise_sigma_a,
                                 Q);

        for (int r = 0; r < 9; ++r) {
            for (int c = 0; c < 9; ++c) {
                CHECK(Q[r * 9 + c] == doctest::Approx(Q[c * 9 + r]));
            }
        }

        for (int axis = 0; axis < 3; ++axis) {
            const int p = axis;
            const int v = 3 + axis;
            const int a = 6 + axis;

            CHECK(Q[p * 9 + p] >= 0.0);
            CHECK(Q[v * 9 + v] >= 0.0);
            CHECK(Q[a * 9 + a] >= 0.0);
            CHECK(Q[p * 9 + v] * Q[p * 9 + v] <= Q[p * 9 + p] * Q[v * 9 + v] + 1.0e-12);
            CHECK(Q[p * 9 + a] * Q[p * 9 + a] <= Q[p * 9 + p] * Q[a * 9 + a] + 1.0e-12);
            CHECK(Q[v * 9 + a] * Q[v * 9 + a] <= Q[v * 9 + v] * Q[a * 9 + a] + 1.0e-12);
        }
    }

    TEST_CASE("singer_transition_matches_analytic_acceleration_decay_and_coasting") {
        missile_seeker::SeekerEkfState initial;
        initial.initialized = true;
        initial.last_predict_time_s = 0.0;
        for (int axis = 0; axis < 3; ++axis) {
            initial.x[axis] = 1000.0 * (axis + 1);
            initial.x[3 + axis] = -100.0 * (axis + 1);
            initial.x[6 + axis] = 30.0 * (axis + 1);
        }
        for (double tau : {0.25, 2.0, 15.0}) {
            CAPTURE(tau);
            missile_seeker::SeekerEkfParams params;
            params.maneuver_tau_s = tau;
            params.process_noise_sigma_a = 0.0;
            auto coast = initial;
            constexpr double duration = 4.0;
            for (int i = 0; i < 240; ++i)
                missile_seeker::ekf_predict(coast, params, duration / 240.0);
            const double e = std::exp(-duration / tau);
            for (int axis = 0; axis < 3; ++axis) {
                check_relative(coast.x[6 + axis], initial.x[6 + axis] * e);
                check_relative(coast.x[3 + axis],
                               initial.x[3 + axis] + initial.x[6 + axis] * tau * (1.0 - e));
                check_relative(coast.x[axis],
                               initial.x[axis] + initial.x[3 + axis] * duration +
                                   initial.x[6 + axis] * tau * (duration - tau * (1.0 - e)));
                CHECK(coast.x[axis] < initial.x[axis] + initial.x[3 + axis] * duration +
                                          0.5 * initial.x[6 + axis] * duration * duration);
            }
            check_relative(coast.last_predict_time_s, duration);
        }
    }

    TEST_CASE("singer_covariance_matches_integrated_markov_noise_and_stationary_variance") {
        for (double ratio : {0.01, 0.49, 0.5, 0.51, 1.0, 5.0, 20.0}) {
            CAPTURE(ratio);
            constexpr double tau = 2.0;
            constexpr double sigma = 7.0;
            const double dt = ratio * tau;
            double q[81], reference[9];
            missile_seeker::singer_Q(dt, tau, sigma, q);
            integrated_singer_covariance(dt, tau, sigma, reference);
            for (int axis = 0; axis < 3; ++axis) {
                for (int r = 0; r < 3; ++r) {
                    for (int c = 0; c < 3; ++c) {
                        check_relative(q[(3 * r + axis) * 9 + 3 * c + axis], reference[r * 3 + c],
                                       2.0e-9);
                    }
                }
            }
            CHECK(q[6] > 0.0); // p-a and v-a coupling is not optional
            CHECK(q[3 * 9 + 6] > 0.0);
            check_relative(q[6 * 9 + 6], sigma * sigma * -std::expm1(-2.0 * ratio));
            check_covariance_psd(q);

            missile_seeker::SeekerEkfState state;
            state.initialized = true;
            for (int axis = 0; axis < 3; ++axis)
                state.P[(6 + axis) * 9 + 6 + axis] = sigma * sigma;
            missile_seeker::SeekerEkfParams params;
            params.maneuver_tau_s = tau;
            params.process_noise_sigma_a = sigma;
            missile_seeker::ekf_predict(state, params, dt);
            for (int axis = 0; axis < 3; ++axis)
                check_relative(state.P[(6 + axis) * 9 + 6 + axis], sigma * sigma);
        }
    }

    TEST_CASE("singer_tiny_steps_and_extreme_correlation_times_preserve_limits") {
        constexpr double sigma = 3.0;
        for (double dt : {1.0e-12, 1.0e-7, 0.01, 2.0}) {
            constexpr double tau = 1.0e12;
            CAPTURE(dt);
            const double density = 2.0 * sigma * sigma / tau;
            double q[81], f[81];
            missile_seeker::singer_Q(dt, tau, sigma, q);
            transition_matrix(dt, tau, f);
            check_relative(f[3], dt);
            check_relative(f[6], 0.5 * dt * dt);
            check_relative(f[3 * 9 + 6], dt);
            check_relative(q[0], density * std::pow(dt, 5) / 20.0);
            check_relative(q[3], density * std::pow(dt, 4) / 8.0);
            check_relative(q[6], density * std::pow(dt, 3) / 6.0);
            check_relative(q[3 * 9 + 3], density * std::pow(dt, 3) / 3.0);
            check_relative(q[3 * 9 + 6], density * dt * dt / 2.0);
            check_relative(q[6 * 9 + 6], density * dt);
            check_covariance_psd(q);
        }
        for (double tau : {std::numeric_limits<double>::denorm_min(), 1.0e-100, 1.0e-12, 1.0e12,
                           std::numeric_limits<double>::max()}) {
            CAPTURE(tau);
            double q[81], f[81];
            missile_seeker::singer_Q(2.0, tau, sigma, q);
            transition_matrix(2.0, tau, f);
            for (double value : q)
                CHECK(std::isfinite(value));
            for (double value : f)
                CHECK(std::isfinite(value));
            CHECK(f[6] >= 0.0);
            CHECK(f[6] <= 2.0);
            CHECK(f[3 * 9 + 6] >= 0.0);
            CHECK(f[3 * 9 + 6] <= 2.0);
            CHECK(f[6 * 9 + 6] >= 0.0);
            CHECK(f[6 * 9 + 6] <= 1.0);
            CHECK(q[6 * 9 + 6] >= 0.0);
            CHECK(q[6 * 9 + 6] <= sigma * sigma);
        }
        for (double tau : {0.0, -1.0, std::numeric_limits<double>::infinity()}) {
            CAPTURE(tau);
            double q[81], f[81];
            missile_seeker::singer_Q(2.0, tau, sigma, q);
            transition_matrix(2.0, tau, f);
            const bool persistent = tau > 0.0;
            CHECK(f[6 * 9 + 6] == (persistent ? 1.0 : 0.0));
            CHECK(f[6] == (persistent ? 2.0 : 0.0));
            CHECK(q[6 * 9 + 6] == (persistent ? 0.0 : sigma * sigma));
            CHECK(q[0] == 0.0);
        }
        double q[81], f[81];
        missile_seeker::singer_Q(0.0, 2.0, sigma, q);
        transition_matrix(0.0, 2.0, f);
        for (int r = 0; r < 9; ++r) {
            for (int c = 0; c < 9; ++c) {
                CHECK(q[r * 9 + c] == 0.0);
                CHECK(f[r * 9 + c] == (r == c ? 1.0 : 0.0));
            }
        }
        missile_seeker::SeekerEkfState tiny;
        tiny.initialized = true;
        tiny.last_predict_time_s = 0.0;
        tiny.x[3] = 1.0;
        missile_seeker::ekf_predict(tiny, {}, 1.0e-12);
        check_relative(tiny.x[0], 1.0e-12);
        check_relative(tiny.last_predict_time_s, 1.0e-12);
    }

    TEST_CASE("singer_timestep_composition_preserves_state_and_full_covariance") {
        for (double tau : {1.0e-8, 0.1, 2.0, 7.0, 15.0, 1.0e12}) {
            for (double duration : {1.0e-12, 0.05, 4.0}) {
                CAPTURE(tau);
                CAPTURE(duration);
                const double first_dt = duration * 0.37;
                const double second_dt = duration - first_dt;
                double f1[81], f2[81], full_f[81], product[81];
                transition_matrix(first_dt, tau, f1);
                transition_matrix(second_dt, tau, f2);
                transition_matrix(duration, tau, full_f);
                multiply9(f2, f1, product);
                for (int i = 0; i < 81; ++i)
                    check_relative(product[i], full_f[i]);

                missile_seeker::SeekerEkfParams params;
                params.maneuver_tau_s = tau;
                params.process_noise_sigma_a = 7.0;
                // Zero initial P isolates Q(t1+t2) = F2 Q1 F2' + Q2.
                // Dense positive definite initial P additionally tests transport
                // across Cartesian axes, rather than only axis-local blocks.
                for (bool dense : {false, true}) {
                    missile_seeker::SeekerEkfState full;
                    full.initialized = true;
                    full.last_predict_time_s = 0.0;
                    for (int r = 0; r < 9; ++r) {
                        full.x[r] = r + 1.0;
                        if (dense) {
                            for (int c = 0; c < 9; ++c)
                                full.P[r * 9 + c] =
                                    (r == c ? 1.0 : 0.0) + 0.01 * (r + 1.0) * (c + 1.0);
                        }
                    }
                    auto split = full;
                    missile_seeker::ekf_predict(full, params, duration);
                    missile_seeker::ekf_predict(split, params, first_dt);
                    missile_seeker::ekf_predict(split, params, second_dt);
                    for (int i = 0; i < 9; ++i)
                        check_relative(split.x[i], full.x[i]);
                    for (int i = 0; i < 81; ++i)
                        check_relative(split.P[i], full.P[i]);
                    check_covariance_psd(full.P);
                    check_covariance_psd(split.P);
                }
            }
        }
    }

    TEST_CASE("existing_observation_scenarios_respond_to_maneuver_tau") {
        for (std::string_view scenario :
             {"constant_velocity", "dropout_reacquire", "weaving_target"}) {
            CAPTURE(scenario);
            const auto short_tau = run_observation_scenario(scenario, 2.0);
            const auto long_tau = run_observation_scenario(scenario, 30.0);
            CAPTURE(short_tau.rmse_m);
            CAPTURE(long_tau.rmse_m);
            CAPTURE(short_tau.final_accel_cov_trace);
            CAPTURE(long_tau.final_accel_cov_trace);
            CHECK(std::abs(short_tau.final_accel_cov_trace - long_tau.final_accel_cov_trace) > 1.0);
            CHECK(std::abs(short_tau.rmse_m - long_tau.rmse_m) > 0.01);
            CHECK(short_tau.rmse_m < 40.0);
            if (scenario == "weaving_target") {
                // A 0.22 Hz weave decorrelates on a seconds, not tens-of-seconds,
                // timescale. With fixed stationary variance, longer tau supplies
                // less short-term maneuver noise and increases tracking lag.
                CHECK(short_tau.rmse_m < long_tau.rmse_m);
            }
        }
    }

    TEST_CASE("observation_update_remains_stable_for_guidance_scenarios") {
        const ScenarioResult constant = run_observation_scenario("constant_velocity");
        CHECK(constant.rmse_m < 15.0);
        CHECK(constant.max_error_m < 60.0);
        CHECK(constant.final_error_m < 20.0);

        const ScenarioResult reacquire = run_observation_scenario("dropout_reacquire");
        CHECK(reacquire.rmse_m < 35.0);
        CHECK(reacquire.max_error_m < 130.0);
        CHECK(reacquire.final_error_m < 25.0);

        // Match the fast weave's maneuver timescale without retuning production defaults.
        const ScenarioResult weaving = run_observation_scenario("weaving_target", 2.0);
        CHECK(weaving.rmse_m < 40.0);
        CHECK(weaving.max_error_m < 120.0);
        CHECK(weaving.final_error_m < 60.0);
    }

    TEST_CASE("tracking_covariance_converges_and_weaving_track_is_continuous") {
        const ScenarioResult constant = run_observation_scenario("constant_velocity");
        CHECK(constant.initial_position_cov_trace == doctest::Approx(300.0));
        CHECK(constant.final_position_cov_trace < constant.initial_position_cov_trace * 0.30);
        CHECK(constant.final_velocity_cov_trace < 2000.0);
        CHECK(constant.final_accel_cov_trace < 20000.0);

        const ScenarioResult reacquire = run_observation_scenario("dropout_reacquire");
        CHECK(reacquire.max_position_cov_trace > reacquire.initial_position_cov_trace * 100.0);
        CHECK(reacquire.final_position_cov_trace < reacquire.initial_position_cov_trace * 0.30);
        CHECK(reacquire.final_error_m < 25.0);

        // Match the fast weave's maneuver timescale without retuning production defaults.
        const ScenarioResult weaving = run_observation_scenario("weaving_target", 2.0);
        CHECK(weaving.final_position_cov_trace < weaving.initial_position_cov_trace * 0.35);
        CHECK(weaving.max_estimate_step_m < 20.0);
        CHECK(weaving.max_error_step_m < 15.0);
        CHECK(weaving.rmse_m < 40.0);
    }

} // TEST_SUITE("kalman_seeker")
