#include "systems/systems/sensor_system.h"

#include "components/basic/common.h"
#include "components/systems/sensor.h"
#include "core/interfaces/sensor_model.h"

#include <spdlog/spdlog.h>

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstdint>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <unordered_set>
#include <vector>

namespace sensor_scan {
namespace {
struct ExecutionState {
    bool active = false;
    bool failed = false;
    std::string reason;
    void fail(const char *detail) noexcept {
        if (failed) return;
        failed = true;
        try {
            reason = detail;
        } catch (...) {
            reason.clear();
        }
    }
};
ExecutionState *execution(const flecs::world &world) {
    const auto id = ecs_lookup(world.c_ptr(), "SensorSystem");
    if (!id) return nullptr;
    const auto *system = ecs_system_get(world.c_ptr(), id);
    if (!system || !system->ctx) throw std::logic_error("sensor scan execution context is missing");
    return static_cast<ExecutionState *>(system->ctx);
}
void require(bool value, const char *reason) {
    if (!value) throw std::runtime_error(reason);
}
template <typename... Values> void require_finite(Values... values) {
    require((std::isfinite(values) && ...), "sensor scan consumed input/output must be finite");
}
auto values(const Transform &v) {
    return std::array{v.x, v.y, v.z, v.heading, v.pitch, v.roll};
}
auto values(const Sensor &v) {
    return std::array{v.max_range,
                      v.fov_deg,
                      v.scan_period,
                      v.last_scan_time,
                      v.detection_prob,
                      v.range_power,
                      v.bearing_noise_std,
                      v.range_noise_std,
                      v.track_memory_s,
                      v.aspect_influence,
                      v.doppler_notch_width,
                      v.reference_snr_db,
                      v.reference_range_m,
                      v.reference_rcs_m2,
                      v.pfa,
                      v.velocity_noise_std,
                      v.alpha_beta_alpha,
                      v.alpha_beta_beta,
                      v.antenna_height_m,
                      v.target_height_bias_m,
                      v.sea_clutter_sensitivity,
                      v.sea_state_loss_per_level,
                      v.ducting_gain_factor,
                      v.ducting_max_bonus_m,
                      v.bearing_only_min_range_m,
                      v.rf_eirp_watts,
                      v.rf_frequency_mhz,
                      v.rf_bandwidth_mhz};
}
auto values(const Detection &v) {
    return std::array{v.range,           v.bearing, v.elevation,           v.closing_speed,
                      v.signal_strength, v.snr_db,  v.detection_prob_used, v.measured_vr,
                      v.timestamp};
}
template <typename T> bool same_values(const T &a, const T &b) {
    const auto left = values(a), right = values(b);
    for (std::size_t i = 0; i < left.size(); ++i)
        if (std::bit_cast<std::uint64_t>(left[i]) != std::bit_cast<std::uint64_t>(right[i]))
            return false;
    return true;
}
bool same(const Sensor &a, const Sensor &b) {
    return same_values(a, b) && a.confirm_hits_m == b.confirm_hits_m &&
           a.confirm_window_n == b.confirm_window_n &&
           a.environment_domain == b.environment_domain && a.enable_ducting == b.enable_ducting &&
           a.sea_clutter_enabled == b.sea_clutter_enabled && a.bearing_only == b.bearing_only &&
           a.type == b.type;
}
bool same(const Detection &a, const Detection &b) {
    return same_values(a, b) && a.target_id == b.target_id && a.sensor_type == b.sensor_type &&
           a.local_sensor_hit == b.local_sensor_hit &&
           a.iff_response_received == b.iff_response_received &&
           a.iff_friendly_confirmed == b.iff_friendly_confirmed &&
           a.nctr_evidence_present == b.nctr_evidence_present &&
           a.nctr_suggested_class == b.nctr_suggested_class;
}
bool same(const ContactList &a, const ContactList &b) {
    if (a.contacts.size() != b.contacts.size()) return false;
    for (std::size_t i = 0; i < a.contacts.size(); ++i)
        if (!same(a.contacts[i], b.contacts[i])) return false;
    return true;
}
bool same(const MountedSensors &a, const MountedSensors &b) {
    if (a.mounts.size() != b.mounts.size()) return false;
    for (std::size_t i = 0; i < a.mounts.size(); ++i)
        if (a.mounts[i].label != b.mounts[i].label || !same(a.mounts[i].sensor, b.mounts[i].sensor))
            return false;
    return true;
}
template <typename T> std::optional<T> copied(flecs::entity entity) {
    const auto *v = entity.get<T>();
    return v ? std::optional<T>(*v) : std::nullopt;
}
template <typename T> bool same_optional(const std::optional<T> &prior, const T *now) {
    return prior.has_value() == bool(now) && (!prior || same(*prior, *now));
}
bool prefer_detection_over_existing(const Detection &candidate, const Detection &existing) {
    const bool candidate_has_range = candidate.range > 1.0;
    const bool existing_has_range = existing.range > 1.0;
    if (candidate_has_range != existing_has_range) return candidate_has_range;
    if (candidate.sensor_type != existing.sensor_type) {
        if (candidate.sensor_type == static_cast<int>(SensorType::Radar)) return true;
        if (existing.sensor_type == static_cast<int>(SensorType::Radar)) return false;
    }
    if (std::abs(candidate.signal_strength - existing.signal_strength) > 1.0e-9)
        return candidate.signal_strength > existing.signal_strength;
    return candidate.timestamp >= existing.timestamp;
}
struct Candidate {
    flecs::entity entity;
    Transform transform;
    ContactList prior;
    std::optional<Sensor> sensor;
    std::optional<MountedSensors> mounted;
    ContactList contacts;
    std::optional<Sensor> next_sensor;
    std::optional<MountedSensors> next_mounted;
    ContactList *target_contacts = nullptr;
    Sensor *target_sensor = nullptr;
    MountedSensors *target_mounted = nullptr;
};
void compute(Candidate &c, flecs::world &world, ISensorModel &model, double time) {
    for (double x : values(c.transform))
        require_finite(x);
    for (const auto &det : c.prior.contacts)
        for (double x : values(det))
            require_finite(x);
    double memory = 0;
    auto remember = [&](const Sensor &s) {
        require_finite(s.track_memory_s, s.scan_period, s.last_scan_time);
        memory = std::max(memory, s.track_memory_s);
    };
    if (c.sensor) remember(*c.sensor);
    if (c.mounted)
        for (const auto &m : c.mounted->mounts)
            remember(m.sensor);
    std::vector<Detection> fresh;
    bool scanned = false;
    auto scan_one = [&](Sensor &sensor) {
        const double elapsed = time - sensor.last_scan_time;
        if (sensor.last_scan_time >= 0 && elapsed < sensor.scan_period) return;
        for (double x : values(sensor))
            require_finite(x);
        sensor.last_scan_time = time;
        ContactList out;
        model.scan(world, c.entity, c.transform, sensor, out, time);
        scanned = true;
        for (const auto &det : out.contacts) {
            for (double x : values(det))
                require_finite(x);
            const auto found = std::find_if(fresh.begin(), fresh.end(), [&](const Detection &v) {
                return v.target_id == det.target_id;
            });
            if (found == fresh.end())
                fresh.push_back(det);
            else if (prefer_detection_over_existing(det, *found))
                *found = det;
        }
    };
    if (c.next_sensor) scan_one(*c.next_sensor);
    if (c.next_mounted)
        for (auto &m : c.next_mounted->mounts)
            scan_one(m.sensor);
    if (!scanned) {
        if (memory > 0)
            std::erase_if(c.contacts.contacts,
                          [&](const Detection &d) { return time - d.timestamp > memory; });
        return;
    }
    std::unordered_set<std::uint64_t> seen;
    std::vector<Detection> merged;
    merged.reserve(fresh.size() + c.prior.contacts.size());
    for (const auto &det : fresh) {
        merged.push_back(det);
        seen.insert(det.target_id);
    }
    if (memory > 0)
        for (const auto &det : c.prior.contacts)
            if (!seen.contains(det.target_id) && time - det.timestamp <= memory)
                merged.push_back(det);
    c.contacts.contacts.swap(merged);
}
} // namespace

void require_quiescent(const flecs::world &world) {
    const auto *state = execution(world);
    if (!state) return;
    if (state->active) throw std::logic_error("sensor scan publication is active");
    if (state->failed)
        throw std::runtime_error("sensor_scan execution failed: " +
                                 (state->reason.empty() ? "latched owner failure" : state->reason));
}
void require_resettable(const flecs::world &world) {
    const auto *state = execution(world);
    require(!state || !state->active, "sensor scan reset during publication");
}
void reset_execution(flecs::world &world) {
    auto *state = execution(world);
    if (!state) return;
    require_resettable(world);
    *state = {};
}
} // namespace sensor_scan

void register_sensor_system(flecs::world &ecs) {
    using namespace sensor_scan;
    auto state = std::make_shared<ExecutionState>();
    ecs.system<Transform, ContactList>("SensorSystem")
        .kind(flecs::OnUpdate)
        .ctx(state.get())
        .run([state](flecs::iter &it) noexcept {
            if (state->active || state->failed) {
                it.fini();
                return;
            }
            state->active = true;
            try {
                std::vector<Candidate> candidates;
                while (it.next()) {
                    const auto transforms = it.field<Transform>(0);
                    const auto contacts = it.field<ContactList>(1);
                    for (auto i : it) {
                        if (state->failed) continue;
                        try {
                            auto sensor = copied<Sensor>(it.entity(i));
                            auto mounted = copied<MountedSensors>(it.entity(i));
                            if (!sensor && (!mounted || mounted->mounts.empty())) continue;
                            candidates.push_back({it.entity(i), transforms[i], contacts[i], sensor,
                                                  mounted, contacts[i], sensor, mounted});
                        } catch (const std::exception &error) {
                            state->fail(error.what());
                        } catch (...) {
                            state->fail("unknown sensor scan preparation failure");
                        }
                    }
                }
                if (!state->failed && !candidates.empty()) {
                    const auto *ref = it.world().get<SensorModelRef>();
                    ISensorModel *model = ref ? ref->model : nullptr;
                    if (!model) {
                        spdlog::warn("Sensor model not configured; skipping scan.");
                    } else {
                        const auto *info = ecs_get_world_info(it.world().c_ptr());
                        const double time = info ? double(info->world_time_total) : 0;
                        require_finite(time);
                        auto world = it.world();
                        for (auto &c : candidates)
                            compute(c, world, *model, time);
                        const auto *current = it.world().get<SensorModelRef>();
                        require((current ? current->model : nullptr) == model,
                                "sensor scan provider changed during sampling");
                        for (auto &c : candidates) {
                            require(c.entity.is_alive(),
                                    "sensor scan source retired during sampling");
                            const auto *transform = c.entity.get<Transform>();
                            c.target_contacts = c.entity.get_mut<ContactList>();
                            c.target_sensor =
                                c.entity.has<Sensor>() ? c.entity.get_mut<Sensor>() : nullptr;
                            c.target_mounted = c.entity.has<MountedSensors>()
                                                   ? c.entity.get_mut<MountedSensors>()
                                                   : nullptr;
                            require(transform && same_values(*transform, c.transform) &&
                                        c.target_contacts && same(c.prior, *c.target_contacts) &&
                                        same_optional(c.sensor, c.target_sensor) &&
                                        same_optional(c.mounted, c.target_mounted),
                                    "sensor scan local source changed during sampling");
                        }
                        // No allocation/provider/query after the first publication.
                        // Only scan clocks and contact vectors belong to this owner;
                        // model RWR/ESM side effects are not rolled back or claimed atomic.
                        for (auto &c : candidates) {
                            if (c.target_sensor)
                                c.target_sensor->last_scan_time = c.next_sensor->last_scan_time;
                            if (c.target_mounted)
                                for (std::size_t i = 0; i < c.next_mounted->mounts.size(); ++i)
                                    c.target_mounted->mounts[i].sensor.last_scan_time =
                                        c.next_mounted->mounts[i].sensor.last_scan_time;
                            c.target_contacts->contacts.swap(c.contacts.contacts);
                        }
                    }
                }
            } catch (const std::exception &error) {
                state->fail(error.what());
            } catch (...) {
                state->fail("unknown sensor scan failure");
            }
            state->active = false;
        });
}
