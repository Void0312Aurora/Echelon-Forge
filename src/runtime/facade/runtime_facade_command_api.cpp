#include "runtime/facade/runtime_facade_internal.h"

#include <limits>
#include <vector>

void RuntimeFacade::set_pilot_actions_batch(
    const std::vector<WorldPilotActionAssignment> &assignments) {
    (void)runtime_->inject(runtime::backend::InputBatch{.pilot_actions = assignments});
}

void RuntimeFacade::set_command_links_batch(
    const std::vector<WorldCommandLinkAssignment> &assignments) {
    (void)runtime_->inject(runtime::backend::InputBatch{.command_links = assignments});
}

std::vector<LaunchEvent>
RuntimeFacade::apply_launch_requests_batch(const std::vector<LaunchRequest> &requests) {
    return runtime_->inject(runtime::backend::InputBatch{.launch_requests = requests})
        .launch_events;
}

void RuntimeFacade::set_mission_commands_maintained_batch(
    const std::vector<WorldMissionCommandMaintainedAssignment> &assignments) {
    (void)runtime_->inject(runtime::backend::InputBatch{.mission_commands = assignments});
}

void RuntimeFacade::set_task_orders_maintained_batch(
    const std::vector<WorldTaskOrderMaintainedAssignment> &assignments) {
    (void)runtime_->inject(runtime::backend::InputBatch{.task_orders = assignments});
}

void RuntimeFacade::set_leader_intents_maintained_batch(
    const std::vector<WorldLeaderIntentMaintainedAssignment> &assignments) {
    (void)runtime_->inject(runtime::backend::InputBatch{.leader_intents = assignments});
}

void RuntimeFacade::set_pilot_reports_maintained_batch(
    const std::vector<WorldPilotReportMaintainedAssignment> &assignments) {
    (void)runtime_->inject(runtime::backend::InputBatch{.pilot_reports = assignments});
}

void RuntimeFacade::step_batch() {
    namespace rtc = echelon_forge::runtime_contracts::v1;
    using Readout = runtime::mechanisms::reference_physics::RoomTemperatureReadout;
    struct RoomStepAttempt {
        rtc::RuntimeEpisodeRef episode;
        std::uint64_t sequence;
    };
    std::optional<Readout> before;
    std::optional<RoomStepAttempt> attempt;
    // The existing runtime operation remains the sole execution boundary. A
    // selected owner observes actual pre/post publication; ordinary facade
    // callers do not take a new admission or execution path.
    if (identity_ && identity_->selected_room_episode) {
        auto &selection = *identity_->selected_room_episode;
        selection.completion.reset(); // Any attempt retires the prior result.
        if (runtime_episode_ref_is_current(selection.episode) &&
            selection.attempt_sequence != std::numeric_limits<std::uint64_t>::max()) {
            try {
                before = read_room_temperature(WorldEntityRef{
                    .world_index = selection.source.world.world_slot,
                    .entity_id = selection.source.entity_id});
                if (runtime_entity_ref(*before) == selection.source &&
                    before->publication_index() != std::numeric_limits<std::uint64_t>::max()) {
                    // Reserve a non-reused internal attempt sequence, not a
                    // publicly admitted request. Failed/unqualified attempts
                    // cannot issue a RuntimeRequestRef or RuntimeResultRef.
                    attempt = RoomStepAttempt{selection.episode, ++selection.attempt_sequence};
                }
            } catch (const std::exception &) {
                // Refused source projection must not alter legacy step semantics.
                before.reset();
            }
        }
    }
    // On exception the existing native failure remains authoritative; an
    // unsuccessful attempt never leaves a fabricated or stale live result.
    (void)runtime_->advance(runtime::backend::AdvanceRequest{});
    if (attempt) {
        auto &selection = *identity_->selected_room_episode;
        try {
            auto after = read_room_temperature(before->ref());
            if (runtime_entity_ref(after) == selection.source &&
                after.publication_index() == before->publication_index() + 1 &&
                runtime_episode_ref_is_current(attempt->episode)) {
                // The public request and its single terminal result are
                // admitted together, with the actual successful publication.
                selection.completion = RuntimeSelectedRoomEpisode::Completion{
                    .result = {{attempt->episode, attempt->sequence}},
                    .readout = std::move(after)};
            }
        } catch (const std::exception &) {
            // No exact new published source means no supported public result.
        }
    }
}

std::vector<MissionCommandMaintainedBatchContract>
RuntimeFacade::get_mission_commands_maintained_batch(
    const std::vector<WorldEntityRef> &refs) const {
    return runtime_
        ->export_state(runtime::backend::ExportRequest{
            .refs = refs,
            .include_mission_commands = true,
        })
        .mission_commands;
}

std::vector<TaskOrderMaintainedBatchContract>
RuntimeFacade::get_task_orders_maintained_batch(const std::vector<WorldEntityRef> &refs) const {
    return runtime_
        ->export_state(runtime::backend::ExportRequest{
            .refs = refs,
            .include_task_orders = true,
        })
        .task_orders;
}

std::vector<LeaderIntentMaintainedBatchContract>
RuntimeFacade::get_leader_intents_maintained_batch(const std::vector<WorldEntityRef> &refs) const {
    return runtime_
        ->export_state(runtime::backend::ExportRequest{
            .refs = refs,
            .include_leader_intents = true,
        })
        .leader_intents;
}

std::vector<PilotReportMaintainedBatchContract>
RuntimeFacade::get_pilot_reports_maintained_batch(const std::vector<WorldEntityRef> &refs) const {
    return runtime_
        ->export_state(runtime::backend::ExportRequest{
            .refs = refs,
            .include_pilot_reports = true,
        })
        .pilot_reports;
}

std::vector<std::vector<CommPacket>>
RuntimeFacade::get_unit_messages_batch(const std::vector<WorldEntityRef> &refs) const {
    return runtime_
        ->export_state(runtime::backend::ExportRequest{
            .refs = refs,
            .include_unit_messages = true,
        })
        .unit_messages;
}
