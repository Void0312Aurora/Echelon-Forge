#include "runtime/facade/runtime_facade_internal.h"

#include "runtime/facade/internal/world_batch_backend_provider.h"
#include "runtime/contracts/authority/runtime_authority_contract.h"
#include "runtime/contracts/composition/resolved_execution_plan.v1.generated.h"
#include "runtime/contracts/composition/runtime_composition_evidence.v1.generated.h"
#include "runtime/contracts/composition/mechanism_reference_manifest.v1.generated.h"
#include "core/engine/default_executable_composition_graph.h"

#include <nlohmann/json.hpp>

#include <cstddef>
#include <memory>
#include <random>
#include <limits>
#include <stdexcept>
#include <utility>

namespace {
std::shared_ptr<const RuntimeCompositionEvidence>
admit_composition_identity(const std::string &plan_json) {
    const auto manifest_json =
        runtime::authority_contracts::resolved_manifest_from_execution_plan_json(plan_json);
    if (!manifest_json) {
        throw std::invalid_argument(manifest_json.error().code + ":" +
                                    manifest_json.error().detail);
    }
    runtime::composition_contracts::BuiltinExecutionProfile profile;
    if (!runtime::engine::admit_builtin_execution_profile(manifest_json.value(), &profile)) {
        throw std::invalid_argument(
            "closed execution plan does not select an exact owner manifest");
    }
    const auto plan = nlohmann::json::parse(plan_json);
    const auto &inputs = plan.at("owner_inputs");
    const auto &bindings = plan.at("input_bindings");
    const auto &resolved = inputs.at("resolved_manifest");
    const auto &manifest = resolved.at("manifest");
    const auto &backend = inputs.at("backend_request");
    RuntimeCompositionEvidence anchors;
    anchors.composition_id = manifest.at("composition_id");
    anchors.requested_profile_id = manifest.at("requested_profile").at("profile_id");
    anchors.requested_profile_version = manifest.at("requested_profile").at("profile_version");
    anchors.runtime_request_sha256 = bindings.at("request_sha256");
    anchors.requested_manifest_sha256 = bindings.at("requested_manifest_sha256");
    anchors.resolved_manifest_sha256 = bindings.at("resolved_manifest_sha256");
    anchors.catalog_lock_sha256 = bindings.at("catalog_lock_sha256");
    anchors.profile_projection_sha256 = bindings.at("profile_projection_sha256");
    anchors.resolver_contract_version = resolved.at("resolver_contract_version");
    for (const auto &provider : manifest.at("providers")) {
        anchors.provider_versions.push_back(
            {provider.at("provider_id"), provider.at("implementation_version")});
    }
    anchors.backend = {
        .provider_id = backend.at("provider_id"),
        .implementation_version = backend.at("provider_implementation_version"),
        .backend_profile_id = backend.at("backend_profile_id"),
        .admitted_capabilities =
            backend.at("required_capabilities").get<std::vector<std::string>>(),
    };
    anchors.executable_graph_sha256 =
        profile == runtime::composition_contracts::BuiltinExecutionProfile::DefaultCompatibility
            ? std::string(
                  runtime::composition_evidence_contracts::generated::kExecutableGraphSha256)
            : std::string(runtime::composition_contracts::generated::
                              kMechanismReferenceExecutableGraphSha256);
    anchors.stage_contract_version = manifest.at("contract_versions").at("stage");
    return std::make_shared<const RuntimeCompositionEvidence>(std::move(anchors));
}

void verify_certified_realized_identities(const RuntimeFacadeIdentity &identity,
                                          const IWorldBatchBackend &backend) {
    if (!identity.admitted_composition) {
        throw std::logic_error("certified facade is missing admitted composition anchors");
    }
    const auto &anchors = *identity.admitted_composition;
    const runtime::backend::Diagnostics diagnostics = backend.diagnostics();
    for (const auto &world : diagnostics.world_compositions) {
        if (world.requested_manifest_sha256 != anchors.requested_manifest_sha256 ||
            world.resolved_manifest_sha256 != anchors.resolved_manifest_sha256 ||
            world.executable_graph_sha256 != anchors.executable_graph_sha256) {
            throw std::logic_error(
                "realized world identity does not match the admitted certified plan anchor");
        }
    }
}
} // namespace

echelon_forge::runtime_contracts::v1::RuntimeIncarnationRef issue_native_runtime_incarnation() {
    namespace rtc = echelon_forge::runtime_contracts::v1;
    // Distinguish maintained host instances without deriving identity from
    // data, memory addresses, or the selected configuration. Not a secret,
    // authentication mechanism, or cross-process registry.
    static const rtc::RuntimeHostIdentity host = [] {
        std::random_device source;
        std::uniform_int_distribution<std::uint64_t> distribution;
        const auto make_identity = [&] {
            rtc::RuntimeIdentity128 identity;
            do {
                identity = {distribution(source), distribution(source)};
            } while (!identity.well_formed());
            return identity;
        };
        return rtc::RuntimeHostIdentity{make_identity(), make_identity()};
    }();
    return {host, next_native_runtime_lifecycle_generation()};
}

RuntimeFacade::RuntimeFacade(std::size_t world_count)
    : RuntimeFacade(world_count,
                    std::string(runtime::contracts::generated::kDefaultResolvedExecutionPlanJson)) {
}

RuntimeFacade::RuntimeFacade(std::size_t world_count, std::string resolved_execution_plan_json)
    : identity_(std::make_shared<RuntimeFacadeIdentity>()) {
    if (resolved_execution_plan_json.empty()) {
        throw std::invalid_argument(
            "resolved_execution_plan_json must not be empty; use the default constructor for the "
            "certified default plan");
    }
    identity_->certification_status = RuntimeCompositionCertificationStatus::CertifiedMaintained;
    identity_->admitted_composition = admit_composition_identity(resolved_execution_plan_json);
    runtime::backend_provider::WorldBatchBackendProviderMaterialization materialized =
        runtime::backend_provider::materialize_default_world_batch_backend(
            world_count, resolved_execution_plan_json);
    if (!materialized) {
        throw std::runtime_error(materialized.error.code + "@" + materialized.error.subject + ": " +
                                 materialized.error.detail);
    }
    verify_certified_realized_identities(*identity_, *materialized.backend);
    identity_->backend_identity = std::move(materialized.identity);
    runtime_ = std::move(materialized.backend);
}

RuntimeFacade::RuntimeFacade(DevelopmentCompositionTag, std::size_t world_count,
                             std::string domain_profile, std::string pipeline_phase_policy)
    : identity_(std::make_shared<RuntimeFacadeIdentity>()) {
    identity_->certification_status = RuntimeCompositionCertificationStatus::UncertifiedDevelopment;
    identity_->admitted_composition = nullptr;
    const std::string bootstrap_plan_json(
        runtime::contracts::generated::kDefaultResolvedExecutionPlanJson);
    runtime::backend_provider::WorldBatchBackendProviderMaterialization materialized =
        runtime::backend_provider::materialize_default_world_batch_backend(
            world_count, bootstrap_plan_json, domain_profile, pipeline_phase_policy);
    if (!materialized) {
        throw std::runtime_error(materialized.error.code + "@" + materialized.error.subject + ": " +
                                 materialized.error.detail);
    }
    identity_->backend_identity = std::move(materialized.identity);
    runtime_ = std::move(materialized.backend);
}

RuntimeFacade RuntimeFacade::create_development_composition(std::size_t world_count,
                                                            std::string domain_profile,
                                                            std::string pipeline_phase_policy) {
    if (domain_profile.empty()) {
        throw std::invalid_argument("domain_profile must not be empty");
    }
    if (pipeline_phase_policy.empty()) {
        throw std::invalid_argument("pipeline_phase_policy must not be empty");
    }
    const auto mask = runtime::systems::parse_contribution_domain_mask(domain_profile);
    const auto policy = runtime::systems::parse_pipeline_phase_policy(pipeline_phase_policy);
    if (mask == runtime::systems::ContributionDomain::All &&
        policy == runtime::systems::PipelinePhasePolicy::SemanticCausalPhases) {
        return RuntimeFacade(world_count);
    }
    return RuntimeFacade(DevelopmentCompositionTag{}, world_count,
                         runtime::systems::contribution_domain_mask_name(mask),
                         std::string(runtime::systems::pipeline_phase_policy_name(policy)));
}

RuntimeFacade::RuntimeFacade(const RuntimeBatchConfig &config) : RuntimeFacade(config.world_count) {
    configure_batch(config);
}

// Out-of-line so std::unique_ptr<IWorldBatchBackend> can stay incomplete at
// the public header boundary.
RuntimeFacade::RuntimeFacade(RuntimeFacade &&) noexcept = default;
RuntimeFacade &RuntimeFacade::operator=(RuntimeFacade &&) noexcept = default;
RuntimeFacade::~RuntimeFacade() = default;

runtime::mechanisms::reference_physics::RoomTemperatureReadout
RuntimeFacade::read_room_temperature(const WorldEntityRef &ref, const std::string &unit) const {
    if (!runtime_) {
        throw std::logic_error("room temperature source facade is unavailable");
    }
    return runtime_->read_room_temperature(ref, unit);
}

bool RuntimeFacade::room_temperature_readout_is_current(
    const runtime::mechanisms::reference_physics::RoomTemperatureReadout &readout) const {
    return runtime_ && runtime_->room_temperature_readout_is_current(readout);
}

runtime::environment::TerrainElevationReadout
RuntimeFacade::read_terrain_elevation(std::size_t world_index, double x_m, double y_m) const {
    if (!runtime_) throw std::logic_error("terrain elevation source facade is unavailable");
    return runtime_->read_terrain_elevation(world_index, x_m, y_m);
}

bool RuntimeFacade::terrain_elevation_readout_is_current(
    const runtime::environment::TerrainElevationReadout &readout) const {
    return runtime_ && runtime_->terrain_elevation_readout_is_current(readout);
}

std::optional<runtime::environment::TerrainElevationRegion>
RuntimeFacade::read_terrain_elevation_region(std::size_t world_index,
                                             runtime::environment::TerrainCellBounds bounds) const {
    if (!runtime_) return std::nullopt;
    return runtime_->read_terrain_elevation_region(world_index, bounds);
}

std::optional<runtime::environment::TerrainElevationRegion>
RuntimeFacade::correspond_terrain_elevation_region(
    const runtime::environment::TerrainElevationRegion &prior) const {
    if (!prior.world_index()) return std::nullopt;
    auto current = read_terrain_elevation_region(*prior.world_index(), prior.bounds());
    if (!current || !current->same_logical_region(prior)) return std::nullopt;
    return current;
}

bool RuntimeFacade::terrain_elevation_region_is_current(
    const runtime::environment::TerrainElevationRegion &region) const {
    const auto current = correspond_terrain_elevation_region(region);
    return current && current->source().same_current_source(region.source());
}

std::optional<runtime::environment::TerrainElevationRegion>
RuntimeFacade::refine_terrain_elevation_region(
    const runtime::environment::TerrainElevationRegion &parent,
    runtime::environment::TerrainCellBounds child) const {
    if (!parent.world_index() || child == parent.bounds() || !parent.bounds().contains(child))
        return std::nullopt;
    // The newly acquired child also checks the provider and World epochs of
    // the parent. No gap between a separate parent check and the child read.
    auto view = read_terrain_elevation_region(*parent.world_index(), child);
    if (!view ||
        view->relation_to(parent) != runtime::environment::TerrainRegionRelation::StrictRefinement)
        return std::nullopt;
    return view;
}

bool RuntimeFacade::set_terrain_raster_layout(std::size_t world_index,
                                              runtime::environment::TerrainRasterLayout layout) {
    if (!runtime_) throw std::logic_error("terrain elevation source facade is unavailable");
    return runtime_->set_terrain_raster_layout(world_index, layout);
}

runtime::environment::TerrainResourceAdmission RuntimeFacade::admit_terrain_resource(
    const runtime::environment::TerrainResourceRequest &request,
    const runtime::environment::TerrainElevationReadout &expected) {
    if (!runtime_) throw std::logic_error("terrain resource facade is unavailable");
    return runtime_->admit_terrain_resource(request, expected);
}

runtime::environment::WindFieldReadout RuntimeFacade::read_wind_field(std::size_t world_index,
                                                                      double altitude_m) const {
    if (!runtime_) throw std::logic_error("wind Field facade is unavailable");
    return runtime_->read_wind_field(world_index, altitude_m);
}

bool RuntimeFacade::wind_field_readout_is_current(
    const runtime::environment::WindFieldReadout &readout) const {
    return runtime_ && runtime_->wind_field_readout_is_current(readout);
}

runtime::environment::WindFieldWriter
RuntimeFacade::bind_wind_field_writer(std::string writer_id,
                                      const runtime::environment::WindFieldReadout &expected) {
    if (!runtime_) throw std::logic_error("wind Field facade is unavailable");
    return runtime_->bind_wind_field_writer(std::move(writer_id), expected);
}

runtime::environment::WindFieldAdmission
RuntimeFacade::commit_wind_field(const runtime::environment::WindFieldParameters &parameters,
                                 const runtime::environment::WindFieldWriter &writer) {
    if (!runtime_) throw std::logic_error("wind Field facade is unavailable");
    return runtime_->commit_wind_field(parameters, writer);
}

runtime::state::ChildOfPartitionReadout
RuntimeFacade::read_child_of_partition(const WorldEntityRef &root) const {
    if (!runtime_) throw std::logic_error("ChildOf partition facade is unavailable");
    return runtime_->read_child_of_partition(root);
}

bool RuntimeFacade::child_of_partition_is_current(
    const runtime::state::ChildOfPartitionReadout &readout) const {
    return runtime_ && runtime_->child_of_partition_is_current(readout);
}

runtime::naval::StationRelationReadout
RuntimeFacade::read_station_relations(std::size_t world_index,
                                      std::vector<std::uint64_t> source_ids) const {
    if (!runtime_) throw std::logic_error("station relation facade is unavailable");
    return runtime_->read_station_relations(world_index, std::move(source_ids));
}

bool RuntimeFacade::station_relations_are_current(
    const runtime::naval::StationRelationReadout &readout) const {
    return runtime_ && runtime_->station_relations_are_current(readout);
}

runtime::naval::StationRelationWriter RuntimeFacade::bind_station_relation_writer(
    std::string writer_id, const runtime::naval::StationRelationReadout &expected) {
    if (!runtime_) throw std::logic_error("station relation facade is unavailable");
    return runtime_->bind_station_relation_writer(std::move(writer_id), expected);
}

void RuntimeFacade::commit_station_relations(
    const runtime::naval::StationRelationWriter &writer,
    const std::vector<runtime::naval::StationRelationUpdate> &updates) {
    if (!runtime_) throw std::logic_error("station relation facade is unavailable");
    runtime_->commit_station_relations(writer, updates);
}

echelon_forge::runtime_contracts::v1::RuntimeIncarnationRef
RuntimeFacade::runtime_incarnation_ref() const {
    if (!runtime_ || !identity_) {
        throw std::logic_error("runtime facade owner is unavailable");
    }
    // A failed batch cannot certify a live incarnation.
    if (!runtime_->failure_status().healthy) {
        throw std::logic_error("runtime facade owner is failed-closed");
    }
    return identity_->runtime_incarnation;
}

echelon_forge::runtime_contracts::v1::RuntimeWorldRef
RuntimeFacade::runtime_world_ref(std::size_t world_index) const {
    return {runtime_incarnation_ref(), static_cast<std::uint64_t>(world_index),
            runtime_->native_runtime_world_generation(world_index)};
}

bool RuntimeFacade::runtime_world_ref_is_current(
    const echelon_forge::runtime_contracts::v1::RuntimeWorldRef &expected) const {
    if (!expected.well_formed() || expected.world_slot > std::numeric_limits<std::size_t>::max()) {
        return false;
    }
    try {
        return runtime_world_ref(static_cast<std::size_t>(expected.world_slot)) == expected;
    } catch (const std::exception &) {
        return false;
    }
}

echelon_forge::runtime_contracts::v1::RuntimeEntityRef RuntimeFacade::runtime_entity_ref(
    const runtime::mechanisms::reference_physics::RoomTemperatureReadout &readout) const {
    // Validate the actual W2 publication before lifting it into this native
    // owner. Facade callers serialize operations with lifecycle mutations.
    if (!room_temperature_readout_is_current(readout)) {
        throw std::invalid_argument("public room entity requires a current admitted readout");
    }
    const auto ref = readout.ref();
    return {runtime_world_ref(static_cast<std::size_t>(ref.world_index)), ref.entity_id,
            readout.source_entity_serial()};
}

bool RuntimeFacade::runtime_entity_ref_is_current(
    const echelon_forge::runtime_contracts::v1::RuntimeEntityRef &expected) const {
    if (!expected.well_formed() || !runtime_world_ref_is_current(expected.world)) {
        return false;
    }
    try {
        // Full generation-bearing local Flecs id plus actual non-zero stable
        // spawn serial avoids reusing a public entity on allocator rollover.
        const auto readout = read_room_temperature(WorldEntityRef{
            .world_index = expected.world.world_slot, .entity_id = expected.entity_id});
        return readout.source_entity_serial() == expected.entity_generation;
    } catch (const std::exception &) {
        return false;
    }
}

echelon_forge::runtime_contracts::v1::RuntimeEpisodeRef RuntimeFacade::runtime_episode_ref(
    const runtime::mechanisms::reference_physics::RoomTemperatureReadout &readout) {
    if (!runtime_ || !identity_ || world_count() != 1 || readout.ref().world_index != 0) {
        throw std::invalid_argument("runtime episode requires one selected ordinary-room world");
    }
    // Existing W2 native issuance verifies live admission, actual entity and
    // exact room publication (including owner token). No separate episode law.
    const auto source = runtime_entity_ref(readout);
    auto &selection = identity_->selected_room_episode;
    if (selection && selection->episode.world == source.world) {
        if (selection->source != source ||
            selection->composition_incarnation != identity_->composition_incarnation) {
            throw std::invalid_argument(
                "runtime episode selection changed; a new world epoch is required");
        }
        return selection->episode;
    }
    // In this maintained scope the kernel's reset/world lifetime IS the
    // episode boundary. One actual issuer, never seed or state-digest identity.
    const auto generation = source.world.world_generation;
    selection = RuntimeSelectedRoomEpisode{
        .episode = {source.world,
                    {source.world.incarnation.incarnation_epoch, generation},
                    generation},
        .source = source,
        .composition_incarnation = identity_->composition_incarnation,
    };
    return selection->episode;
}

bool RuntimeFacade::runtime_episode_ref_is_current(
    const echelon_forge::runtime_contracts::v1::RuntimeEpisodeRef &expected) const {
    if (!expected.well_formed() || !runtime_ || !identity_ || !identity_->selected_room_episode ||
        world_count() != 1) {
        return false;
    }
    const auto &selection = *identity_->selected_room_episode;
    return selection.episode == expected &&
           selection.composition_incarnation == identity_->composition_incarnation &&
           runtime_entity_ref_is_current(selection.source);
}

echelon_forge::runtime_contracts::v1::RuntimeRequestRef RuntimeFacade::runtime_request_ref(
    const runtime::mechanisms::reference_physics::RoomTemperatureReadout &readout) const {
    return runtime_result_ref(readout).request;
}

bool RuntimeFacade::runtime_request_ref_is_current(
    const echelon_forge::runtime_contracts::v1::RuntimeRequestRef &expected) const {
    return runtime_result_ref_is_current({expected});
}

echelon_forge::runtime_contracts::v1::RuntimeResultRef RuntimeFacade::runtime_result_ref(
    const runtime::mechanisms::reference_physics::RoomTemperatureReadout &readout) const {
    if (!identity_ || !identity_->selected_room_episode) {
        throw std::invalid_argument("room publication has no selected runtime episode result");
    }
    const auto &selection = *identity_->selected_room_episode;
    if (!selection.completion || !runtime_result_ref_is_current(selection.completion->result) ||
        runtime_entity_ref(readout) != selection.source ||
        readout.publication_index() != selection.completion->readout.publication_index()) {
        throw std::invalid_argument("room publication has no current completed runtime result");
    }
    return selection.completion->result;
}

bool RuntimeFacade::runtime_result_ref_is_current(
    const echelon_forge::runtime_contracts::v1::RuntimeResultRef &expected) const {
    if (!expected.well_formed() || !runtime_episode_ref_is_current(expected.request.episode)) {
        return false;
    }
    const auto &selection = *identity_->selected_room_episode;
    try {
        return selection.completion && selection.completion->result == expected &&
               room_temperature_readout_is_current(selection.completion->readout) &&
               runtime_entity_ref(selection.completion->readout) == selection.source;
    } catch (const std::exception &) {
        return false;
    }
}

RuntimeNativeSnapshotFacts RuntimeFacade::native_snapshot_facts(std::size_t world_index) const {
    return runtime_->native_snapshot_facts(world_index);
}

RuntimeNativeSnapshotExpectation
RuntimeFacade::native_snapshot_expectation(std::size_t world_index) const {
    if (!runtime_) {
        throw std::logic_error("native snapshot source facade is unavailable");
    }
    return runtime_->native_snapshot_expectation(world_index);
}

RuntimeNativeWorldCheckpoint::RuntimeNativeWorldCheckpoint(
    std::shared_ptr<const State> state) noexcept
    : state_(std::move(state)) {}

std::size_t RuntimeNativeWorldCheckpoint::world_count() const noexcept {
    return state_->checkpoint.worlds.size();
}

bool RuntimeNativeWorldCheckpoint::same_state_as(
    const RuntimeNativeWorldCheckpoint &other) const noexcept {
    const auto &a = state_->checkpoint;
    const auto &b = other.state_->checkpoint;
    if (a.plan != b.plan || a.selection != b.selection ||
        a.catalog_identity != b.catalog_identity || a.worlds.size() != b.worlds.size())
        return false;
    for (std::size_t i = 0; i < a.worlds.size(); ++i) {
        const auto &x = a.worlds[i];
        const auto &y = b.worlds[i];
        if (x.step != y.step || x.world != y.world || x.rng != y.rng || x.clock != y.clock ||
            x.scenario != y.scenario || x.execution != y.execution ||
            x.episode_seed != y.episode_seed || x.events.identity != y.events.identity)
            return false;
    }
    return true;
}

RuntimeNativeWorldCheckpoint
RuntimeFacade::capture_world_batch(const std::vector<RuntimeNativeSnapshotExpectation> &expected,
                                   const std::vector<WorldEntityRef> &refs) {
    if (!runtime_ || !identity_ || !identity_->admitted_composition || expected.empty() ||
        expected.size() != world_count()) {
        throw std::invalid_argument(
            "native checkpoint requires one expectation per certified World");
    }
    for (std::size_t i = 0; i < expected.size(); ++i) {
        const auto checked = validate_native_snapshot_expectation(i, expected[i]);
        if (!checked.current()) throw std::invalid_argument(checked.diagnostic);
    }
    verify_certified_realized_identities(*identity_, *runtime_);
    auto checkpoint = runtime_->capture_world_batch(refs);
    for (std::size_t i = 0; i < expected.size(); ++i) {
        if (!validate_native_snapshot_expectation(i, expected[i]).current()) {
            throw std::runtime_error("native checkpoint source changed during capture");
        }
    }
    return checkpoint;
}

RuntimeRestoredBatch
RuntimeFacade::restore_world_batch(const RuntimeNativeWorldCheckpoint &checkpoint) {
    RuntimeFacade receiver(checkpoint.world_count(), checkpoint.state_->checkpoint.plan);
    auto refs = receiver.runtime_->restore_world_batch(checkpoint);
    verify_certified_realized_identities(*receiver.identity_, *receiver.runtime_);
    return {std::move(receiver), std::move(refs)};
}

RuntimeNativeWorldCheckpoint
RuntimeFacade::capture_single_world(const RuntimeNativeSnapshotExpectation &expected,
                                    const std::vector<std::uint64_t> &entity_ids) {
    if (!runtime_ || world_count() != 1) {
        throw std::invalid_argument("native checkpoint requires one certified World");
    }
    std::vector<WorldEntityRef> refs;
    refs.reserve(entity_ids.size());
    for (const auto id : entity_ids)
        refs.push_back({.world_index = 0, .entity_id = id});
    return capture_world_batch({expected}, refs);
}

RuntimeRestoredWorld
RuntimeFacade::restore_single_world(const RuntimeNativeWorldCheckpoint &checkpoint) {
    if (checkpoint.world_count() != 1) {
        throw std::invalid_argument("single-World restore requires exactly one World");
    }
    auto restored = restore_world_batch(checkpoint);
    std::vector<std::uint64_t> ids;
    ids.reserve(restored.refs.size());
    for (const auto &ref : restored.refs)
        ids.push_back(ref.entity_id);
    return {std::move(restored.facade), std::move(ids)};
}

RuntimeNativeSnapshotCheckResult RuntimeFacade::validate_native_snapshot_expectation(
    std::size_t world_index, const RuntimeNativeSnapshotExpectation &expected) const {
    if (!runtime_) {
        return {.status = RuntimeNativeSnapshotCheckStatus::SourceRejected,
                .diagnostic = "native snapshot source facade is unavailable"};
    }
    return runtime_->validate_native_snapshot_expectation(world_index, expected);
}

RuntimeNativeBranchForkResult RuntimeFacade::fork_native_branch_if_current(
    std::size_t world_index, const RuntimeNativeSnapshotExpectation &expected,
    std::string intervention_digest, std::uint64_t horizon) {
    if (!runtime_) {
        return {.status = RuntimeNativeBranchForkStatus::SourceRejected,
                .diagnostic = "native branch source facade is unavailable"};
    }
    return runtime_->fork_native_branch_if_current(world_index, expected,
                                                   std::move(intervention_digest), horizon);
}

std::unique_ptr<RuntimeFacadeNativeBranch>
RuntimeFacade::fork_native_branch(std::size_t world_index, std::string intervention_digest,
                                  std::uint64_t horizon) {
    return runtime_->fork_native_branch(world_index, std::move(intervention_digest), horizon);
}
