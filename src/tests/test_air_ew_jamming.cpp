// Native Air EW jamming mechanism tests: data-driven burn-through, the pod's
// main-beam geometry, spot power concentration, DRFM range deception, and the
// transmitting pod as an ESM emitter. Each case drives the composed sensor
// model directly with a deterministic probe radar, so the asserted boundary
// is the jamming geometry and not a detection-probability draw.

#include "core/engine/simulation_kernel.h"

#include "components/basic/common.h"
#include "components/systems/ew.h"
#include "components/systems/sensor.h"
#include "content/unit_definition.h"
#include "content/unit_definition_loader.h"
#include "core/interfaces/sensor_model.h"
#include "core/mission/runtime/execution_observation_runtime.h"
#include "systems/systems/ew_system.h"

#include <doctest/doctest.h>
#include <flecs.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <optional>
#include <string>
#include <vector>

namespace {

constexpr const char *kDatabasePath = "examples/config/database";
constexpr double kAltitudeM = 5000.0;
// Gen-4 pod: 1 kW ERP, 60 deg main beam, burn-through reference reproducing
// the legacy K = 283000 calibration point.
constexpr double kPodErpW = 1000.0;
constexpr double kPodBeamDeg = 60.0;
constexpr double kGen4BurnThroughReferenceM = 20011.121907579294;

std::string resolve_database_path() {
    const std::filesystem::path source_file{__FILE__};
    if (source_file.is_absolute()) {
        const std::filesystem::path source_root =
            source_file.parent_path().parent_path().parent_path();
        const std::filesystem::path source_relative = source_root / kDatabasePath;
        if (std::filesystem::exists(source_relative)) {
            return source_relative.string();
        }
    }
    for (std::filesystem::path candidate_root = std::filesystem::current_path();
         !candidate_root.empty(); candidate_root = candidate_root.parent_path()) {
        const std::filesystem::path candidate = candidate_root / kDatabasePath;
        if (std::filesystem::exists(candidate)) {
            return candidate.string();
        }
        if (candidate_root == candidate_root.root_path()) {
            break;
        }
    }
    return (std::filesystem::path{kDatabasePath}).string();
}

// A noise-free radar whose single-scan Pd is 1 to double precision over the
// probed ranges: the reference SNR is far above threshold and the range
// roll-off exponent makes the range factor indistinguishable from 1.
Sensor probe_radar() {
    Sensor sensor = make_unit_definition_default_sensor();
    sensor.type = static_cast<int>(SensorType::Radar);
    sensor.max_range = 1.0e6;
    sensor.fov_deg = 360.0;
    sensor.detection_prob = 1.0;
    sensor.range_power = 8.0;
    sensor.reference_snr_db = 60.0;
    sensor.reference_range_m = 1.0e6;
    sensor.reference_rcs_m2 = 5.0;
    sensor.bearing_noise_std = 0.0;
    sensor.range_noise_std = 0.0;
    sensor.velocity_noise_std = 0.0;
    sensor.aspect_influence = 0.0;
    return sensor;
}

Sensor probe_esm() {
    Sensor sensor = probe_radar();
    sensor.type = static_cast<int>(SensorType::ESM);
    sensor.max_range = 200000.0;
    sensor.reference_range_m = 200000.0;
    sensor.bearing_only = true;
    return sensor;
}

Jammer gen4_pod(JammingType type) {
    Jammer pod{false, kPodErpW, 2000.0, type, kPodBeamDeg};
    pod.burn_through_reference_m = kGen4BurnThroughReferenceM;
    return pod;
}

struct Pair {
    std::uint64_t radar = 0;
    std::uint64_t jammer = 0;
};

// Blue radar at the origin facing north; Red pod platform due north at
// `range_m`, nose rotated `jammer_heading_deg` (180 points it at the radar).
Pair spawn_pair(SimulationKernel &kernel, double range_m, double jammer_heading_deg) {
    auto radar = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, kAltitudeM, 0.0, 0.0, 0.0, 0.0,
                                   0.0, 0.0);
    auto jammer = kernel.spawn_unit(Side::Red, "Aircraft", 0.0, range_m, kAltitudeM,
                                    jammer_heading_deg, 0.0, 0.0, 0.0, 0.0, 0.0);
    REQUIRE(radar.is_valid());
    REQUIRE(jammer.is_valid());
    auto lease = kernel.acquire_world_lease();
    flecs::world &world = lease.world();
    world.entity(radar.id()).set<Transform>({0.0, 0.0, kAltitudeM, 0.0, 0.0, 0.0});
    world.entity(jammer.id())
        .set<Transform>({0.0, range_m, kAltitudeM, jammer_heading_deg, 0.0, 0.0});
    return {radar.id(), jammer.id()};
}

void install_pod(SimulationKernel &kernel, std::uint64_t entity_id, Jammer pod, bool transmit) {
    pod.is_active = transmit;
    auto lease = kernel.acquire_world_lease();
    lease.world().entity(entity_id).set<Jammer>(pod);
}

void move_jammer(SimulationKernel &kernel, std::uint64_t entity_id, double range_m,
                 double heading_deg) {
    auto lease = kernel.acquire_world_lease();
    lease.world().entity(entity_id).set<Transform>(
        {0.0, range_m, kAltitudeM, heading_deg, 0.0, 0.0});
}

// One scan of `sensor` from `owner_id` through the world's composed sensor
// model; returns the contact on `target_id`, if any.
std::optional<Detection> scan_for(SimulationKernel &kernel, std::uint64_t owner_id,
                                  std::uint64_t target_id, const Sensor &sensor,
                                  double current_time = 0.0) {
    auto lease = kernel.acquire_world_lease();
    flecs::world &world = lease.world();
    const SensorModelRef *model_ref = world.get<SensorModelRef>();
    REQUIRE(model_ref != nullptr);
    REQUIRE(model_ref->model != nullptr);
    flecs::entity owner = world.entity(owner_id);
    const Transform owner_t = *owner.get<Transform>();
    ContactList contacts;
    model_ref->model->scan(world, owner, owner_t, sensor, contacts, current_time);
    const auto found =
        std::find_if(contacts.contacts.begin(), contacts.contacts.end(),
                     [&](const Detection &det) { return det.target_id == target_id; });
    if (found == contacts.contacts.end()) {
        return std::nullopt;
    }
    return *found;
}

std::vector<EmitterDetection> esm_detections(SimulationKernel &kernel, std::uint64_t owner_id) {
    auto lease = kernel.acquire_world_lease();
    const ESMReceiver *esm = lease.world().entity(owner_id).get<ESMReceiver>();
    REQUIRE(esm != nullptr);
    return esm->detections;
}

void clear_esm(SimulationKernel &kernel, std::uint64_t owner_id) {
    auto lease = kernel.acquire_world_lease();
    lease.world().entity(owner_id).get_mut<ESMReceiver>()->detections.clear();
}

void remove_radar(SimulationKernel &kernel, std::uint64_t entity_id) {
    auto lease = kernel.acquire_world_lease();
    flecs::entity entity = lease.world().entity(entity_id);
    entity.remove<Sensor>();
    entity.remove<MountedSensors>();
}

} // namespace

TEST_SUITE("air_ew_jamming") {
    TEST_CASE("gen4 burn-through data reproduces the legacy calibration point") {
        Jammer legacy = gen4_pod(JammingType::NoiseBarrage);
        legacy.burn_through_reference_m = 0.0;
        const Jammer gen4 = gen4_pod(JammingType::NoiseBarrage);
        for (const double rcs : {0.5, 5.0, 25.0}) {
            const double legacy_r_bt = kLegacyBurnThroughConstant * std::sqrt(rcs / kPodErpW);
            CHECK(jammer_burn_through_range_m(legacy, rcs) == doctest::Approx(legacy_r_bt));
            CHECK(jammer_burn_through_range_m(gen4, rcs) ==
                  doctest::Approx(legacy_r_bt).epsilon(0.01));
        }
        // The reference is the burn-through range against 5 m^2 at the pod ERP.
        CHECK(jammer_burn_through_range_m(gen4, kBurnThroughReferenceRcsM2) ==
              doctest::Approx(kGen4BurnThroughReferenceM));

        // The radar boundary itself: tracked just inside, denied just outside,
        // identically for the legacy constant and the data-driven pod.
        const double r_bt = jammer_burn_through_range_m(gen4, 5.0);
        for (const Jammer &pod : {legacy, gen4}) {
            SimulationKernel kernel;
            kernel.reset(41);
            const Pair pair = spawn_pair(kernel, 0.99 * r_bt, 180.0);
            install_pod(kernel, pair.jammer, pod, true);
            CHECK(scan_for(kernel, pair.radar, pair.jammer, probe_radar()).has_value());
            move_jammer(kernel, pair.jammer, 1.01 * r_bt, 180.0);
            CHECK_FALSE(scan_for(kernel, pair.radar, pair.jammer, probe_radar()).has_value());
        }
    }

    TEST_CASE("the shipped gen4 suite loads the burn-through, spot and DRFM data") {
        SimulationKernel kernel;
        kernel.reset(42);
        REQUIRE(kernel.load_database(resolve_database_path()));
        auto fighter = kernel.spawn_unit(Side::Blue, "F-16C_Block50", 0.0, 0.0, kAltitudeM, 0.0,
                                         0.0, 0.0, 0.0, 200.0, 0.0);
        REQUIRE(fighter.is_valid());
        auto lease = kernel.acquire_world_lease();
        const Jammer *pod = lease.world().entity(fighter.id()).get<Jammer>();
        REQUIRE(pod != nullptr);
        CHECK(pod->burn_through_reference_m == doctest::Approx(kGen4BurnThroughReferenceM));
        CHECK(pod->spot_power_gain == doctest::Approx(1.0));
        CHECK(pod->drfm_range_offset_m == doctest::Approx(0.0));
        CHECK(pod->effective_angle == doctest::Approx(kPodBeamDeg));
        CHECK(jammer_burn_through_range_m(*pod, 5.0) ==
              doctest::Approx(kLegacyBurnThroughConstant * std::sqrt(5.0 / kPodErpW)));
    }

    TEST_CASE("noise jamming suppresses only a radar inside the pod main beam") {
        SimulationKernel kernel;
        kernel.reset(43);
        // 40 km is well beyond the 20 km burn-through range.
        const Pair pair = spawn_pair(kernel, 40000.0, 180.0);
        install_pod(kernel, pair.jammer, gen4_pod(JammingType::NoiseBarrage), true);
        // Nose on the radar, and 25 deg off it: inside the 30 deg half-beam.
        CHECK_FALSE(scan_for(kernel, pair.radar, pair.jammer, probe_radar()).has_value());
        move_jammer(kernel, pair.jammer, 40000.0, 205.0);
        CHECK_FALSE(scan_for(kernel, pair.radar, pair.jammer, probe_radar()).has_value());
        // 35 deg off, beam-on, and tail-on: outside the beam, not suppressed.
        for (const double heading : {215.0, 90.0, 0.0}) {
            move_jammer(kernel, pair.jammer, 40000.0, heading);
            CHECK(scan_for(kernel, pair.radar, pair.jammer, probe_radar()).has_value());
        }

        // A pod without beam-width data radiates omnidirectionally.
        Jammer omni = gen4_pod(JammingType::NoiseBarrage);
        omni.effective_angle = 0.0;
        install_pod(kernel, pair.jammer, omni, true);
        CHECK_FALSE(scan_for(kernel, pair.radar, pair.jammer, probe_radar()).has_value());
    }

    TEST_CASE("spot power gain shrinks burn-through as the inverse square root") {
        const Jammer barrage = gen4_pod(JammingType::NoiseBarrage);
        Jammer spot = gen4_pod(JammingType::NoiseSpot);
        CHECK(jammer_burn_through_range_m(spot, 5.0) ==
              doctest::Approx(jammer_burn_through_range_m(barrage, 5.0)));
        spot.spot_power_gain = 4.0;
        const double r_bt_barrage = jammer_burn_through_range_m(barrage, 5.0);
        CHECK(jammer_burn_through_range_m(spot, 5.0) == doctest::Approx(0.5 * r_bt_barrage));
        // The gain belongs to the spot technique; barrage ignores it.
        Jammer barrage_with_gain = barrage;
        barrage_with_gain.spot_power_gain = 4.0;
        CHECK(jammer_burn_through_range_m(barrage_with_gain, 5.0) == doctest::Approx(r_bt_barrage));

        // Between the two burn-through ranges, barrage burns through and the
        // gain-4 spot still denies the track.
        SimulationKernel kernel;
        kernel.reset(44);
        const Pair pair = spawn_pair(kernel, 0.75 * r_bt_barrage, 180.0);
        install_pod(kernel, pair.jammer, barrage, true);
        CHECK(scan_for(kernel, pair.radar, pair.jammer, probe_radar()).has_value());
        Jammer unit_gain_spot = gen4_pod(JammingType::NoiseSpot);
        install_pod(kernel, pair.jammer, unit_gain_spot, true);
        CHECK(scan_for(kernel, pair.radar, pair.jammer, probe_radar()).has_value());
        install_pod(kernel, pair.jammer, spot, true);
        CHECK_FALSE(scan_for(kernel, pair.radar, pair.jammer, probe_radar()).has_value());
        move_jammer(kernel, pair.jammer, 0.45 * r_bt_barrage, 180.0);
        CHECK(scan_for(kernel, pair.radar, pair.jammer, probe_radar()).has_value());
    }

    TEST_CASE("explicit RF jamming requires a valid overlapping radar band") {
        Jammer pod = gen4_pod(JammingType::NoiseBarrage);
        pod.rf_eirp_watts = 100.0;
        pod.rf_frequency_mhz = 1000.0;
        pod.bandwidth_mhz = 20.0;
        const double range_m = 1.1 * jammer_burn_through_range_m(pod, 5.0);

        SimulationKernel kernel;
        kernel.reset(48);
        const Pair pair = spawn_pair(kernel, range_m, 180.0);
        install_pod(kernel, pair.jammer, pod, true);

        Sensor matching = probe_radar();
        matching.rf_eirp_watts = 100.0;
        matching.rf_frequency_mhz = 1000.0;
        matching.rf_bandwidth_mhz = 20.0;
        CHECK_FALSE(scan_for(kernel, pair.radar, pair.jammer, matching).has_value());

        Sensor partial_overlap = matching;
        partial_overlap.rf_frequency_mhz = 1005.0;
        CHECK(scan_for(kernel, pair.radar, pair.jammer, partial_overlap).has_value());

        Sensor off_band = matching;
        off_band.rf_frequency_mhz = 1100.0;
        CHECK(scan_for(kernel, pair.radar, pair.jammer, off_band).has_value());

        Sensor legacy_receiver = probe_radar();
        CHECK(scan_for(kernel, pair.radar, pair.jammer, legacy_receiver).has_value());
    }

    TEST_CASE("jammer burst budget stops transmission and enforces cooldown") {
        Jammer pod = gen4_pod(JammingType::NoiseBarrage);
        pod.max_continuous_transmit_s = 1.0;
        pod.cooldown_s = 2.0;

        CHECK(apply_jammer_command(pod, true, 0, 10.0));
        CHECK(jammer_transmitting_at(pod, 10.5));
        advance_jammer_budget(pod, 11.0);
        CHECK_FALSE(pod.is_active);
        CHECK(pod.transmit_elapsed_s == doctest::Approx(1.0));
        CHECK(pod.cooldown_until_time_s == doctest::Approx(13.0));
        CHECK_FALSE(jammer_transmitting_at(pod, 11.0));
        CHECK_FALSE(apply_jammer_command(pod, true, 0, 12.0));
        CHECK_FALSE(pod.is_active);

        advance_jammer_budget(pod, 13.0);
        CHECK(pod.cooldown_until_time_s == -1.0);
        CHECK(apply_jammer_command(pod, true, 0, 13.0));
        CHECK(jammer_transmitting_at(pod, 13.25));
        CHECK(apply_jammer_command(pod, false, 0, 13.25));
        CHECK_FALSE(jammer_transmitting_at(pod, 13.25));
        CHECK(pod.cooldown_until_time_s == doctest::Approx(15.25));
        InstrumentState receipt{};
        project_jammer_instrument(receipt, &pod, 14.0);
        CHECK_FALSE(receipt.jammer_transmitting);
        CHECK(receipt.jammer_budget_enabled);
        CHECK(receipt.jammer_transmit_remaining_s == doctest::Approx(0.75));
        CHECK(receipt.jammer_cooldown_remaining_s == doctest::Approx(1.25));
        CHECK(receipt.jammer_snapshot_time_s == doctest::Approx(14.0));

        SimulationKernel kernel;
        kernel.reset(49);
        const Pair pair = spawn_pair(kernel, 40000.0, 180.0);
        Jammer effect_window = gen4_pod(JammingType::NoiseBarrage);
        effect_window.max_continuous_transmit_s = 1.0;
        effect_window.cooldown_s = 2.0;
        effect_window.transmit_start_time_s = 0.0;
        install_pod(kernel, pair.jammer, effect_window, true);
        CHECK_FALSE(scan_for(kernel, pair.radar, pair.jammer, probe_radar(), 0.5).has_value());
        CHECK(scan_for(kernel, pair.radar, pair.jammer, probe_radar(), 1.0).has_value());
    }

    TEST_CASE("signed drfm displaces the same target range beyond burn-through only") {
        constexpr double kOffsetM = 3000.0;
        const double r_bt = jammer_burn_through_range_m(gen4_pod(JammingType::DeceptionDRFM), 5.0);
        const double beyond_m = 2.0 * r_bt;
        const double inside_m = 0.5 * r_bt;

        SimulationKernel kernel;
        kernel.reset(45);
        const Pair pair = spawn_pair(kernel, beyond_m, 180.0);
        const auto clear = scan_for(kernel, pair.radar, pair.jammer, probe_radar());
        REQUIRE(clear.has_value());
        CHECK(clear->range == doctest::Approx(beyond_m));

        // Offset 0: the technique is admitted but inert.
        install_pod(kernel, pair.jammer, gen4_pod(JammingType::DeceptionDRFM), true);
        const auto inert = scan_for(kernel, pair.radar, pair.jammer, probe_radar());
        REQUIRE(inert.has_value());
        CHECK(inert->range == clear->range);
        CHECK(inert->bearing == clear->bearing);

        Jammer deceiving = gen4_pod(JammingType::DeceptionDRFM);
        deceiving.drfm_range_offset_m = kOffsetM;
        install_pod(kernel, pair.jammer, deceiving, true);
        const auto deceived = scan_for(kernel, pair.radar, pair.jammer, probe_radar());
        REQUIRE(deceived.has_value());
        CHECK(deceived->range == doctest::Approx(beyond_m + kOffsetM));
        CHECK(deceived->bearing == doctest::Approx(clear->bearing));

        Jammer shortening = deceiving;
        shortening.drfm_range_offset_m = -kOffsetM;
        install_pod(kernel, pair.jammer, shortening, true);
        const auto shortened = scan_for(kernel, pair.radar, pair.jammer, probe_radar());
        REQUIRE(shortened.has_value());
        CHECK(shortened->target_id == pair.jammer);
        CHECK(shortened->range == doctest::Approx(beyond_m - kOffsetM));
        CHECK(shortened->bearing == doctest::Approx(clear->bearing));

        // Outside the beam the radar sees the true range.
        move_jammer(kernel, pair.jammer, beyond_m, 0.0);
        const auto off_beam = scan_for(kernel, pair.radar, pair.jammer, probe_radar());
        REQUIRE(off_beam.has_value());
        CHECK(off_beam->range == doctest::Approx(beyond_m));

        // Inside burn-through the skin return wins over the false target.
        move_jammer(kernel, pair.jammer, inside_m, 180.0);
        const auto burned = scan_for(kernel, pair.radar, pair.jammer, probe_radar());
        REQUIRE(burned.has_value());
        CHECK(burned->range == doctest::Approx(inside_m));
    }

    TEST_CASE("a transmitting pod is an esm emitter and a standby pod is not") {
        SimulationKernel kernel;
        kernel.reset(46);
        // The ESM receiver is the radar-side aircraft; the pod platform carries
        // no radar, so the pod is its only emitter.
        const Pair pair = spawn_pair(kernel, 60000.0, 0.0);
        remove_radar(kernel, pair.jammer);

        install_pod(kernel, pair.jammer, gen4_pod(JammingType::NoiseBarrage), false);
        CHECK_FALSE(scan_for(kernel, pair.radar, pair.jammer, probe_esm()).has_value());
        CHECK(esm_detections(kernel, pair.radar).empty());

        // Any technique radiates, and the beam does not gate the ESM view
        // (the pod faces away from the receiver here).
        for (const JammingType type :
             {JammingType::NoiseBarrage, JammingType::NoiseSpot, JammingType::DeceptionDRFM}) {
            clear_esm(kernel, pair.radar);
            install_pod(kernel, pair.jammer, gen4_pod(type), true);
            const auto strobe = scan_for(kernel, pair.radar, pair.jammer, probe_esm());
            REQUIRE(strobe.has_value());
            CHECK(strobe->range == doctest::Approx(0.0));
            const auto detections = esm_detections(kernel, pair.radar);
            REQUIRE(detections.size() == 1);
            CHECK(detections.front().source_id == pair.jammer);
            CHECK(detections.front().is_jammer);
            CHECK_FALSE(detections.front().is_radar_lock);
            CHECK_FALSE(detections.front().is_missile_guidance);
            // Due north of a north-facing receiver.
            CHECK(detections.front().bearing_deg == doctest::Approx(0.0));
        }

        // The strobe reaches the observation as a plain emitter row.
        const AgentObservation obs = kernel.get_agent_observation(pair.radar);
        const auto row =
            std::find_if(obs.rwr_warnings.begin(), obs.rwr_warnings.end(),
                         [&](const RWREvent &event) { return event.source_id == pair.jammer; });
        REQUIRE(row != obs.rwr_warnings.end());
        CHECK_FALSE(row->is_lock);
        CHECK_FALSE(row->is_launch);

        // Back in standby the platform is silent again.
        clear_esm(kernel, pair.radar);
        install_pod(kernel, pair.jammer, gen4_pod(JammingType::NoiseBarrage), false);
        CHECK_FALSE(scan_for(kernel, pair.radar, pair.jammer, probe_esm()).has_value());
        CHECK(esm_detections(kernel, pair.radar).empty());
    }

    TEST_CASE("a radar platform that also jams yields a radar and a jammer detection") {
        SimulationKernel kernel;
        kernel.reset(47);
        const Pair pair = spawn_pair(kernel, 60000.0, 180.0);
        install_pod(kernel, pair.jammer, gen4_pod(JammingType::NoiseBarrage), false);
        REQUIRE(scan_for(kernel, pair.radar, pair.jammer, probe_esm()).has_value());
        auto detections = esm_detections(kernel, pair.radar);
        REQUIRE(detections.size() == 1);
        CHECK_FALSE(detections.front().is_jammer);

        clear_esm(kernel, pair.radar);
        install_pod(kernel, pair.jammer, gen4_pod(JammingType::NoiseBarrage), true);
        REQUIRE(scan_for(kernel, pair.radar, pair.jammer, probe_esm()).has_value());
        detections = esm_detections(kernel, pair.radar);
        REQUIRE(detections.size() == 2);
        const auto jammer_rows =
            std::count_if(detections.begin(), detections.end(),
                          [](const EmitterDetection &det) { return det.is_jammer; });
        CHECK(jammer_rows == 1);
        for (const auto &det : detections) {
            CHECK(det.source_id == pair.jammer);
        }

        const AgentObservation public_observation = kernel.get_agent_observation(pair.radar);
        REQUIRE(public_observation.rwr_warnings.size() == 1);
        CHECK(public_observation.rwr_warnings.front().source_id == pair.jammer);
        const auto bounded_air_projection = compute_execution_observation_runtime(
            InstrumentState{}, public_observation, 0.0, 0.0, 0.0, 0.0, 0, 1);
        REQUIRE(bounded_air_projection.rwr_values.size() == 4);
        CHECK(bounded_air_projection.rwr_values[0] ==
              doctest::Approx(public_observation.rwr_warnings.front().bearing));
        CHECK(bounded_air_projection.rwr_values[1] ==
              doctest::Approx(public_observation.rwr_warnings.front().signal_strength));
    }

    TEST_CASE("escort and stand-off jamming screens allied wingmen inside cone and respects "
              "terrain LOS") {
        SimulationKernel kernel;
        kernel.reset(51);
        auto radar = kernel.spawn_unit(Side::Blue, "Aircraft", 0.0, 0.0, kAltitudeM, 0.0, 0.0, 0.0,
                                       0.0, 0.0, 0.0);
        // Unjammed allied striker at 45 km due north.
        auto striker = kernel.spawn_unit(Side::Red, "Aircraft", 0.0, 45000.0, kAltitudeM, 180.0,
                                         0.0, 0.0, 0.0, 0.0, 0.0);
        // Escort jammer slightly offset (within 5 deg cone) at 45 km north.
        auto escort = kernel.spawn_unit(Side::Red, "Aircraft", 2000.0, 45000.0, kAltitudeM, 180.0,
                                        0.0, 0.0, 0.0, 0.0, 0.0);
        REQUIRE(radar.is_valid());
        REQUIRE(striker.is_valid());
        REQUIRE(escort.is_valid());

        {
            auto lease = kernel.acquire_world_lease();
            lease.world().entity(radar.id()).set<Transform>({0.0, 0.0, kAltitudeM, 0.0, 0.0, 0.0});
            lease.world()
                .entity(striker.id())
                .set<Transform>({0.0, 45000.0, kAltitudeM, 180.0, 0.0, 0.0});
            lease.world()
                .entity(escort.id())
                .set<Transform>({2000.0, 45000.0, kAltitudeM, 180.0, 0.0, 0.0});
        }

        // Without escort cone configured (default 0.0), escort jammer only protects itself.
        Jammer self_only = gen4_pod(JammingType::NoiseBarrage);
        install_pod(kernel, escort.id(), self_only, true);
        CHECK_FALSE(scan_for(kernel, radar.id(), escort.id(), probe_radar()).has_value());
        CHECK(scan_for(kernel, radar.id(), striker.id(), probe_radar()).has_value());

        // With opt-in escort cone enabled, the allied striker within the cone is screened.
        Jammer escort_pod = gen4_pod(JammingType::NoiseBarrage);
        escort_pod.escort_cone_half_angle_deg = 10.0;
        install_pod(kernel, escort.id(), escort_pod, true);
        CHECK_FALSE(scan_for(kernel, radar.id(), striker.id(), probe_radar()).has_value());

        // Move escort outside the 10 deg angular cone: striker becomes visible again.
        {
            auto lease = kernel.acquire_world_lease();
            lease.world()
                .entity(escort.id())
                .set<Transform>({20000.0, 45000.0, kAltitudeM, 180.0, 0.0, 0.0});
        }
        CHECK(scan_for(kernel, radar.id(), striker.id(), probe_radar()).has_value());
    }

    TEST_CASE("fixed total power PSD bandwidth mode aligns non-RF monotonicity with RF pods") {
        SimulationKernel kernel;
        kernel.reset(52);
        const double r_bt_ref =
            jammer_burn_through_range_m(gen4_pod(JammingType::NoiseBarrage), 5.0);
        // Place target at 1.4 * r_bt_ref so bw_factor=1.0 suppresses while bw_factor=0.25 burns
        // through.
        const Pair pair = spawn_pair(kernel, 1.4 * r_bt_ref, 180.0);

        Jammer narrow_psd = gen4_pod(JammingType::NoiseBarrage);
        narrow_psd.bandwidth_mode = JammerBandwidthMode::FixedTotalPowerPSD;
        narrow_psd.bandwidth_mhz = 200.0; // Concentrated PSD -> factor = 1.0 -> suppresses
        install_pod(kernel, pair.jammer, narrow_psd, true);
        CHECK_FALSE(scan_for(kernel, pair.radar, pair.jammer, probe_radar()).has_value());

        Jammer wide_psd = narrow_psd;
        wide_psd.bandwidth_mhz = 2000.0; // Diluted PSD -> factor = 0.1 -> radar burns through
        install_pod(kernel, pair.jammer, wide_psd, true);
        CHECK(scan_for(kernel, pair.radar, pair.jammer, probe_radar()).has_value());
    }

    TEST_CASE("EW suite loader parses, validates, and spawns escort/PSD jammer and decoy "
              "kinematics options") {
        using json = nlohmann::json;
        const auto dir = std::filesystem::temp_directory_path() / "ef_ew_suite_r1_loader_test";
        std::filesystem::create_directories(dir);
        const auto db_file = dir / "ew_suite_options.json";

        const json authored_suite = {{"type", "EWSuite"},
                                     {"name", "EW_Authored_Suite"},
                                     {"jammer",
                                      {{"is_active", true},
                                       {"power_watts", 1200.0},
                                       {"bandwidth_mhz", 250.0},
                                       {"type", "NoiseBarrage"},
                                       {"effective_angle", 45.0},
                                       {"bandwidth_mode", "FixedTotalPowerPSD"},
                                       {"escort_cone_half_angle_deg", 18.5}}},
                                     {"countermeasures",
                                      {{"chaff_count", 24},
                                       {"flare_count", 18},
                                       {"release_interval", 0.5},
                                       {"auto_mode", false},
                                       {"chaff_drag_coeff_per_s", 0.45},
                                       {"chaff_wind_coupling", 0.8},
                                       {"flare_drag_coeff_per_s", 0.25},
                                       {"flare_gravity_mps2", 9.81}}}};

        const json default_suite = {
            {"type", "EWSuite"},
            {"name", "EW_Default_Suite"},
            {"jammer", {{"power_watts", 500.0}, {"bandwidth_mhz", 1000.0}}},
            {"countermeasures", {{"chaff_count", 10}, {"flare_count", 10}}}};

        const json db_doc = {{"units", json::array({authored_suite,
                                                    default_suite,
                                                    {{"type", "Aircraft"},
                                                     {"name", "Test_EW_Authored_Air"},
                                                     {"ew_suite_ref", "EW_Authored_Suite"}},
                                                    {{"type", "Aircraft"},
                                                     {"name", "Test_EW_Default_Air"},
                                                     {"ew_suite_ref", "EW_Default_Suite"}}})}};
        {
            std::ofstream out(db_file);
            out << db_doc;
        }

        SimulationKernel kernel;
        kernel.reset(53);
        REQUIRE(kernel.load_database(dir.string()));

        const auto authored_entity = kernel.spawn_unit(Side::Blue, "Test_EW_Authored_Air", 0.0, 0.0,
                                                       5000.0, 0.0, 0.0, 0.0, 0.0, 200.0, 0.0);
        const auto default_entity = kernel.spawn_unit(Side::Blue, "Test_EW_Default_Air", 500.0, 0.0,
                                                      5000.0, 0.0, 0.0, 0.0, 0.0, 200.0, 0.0);
        REQUIRE(authored_entity.is_valid());
        REQUIRE(default_entity.is_valid());

        {
            auto lease = kernel.acquire_world_lease();
            const Jammer *authored_j = lease.world().entity(authored_entity.id()).get<Jammer>();
            const Countermeasures *authored_c =
                lease.world().entity(authored_entity.id()).get<Countermeasures>();
            REQUIRE(authored_j != nullptr);
            REQUIRE(authored_c != nullptr);
            CHECK(authored_j->bandwidth_mode == JammerBandwidthMode::FixedTotalPowerPSD);
            CHECK(authored_j->escort_cone_half_angle_deg == doctest::Approx(18.5));
            CHECK(authored_c->chaff_drag_coeff_per_s == doctest::Approx(0.45));
            CHECK(authored_c->chaff_wind_coupling == doctest::Approx(0.8));
            CHECK(authored_c->flare_drag_coeff_per_s == doctest::Approx(0.25));
            CHECK(authored_c->flare_gravity_mps2 == doctest::Approx(9.81));

            const Jammer *default_j = lease.world().entity(default_entity.id()).get<Jammer>();
            const Countermeasures *default_c =
                lease.world().entity(default_entity.id()).get<Countermeasures>();
            REQUIRE(default_j != nullptr);
            REQUIRE(default_c != nullptr);
            CHECK(default_j->bandwidth_mode == JammerBandwidthMode::LegacyCoverageFraction);
            CHECK(default_j->escort_cone_half_angle_deg == doctest::Approx(0.0));
            CHECK(default_c->chaff_drag_coeff_per_s == doctest::Approx(0.0));
            CHECK(default_c->chaff_wind_coupling == doctest::Approx(0.0));
            CHECK(default_c->flare_drag_coeff_per_s == doctest::Approx(0.0));
            CHECK(default_c->flare_gravity_mps2 == doctest::Approx(0.0));
        }

        // Reject malformed authored EW/decoy options atomically.
        const auto bad_file = dir / "ew_suite_bad.json";
        for (int defect = 0; defect < 10; ++defect) {
            CAPTURE(defect);
            json bad = authored_suite;
            if (defect == 0) bad["jammer"]["bandwidth_mode"] = "UnknownMode";
            if (defect == 1) bad["jammer"]["bandwidth_mode"] = 2;
            if (defect == 2) bad["jammer"]["bandwidth_mode"] = true;
            if (defect == 3) bad["jammer"]["escort_cone_half_angle_deg"] = -1.0;
            if (defect == 4) bad["jammer"]["escort_cone_half_angle_deg"] = 181.0;
            if (defect == 5) bad["countermeasures"]["chaff_drag_coeff_per_s"] = -0.1;
            if (defect == 6) bad["countermeasures"]["chaff_wind_coupling"] = -0.05;
            if (defect == 7) bad["countermeasures"]["chaff_wind_coupling"] = 1.25;
            if (defect == 8) bad["countermeasures"]["flare_drag_coeff_per_s"] = "fast";
            if (defect == 9) bad["countermeasures"]["flare_gravity_mps2"] = -9.81;
            {
                std::ofstream out(bad_file);
                out << bad;
            }
            std::vector<UnitDefinition> defs;
            std::string error;
            CHECK_FALSE(load_unit_definitions_json(bad_file.string(), defs, &error));
            CHECK_FALSE(error.empty());
        }
        std::filesystem::remove_all(dir);
    }
}
