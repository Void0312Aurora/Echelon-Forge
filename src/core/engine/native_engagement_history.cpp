#include "core/engine/native_world_state_codec.h"

#include "core/engine/native_entity_reference.h"
#include "core/engine/simulation_kernel.h"
#include "core/engine/simulation_kernel_engagement_event_store.h"
#include "echelon_forge/kernel/hash.h"

#include <bit>
#include <concepts>
#include <cstdint>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

namespace runtime::contracts {

// Operation-private, same-build value. The actual recorder order matters for
// reverse lookups and eviction. The sorted public export is not a checkpoint.
// Nonzero entity references in this copy are slots in keys, never Flecs ids.
struct NativeEventHistory {
    RecentEngagementEvents rows;
    std::uint64_t next_id;
    std::uint64_t pending;
    double epoch_time;
    std::int64_t epoch_frame;
    std::vector<std::string> keys;
    std::string identity;
    std::string world_digest;
    std::string clock;
    std::uint64_t episode_seed;
    std::uint64_t step;
};

namespace {

SimulationKernelEngagementEventStore &require_store(IEngagementEventStore *store) {
    auto *actual = dynamic_cast<SimulationKernelEngagementEventStore *>(store);
    if (!actual) throw std::runtime_error("native_state_transfer.event_store_unsupported");
    return *actual;
}

// Traverse the maintained field lists for both rebinding and identity. The
// projection has fixed field order, length-delimited collections/strings and
// exact binary64 bits. It is neither a parser nor an external wire format.
template <typename Rebind> struct EventFields {
    Rebind rebind;
    std::string *facts;

    void value(std::integral auto number) {
        if (!facts) return;
        facts->append(std::to_string(number));
        facts->push_back(';');
    }
    void value(double number) { value(std::bit_cast<std::uint64_t>(number)); }
    void value(const std::string &text) {
        if (!facts) return;
        value(text.size());
        facts->append(text);
    }
    template <typename T> void value(std::vector<T> &values) {
        value(values.size());
        for (auto &item : values)
            value(item);
    }

#define EF_HISTORY_FIELD(type, name, default_value) value(row.name);
    void value(EngagementEntityRef &row) {
        rebind(row);
#define EF_ENGAGEMENT_ENTITY_REF_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/engagement/engagement_entity_ref.inc"
    }
    void value(LethalityChainHeader &row) {
#define EF_LETHALITY_CHAIN_HEADER_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/engagement/lethality_chain_header.inc"
    }
    void value(NearestApproachEvent &row) {
#define EF_NEAREST_APPROACH_EVENT_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/engagement/nearest_approach_event.inc"
    }
    void value(FuzeEvaluationEvent &row) {
#define EF_FUZE_EVALUATION_EVENT_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/engagement/fuze_evaluation_event.inc"
    }
    void value(WarheadMechanismEvent &row) {
#define EF_WARHEAD_MECHANISM_EVENT_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/engagement/warhead_mechanism_event.inc"
    }
    void value(SpatialCoverageEvent &row) {
#define EF_SPATIAL_COVERAGE_EVENT_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/engagement/spatial_coverage_event.inc"
    }
    void value(ComponentLoadEvent &row) {
#define EF_COMPONENT_LOAD_EVENT_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/damage/component_load_event.inc"
    }
    void value(ComponentDamageEvent &row) {
#define EF_COMPONENT_DAMAGE_EVENT_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/damage/component_damage_event.inc"
    }
    void value(PlatformConsequenceEvent &row) {
#define EF_PLATFORM_CONSEQUENCE_EVENT_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/damage/platform_consequence_event.inc"
    }
    void value(StructuralBreakupEvent &row) {
#define EF_STRUCTURAL_BREAKUP_EVENT_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/damage/structural_breakup_event.inc"
    }
    void value(LifecycleTransitionEvent &row) {
#define EF_LIFECYCLE_TRANSITION_EVENT_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/damage/lifecycle_transition_event.inc"
    }
    void value(TrainingProjectionEvent &row) {
#define EF_TRAINING_PROJECTION_EVENT_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/damage/training_projection_event.inc"
    }
    void value(ComponentMechanismLoadRow &row) {
#define EF_COMPONENT_MECHANISM_LOAD_ROW_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/damage/component_mechanism_load_row.inc"
    }
    void value(ComponentResponseRow &row) {
#define EF_COMPONENT_RESPONSE_ROW_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/damage/component_response_row.inc"
    }
    void value(LaunchEvent &row) {
#define EF_LAUNCH_EVENT_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/engagement/launch_event.inc"
    }
    void value(EffectsEvent &row) {
#define EF_EFFECTS_EVENT_FIELD EF_HISTORY_FIELD
#define EF_EFFECTS_EVENT_RESULT_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/damage/effects_event_fields.inc"
#undef EF_EFFECTS_EVENT_FIELD
#undef EF_EFFECTS_EVENT_RESULT_FIELD
    }
    void value(DamageReport &row) {
#define EF_DAMAGE_REPORT_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/damage/damage_report.inc"
    }
    void value(DiagnosticsTrace &row) {
#define EF_DIAGNOSTICS_TRACE_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/engagement/diagnostics_trace.inc"
    }
    void value(RecentEngagementEvents &row) {
#define EF_RECENT_ENGAGEMENT_EVENTS_FIELD EF_HISTORY_FIELD
#include "runtime/contracts/detail/engagement/recent_engagement_events.inc"
    }
#undef EF_HISTORY_FIELD
};

} // namespace

NativeEventCapture NativeWorldStateCodec::capture_events(SimulationKernel &kernel,
                                                         const NativeWorldCapture &world,
                                                         const std::string &clock,
                                                         std::uint64_t step) {
    const auto &store = require_store(kernel.engagement_event_store());
    auto history = std::make_shared<NativeEventHistory>();
    history->rows = store.recent_engagement_events_;
    history->next_id = store.next_engagement_event_id_;
    history->pending = store.pending_effects_launch_event_id_;
    history->epoch_time = store.recent_engagement_event_epoch_time_s_;
    history->epoch_frame = store.recent_engagement_event_epoch_frame_;
    history->world_digest = echelon_forge::kernel::sha256_hex(world.payload);
    history->clock = clock;
    history->step = step;
    history->episode_seed = world.episode_seed;

    // First use in the fixed traversal defines slot order. No iteration order
    // or address from the local index contributes to the history identity.
    std::unordered_map<std::uint64_t, std::string_view> live;
    std::unordered_map<std::uint64_t, std::uint64_t> slots;
    auto bind = [&](EngagementEntityRef &ref) {
        if (ref.world_index != 0)
            throw std::runtime_error("native_state_transfer.foreign_event_reference");
        const auto raw = ref.entity_id;
        if (!raw) return;
        if (live.empty()) {
            for (const auto &[key, id] : world.local_ids_by_key)
                live.emplace(id, key);
        }
        if (const auto found = live.find(raw); found != live.end()) {
            const auto [slot, inserted] = slots.emplace(raw, history->keys.size() + 1);
            if (inserted) history->keys.emplace_back(found->second);
            ref.entity_id = slot->second;
        } else if (entity_transfer::retired_in_range(kernel.ecs.c_ptr(), raw)) {
            ref.entity_id = 0;
        } else {
            throw std::runtime_error("native_state_transfer.unresolved_event_reference");
        }
    };
    std::string facts = "native.event-history.v1;";
    EventFields projection{bind, &facts};
    projection.value(history->next_id);
    projection.value(history->pending);
    projection.value(history->epoch_time);
    projection.value(history->epoch_frame);
    projection.value(history->rows);
    projection.value(history->keys);
    history->identity = echelon_forge::kernel::sha256_hex(facts);
    return {history->identity, std::move(history)};
}

void NativeWorldStateCodec::require_event_receiver(SimulationKernel &kernel,
                                                   const NativeWorldTransfer &transfer) {
    const auto &store = require_store(kernel.engagement_event_store());
    const auto &history = transfer.events.history;
    bool has_records = false;
#define EF_RECENT_ENGAGEMENT_EVENTS_FIELD(type, name, default_value)                               \
    has_records = has_records || !store.recent_engagement_events_.name.empty();
#include "runtime/contracts/detail/engagement/recent_engagement_events.inc"
    // Recording through the published service need not mark the ECS dirty.
    // Check it independently before installing any catalog, rows or clock.
    if (has_records || store.next_engagement_event_id_ != 1 ||
        store.pending_effects_launch_event_id_ != 0 ||
        store.recent_engagement_event_epoch_time_s_ != 0 ||
        store.recent_engagement_event_epoch_frame_ != 0) {
        throw std::invalid_argument("native_state_transfer.event_receiver_not_pristine");
    }
    if (!history || history->identity != transfer.events.identity ||
        history->step != transfer.step || history->episode_seed != transfer.episode_seed ||
        history->clock != transfer.clock ||
        history->world_digest != echelon_forge::kernel::sha256_hex(transfer.world)) {
        throw std::invalid_argument("native_state_transfer.event_history_mismatch");
    }
}

void NativeWorldStateCodec::install_events(SimulationKernel &kernel,
                                           const NativeEventHistory &history,
                                           const NativeLocalEntityIndex &restored) {
    auto &store = require_store(kernel.engagement_event_store());
    auto rows = history.rows;
    auto bind = [&](EngagementEntityRef &ref) {
        if (!ref.entity_id) return;
        const auto &key = history.keys.at(ref.entity_id - 1);
        ref.entity_id = restored.at(key);
    };
    EventFields{bind, nullptr}.value(rows);
    store.recent_engagement_events_ = std::move(rows);
    store.next_engagement_event_id_ = history.next_id;
    store.pending_effects_launch_event_id_ = history.pending;
    store.recent_engagement_event_epoch_time_s_ = history.epoch_time;
    store.recent_engagement_event_epoch_frame_ = history.epoch_frame;
}

} // namespace runtime::contracts
