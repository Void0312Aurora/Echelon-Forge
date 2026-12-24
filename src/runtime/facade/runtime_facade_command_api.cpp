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

namespace {
void finish_unpublished_room_step(RuntimeSelectedRoomStepStatus &record,
                                  RuntimeSelectedRoomStepState state) {
    // This is the actual owner adjudication of the admitted operation, not
    // a current room publication. There is exactly one terminal identity
    // for each admitted request even when publication/effects are unavailable.
    record.result = echelon_forge::runtime_contracts::v1::RuntimeResultRef{record.request};
    record.publication_index.reset();
    record.state = state;
}
} // namespace

echelon_forge::runtime_contracts::v1::RuntimeRequestRef RuntimeFacade::admit_selected_room_step(
    const echelon_forge::runtime_contracts::v1::RuntimeEpisodeRef &episode,
    const echelon_forge::runtime_contracts::v1::RuntimeEntityRef &source) {
    if (!runtime_episode_ref_is_current(episode) ||
        identity_->selected_room_episode->source != source) {
        throw std::invalid_argument("exact current selected room episode/source required");
    }
    if (identity_->admitted_room_step) {
        throw std::invalid_argument("selected room step status slot occupied");
    }
    auto &selection = *identity_->selected_room_episode;
    const auto before = read_room_temperature(
        WorldEntityRef{.world_index = source.world.world_slot, .entity_id = source.entity_id});
    if (runtime_entity_ref(before) != source ||
        before.publication_index() == std::numeric_limits<std::uint64_t>::max() ||
        selection.attempt_sequence == std::numeric_limits<std::uint64_t>::max()) {
        throw std::invalid_argument("selected room step admission boundary unavailable");
    }
    const echelon_forge::runtime_contracts::v1::RuntimeRequestRef request{
        episode, ++selection.attempt_sequence};
    identity_->admitted_room_step = RuntimeSelectedRoomStepStatus{
        .source = source, .request = request,
        .before_publication_index = before.publication_index(),
        .state = RuntimeSelectedRoomStepState::Admitted,
    };
    return request;
}

std::optional<RuntimeSelectedRoomStepStatus> RuntimeFacade::selected_room_step_status(
    const echelon_forge::runtime_contracts::v1::RuntimeRequestRef &expected) {
    if (!identity_ || !identity_->admitted_room_step ||
        identity_->admitted_room_step->request != expected) {
        return std::nullopt;
    }
    auto &record = *identity_->admitted_room_step;
    if (record.state == RuntimeSelectedRoomStepState::Admitted) {
        // Retirement before execution is known, even if an unrelated owner
        // mutation had effects. Do not report those effects for this request.
        bool current = false;
        try {
            if (runtime_episode_ref_is_current(expected.episode) &&
                identity_->selected_room_episode->source == record.source) {
                const auto before = read_room_temperature(
                    WorldEntityRef{.world_index = record.source.world.world_slot,
                                   .entity_id = record.source.entity_id});
                current = runtime_entity_ref(before) == record.source &&
                          before.publication_index() == record.before_publication_index;
            }
        } catch (const std::exception &) {
            // No safe pre-effect boundary remains; the request was not executed.
        }
        if (!current) {
            finish_unpublished_room_step(record, RuntimeSelectedRoomStepState::NotExecuted);
        }
    }
    return record;
}

void RuntimeFacade::execute_admitted_room_step(
    const echelon_forge::runtime_contracts::v1::RuntimeRequestRef &expected) {
    const auto status = selected_room_step_status(expected);
    if (!status || status->state != RuntimeSelectedRoomStepState::Admitted) {
        throw std::invalid_argument("exact pending selected room request required");
    }
    step_batch_impl(expected);
}

void RuntimeFacade::cancel_admitted_room_step_before_execution(
    const echelon_forge::runtime_contracts::v1::RuntimeRequestRef &expected) {
    const auto status = selected_room_step_status(expected);
    if (!status || status->state != RuntimeSelectedRoomStepState::Admitted) {
        throw std::invalid_argument("exact pending selected room request required");
    }
    finish_unpublished_room_step(*identity_->admitted_room_step,
                                 RuntimeSelectedRoomStepState::NotExecuted);
}

void RuntimeFacade::release_selected_room_step_status(
    const echelon_forge::runtime_contracts::v1::RuntimeRequestRef &expected) {
    const auto status = selected_room_step_status(expected);
    if (!status || status->state == RuntimeSelectedRoomStepState::Admitted) {
        throw std::invalid_argument("exact nonpending selected room request required");
    }
    identity_->admitted_room_step.reset();
}

void RuntimeFacade::step_batch() {
    // Legacy trusted-owner execution remains unchanged. It cannot implicitly
    // execute an explicitly admitted request or inherit its correlation.
    if (identity_ && identity_->admitted_room_step &&
        identity_->admitted_room_step->state == RuntimeSelectedRoomStepState::Admitted) {
        finish_unpublished_room_step(*identity_->admitted_room_step,
                                     RuntimeSelectedRoomStepState::NotExecuted);
    }
    step_batch_impl(std::nullopt);
}

void RuntimeFacade::step_batch_impl(
    std::optional<echelon_forge::runtime_contracts::v1::RuntimeRequestRef> admitted) {
    namespace rtc = echelon_forge::runtime_contracts::v1;
    using Readout = runtime::mechanisms::reference_physics::RoomTemperatureReadout;
    std::optional<Readout> before;
    std::optional<rtc::RuntimeRequestRef> attempt;
    // One existing execution boundary, never a parallel execution mechanism.
    if (identity_ && identity_->selected_room_episode) {
        auto &selection = *identity_->selected_room_episode;
        if (!admitted) {
            selection.completion.reset(); // Legacy attempt retires prior result.
        }
        if (runtime_episode_ref_is_current(selection.episode) &&
            (admitted || selection.attempt_sequence != std::numeric_limits<std::uint64_t>::max())) {
            try {
                before = read_room_temperature(
                    WorldEntityRef{.world_index = selection.source.world.world_slot,
                                   .entity_id = selection.source.entity_id});
                if (runtime_entity_ref(*before) == selection.source &&
                    before->publication_index() != std::numeric_limits<std::uint64_t>::max()) {
                    if (admitted) {
                        const auto &record = *identity_->admitted_room_step;
                        if (record.request == *admitted && record.source == selection.source &&
                            record.request.episode == selection.episode &&
                            record.state == RuntimeSelectedRoomStepState::Admitted &&
                            record.before_publication_index == before->publication_index()) {
                            attempt = *admitted;
                        }
                    } else {
                        // Legacy public admission still occurs only on success.
                        attempt = rtc::RuntimeRequestRef{selection.episode, ++selection.attempt_sequence};
                    }
                }
            } catch (const std::exception &) {
                // Refused source projection must not alter legacy step semantics.
                before.reset();
            }
        }
    }
    if (admitted) {
        auto &record = *identity_->admitted_room_step;
        if (!attempt) {
            finish_unpublished_room_step(record, RuntimeSelectedRoomStepState::NotExecuted);
            throw std::invalid_argument("admitted room step boundary retired before execution");
        }
        identity_->selected_room_episode->completion.reset();
        // From the effect boundary onward, absence of a qualified publication
        // is NOT proof of failure, rollback or successful completion.
        record.state = RuntimeSelectedRoomStepState::OutcomeUnavailable;
    }
    // Native exceptions still propagate. Explicit admission remains known
    // and receives its terminal identity at the end of this synchronous call.
    try {
        (void)runtime_->advance(runtime::backend::AdvanceRequest{});
    } catch (...) {
        if (admitted) {
            finish_unpublished_room_step(*identity_->admitted_room_step,
                                         RuntimeSelectedRoomStepState::OutcomeUnavailable);
        }
        throw;
    }
    if (attempt) {
        auto &selection = *identity_->selected_room_episode;
        try {
            auto after = read_room_temperature(before->ref());
            if (runtime_entity_ref(after) == selection.source &&
                after.publication_index() == before->publication_index() + 1 &&
                runtime_episode_ref_is_current(attempt->episode)) {
                const auto publication_index = after.publication_index();
                selection.completion = RuntimeSelectedRoomEpisode::Completion{
                    .result = {*attempt}, .readout = std::move(after)};
                if (admitted) {
                    auto &record = *identity_->admitted_room_step;
                    record.result = selection.completion->result;
                    record.publication_index = publication_index;
                    record.state = RuntimeSelectedRoomStepState::Published;
                }
            }
        } catch (const std::exception &) {
            // No exact new published source means no supported live publication.
        } catch (...) {
            if (admitted) {
                finish_unpublished_room_step(*identity_->admitted_room_step,
                                             RuntimeSelectedRoomStepState::OutcomeUnavailable);
            }
            throw;
        }
    }
    if (admitted && identity_->admitted_room_step->state != RuntimeSelectedRoomStepState::Published) {
        finish_unpublished_room_step(*identity_->admitted_room_step,
                                     RuntimeSelectedRoomStepState::OutcomeUnavailable);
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
