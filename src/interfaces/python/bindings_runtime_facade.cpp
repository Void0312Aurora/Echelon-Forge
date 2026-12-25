#include "interfaces/python/bindings_runtime_detail.h"

#include <nanobind/stl/optional.h>

#include <cstddef>
#include <cstdint>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <spdlog/spdlog.h>

#include "runtime/facade/runtime_facade.h"

void bind_runtime_facade(nb::module_ &m) {
    // Maintained runtime facade surface for frontend-facing batch use cases.
    nb::enum_<RuntimeSelectedRoomStepState>(m, "RuntimeSelectedRoomStepState")
        .value("Admitted", RuntimeSelectedRoomStepState::Admitted)
        .value("Published", RuntimeSelectedRoomStepState::Published)
        .value("NotExecuted", RuntimeSelectedRoomStepState::NotExecuted)
        .value("OutcomeUnavailable", RuntimeSelectedRoomStepState::OutcomeUnavailable);
    nb::class_<RuntimeSelectedRoomStepStatus>(m, "RuntimeSelectedRoomStepStatus")
        .def_prop_ro("source", [](const RuntimeSelectedRoomStepStatus &status) { return status.source; })
        .def_prop_ro("request", [](const RuntimeSelectedRoomStepStatus &status) { return status.request; })
        .def_ro("before_publication_index", &RuntimeSelectedRoomStepStatus::before_publication_index)
        .def_ro("state", &RuntimeSelectedRoomStepStatus::state)
        .def_prop_ro("result", [](const RuntimeSelectedRoomStepStatus &status) { return status.result; })
        .def_ro("publication_index", &RuntimeSelectedRoomStepStatus::publication_index);

    nb::class_<RuntimeBatchFailureStatus>(m, "RuntimeBatchFailureStatus")
        .def_ro("healthy", &RuntimeBatchFailureStatus::healthy)
        .def_ro("generation", &RuntimeBatchFailureStatus::generation)
        .def_ro("requires_host_recreate", &RuntimeBatchFailureStatus::requires_host_recreate)
        .def_ro("failure_reason", &RuntimeBatchFailureStatus::failure_reason);

    using runtime::mechanisms::reference_physics::RoomTemperatureReadout;
    nb::class_<RoomTemperatureReadout>(m, "RoomTemperatureReadout")
        .def_prop_ro("ref", &RoomTemperatureReadout::ref)
        .def_prop_ro("binding_id", &RoomTemperatureReadout::binding_id)
        .def_prop_ro("graph_identity_digest", &RoomTemperatureReadout::graph_identity_digest)
        .def_prop_ro("parameter_overrides_sha256",
                     &RoomTemperatureReadout::parameter_overrides_sha256)
        .def_prop_ro("identity_digest", &RoomTemperatureReadout::identity_digest)
        .def_prop_ro("publication_index", &RoomTemperatureReadout::publication_index)
        .def_prop_ro("source_temperature_kelvin",
                     &RoomTemperatureReadout::source_temperature_kelvin)
        .def_prop_ro("source_publication_interval_seconds",
                     &RoomTemperatureReadout::source_publication_interval_seconds)
        .def_prop_ro("unit", &RoomTemperatureReadout::unit)
        .def_prop_ro("value", &RoomTemperatureReadout::value)
        .def("reproject", &RoomTemperatureReadout::reproject, nb::arg("unit"));

    nb::class_<RuntimeFacade>(m, "RuntimeFacade")
        .def(
            "__init__",
            [](RuntimeFacade *self, size_t world_count,
               std::optional<std::string> resolved_execution_plan_json,
               std::optional<std::string> domain_profile,
               std::optional<std::string> pipeline_phase_policy) {
                const bool has_plan_arg = resolved_execution_plan_json.has_value();
                const bool has_dev_arg =
                    domain_profile.has_value() || pipeline_phase_policy.has_value();
                if (has_plan_arg) {
                    if (resolved_execution_plan_json->empty()) {
                        throw std::invalid_argument(
                            "resolved_execution_plan_json must not be empty; omit the argument "
                            "to select the certified default plan");
                    }
                    if (has_dev_arg) {
                        throw std::invalid_argument(
                            "explicit closed execution plan cannot be combined with development "
                            "composition overrides; omit resolved_execution_plan_json or call "
                            "RuntimeFacade.create_development_composition");
                    }
                    new (self) RuntimeFacade(world_count, std::move(*resolved_execution_plan_json));
                    return;
                }
                if (!has_dev_arg) {
                    new (self) RuntimeFacade(world_count);
                    return;
                }
                if (domain_profile.has_value() && domain_profile->empty()) {
                    throw std::invalid_argument("domain_profile must not be empty");
                }
                if (pipeline_phase_policy.has_value() && pipeline_phase_policy->empty()) {
                    throw std::invalid_argument("pipeline_phase_policy must not be empty");
                }
                new (self) RuntimeFacade(RuntimeFacade::create_development_composition(
                    world_count, domain_profile.value_or("all"),
                    pipeline_phase_policy.value_or("semantic_causal_phases")));
            },
            nb::arg("world_count") = 0, nb::arg("resolved_execution_plan_json") = nb::none(),
            nb::arg("domain_profile") = nb::none(), nb::arg("pipeline_phase_policy") = nb::none())
        .def(nb::init<const RuntimeBatchConfig &>(), nb::arg("config"))
        .def_static("create_development_composition",
                    &RuntimeFacade::create_development_composition, nb::arg("world_count"),
                    nb::arg("domain_profile") = "all",
                    nb::arg("pipeline_phase_policy") = "semantic_causal_phases")
        .def("batch_config", &RuntimeFacade::batch_config)
        .def("domain_profile", &RuntimeFacade::domain_profile)
        .def("pipeline_phase_policy", &RuntimeFacade::pipeline_phase_policy)
        .def("composition_certification_status", &RuntimeFacade::composition_certification_status)
        .def("batch_failure_status", &RuntimeFacade::batch_failure_status)
        .def("capabilities", &RuntimeFacade::capabilities)
        .def("export_composition_evidence", &RuntimeFacade::export_composition_evidence)
        .def("compare_composition_evidence", &RuntimeFacade::compare_composition_evidence,
             nb::arg("expected"))
        .def("admit_backend_request", &RuntimeFacade::admit_backend_request, nb::arg("request"))
        .def("admit_fidelity_request", &RuntimeFacade::admit_fidelity_request, nb::arg("request"))
        .def("runtime_incarnation_ref", &RuntimeFacade::runtime_incarnation_ref)
        .def("runtime_world_ref", &RuntimeFacade::runtime_world_ref, nb::arg("world_index") = 0)
        .def("read_world_geometry", &RuntimeFacade::read_world_geometry, nb::arg("expected"))
        .def("runtime_world_ref_is_current", &RuntimeFacade::runtime_world_ref_is_current,
             nb::arg("expected"))
        .def("runtime_entity_ref", &RuntimeFacade::runtime_entity_ref, nb::arg("readout"))
        .def("runtime_entity_ref_is_current", &RuntimeFacade::runtime_entity_ref_is_current,
             nb::arg("expected"))
        .def("selected_room_elapsed_simulation_time_seconds",
             &RuntimeFacade::selected_room_elapsed_simulation_time_seconds,
             nb::arg("source"), nb::arg("expected_publication_index"))
        .def("selected_room_committed_world_step_index",
             &RuntimeFacade::selected_room_committed_world_step_index,
             nb::arg("source"), nb::arg("expected_publication_index"))
        .def("runtime_episode_ref", &RuntimeFacade::runtime_episode_ref, nb::arg("readout"))
        .def("runtime_episode_ref_is_current", &RuntimeFacade::runtime_episode_ref_is_current,
             nb::arg("expected"))
        .def("runtime_request_ref", &RuntimeFacade::runtime_request_ref, nb::arg("readout"))
        .def("runtime_request_ref_is_current", &RuntimeFacade::runtime_request_ref_is_current,
             nb::arg("expected"))
        .def("runtime_result_ref", &RuntimeFacade::runtime_result_ref, nb::arg("readout"))
        .def("runtime_result_ref_is_current", &RuntimeFacade::runtime_result_ref_is_current,
             nb::arg("expected"))
        .def("admit_selected_room_step", &RuntimeFacade::admit_selected_room_step,
             nb::arg("episode"), nb::arg("source"))
        .def("execute_admitted_room_step", &RuntimeFacade::execute_admitted_room_step,
             nb::arg("expected"))
        .def("selected_room_step_status", &RuntimeFacade::selected_room_step_status,
             nb::arg("expected"))
        .def("cancel_admitted_room_step_before_execution",
             &RuntimeFacade::cancel_admitted_room_step_before_execution, nb::arg("expected"))
        .def("release_selected_room_step_status", &RuntimeFacade::release_selected_room_step_status,
             nb::arg("expected"))
        .def("native_snapshot_facts", &RuntimeFacade::native_snapshot_facts,
             nb::arg("world_index") = 0)
        .def("native_snapshot_expectation", &RuntimeFacade::native_snapshot_expectation,
             nb::arg("world_index") = 0)
        .def("validate_native_snapshot_expectation",
             &RuntimeFacade::validate_native_snapshot_expectation, nb::arg("world_index"),
             nb::arg("expected"))
        .def("fork_native_branch_if_current", &RuntimeFacade::fork_native_branch_if_current,
             nb::arg("world_index"), nb::arg("expected"), nb::arg("intervention_digest"),
             nb::arg("horizon") = 1)
        .def(
            "fork_native_branch",
            [](RuntimeFacade &self, std::size_t world_index, std::string intervention_digest,
               std::uint64_t horizon) {
                return self.fork_native_branch(world_index, std::move(intervention_digest), horizon)
                    .release();
            },
            nb::arg("world_index"), nb::arg("intervention_digest"), nb::arg("horizon") = 1,
            nb::rv_policy::take_ownership)
        .def("world_count", &RuntimeFacade::world_count)
        .def("resize", &RuntimeFacade::resize, nb::arg("world_count"))
        .def("set_worker_threads", &RuntimeFacade::set_worker_threads, nb::arg("worker_threads"))
        .def("worker_threads", &RuntimeFacade::worker_threads)
        .def("effective_worker_threads", &RuntimeFacade::effective_worker_threads)
        .def("load_database", &RuntimeFacade::load_database, nb::arg("path"))
        .def(
            "load_unit_definitions",
            [](RuntimeFacade &self, const std::string &path) {
                std::string error;
                bool ok = self.load_unit_definitions(path, &error);
                if (!ok && !error.empty()) {
                    spdlog::warn("RuntimeFacade failed to load unit definitions: {}", error);
                }
                return ok;
            },
            nb::arg("path"))
        .def("reset_batch", [](RuntimeFacade &self) { self.reset_batch(BatchResetRequest{}); })
        .def("reset_batch", &RuntimeFacade::reset_batch, nb::arg("request"))
        .def("step_batch", &RuntimeFacade::step_batch)
        .def("apply_world_setup_batch", &RuntimeFacade::apply_world_setup_batch, nb::arg("seeds"),
             nb::arg("terrain_assignments"), nb::arg("wind_assignments"), nb::arg("zones"),
             nb::arg("requests"), nb::arg("time_steps") = std::vector<double>{},
             nb::arg("sun_assignments") = std::vector<WorldSunAssignment>{},
             nb::arg("geodetic_anchor_assignments") = std::vector<WorldGeodeticAnchorAssignment>{},
             nb::arg("maritime_assignments") = std::vector<WorldMaritimeAssignment>{})
        .def("apply_world_setup", &RuntimeFacade::apply_world_setup, nb::arg("request"))
        .def("apply_world_layout", &RuntimeFacade::apply_world_layout, nb::arg("request"))
        .def("world_time_step", &RuntimeFacade::world_time_step, nb::arg("world_index"))
        .def("read_room_temperature", &RuntimeFacade::read_room_temperature, nb::arg("ref"),
             nb::arg("unit") = "kelvin")
        .def("room_temperature_readout_is_current",
             &RuntimeFacade::room_temperature_readout_is_current, nb::arg("readout"))
        .def("get_sensor_candidate_ids_batch", &RuntimeFacade::get_sensor_candidate_ids_batch,
             nb::arg("refs"), nb::arg("use_gpu") = false)
        .def("get_visual_candidate_ids_batch", &RuntimeFacade::get_visual_candidate_ids_batch,
             nb::arg("refs"), nb::arg("range_m") = 25000.0, nb::arg("use_gpu") = false)
        .def("get_comm_candidate_ids_batch", &RuntimeFacade::get_comm_candidate_ids_batch,
             nb::arg("refs"), nb::arg("use_gpu") = false)
        .def("set_pilot_actions_batch", &RuntimeFacade::set_pilot_actions_batch,
             nb::arg("assignments"))
        .def("set_command_links_batch", &RuntimeFacade::set_command_links_batch,
             nb::arg("assignments"))
        .def("apply_launch_requests_batch", &RuntimeFacade::apply_launch_requests_batch,
             nb::arg("requests"))
        .def("set_mission_commands_maintained_batch",
             &RuntimeFacade::set_mission_commands_maintained_batch, nb::arg("assignments"))
        .def("set_task_orders_maintained_batch", &RuntimeFacade::set_task_orders_maintained_batch,
             nb::arg("assignments"))
        .def("set_leader_intents_maintained_batch",
             &RuntimeFacade::set_leader_intents_maintained_batch, nb::arg("assignments"))
        .def("set_pilot_reports_maintained_batch",
             &RuntimeFacade::set_pilot_reports_maintained_batch, nb::arg("assignments"))
        .def("get_agent_observations_batch", &RuntimeFacade::get_agent_observations_batch,
             nb::arg("refs"))
        .def("get_instrument_states_batch", &RuntimeFacade::get_instrument_states_batch,
             nb::arg("refs"))
        .def("get_mission_commands_maintained_batch",
             &RuntimeFacade::get_mission_commands_maintained_batch, nb::arg("refs"))
        .def("get_task_orders_maintained_batch", &RuntimeFacade::get_task_orders_maintained_batch,
             nb::arg("refs"))
        .def("get_leader_intents_maintained_batch",
             &RuntimeFacade::get_leader_intents_maintained_batch, nb::arg("refs"))
        .def("get_pilot_reports_maintained_batch",
             &RuntimeFacade::get_pilot_reports_maintained_batch, nb::arg("refs"))
        .def("get_unit_messages_batch", &RuntimeFacade::get_unit_messages_batch, nb::arg("refs"))
        .def(
            "export_observation_packet",
            [](const RuntimeFacade &self, const std::vector<WorldEntityRef> &refs) {
                return self.export_observation_packet(refs);
            },
            nb::arg("refs"))
        .def(
            "export_observation_packet",
            [](const RuntimeFacade &self, const ObservationBatchRequest &request) {
                return self.export_observation_packet(request);
            },
            nb::arg("request"))
        .def("export_tasking_packet", &RuntimeFacade::export_tasking_packet, nb::arg("request"))
        .def("export_engagement_event_packet", &RuntimeFacade::export_engagement_event_packet,
             nb::arg("request"))
        .def("export_diagnostics_traces", &RuntimeFacade::export_diagnostics_traces,
             nb::arg("request"))
        .def("run_window", &RuntimeFacade::run_window, nb::arg("request"));
}
