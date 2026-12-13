#include "systems/systems/data_link_system.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <flecs.h>
#include <limits>
#include <map>
#include <spdlog/spdlog.h>
#include <unordered_map>
#include <utility>
#include <vector>

#include "components/command/legacy_command_bridge.h"
#include "components/domains/naval/platform/ship_platform.h"
#include "components/physics/geodesy.h"
#include "components/systems/comm.h"
#include "components/systems/data_link.h"
#include "components/systems/sensor.h"
#include "components/systems/track_management.h"
#include "core/interfaces/environment_model.h"
#include "systems/systems/comm_link_quality.h"

namespace {
inline double data_link_effective_height_m(flecs::entity entity, const Transform &transform) {
    double height_m = std::max(0.0, transform.z);
    if (const ShipPlatform *ship = entity.get<ShipPlatform>()) {
        height_m += std::max(0.0, ship->height_above_waterline_m);
    }
    return height_m;
}

struct NetworkSideBucketKey {
    int network_id = 0;
    int side = 0;
    bool operator<(const NetworkSideBucketKey &other) const noexcept {
        if (network_id != other.network_id) return network_id < other.network_id;
        return side < other.side;
    }
};

struct GridCellKey {
    std::int64_t cx = 0;
    std::int64_t cy = 0;
    bool operator==(const GridCellKey &other) const noexcept {
        return cx == other.cx && cy == other.cy;
    }
};

struct GridCellKeyHash {
    std::size_t operator()(const GridCellKey &k) const noexcept {
        const std::size_t h1 = std::hash<std::int64_t>{}(k.cx);
        const std::size_t h2 = std::hash<std::int64_t>{}(k.cy);
        return h1 ^ ((h2 << 13) | (h2 >> (sizeof(std::size_t) * 8 - 13)));
    }
};

inline bool
data_link_pair_is_eligible(const flecs::entity &sender_entity, const DataLink &sender_link,
                           const Transform &sender_trans, double sender_effective_height_m,
                           const flecs::entity &receiver_entity, const DataLink &receiver_link,
                           const Transform &receiver_trans, double receiver_effective_height_m,
                           const Alliance *sender_side, const Alliance *receiver_side) {
    if (sender_entity == receiver_entity) {
        return false;
    }
    if (!receiver_link.active) {
        return false;
    }
    if (sender_link.network_id != receiver_link.network_id) {
        return false;
    }
    if (!sender_side || !receiver_side || sender_side->side != receiver_side->side) {
        return false;
    }

    const double dx = sender_trans.x - receiver_trans.x;
    const double dy = sender_trans.y - receiver_trans.y;
    const double dz = sender_trans.z - receiver_trans.z;
    const double dist_km = std::sqrt(dx * dx + dy * dy + dz * dz) / 1000.0;
    if (dist_km > sender_link.max_range_km) {
        return false;
    }

    // Radio horizon over a smooth 4/3-effective earth (Geodetic Frame P3-A),
    // compared against the horizontal separation in the local frame.
    const double re =
        geodesy::effective_radius_m(geodesy::EarthModel{}, geodesy::kStandardRefractionFactor);
    const double horizon_m =
        geodesy::two_way_horizon_arc_m(re, sender_effective_height_m, receiver_effective_height_m);
    return std::sqrt(dx * dx + dy * dy) <= horizon_m;
}

inline double data_link_sender_local_support_window_s(const Sensor *sensor) {
    if (!sensor) {
        return 1.0;
    }
    return std::min(track_recent_local_support_window_s(sensor->scan_period),
                    std::max(1.0, sensor->track_memory_s));
}

} // namespace

void register_data_link_system(flecs::world &ecs) {
    // We run after SensorSystem to fuse the new contacts
    ecs.system<const DataLink, const Transform, const ContactList, const TrackDatabase,
               const Sensor>("DataLinkFusionSystem")
        .kind(flecs::OnUpdate)
        .run([](flecs::iter &it) {
            struct LinkNode {
                flecs::entity entity;
                const DataLink *link;
                const Transform *trans;
                const ContactList *contacts;
                const TrackDatabase *track_db;
                const Sensor *sensor;
                const Alliance *alliance;
                double effective_height_m;
            };
            std::vector<LinkNode> nodes;

            while (it.next()) {
                auto link = it.field<const DataLink>(0);
                auto trans = it.field<const Transform>(1);
                auto contacts = it.field<const ContactList>(2);
                auto track_db = it.field<const TrackDatabase>(3);
                auto sensor = it.field<const Sensor>(4);

                for (auto i : it) {
                    const flecs::entity e = it.entity(i);
                    nodes.push_back({e, &link[i], &trans[i], &contacts[i], &track_db[i], &sensor[i],
                                     e.get<Alliance>(), data_link_effective_height_m(e, trans[i])});
                }
            }

            if (nodes.empty()) {
                return;
            }

            const ecs_world_info_t *info = ecs_get_world_info(it.world().c_ptr());
            const double current_time = info ? static_cast<double>(info->world_time_total) : 0.0;
            const EnvironmentModelRef *env_ref = it.world().get<EnvironmentModelRef>();
            IEnvironmentModel *env = env_ref ? env_ref->model : nullptr;

            // Collect active jammers once only if at least one node enables SINR jamming coupling.
            bool any_sinr_enabled = false;
            for (const auto &node : nodes) {
                if (node.link->enable_jamming_sinr) {
                    any_sinr_enabled = true;
                    break;
                }
            }
            const std::vector<comm_link_quality::ActiveCommJammer> active_jammers =
                any_sinr_enabled
                    ? comm_link_quality::collect_active_comm_jammers(it.world(), current_time)
                    : std::vector<comm_link_quality::ActiveCommJammer>{};

            // Bucket active receivers by (network_id, side) and index with a 2D spatial hash
            // to replace the O(N^2) full peer scan while preserving deterministic order (#389).
            struct SpatialBucket {
                double cell_size_m = 25000.0;
                std::vector<std::size_t> node_indices;
                std::unordered_map<GridCellKey, std::vector<std::size_t>, GridCellKeyHash> cells;
            };
            std::map<NetworkSideBucketKey, SpatialBucket> buckets;
            for (std::size_t idx = 0; idx < nodes.size(); ++idx) {
                const auto &node = nodes[idx];
                if (!node.link->active || !node.alliance) {
                    continue;
                }
                const NetworkSideBucketKey key{node.link->network_id,
                                               static_cast<int>(node.alliance->side)};
                buckets[key].node_indices.push_back(idx);
            }
            for (auto &[key, bucket] : buckets) {
                double max_range_m = 0.0;
                for (const std::size_t idx : bucket.node_indices) {
                    if (std::isfinite(nodes[idx].link->max_range_km) &&
                        nodes[idx].link->max_range_km > 0.0) {
                        max_range_m = std::max(max_range_m, nodes[idx].link->max_range_km * 1000.0);
                    }
                }
                bucket.cell_size_m =
                    std::clamp(max_range_m > 0.0 ? max_range_m * 0.5 : 25000.0, 5000.0, 100000.0);
                for (const std::size_t idx : bucket.node_indices) {
                    const double x = nodes[idx].trans->x;
                    const double y = nodes[idx].trans->y;
                    const GridCellKey cell{
                        static_cast<std::int64_t>(std::floor(x / bucket.cell_size_m)),
                        static_cast<std::int64_t>(std::floor(y / bucket.cell_size_m))};
                    bucket.cells[cell].push_back(idx);
                }
            }

            std::vector<std::size_t> candidate_receivers;
            for (std::size_t sender_idx = 0; sender_idx < nodes.size(); ++sender_idx) {
                const auto &sender = nodes[sender_idx];
                if (!sender.link->active) continue;
                DataLink *sender_link_mut = sender.entity.get_mut<DataLink>();
                if (!sender_link_mut) {
                    continue;
                }
                sender_link_mut->reports_sent_last_update = 0;
                sender_link_mut->messages_sent_last_update = 0;
                sender_link_mut->reports_dropped_last_update = 0;
                sender_link_mut->messages_dropped_last_update = 0;

                const bool has_tracks = sender.track_db && !sender.track_db->tracks.empty();

                // Messaging remains a compatibility-only legacy command seam.
                ActionCommand *cmd = sender.entity.get_mut<ActionCommand>();
                const auto message_command = resolve_compatibility_message_command(sender.entity);
                const bool sending_msg = message_command.send;
                int report_budget_remaining = std::max(0, sender.link->max_reports_per_update);
                int message_budget_remaining = std::max(0, sender.link->max_messages_per_update);

                if ((!has_tracks && !sending_msg) || !sender.alliance) {
                    if (sending_msg && cmd) {
                        cmd->send_msg = false;
                    }
                    continue;
                }

                // Query deterministic spatial neighborhood inside sender's (network_id, side)
                // bucket.
                candidate_receivers.clear();
                const NetworkSideBucketKey bucket_key{sender.link->network_id,
                                                      static_cast<int>(sender.alliance->side)};
                const auto bucket_it = buckets.find(bucket_key);
                if (bucket_it != buckets.end()) {
                    const auto &bucket = bucket_it->second;
                    const double range_m = std::max(0.0, sender.link->max_range_km) * 1000.0;
                    const std::int64_t min_cx = static_cast<std::int64_t>(
                        std::floor((sender.trans->x - range_m) / bucket.cell_size_m));
                    const std::int64_t max_cx = static_cast<std::int64_t>(
                        std::floor((sender.trans->x + range_m) / bucket.cell_size_m));
                    const std::int64_t min_cy = static_cast<std::int64_t>(
                        std::floor((sender.trans->y - range_m) / bucket.cell_size_m));
                    const std::int64_t max_cy = static_cast<std::int64_t>(
                        std::floor((sender.trans->y + range_m) / bucket.cell_size_m));
                    // Guard against huge radius spanning too many cells: iterate bucket directly.
                    const std::int64_t span_x = max_cx - min_cx + 1;
                    const std::int64_t span_y = max_cy - min_cy + 1;
                    if (span_x <= 0 || span_y <= 0 ||
                        static_cast<std::size_t>(span_x) * static_cast<std::size_t>(span_y) >
                            bucket.node_indices.size()) {
                        candidate_receivers = bucket.node_indices;
                    } else {
                        for (std::int64_t cx = min_cx; cx <= max_cx; ++cx) {
                            for (std::int64_t cy = min_cy; cy <= max_cy; ++cy) {
                                const auto cell_it = bucket.cells.find(GridCellKey{cx, cy});
                                if (cell_it == bucket.cells.end()) {
                                    continue;
                                }
                                candidate_receivers.insert(candidate_receivers.end(),
                                                           cell_it->second.begin(),
                                                           cell_it->second.end());
                            }
                        }
                        std::sort(candidate_receivers.begin(), candidate_receivers.end());
                    }
                }

                auto link_quality_allows = [&](const LinkNode &receiver) {
                    const bool check_los =
                        sender.link->enable_terrain_los || receiver.link->enable_terrain_los;
                    const bool check_sinr =
                        sender.link->enable_jamming_sinr || receiver.link->enable_jamming_sinr;
                    if (!check_los && !check_sinr) {
                        return true;
                    }
                    const double threshold_db =
                        std::max(sender.link->sinr_threshold_db, receiver.link->sinr_threshold_db);
                    const double noise_w = std::max(sender.link->receiver_noise_floor_watts,
                                                    receiver.link->receiver_noise_floor_watts);
                    return comm_link_quality::link_passes_los_and_sinr(
                        *sender.trans, *receiver.trans, receiver.alliance, check_los, check_sinr,
                        sender.link->tx_power_watts, threshold_db, noise_w, active_jammers, env);
                };

                if (sending_msg) {
                    for (const std::size_t recv_idx : candidate_receivers) {
                        auto &receiver = nodes[recv_idx];
                        if (!data_link_pair_is_eligible(sender.entity, *sender.link, *sender.trans,
                                                        sender.effective_height_m, receiver.entity,
                                                        *receiver.link, *receiver.trans,
                                                        receiver.effective_height_m,
                                                        sender.alliance, receiver.alliance)) {
                            continue;
                        }

                        if (message_command.recipient != 0 &&
                            message_command.recipient != receiver.entity.id()) {
                            continue;
                        }

                        if (!link_quality_allows(receiver)) {
                            sender_link_mut->messages_dropped_last_update += 1;
                            sender_link_mut->messages_dropped_total += 1;
                            continue;
                        }

                        if (message_budget_remaining <= 0) {
                            sender_link_mut->messages_dropped_last_update += 1;
                            sender_link_mut->messages_dropped_total += 1;
                            continue;
                        }

                        CommQueue *q = receiver.entity.get_mut<CommQueue>();
                        if (!q) {
                            continue;
                        }

                        q->inbox.push_back({
                            sender.entity.id(),
                            message_command.recipient, // 0 if broadcast
                            static_cast<CommMsgType>(message_command.msg_type), message_command.arg,
                            0, // track_ref
                            sender.trans->x, sender.trans->y, sender.trans->z,
                            0.0,         // velocity_x
                            0.0,         // velocity_y
                            0.0,         // velocity_z
                            0.0,         // value (default 0 as ActionCommand doesn't have it)
                            0.0,         // quality
                            0,           // status_code
                            current_time // Actual Timestamp
                        });
                        --message_budget_remaining;
                        sender_link_mut->messages_sent_last_update += 1;
                        sender_link_mut->messages_sent_total += 1;
                        spdlog::trace("Msg delivered from {} to {}", sender.entity.id(),
                                      receiver.entity.id());
                    }
                }

                for (const std::size_t recv_idx : candidate_receivers) {
                    auto &receiver = nodes[recv_idx];
                    if (!data_link_pair_is_eligible(
                            sender.entity, *sender.link, *sender.trans, sender.effective_height_m,
                            receiver.entity, *receiver.link, *receiver.trans,
                            receiver.effective_height_m, sender.alliance, receiver.alliance)) {
                        continue;
                    }

                    if (has_tracks) {
                        CommQueue *q = receiver.entity.get_mut<CommQueue>();
                        if (q) {
                            const bool receiver_quality_ok = link_quality_allows(receiver);
                            const TrackDatabase *receiver_db = receiver.track_db;
                            const double sender_local_support_window_s =
                                data_link_sender_local_support_window_s(sender.sensor);
                            for (const auto &trk : sender.track_db->tracks) {
                                if (trk.status != TrackStatus::Confirmed) {
                                    continue;
                                }
                                if (trk.last_datalink_update_time >= 0.0) {
                                    continue;
                                }
                                if (!track_has_recent_local_support(
                                        trk, current_time, sender_local_support_window_s)) {
                                    continue;
                                }
                                bool should_report = true;
                                if (receiver_db != nullptr) {
                                    for (const auto &known : receiver_db->tracks) {
                                        const bool same_track =
                                            (known.entity_id != 0 &&
                                             known.entity_id == trk.entity_id) ||
                                            (known.track_id != 0 && known.track_id == trk.track_id);
                                        if (!same_track) {
                                            continue;
                                        }
                                        const double pos_dx = known.x - trk.x;
                                        const double pos_dy = known.y - trk.y;
                                        const double pos_dz = known.z - trk.z;
                                        const double vel_dx = known.vx - trk.vx;
                                        const double vel_dy = known.vy - trk.vy;
                                        const double vel_dz = known.vz - trk.vz;
                                        const double pos_delta_m = std::sqrt(
                                            pos_dx * pos_dx + pos_dy * pos_dy + pos_dz * pos_dz);
                                        const double vel_delta_mps = std::sqrt(
                                            vel_dx * vel_dx + vel_dy * vel_dy + vel_dz * vel_dz);
                                        const double since_last_dl =
                                            known.last_datalink_update_time < 0.0
                                                ? std::numeric_limits<double>::infinity()
                                                : (current_time - known.last_datalink_update_time);
                                        should_report = pos_delta_m > 500.0 ||
                                                        vel_delta_mps > 2.0 || since_last_dl >= 5.0;
                                        break;
                                    }
                                }
                                if (!should_report) {
                                    continue;
                                }
                                if (!receiver_quality_ok || report_budget_remaining <= 0) {
                                    sender_link_mut->reports_dropped_last_update += 1;
                                    sender_link_mut->reports_dropped_total += 1;
                                    continue;
                                }
                                q->inbox.push_back(
                                    {sender.entity.id(), receiver.entity.id(),
                                     CommMsgType::ReportTrack, trk.entity_id, trk.track_id, trk.x,
                                     trk.y, trk.z, trk.vx, trk.vy, trk.vz, 0.0, trk.quality,
                                     static_cast<int>(trk.classification), current_time});
                                --report_budget_remaining;
                                sender_link_mut->reports_sent_last_update += 1;
                                sender_link_mut->reports_sent_total += 1;
                            }
                        }
                    }
                }

                if (sending_msg && cmd) {
                    cmd->send_msg = false;
                }
            }
        });

    // Clear Inbox System (TTL-based Pruning)
    ecs.system<CommQueue>("ClearCommInbox").kind(flecs::PreUpdate).run([](flecs::iter &it) {
        const ecs_world_info_t *info = ecs_get_world_info(it.world().c_ptr());
        double time = info ? (double)info->world_time_total : 0.0;
        constexpr double kMessageTTL = 0.5; // Keep messages for 0.5s

        while (it.next()) {
            auto q = it.field<CommQueue>(0);
            for (auto i : it) {
                // Remove messages older than TTL
                std::erase_if(q[i].inbox, [time](const CommPacket &pkg) {
                    return (time - pkg.timestamp) > kMessageTTL;
                });
            }
        }
    });
}
