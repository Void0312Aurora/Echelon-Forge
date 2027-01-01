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
    nb::class_<RuntimeBatchFailureStatus>(m, "RuntimeBatchFailureStatus")
        .def_ro("healthy", &RuntimeBatchFailureStatus::healthy)
        .def_ro("generation", &RuntimeBatchFailureStatus::generation)
        .def_ro("requires_host_recreate", &RuntimeBatchFailureStatus::requires_host_recreate)
        .def_ro("failure_reason", &RuntimeBatchFailureStatus::failure_reason);

    using runtime::state::StateKind;
    using runtime::state::StateSourceReference;
    nb::enum_<StateKind>(m, "StateKind")
        .value("Entity", StateKind::Entity)
        .value("Field", StateKind::Field)
        .value("Relation", StateKind::Relation);
    nb::class_<StateSourceReference>(m, "StateSourceReference")
        .def_prop_ro("kind", &StateSourceReference::kind)
        .def_prop_ro("state_id", &StateSourceReference::state_id)
        .def_prop_ro("logical_revision", &StateSourceReference::logical_revision)
        .def_prop_ro("representation_id", &StateSourceReference::representation_id)
        .def_prop_ro("representation_revision", &StateSourceReference::representation_revision)
        .def("same_state_instance", &StateSourceReference::same_state_instance)
        .def("same_logical_revision", &StateSourceReference::same_logical_revision)
        .def("same_current_source", &StateSourceReference::same_current_source);
    using Layout = runtime::environment::TerrainRasterLayout;
    nb::enum_<Layout>(m, "TerrainRasterLayout")
        .value("RowMajor", Layout::RowMajor)
        .value("ColumnMajor", Layout::ColumnMajor);
    using echelon_forge::kernel::ContentPin;
    using runtime::environment::TerrainResourceAdmission;
    using runtime::environment::TerrainResourceRequest;
    nb::class_<ContentPin>(m, "ResourceContentPin")
        .def(nb::init<>())
        .def_rw("profile", &ContentPin::profile)
        .def_rw("digest", &ContentPin::digest);
    using runtime::content::UnitCatalogAdmission;
    using runtime::content::UnitCatalogRequest;
    using runtime::content::UnitCatalogResult;
    nb::class_<UnitCatalogRequest>(m, "UnitCatalogRequest")
        .def(nb::init<>())
        .def_rw("manifest_path", &UnitCatalogRequest::manifest_path)
        .def_rw("catalog_id", &UnitCatalogRequest::catalog_id)
        .def_rw("exact_version", &UnitCatalogRequest::exact_version)
        .def_rw("manifest_pin", &UnitCatalogRequest::manifest_pin);
    nb::enum_<UnitCatalogAdmission>(m, "UnitCatalogAdmission")
        .value("Admitted", UnitCatalogAdmission::Admitted)
        .value("Rejected", UnitCatalogAdmission::Rejected)
        .value("UnsupportedBackend", UnitCatalogAdmission::UnsupportedBackend);
    nb::class_<UnitCatalogResult>(m, "UnitCatalogResult")
        .def_ro("status", &UnitCatalogResult::status)
        .def_ro("diagnostic", &UnitCatalogResult::diagnostic)
        .def_ro("catalog_id", &UnitCatalogResult::catalog_id)
        .def_ro("exact_version", &UnitCatalogResult::exact_version)
        .def_ro("manifest_sha256", &UnitCatalogResult::manifest_sha256)
        .def_ro("definition_count", &UnitCatalogResult::definition_count)
        .def("admitted", &UnitCatalogResult::admitted);
    nb::class_<TerrainResourceRequest>(m, "TerrainResourceRequest")
        .def(nb::init<>())
        .def_rw("resource_id", &TerrainResourceRequest::resource_id)
        .def_rw("exact_version", &TerrainResourceRequest::exact_version)
        .def_rw("descriptor_pin", &TerrainResourceRequest::descriptor_pin)
        .def_rw("resource_root", &TerrainResourceRequest::resource_root)
        .def_rw("horizontal_frame", &TerrainResourceRequest::horizontal_frame)
        .def_rw("vertical_datum", &TerrainResourceRequest::vertical_datum)
        .def_rw("elevation_unit", &TerrainResourceRequest::elevation_unit)
        .def_rw("coverage_id", &TerrainResourceRequest::coverage_id)
        .def_rw("field_overlay_pin", &TerrainResourceRequest::field_overlay_pin);
    nb::enum_<TerrainResourceAdmission>(m, "TerrainResourceAdmission")
        .value("Admitted", TerrainResourceAdmission::Admitted)
        .value("UnsupportedBackend", TerrainResourceAdmission::UnsupportedBackend)
        .value("UnsupportedSelection", TerrainResourceAdmission::UnsupportedSelection)
        .value("SourceNotCurrent", TerrainResourceAdmission::SourceNotCurrent)
        .value("ResourceRejected", TerrainResourceAdmission::ResourceRejected);
    using runtime::environment::TerrainCellBounds;
    using runtime::environment::TerrainElevationRegion;
    using runtime::environment::TerrainRegionRelation;
    using runtime::environment::TerrainRegionSemantics;
    nb::class_<TerrainCellBounds>(m, "TerrainCellBounds")
        .def(nb::init<int, int, int, int>(), nb::arg("first_column"), nb::arg("first_row"),
             nb::arg("end_column"), nb::arg("end_row"))
        .def_ro("first_column", &TerrainCellBounds::first_column)
        .def_ro("first_row", &TerrainCellBounds::first_row)
        .def_ro("end_column", &TerrainCellBounds::end_column)
        .def_ro("end_row", &TerrainCellBounds::end_row);
    nb::enum_<TerrainRegionRelation>(m, "TerrainRegionRelation")
        .value("Incompatible", TerrainRegionRelation::Incompatible)
        .value("SameCoverage", TerrainRegionRelation::SameCoverage)
        .value("StrictRefinement", TerrainRegionRelation::StrictRefinement)
        .value("Contains", TerrainRegionRelation::Contains)
        .value("Overlap", TerrainRegionRelation::Overlap)
        .value("Disjoint", TerrainRegionRelation::Disjoint);
    nb::class_<TerrainRegionSemantics>(m, "TerrainRegionSemantics")
        .def_ro("horizontal_frame", &TerrainRegionSemantics::horizontal_frame)
        .def_ro("vertical_datum", &TerrainRegionSemantics::vertical_datum)
        .def_ro("elevation_source", &TerrainRegionSemantics::elevation_source)
        .def_ro("descriptor_sha256", &TerrainRegionSemantics::descriptor_sha256)
        .def_ro("tile_id", &TerrainRegionSemantics::tile_id)
        .def_ro("origin_x_m", &TerrainRegionSemantics::origin_x_m)
        .def_ro("origin_y_m", &TerrainRegionSemantics::origin_y_m)
        .def_ro("step_x_m", &TerrainRegionSemantics::step_x_m)
        .def_ro("step_y_m", &TerrainRegionSemantics::step_y_m)
        .def_ro("columns", &TerrainRegionSemantics::columns)
        .def_ro("rows", &TerrainRegionSemantics::rows);
    nb::class_<TerrainElevationRegion>(m, "TerrainElevationRegion")
        .def_prop_ro("world_index", &TerrainElevationRegion::world_index)
        .def_prop_ro("source", &TerrainElevationRegion::source)
        .def_prop_ro("bounds", &TerrainElevationRegion::bounds)
        .def_prop_ro("semantics", &TerrainElevationRegion::semantics)
        .def_prop_ro("minimum_m", &TerrainElevationRegion::minimum_m)
        .def_prop_ro("maximum_m", &TerrainElevationRegion::maximum_m)
        .def("relation_to", &TerrainElevationRegion::relation_to)
        .def("same_logical_region", &TerrainElevationRegion::same_logical_region);
    using runtime::environment::TerrainElevationReadout;
    nb::class_<TerrainElevationReadout>(m, "TerrainElevationReadout")
        .def_prop_ro("world_index", &TerrainElevationReadout::world_index)
        .def_prop_ro("source", &TerrainElevationReadout::source)
        .def_prop_ro("x_m", &TerrainElevationReadout::x_m)
        .def_prop_ro("y_m", &TerrainElevationReadout::y_m)
        .def_prop_ro("elevation_m", &TerrainElevationReadout::elevation_m);

    using runtime::environment::WindFieldAdmission;
    using runtime::environment::WindFieldParameters;
    using runtime::environment::WindFieldReadout;
    using runtime::environment::WindFieldWriter;
    using runtime::mechanisms::reference_physics::RoomTemperatureReadout;
    nb::enum_<WindFieldAdmission>(m, "WindFieldAdmission")
        .value("Admitted", WindFieldAdmission::Admitted)
        .value("SourceNotCurrent", WindFieldAdmission::SourceNotCurrent)
        .value("InvalidParameters", WindFieldAdmission::InvalidParameters);
    nb::class_<WindFieldParameters>(m, "WindFieldParameters")
        .def(nb::init<>())
        .def_rw("speed_mps", &WindFieldParameters::speed_mps)
        .def_rw("direction_from_deg", &WindFieldParameters::direction_from_deg)
        .def_rw("shear_mps_per_km", &WindFieldParameters::shear_mps_per_km);
    nb::class_<WindFieldReadout>(m, "WindFieldReadout")
        .def_prop_ro("world_index", &WindFieldReadout::world_index)
        .def_prop_ro("source", &WindFieldReadout::source)
        .def_prop_ro("altitude_m", &WindFieldReadout::altitude_m)
        .def_prop_ro("wind_to_mps", [](const WindFieldReadout &r) {
            const auto w = r.wind_to_mps();
            return nb::make_tuple(w.x, w.y, w.z);
        });
    nb::class_<WindFieldWriter>(m, "WindFieldWriter")
        .def_prop_ro("world_index", &WindFieldWriter::world_index)
        .def_prop_ro("writer_id", &WindFieldWriter::writer_id);
    using runtime::naval::StationRelationEdge;
    using runtime::naval::StationRelationReadout;
    using runtime::naval::StationRelationUpdate;
    using runtime::naval::StationRelationWriter;
    nb::class_<StationRelationEdge>(m, "StationRelationEdge")
        .def_ro("entity_id", &StationRelationEdge::entity_id)
        .def_ro("entity_serial", &StationRelationEdge::entity_serial)
        .def_ro("reference_serial", &StationRelationEdge::reference_serial)
        .def_prop_ro("reference_entity_id",
                     [](const StationRelationEdge &e) { return e.station.reference_entity_id; })
        .def_prop_ro("station_radius_m",
                     [](const StationRelationEdge &e) { return e.station.station_radius_m; })
        .def_prop_ro("station_bearing_deg",
                     [](const StationRelationEdge &e) { return e.station.station_bearing_deg; });
    nb::class_<StationRelationReadout>(m, "StationRelationReadout")
        .def_prop_ro("world_index", &StationRelationReadout::world_index)
        .def_prop_ro("source", &StationRelationReadout::source)
        .def_prop_ro("edges", &StationRelationReadout::edges);
    nb::class_<StationRelationWriter>(m, "StationRelationWriter")
        .def_prop_ro("writer_id", &StationRelationWriter::writer_id)
        .def_prop_ro("world_index", &StationRelationWriter::world_index);
    nb::class_<StationRelationUpdate>(m, "StationRelationUpdate")
        .def(nb::init<>())
        .def_rw("entity_id", &StationRelationUpdate::entity_id)
        .def_prop_rw(
            "reference_entity_id",
            [](const StationRelationUpdate &u) { return u.station.reference_entity_id; },
            [](StationRelationUpdate &u, std::uint64_t value) {
                u.station.reference_entity_id = value;
            })
        .def_prop_rw(
            "station_radius_m",
            [](const StationRelationUpdate &u) { return u.station.station_radius_m; },
            [](StationRelationUpdate &u, double value) { u.station.station_radius_m = value; })
        .def_prop_rw(
            "station_bearing_deg",
            [](const StationRelationUpdate &u) { return u.station.station_bearing_deg; },
            [](StationRelationUpdate &u, double value) { u.station.station_bearing_deg = value; });
    nb::class_<RoomTemperatureReadout>(m, "RoomTemperatureReadout")
        .def_prop_ro("ref", &RoomTemperatureReadout::ref)
        .def_prop_ro("binding_id", &RoomTemperatureReadout::binding_id)
        .def_prop_ro("graph_identity_digest", &RoomTemperatureReadout::graph_identity_digest)
        .def_prop_ro("parameter_overrides_sha256",
                     &RoomTemperatureReadout::parameter_overrides_sha256)
        .def_prop_ro("identity_digest", &RoomTemperatureReadout::identity_digest)
        .def_prop_ro("publication_index", &RoomTemperatureReadout::publication_index)
        .def_prop_ro("source", &RoomTemperatureReadout::source)
        .def_prop_ro("source_temperature_kelvin",
                     &RoomTemperatureReadout::source_temperature_kelvin)
        .def_prop_ro("source_publication_interval_seconds",
                     &RoomTemperatureReadout::source_publication_interval_seconds)
        .def_prop_ro("unit", &RoomTemperatureReadout::unit)
        .def_prop_ro("value", &RoomTemperatureReadout::value)
        .def("reproject", &RoomTemperatureReadout::reproject, nb::arg("unit"));

    nb::class_<RuntimeNativeWorldCheckpoint>(m, "RuntimeNativeWorldCheckpoint")
        .def_prop_ro("world_count", &RuntimeNativeWorldCheckpoint::world_count)
        .def("same_state_as", &RuntimeNativeWorldCheckpoint::same_state_as, nb::arg("other"));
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
        .def("read_station_relations", &RuntimeFacade::read_station_relations,
             nb::arg("world_index"), nb::arg("source_ids"))
        .def("station_relations_are_current", &RuntimeFacade::station_relations_are_current)
        .def("bind_station_relation_writer", &RuntimeFacade::bind_station_relation_writer,
             nb::arg("writer_id"), nb::arg("expected"))
        .def("commit_station_relations", &RuntimeFacade::commit_station_relations,
             nb::arg("writer"), nb::arg("updates"))
        .def("domain_profile", &RuntimeFacade::domain_profile)
        .def("pipeline_phase_policy", &RuntimeFacade::pipeline_phase_policy)
        .def("composition_certification_status", &RuntimeFacade::composition_certification_status)
        .def("batch_failure_status", &RuntimeFacade::batch_failure_status)
        .def("capabilities", &RuntimeFacade::capabilities)
        .def("maintained_stage_node_manifests", &RuntimeFacade::maintained_stage_node_manifests)
        .def("export_composition_evidence", &RuntimeFacade::export_composition_evidence)
        .def("compare_composition_evidence", &RuntimeFacade::compare_composition_evidence,
             nb::arg("expected"))
        .def("admit_backend_request", &RuntimeFacade::admit_backend_request, nb::arg("request"))
        .def("admit_fidelity_request", &RuntimeFacade::admit_fidelity_request, nb::arg("request"))
        .def("runtime_incarnation_ref", &RuntimeFacade::runtime_incarnation_ref)
        .def("runtime_world_ref", &RuntimeFacade::runtime_world_ref, nb::arg("world_index") = 0)
        .def("runtime_world_ref_is_current", &RuntimeFacade::runtime_world_ref_is_current,
             nb::arg("expected"))
        .def("runtime_entity_ref", &RuntimeFacade::runtime_entity_ref, nb::arg("readout"))
        .def("runtime_entity_ref_is_current", &RuntimeFacade::runtime_entity_ref_is_current,
             nb::arg("expected"))
        .def("runtime_episode_ref", &RuntimeFacade::runtime_episode_ref, nb::arg("readout"))
        .def("runtime_episode_ref_is_current", &RuntimeFacade::runtime_episode_ref_is_current,
             nb::arg("expected"))
        .def("runtime_request_ref", &RuntimeFacade::runtime_request_ref, nb::arg("readout"))
        .def("runtime_request_ref_is_current", &RuntimeFacade::runtime_request_ref_is_current,
             nb::arg("expected"))
        .def("runtime_result_ref", &RuntimeFacade::runtime_result_ref, nb::arg("readout"))
        .def("runtime_result_ref_is_current", &RuntimeFacade::runtime_result_ref_is_current,
             nb::arg("expected"))
        .def("native_snapshot_facts", &RuntimeFacade::native_snapshot_facts,
             nb::arg("world_index") = 0)
        .def("native_snapshot_expectation", &RuntimeFacade::native_snapshot_expectation,
             nb::arg("world_index") = 0)
        .def("capture_world_batch", &RuntimeFacade::capture_world_batch, nb::arg("expected"),
             nb::arg("refs"))
        .def_static(
            "restore_world_batch",
            [](const RuntimeNativeWorldCheckpoint &checkpoint) {
                auto result = RuntimeFacade::restore_world_batch(checkpoint);
                return nb::make_tuple(std::move(result.facade), std::move(result.refs));
            },
            nb::arg("checkpoint"))
        .def("capture_single_world", &RuntimeFacade::capture_single_world, nb::arg("expected"),
             nb::arg("entity_ids"))
        .def_static(
            "restore_single_world",
            [](const RuntimeNativeWorldCheckpoint &checkpoint) {
                auto result = RuntimeFacade::restore_single_world(checkpoint);
                return nb::make_tuple(std::move(result.facade), std::move(result.entity_ids));
            },
            nb::arg("checkpoint"))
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
        .def("admit_unit_catalog", &RuntimeFacade::admit_unit_catalog, nb::arg("request"))
        .def("resolve_default_loadout_station", &RuntimeFacade::resolve_default_loadout_station,
             nb::arg("world_index"), nb::arg("platform"), nb::arg("store"))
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
        .def("read_terrain_elevation", &RuntimeFacade::read_terrain_elevation,
             nb::arg("world_index"), nb::arg("x_m"), nb::arg("y_m"))
        .def("terrain_elevation_readout_is_current",
             &RuntimeFacade::terrain_elevation_readout_is_current, nb::arg("readout"))
        .def("read_terrain_elevation_region", &RuntimeFacade::read_terrain_elevation_region,
             nb::arg("world_index"), nb::arg("bounds"))
        .def("terrain_elevation_region_is_current",
             &RuntimeFacade::terrain_elevation_region_is_current, nb::arg("region"))
        .def("correspond_terrain_elevation_region",
             &RuntimeFacade::correspond_terrain_elevation_region, nb::arg("prior"))
        .def("refine_terrain_elevation_region", &RuntimeFacade::refine_terrain_elevation_region,
             nb::arg("parent"), nb::arg("child"))
        .def("set_terrain_raster_layout", &RuntimeFacade::set_terrain_raster_layout,
             nb::arg("world_index"), nb::arg("layout"))
        .def("admit_terrain_resource", &RuntimeFacade::admit_terrain_resource, nb::arg("request"),
             nb::arg("expected"))
        .def("read_wind_field", &RuntimeFacade::read_wind_field, nb::arg("world_index"),
             nb::arg("altitude_m"))
        .def("wind_field_readout_is_current", &RuntimeFacade::wind_field_readout_is_current,
             nb::arg("readout"))
        .def("bind_wind_field_writer", &RuntimeFacade::bind_wind_field_writer, nb::arg("writer_id"),
             nb::arg("expected"))
        .def("commit_wind_field", &RuntimeFacade::commit_wind_field, nb::arg("parameters"),
             nb::arg("writer"))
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
        .def("publish_observation_packet", &RuntimeFacade::publish_observation_packet,
             nb::arg("request"))
        .def("observation_publication_is_current",
             &RuntimeFacade::observation_publication_is_current, nb::arg("publication"))
        .def("export_tasking_packet", &RuntimeFacade::export_tasking_packet, nb::arg("request"))
        .def("export_engagement_event_packet", &RuntimeFacade::export_engagement_event_packet,
             nb::arg("request"))
        .def("export_diagnostics_traces", &RuntimeFacade::export_diagnostics_traces,
             nb::arg("request"))
        .def("run_window", &RuntimeFacade::run_window, nb::arg("request"));
}
