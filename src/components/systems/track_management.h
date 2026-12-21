#pragma once

#include <algorithm>
#include <vector>
#include <cstdint>
#include "components/basic/common.h"

enum class TrackSource {
    None = 0,
    Radar,
    RWR,
    DataLink,
    Fused, // Merged from multiple sources
    Sonar
};

enum class TrackClass { Unknown = 0, Friendly, Hostile, Neutral };

enum class TrackStatus { Tentative = 0, Confirmed, Coasted };

enum class TrackUsability {
    None = 0, // Not suitable for tactical use yet
    Advisory, // Situationally useful, but stale / not for weapons-quality actions
    Tactical  // Fresh enough for tactical cueing / action gating
};

// Independent IFF/NCTR identification state machine (#387).
enum class TrackIdentificationState : int {
    Unknown = 0,
    PendingIFF,
    IFFConfirmedFriendly,
    NCTRSuspectHostile,
    NCTRConfirmedHostile,
    Ambiguous
};

struct SystemTrack {
    uint64_t track_id;
    uint64_t
        entity_id; // True ID in legacy mode; 0 when kinematic association decouples track identity.

    double x, y, z;    // Estimated Position
    double vx, vy, vz; // Estimated Velocity

    double range;
    double azimuth;
    double elevation;

    TrackSource main_source;
    TrackSource local_source = TrackSource::None;
    TrackClass classification;
    TrackStatus status = TrackStatus::Tentative;

    double confidence; // 0.0 - 1.0
    double time_since_update;
    double quality = 0.0;
    int confirm_hit_count = 0;
    int confirm_miss_count = 0;
    int confirm_window_progress = 0;
    double last_local_update_time = -1.0;
    double last_datalink_update_time = -1.0;
    double alpha_beta_alpha = 0.65;
    double alpha_beta_beta = 0.12;
    bool iff_known = false;
    double classification_confidence = 0.0;
    TrackIdentificationState id_state = TrackIdentificationState::Unknown;
    int nctr_observations = 0;
    uint64_t provenance_entity_id = 0; // Optional non-association provenance for reports/replay.
};

// Component attached to the Agent/Aircraft
struct TrackDatabase {
    std::vector<SystemTrack> tracks;
    std::vector<SystemTrack> tentative_tracks;
    // Configuration
    double fusion_radius_m = 1000.0; // Correlate within 1km
    int max_tracks = 32;
    // Opt-in kinematic association and independent IFF/NCTR state machine (#387).
    // Default false preserves existing qualification/replay baselines.
    // Namespace contract:
    // - kinematic_association_enabled == false: legacy world-scoped entity_id
    //   namespace (track_id mirrors entity_id unless entity_id == 0).
    // - kinematic_association_enabled == true: track_id is strictly database-local
    //   (allocated from next_local_track_id per TrackDatabase) and entity_id == 0.
    //   Numeric track_id values MUST NOT be compared across distinct databases.
    bool kinematic_association_enabled = false;
    bool independent_iff_nctr_enabled = false;
    double association_gate_mahalanobis_sq = 9.0; // ~3-sigma 3D gate
    double association_pos_sigma_m = 350.0;
    double nctr_max_range_m = 45000.0;
    int nctr_confirm_observations = 2;
    uint64_t next_local_track_id = 1;
};

constexpr double kTrackAdvisoryQualityThreshold = 0.35;
constexpr double kTrackAdvisoryConfidenceThreshold = 0.35;
constexpr double kTrackTacticalQualityThreshold = 0.60;
constexpr double kTrackTacticalConfidenceThreshold = 0.60;
constexpr double kTrackRecentDataLinkSupportWindowS = 5.0;
constexpr double kTrackDropGraceMinS = 10.0;

inline uint64_t allocate_unique_local_track_id(TrackDatabase &db) {
    if (db.next_local_track_id == 0) {
        db.next_local_track_id = 1;
    }
    auto id_in_use = [&](uint64_t candidate) {
        for (const auto &t : db.tracks) {
            if (t.track_id == candidate) {
                return true;
            }
        }
        for (const auto &t : db.tentative_tracks) {
            if (t.track_id == candidate) {
                return true;
            }
        }
        return false;
    };
    while (id_in_use(db.next_local_track_id)) {
        ++db.next_local_track_id;
    }
    return db.next_local_track_id++;
}

inline bool track_kinematically_matches_state(const SystemTrack &track, double x, double y,
                                              double z, double fusion_radius_m) {
    const double radius = std::max(0.0, fusion_radius_m);
    const double dx = track.x - x;
    const double dy = track.y - y;
    const double dz = track.z - z;
    return std::isfinite(dx) && std::isfinite(dy) && std::isfinite(dz) &&
           (dx * dx + dy * dy + dz * dz) <= radius * radius;
}

// Cross-database track identity matcher enforcing the track_id namespace contract:
// whenever either database uses database-local track IDs (kinematic mode) or either
// record carries no world-scoped entity_id (entity_id == 0), numeric track_id values
// belong to independent local counters and must never be compared across databases.
inline bool cross_database_tracks_match(const SystemTrack &local_track,
                                        const TrackDatabase &local_db,
                                        const SystemTrack &remote_track,
                                        const TrackDatabase &remote_db) {
    if (local_db.kinematic_association_enabled || remote_db.kinematic_association_enabled ||
        local_track.entity_id == 0 || remote_track.entity_id == 0) {
        const double radius_m = std::max(local_db.fusion_radius_m, remote_db.fusion_radius_m);
        return track_kinematically_matches_state(local_track, remote_track.x, remote_track.y,
                                                 remote_track.z, radius_m);
    }
    return local_track.entity_id == remote_track.entity_id ||
           (local_track.track_id != 0 && local_track.track_id == remote_track.track_id);
}

inline bool track_source_is_local(TrackSource source) {
    return source == TrackSource::Radar || source == TrackSource::RWR ||
           source == TrackSource::Sonar;
}

inline double track_recent_local_support_window_s(double scan_period_s) {
    return std::max(1.0, scan_period_s * 1.5);
}

inline bool track_has_recent_local_support(const SystemTrack &track, double current_time,
                                           double local_support_window_s) {
    return track_source_is_local(track.local_source) && track.last_local_update_time >= 0.0 &&
           (current_time - track.last_local_update_time) <= local_support_window_s;
}

inline bool track_has_recent_datalink_support(
    const SystemTrack &track, double current_time,
    double datalink_support_window_s = kTrackRecentDataLinkSupportWindowS) {
    return track.last_datalink_update_time >= 0.0 &&
           (current_time - track.last_datalink_update_time) <= datalink_support_window_s;
}

inline bool track_has_local_geometry_this_update(const SystemTrack &track, double current_time) {
    return track.last_local_update_time >= 0.0 &&
           std::abs(track.last_local_update_time - current_time) <= 1.0e-6;
}

inline TrackSource
resolved_track_source(const SystemTrack &track, double current_time, double local_support_window_s,
                      double datalink_support_window_s = kTrackRecentDataLinkSupportWindowS) {
    const bool has_local =
        track_has_recent_local_support(track, current_time, local_support_window_s);
    const bool has_datalink =
        track_has_recent_datalink_support(track, current_time, datalink_support_window_s);
    if (has_local && has_datalink) {
        return TrackSource::Fused;
    }
    if (has_local) {
        return track.local_source;
    }
    if (has_datalink) {
        return TrackSource::DataLink;
    }
    if (track_source_is_local(track.local_source)) {
        return track.local_source;
    }
    if (track.last_datalink_update_time >= 0.0) {
        return TrackSource::DataLink;
    }
    if (track.main_source != TrackSource::Fused) {
        return track.main_source;
    }
    return TrackSource::None;
}

inline void
refresh_track_source(SystemTrack &track, double current_time, double local_support_window_s,
                     double datalink_support_window_s = kTrackRecentDataLinkSupportWindowS) {
    track.main_source = resolved_track_source(track, current_time, local_support_window_s,
                                              datalink_support_window_s);
}

inline bool track_source_supports_positive_iff(TrackSource source) {
    return source == TrackSource::DataLink || source == TrackSource::Fused;
}

inline bool track_has_any_recent_support(
    const SystemTrack &track, double current_time, double local_support_window_s,
    double datalink_support_window_s = kTrackRecentDataLinkSupportWindowS) {
    return track_has_recent_local_support(track, current_time, local_support_window_s) ||
           track_has_recent_datalink_support(track, current_time, datalink_support_window_s);
}

inline double default_classification_confidence(TrackSource source, TrackClass classification,
                                                bool iff_known) {
    if (classification == TrackClass::Unknown) {
        return 0.0;
    }
    if (iff_known) {
        return 0.90;
    }
    switch (source) {
    case TrackSource::RWR:
        return 0.25;
    case TrackSource::Sonar:
        return 0.30;
    case TrackSource::Radar:
        return 0.35;
    case TrackSource::DataLink:
    case TrackSource::Fused:
        return 0.90;
    case TrackSource::None:
    default:
        return 0.20;
    }
}

inline void refresh_track_identification(
    SystemTrack &track, double current_time,
    double datalink_support_window_s = kTrackRecentDataLinkSupportWindowS) {
    const bool inferred_iff =
        track.classification != TrackClass::Unknown &&
        track_has_recent_datalink_support(track, current_time, datalink_support_window_s) &&
        track_source_supports_positive_iff(track.main_source);
    track.iff_known = inferred_iff;

    if (track.classification == TrackClass::Unknown && !track.iff_known) {
        track.classification_confidence = 0.0;
        return;
    }

    track.classification_confidence =
        default_classification_confidence(track.main_source, track.classification, track.iff_known);
}

// Independent IFF/NCTR state transition helper (#387): evolves identification
// state strictly from explicit IFF/NCTR/report identification evidence without
// reading truth Alliance directly or promoting ordinary detections merely
// because they repeat.
inline void update_independent_iff_nctr_identification(
    SystemTrack &track, double current_time, bool association_ambiguous, bool iff_friendly_response,
    bool nctr_evidence_present, TrackClass nctr_suggested_class, double nctr_max_range_m,
    int nctr_confirm_observations, TrackClass explicit_report_class = TrackClass::Unknown,
    double datalink_support_window_s = kTrackRecentDataLinkSupportWindowS) {
    (void)current_time;
    (void)datalink_support_window_s;

    if (association_ambiguous) {
        track.id_state = TrackIdentificationState::Ambiguous;
        track.iff_known = false;
        track.classification = TrackClass::Unknown;
        track.nctr_observations = 0;
        track.classification_confidence = std::min(track.classification_confidence, 0.20);
        return;
    }

    if (iff_friendly_response || explicit_report_class == TrackClass::Friendly) {
        track.id_state = TrackIdentificationState::IFFConfirmedFriendly;
        track.iff_known = true;
        track.classification = TrackClass::Friendly;
        track.classification_confidence = std::max(track.classification_confidence, 0.92);
        return;
    }

    if (explicit_report_class == TrackClass::Hostile) {
        track.id_state = TrackIdentificationState::NCTRConfirmedHostile;
        track.iff_known = true;
        track.classification = TrackClass::Hostile;
        track.classification_confidence = std::max(track.classification_confidence, 0.85);
        return;
    }

    if (explicit_report_class == TrackClass::Neutral) {
        track.iff_known = true;
        track.classification = TrackClass::Neutral;
        track.classification_confidence = std::max(track.classification_confidence, 0.85);
        return;
    }

    if (nctr_evidence_present && nctr_suggested_class != TrackClass::Unknown && track.range > 0.0 &&
        track.range <= std::max(1.0, nctr_max_range_m)) {
        track.nctr_observations += 1;
        const int required = std::max(1, nctr_confirm_observations);
        const double progress = std::clamp(
            static_cast<double>(track.nctr_observations) / static_cast<double>(required), 0.0, 1.0);
        if (track.nctr_observations >= required) {
            track.classification = nctr_suggested_class;
            track.iff_known = true;
            if (nctr_suggested_class == TrackClass::Hostile) {
                track.id_state = TrackIdentificationState::NCTRConfirmedHostile;
            } else if (nctr_suggested_class == TrackClass::Friendly) {
                track.id_state = TrackIdentificationState::IFFConfirmedFriendly;
            }
            track.classification_confidence = std::max(track.classification_confidence, 0.80);
        } else {
            if (nctr_suggested_class == TrackClass::Hostile) {
                track.id_state = TrackIdentificationState::NCTRSuspectHostile;
            } else if (track.id_state == TrackIdentificationState::Unknown) {
                track.id_state = TrackIdentificationState::PendingIFF;
            }
            track.classification = TrackClass::Unknown;
            track.iff_known = false;
            track.classification_confidence =
                std::max(track.classification_confidence, 0.40 * progress);
        }
        return;
    }

    // No explicit identification evidence in this update: never promote an
    // unknown observation to a confirmed identity merely because detections repeat.
    if (track.id_state == TrackIdentificationState::Unknown) {
        track.id_state = TrackIdentificationState::PendingIFF;
    }
    if (!track.iff_known) {
        track.classification = TrackClass::Unknown;
        track.classification_confidence = std::min(track.classification_confidence, 0.25);
    }
}

inline double track_drop_timeout_s(double track_memory_s, double scan_period_s) {
    return std::max(kTrackDropGraceMinS, std::max(track_memory_s * 2.0, scan_period_s * 3.0));
}

inline TrackUsability track_usability_from_semantics(TrackStatus status, double quality,
                                                     double confidence) {
    if (status == TrackStatus::Tentative) {
        return TrackUsability::None;
    }
    if (quality < kTrackAdvisoryQualityThreshold ||
        confidence < kTrackAdvisoryConfidenceThreshold) {
        return TrackUsability::None;
    }
    if (status == TrackStatus::Coasted) {
        return TrackUsability::Advisory;
    }
    if (quality >= kTrackTacticalQualityThreshold &&
        confidence >= kTrackTacticalConfidenceThreshold) {
        return TrackUsability::Tactical;
    }
    return TrackUsability::Advisory;
}

inline TrackUsability track_usability_for(const SystemTrack &track) {
    return track_usability_from_semantics(track.status, track.quality, track.confidence);
}

inline bool track_is_tactically_usable(const SystemTrack &track) {
    return track_usability_for(track) == TrackUsability::Tactical;
}
