#include "runtime/facade/runtime_facade_types.h"

#include "runtime/facade/internal/flecs_cpu_backend.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "runtime/facade/runtime_facade_internal.h"
#include "echelon_forge/kernel/hash.h"
#include "runtime/contracts/composition/resolved_execution_plan.v1.generated.h"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <limits>
#include <memory>
#include <nlohmann/json.hpp>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace {

bool lower_hex_sha256(const std::string &value) {
    if (value.size() != 64) {
        return false;
    }
    return std::all_of(value.begin(), value.end(), [](unsigned char character) {
        return std::isdigit(character) != 0 || (character >= 'a' && character <= 'f');
    });
}

bool valid_pilot_action(const PilotAction &action) {
    const auto in_range = [](double value, double minimum, double maximum) {
        return std::isfinite(value) && value >= minimum && value <= maximum;
    };
    return action.active && in_range(action.stick_pitch, -1.0, 1.0) &&
           in_range(action.stick_roll, -1.0, 1.0) && in_range(action.rudder, -1.0, 1.0) &&
           in_range(action.throttle, 0.0, 1.0) && in_range(action.gear_handle, 0.0, 1.0) &&
           in_range(action.flaps, 0.0, 1.0) && in_range(action.speedbrake, 0.0, 1.0) &&
           in_range(action.brake, 0.0, 1.0) && std::isfinite(action.radar_scan_az) &&
           std::isfinite(action.radar_scan_el) && action.weapon_select_id >= 0 &&
           action.jammer_mode >= -1 && action.jammer_mode <= 2;
}

std::vector<std::uint8_t> bytes(const std::string &value) {
    return {value.begin(), value.end()};
}

RuntimeNativeSnapshotFacts snapshot_for(SimulationKernel &kernel, std::uint64_t step) {
    const std::string world = runtime::contracts::serialize_native_world_state(kernel);
    const std::string rng = runtime::contracts::serialize_native_rng_state(kernel);
    return {
        .step = step,
        .state_digest = echelon_forge::kernel::sha256_hex(world),
        .event_cursor = step,
        .rng_digest = echelon_forge::kernel::sha256_hex(rng),
        .terminated = false,
        .episode_seed =
            nlohmann::json::parse(world).at("identity").at("episode_seed").get<std::uint64_t>(),
    };
}

using EntityRemap = std::unordered_map<std::uint64_t, std::uint64_t>;

struct ClonedKernel {
    std::shared_ptr<SimulationKernel> kernel;
    // Source-local entity ids to target-local entity ids.  The public branch
    // keeps its source ids as stable handles and composes this map at every
    // checkpoint/fork boundary.
    EntityRemap local_entity_remap;
};

ClonedKernel clone_kernel(SimulationKernel &source, std::uint64_t step) {
    // Existing unguarded checkpoint/fork callers also receive a coherent
    // native transfer bundle. Guarded callers already hold this recursive lock
    // from comparison through clone. Neither contract makes facade-level
    // sequence counters or branch ownership multi-thread safe.
    auto operation = runtime::contracts::NativeWorldStateCodec::acquire_snapshot_operation(source);
    std::unordered_map<std::string, std::uint64_t> source_ids_by_name;
    {
        auto lease = source.acquire_world_lease();
        lease.world().query<SimObject>().each([&](flecs::entity entity, const SimObject &) {
            std::string name = entity.name() != nullptr ? entity.name() : "";
            if (name.empty() || name.starts_with('#')) {
                name = "p4b-simobject-" + std::to_string(entity.id());
            }
            source_ids_by_name.emplace(std::move(name), static_cast<std::uint64_t>(entity.id()));
        });
    }
    const std::string world = runtime::contracts::serialize_native_world_state(source);
    const std::string rng = runtime::contracts::serialize_native_rng_state(source);
    // The native codec requires a nonzero barrier sequence even for the
    // initial step-zero snapshot. This branch barrier is local to the child;
    // it does not claim a candidate-host episode barrier.
    const std::string clock =
        runtime::contracts::serialize_native_clock_state(source, step, step + 1);
    const std::string settings = runtime::contracts::serialize_native_scenario_settings(source);

    // Preserve the source kernel's admitted composition (domain mask and
    // pipeline phase policy) on the generated default execution plan before
    // restoring reflected ECS state, RNG, clock, and scenario settings.
    // Non-default execution profiles (e.g. MechanismReferenceV1) fail closed
    // in serialize_native_world_state(source) above.
    const SimulationKernelCompositionOptions composition_options{
        .domain_mask = source.domain_mask(),
        .phase_policy = source.pipeline_phase_policy(),
    };
    auto child = std::make_shared<SimulationKernel>(
        std::string(runtime::contracts::generated::kDefaultResolvedExecutionPlanJson),
        composition_options);
    if (!runtime::contracts::restore_native_world_state(*child, bytes(world))) {
        throw std::runtime_error("native child branch could not restore world state");
    }
    if (!runtime::contracts::restore_native_rng_state(*child, bytes(rng))) {
        throw std::runtime_error("native child branch could not restore RNG state");
    }
    if (!runtime::contracts::restore_native_clock_state(*child, bytes(clock))) {
        throw std::runtime_error("native child branch could not restore clock state");
    }
    if (!runtime::contracts::restore_native_scenario_settings(*child, bytes(settings))) {
        throw std::runtime_error("native child branch could not restore scenario settings");
    }

    // A successful individual restore is not sufficient to publish a
    // state-transfer owner. Re-export the actual child through the same
    // admitted codecs, requiring the original canonical contents and
    // executable composition before handing an independent world to the
    // caller. The existing default execution-graph admission permits
    // distinct manifest metadata; compare the existing projected graph,
    // not an unrelated manifest identity. Local incarnation/generation and
    // Flecs entity ids are not transferred; the world codec projects logical
    // entity identities.
    if (runtime::contracts::serialize_native_world_state(*child) != world ||
        runtime::contracts::serialize_native_rng_state(*child) != rng ||
        runtime::contracts::serialize_native_clock_state(*child, step, step + 1) != clock ||
        runtime::contracts::serialize_native_scenario_settings(*child) != settings ||
        child->executable_composition_graph_sha256() !=
            source.executable_composition_graph_sha256() ||
        child->domain_mask() != source.domain_mask() ||
        child->pipeline_phase_policy() != source.pipeline_phase_policy()) {
        throw std::runtime_error("native child branch did not reproduce admitted source state");
    }

    const auto document = nlohmann::json::parse(world);
    if (!document.contains("results") || !document.at("results").is_array()) {
        throw std::runtime_error("native child branch world state has no entity identities");
    }
    EntityRemap remap;
    remap.reserve(document.at("results").size());
    auto lease = child->acquire_world_lease();
    for (const auto &result : document.at("results")) {
        if (!result.is_object() || !result.contains("name") || !result.at("name").is_string()) {
            throw std::runtime_error("native child branch entity identity is malformed: " +
                                     result.dump());
        }
        const auto name = result.at("name").get_ref<const std::string &>();
        const auto source_id = source_ids_by_name.find(name);
        if (source_id == source_ids_by_name.end()) {
            throw std::runtime_error("native child branch entity identity has no source owner: " +
                                     name);
        }
        const auto entity = lease.world().lookup(name.c_str());
        if (!entity.is_valid() || !entity.is_alive() || !entity.has<SimObject>() ||
            !remap.emplace(source_id->second, static_cast<std::uint64_t>(entity.id())).second) {
            throw std::runtime_error("native child branch entity identity was not restored");
        }
    }
    return {.kernel = std::move(child), .local_entity_remap = std::move(remap)};
}

std::optional<std::uint64_t> translate_entity(const EntityRemap &remap, std::uint64_t external_id) {
    const auto found = remap.find(external_id);
    return found == remap.end() ? std::nullopt : std::optional<std::uint64_t>(found->second);
}

EntityRemap compose_remap(const EntityRemap &external_to_source,
                          const EntityRemap &source_to_target) {
    EntityRemap result;
    result.reserve(external_to_source.size());
    for (const auto &[external_id, source_id] : external_to_source) {
        const auto target = source_to_target.find(source_id);
        if (target == source_to_target.end()) {
            throw std::runtime_error("native child branch lost an entity identity");
        }
        result.emplace(external_id, target->second);
    }
    return result;
}

} // namespace

bool RuntimeNativeSnapshotFacts::well_formed() const noexcept {
    return lower_hex_sha256(state_digest) && lower_hex_sha256(rng_digest) && event_cursor == step &&
           episode_seed.has_value();
}

// The expectation derives its identity from the exact maintained codec
// payloads used by clone_kernel, including clock and settings (which are not
// part of the legacy detached snapshot facts). The owner epoch is separate
// from content identity, so equality of payloads never grants authority.
class RuntimeNativeSnapshotExpectationAccess {
  public:
    static RuntimeNativeSnapshotExpectation capture(SimulationKernel &source, std::uint64_t step) {
        auto operation =
            runtime::contracts::NativeWorldStateCodec::acquire_snapshot_operation(source);
        RuntimeNativeSnapshotExpectation result;
        result.incarnation_ =
            runtime::contracts::NativeWorldStateCodec::snapshot_incarnation(source);
        result.facts_ = read_runtime_native_snapshot_facts(source, step);
        const auto clock = runtime::contracts::serialize_native_clock_state(source, step, step + 1);
        const auto settings = runtime::contracts::serialize_native_scenario_settings(source);
        result.transfer_identity_ = echelon_forge::kernel::sha256_hex(
            result.facts_.state_digest + result.facts_.rng_digest +
            echelon_forge::kernel::sha256_hex(clock) + echelon_forge::kernel::sha256_hex(settings) +
            source.resolved_composition_sha256() + source.executable_composition_graph_sha256() +
            std::to_string(source.world_composition_generation()));
        if (result.incarnation_.expired()) {
            throw std::logic_error("native snapshot owner incarnation is retired");
        }
        return result;
    }

    static RuntimeNativeSnapshotCheckResult
    validate(SimulationKernel &source, std::uint64_t step,
             const RuntimeNativeSnapshotExpectation &expected) {
        try {
            // Use the same owner and codec admission as a guarded fork, but
            // without creating a child or inventing a transfer request.
            auto operation =
                runtime::contracts::NativeWorldStateCodec::acquire_snapshot_operation(source);
            const auto incarnation =
                runtime::contracts::NativeWorldStateCodec::snapshot_incarnation(source);
            if (expected.incarnation_.expired()) {
                return {.status = RuntimeNativeSnapshotCheckStatus::RetiredExpectation,
                        .diagnostic = "native snapshot expectation owner incarnation is retired"};
            }
            if (incarnation.owner_before(expected.incarnation_) ||
                expected.incarnation_.owner_before(incarnation)) {
                return {.status = RuntimeNativeSnapshotCheckStatus::WrongOwner,
                        .diagnostic = "native snapshot expectation belongs to another owner"};
            }
            const auto current = capture(source, step);
            if (expected.facts_ != current.facts_ ||
                expected.transfer_identity_ != current.transfer_identity_) {
                return {.status = RuntimeNativeSnapshotCheckStatus::StaleState,
                        .diagnostic = "native snapshot expectation no longer matches source state"};
            }
            return {.status = RuntimeNativeSnapshotCheckStatus::Current};
        } catch (const std::exception &error) {
            return {.status = RuntimeNativeSnapshotCheckStatus::SourceRejected,
                    .diagnostic = error.what()};
        }
    }
};

RuntimeNativeSnapshotFacts read_runtime_native_snapshot_facts(SimulationKernel &source,
                                                              std::uint64_t step) {
    auto operation = runtime::contracts::NativeWorldStateCodec::acquire_snapshot_operation(source);
    auto facts = snapshot_for(source, step);
    if (!facts.well_formed()) {
        throw std::runtime_error("native identity owner produced malformed snapshot facts");
    }
    return facts;
}

RuntimeNativeSnapshotExpectation read_runtime_native_snapshot_expectation(SimulationKernel &source,
                                                                          std::uint64_t step) {
    return RuntimeNativeSnapshotExpectationAccess::capture(source, step);
}

RuntimeNativeSnapshotCheckResult
validate_runtime_native_snapshot_expectation(SimulationKernel &source, std::uint64_t step,
                                             const RuntimeNativeSnapshotExpectation &expected) {
    return RuntimeNativeSnapshotExpectationAccess::validate(source, step, expected);
}

std::optional<RuntimeNativeBranchForkResult> check_runtime_native_snapshot_expectation(
    SimulationKernel &source, std::uint64_t step, const RuntimeNativeSnapshotExpectation &expected,
    const std::string &intervention_digest, std::uint64_t horizon) {
    if (horizon == 0 || !lower_hex_sha256(intervention_digest)) {
        return RuntimeNativeBranchForkResult{
            .status = RuntimeNativeBranchForkStatus::InvalidRequest,
            .diagnostic = "native branch requires a digest and positive horizon"};
    }
    auto checked = validate_runtime_native_snapshot_expectation(source, step, expected);
    auto status = RuntimeNativeBranchForkStatus::SourceRejected;
    switch (checked.status) {
    case RuntimeNativeSnapshotCheckStatus::Current:
        return std::nullopt;
    case RuntimeNativeSnapshotCheckStatus::RetiredExpectation:
        status = RuntimeNativeBranchForkStatus::RetiredExpectation;
        break;
    case RuntimeNativeSnapshotCheckStatus::WrongOwner:
        status = RuntimeNativeBranchForkStatus::WrongOwner;
        break;
    case RuntimeNativeSnapshotCheckStatus::StaleState:
        status = RuntimeNativeBranchForkStatus::StaleState;
        break;
    case RuntimeNativeSnapshotCheckStatus::SourceRejected:
        break;
    case RuntimeNativeSnapshotCheckStatus::InvalidRequest:
        status = RuntimeNativeBranchForkStatus::InvalidRequest;
        break;
    }
    return RuntimeNativeBranchForkResult{.status = status,
                                         .diagnostic = std::move(checked.diagnostic)};
}

struct RuntimeFacadeNativeBranch::ConstructionKey {};

struct RuntimeFacadeNativeBranch::State {
    echelon_forge::runtime_contracts::v1::RuntimeIncarnationRef incarnation =
        issue_native_runtime_incarnation();
    std::shared_ptr<SimulationKernel> kernel;
    std::uint64_t step = 0;
    std::uint64_t remaining_steps = 0;
    std::string intervention_digest;
    EntityRemap entity_remap;
    bool valid = false;
};

RuntimeFacadeNativeBranch::RuntimeFacadeNativeBranch(const ConstructionKey &,
                                                     std::shared_ptr<State> state) noexcept
    : state_(std::move(state)) {}

RuntimeFacadeNativeBranch::RuntimeFacadeNativeBranch(RuntimeFacadeNativeBranch &&) noexcept =
    default;
RuntimeFacadeNativeBranch &
RuntimeFacadeNativeBranch::operator=(RuntimeFacadeNativeBranch &&) noexcept = default;
RuntimeFacadeNativeBranch::~RuntimeFacadeNativeBranch() = default;

bool RuntimeFacadeNativeBranch::valid() const noexcept {
    return state_ != nullptr && state_->valid && state_->kernel != nullptr;
}

std::string RuntimeFacadeNativeBranch::domain_profile() const {
    if (!valid()) {
        return {};
    }
    return runtime::systems::contribution_domain_mask_name(state_->kernel->domain_mask());
}

std::string RuntimeFacadeNativeBranch::pipeline_phase_policy() const {
    if (!valid()) {
        return {};
    }
    return std::string(
        runtime::systems::pipeline_phase_policy_name(state_->kernel->pipeline_phase_policy()));
}

std::string RuntimeFacadeNativeBranch::composition_certification_status() const {
    if (!valid()) {
        return {};
    }
    if (state_->kernel->domain_mask() == runtime::systems::ContributionDomain::All &&
        state_->kernel->pipeline_phase_policy() ==
            runtime::systems::PipelinePhasePolicy::SemanticCausalPhases) {
        return "certified_maintained";
    }
    return "uncertified_development";
}

SimulationKernel &runtime::facade::testing::RuntimeFacadeTestAccess::native_branch_kernel(
    RuntimeFacadeNativeBranch &branch) {
    if (!branch.valid()) {
        throw std::logic_error("native branch is unavailable");
    }
    return *branch.state_->kernel;
}

RuntimeNativeSnapshotFacts RuntimeFacadeNativeBranch::snapshot_facts() const {
    if (!valid()) {
        return {};
    }
    try {
        return read_runtime_native_snapshot_facts(*state_->kernel, state_->step);
    } catch (...) {
        return {};
    }
}

echelon_forge::runtime_contracts::v1::RuntimeWorldRef
RuntimeFacadeNativeBranch::runtime_world_ref() const {
    if (!valid()) {
        throw std::logic_error("native branch source is unavailable");
    }
    return {state_->incarnation, 0, state_->kernel->native_runtime_world_generation()};
}

bool RuntimeFacadeNativeBranch::runtime_world_ref_is_current(
    const echelon_forge::runtime_contracts::v1::RuntimeWorldRef &expected) const {
    if (!expected.well_formed()) {
        return false;
    }
    try {
        return runtime_world_ref() == expected;
    } catch (const std::exception &) {
        return false;
    }
}

RuntimeNativeSnapshotExpectation RuntimeFacadeNativeBranch::snapshot_expectation() const {
    if (!valid()) {
        throw std::logic_error("native branch source is unavailable");
    }
    return read_runtime_native_snapshot_expectation(*state_->kernel, state_->step);
}

RuntimeNativeSnapshotCheckResult RuntimeFacadeNativeBranch::validate_snapshot_expectation(
    const RuntimeNativeSnapshotExpectation &expected) const {
    if (!valid()) {
        return {.status = RuntimeNativeSnapshotCheckStatus::SourceRejected,
                .diagnostic = "native branch source is unavailable"};
    }
    return validate_runtime_native_snapshot_expectation(*state_->kernel, state_->step, expected);
}

RuntimeNativeBranchForkResult RuntimeFacadeNativeBranch::fork_native_branch_if_current(
    const RuntimeNativeSnapshotExpectation &expected, std::string intervention_digest,
    std::uint64_t horizon) const {
    if (!valid()) {
        return {.status = RuntimeNativeBranchForkStatus::SourceRejected,
                .diagnostic = "native branch source is unavailable"};
    }
    try {
        auto operation =
            runtime::contracts::NativeWorldStateCodec::acquire_snapshot_operation(*state_->kernel);
        if (auto rejection = check_runtime_native_snapshot_expectation(
                *state_->kernel, state_->step, expected, intervention_digest, horizon)) {
            return std::move(*rejection);
        }
        // Reuse the maintained checkpoint/fork owner path without changing its
        // restore contract or admitting new state-transfer dependencies.
        auto branch = fork_native_branch(std::move(intervention_digest), horizon);
        if (!branch) {
            return {.status = RuntimeNativeBranchForkStatus::CloneFailed,
                    .diagnostic = "native branch checkpoint/restore rejected"};
        }
        return {.status = RuntimeNativeBranchForkStatus::Forked, .branch = std::move(branch)};
    } catch (const std::exception &error) {
        return {.status = RuntimeNativeBranchForkStatus::SourceRejected,
                .diagnostic = error.what()};
    }
}

bool RuntimeFacadeNativeBranch::step_pilot_actions(
    const std::vector<WorldPilotActionAssignment> &actions) {
    if (!valid() || state_->remaining_steps == 0 || actions.size() > 64) {
        return false;
    }
    bool mutation_started = false;
    try {
        std::vector<std::pair<std::uint64_t, const PilotAction *>> translated;
        translated.reserve(actions.size());
        std::set<std::uint64_t> target_ids;
        for (const auto &assignment : actions) {
            if (assignment.world_index != 0 || assignment.entity_id == 0 ||
                !valid_pilot_action(assignment.action)) {
                return false;
            }
            const auto entity_id = translate_entity(state_->entity_remap, assignment.entity_id);
            if (!entity_id.has_value() || !target_ids.insert(*entity_id).second) {
                return false;
            }
            translated.emplace_back(*entity_id, &assignment.action);
        }
        {
            auto lease = state_->kernel->acquire_world_lease();
            for (const auto &[entity_id, _action] : translated) {
                const auto entity = lease.world().entity(entity_id);
                if (!entity.is_valid() || !entity.is_alive() || !entity.has<SimObject>() ||
                    entity.get<Transform>() == nullptr || entity.get<Velocity>() == nullptr) {
                    return false;
                }
            }
        }
        SimulationKernelCommandSurface commands(*state_->kernel);
        mutation_started = true;
        for (const auto &[entity_id, action] : translated) {
            commands.set_pilot_action(entity_id, *action);
        }
        state_->kernel->step();
    } catch (...) {
        // Preflight rejection is retryable; a partially applied action batch
        // or native step has no rollback and must retire this child owner.
        if (mutation_started) {
            state_->valid = false;
        }
        return false;
    }
    ++state_->step;
    --state_->remaining_steps;
    return true;
}

ObservationBatchPacket
RuntimeFacadeNativeBranch::read_observation_packet(const std::vector<WorldEntityRef> &refs) const {
    ObservationBatchPacket packet{};
    packet.refs = refs;
    packet.barrier_id = "export";
    packet.snapshot_version = state_ != nullptr ? state_->step + 1 : 0;
    if (!valid()) {
        return packet;
    }
    try {
        packet.provenance.information_state_layer =
            std::string(kPolicyInformationStateAgentObservation);
        packet.provenance.source_label = std::string(kPolicySourceLabelFacadeObservationPacket);
        packet.provenance.maintained_status = std::string(kPolicyMaintainedStatusMaintained);
        packet.provenance.observation_packet_ids = {"obs:facade-native-branch:" +
                                                    std::to_string(packet.snapshot_version)};
        packet.provenance.source_observation_versions = {"branch:" +
                                                         std::to_string(packet.snapshot_version)};
        for (const auto &ref : refs) {
            if (ref.world_index != 0 || ref.entity_id == 0) {
                return {};
            }
            const auto entity_id = translate_entity(state_->entity_remap, ref.entity_id);
            if (!entity_id.has_value()) {
                return {};
            }
            auto lease = state_->kernel->acquire_world_lease();
            auto entity = lease.world().entity(*entity_id);
            if (!entity.is_valid() || !entity.is_alive() || !entity.get<Transform>() ||
                !entity.get<Velocity>()) {
                return {};
            }
            auto observation = state_->kernel->get_agent_observation(*entity_id);
            // Keep the caller's logical handle stable across a native restore;
            // the child-local Flecs id is an implementation detail.
            observation.id = ref.entity_id;
            packet.agent_observations.push_back(std::move(observation));
            packet.instrument_states.push_back(state_->kernel->get_instrument_state(*entity_id));
        }
        if (!packet.agent_observations.empty()) {
            packet.source_time_s = packet.agent_observations.front().sim_time;
        }
        return packet;
    } catch (...) {
        return {};
    }
}

std::unique_ptr<RuntimeFacadeNativeBranch> RuntimeFacadeNativeBranch::checkpoint() const {
    if (!valid()) {
        return {};
    }
    try {
        auto cloned = clone_kernel(*state_->kernel, state_->step);
        auto child_state = std::make_shared<State>();
        child_state->kernel = std::move(cloned.kernel);
        child_state->step = state_->step;
        child_state->remaining_steps = state_->remaining_steps;
        child_state->intervention_digest = state_->intervention_digest;
        child_state->entity_remap = compose_remap(state_->entity_remap, cloned.local_entity_remap);
        child_state->valid = true;
        return std::unique_ptr<RuntimeFacadeNativeBranch>(
            new RuntimeFacadeNativeBranch(ConstructionKey{}, std::move(child_state)));
    } catch (...) {
        return {};
    }
}

std::unique_ptr<RuntimeFacadeNativeBranch>
RuntimeFacadeNativeBranch::fork_native_branch(std::string intervention_digest,
                                              std::uint64_t horizon) const {
    if (!valid() || horizon == 0 || !lower_hex_sha256(intervention_digest)) {
        return {};
    }
    auto child = checkpoint();
    if (child == nullptr) {
        return {};
    }
    child->state_->remaining_steps = horizon;
    child->state_->intervention_digest = std::move(intervention_digest);
    return child;
}

// Kept in this translation unit so the PIMPL remains opaque at the public
// facade boundary. FlecsCpuBackend is the only constructor of a branch.
std::unique_ptr<RuntimeFacadeNativeBranch>
make_runtime_facade_native_branch(SimulationKernel &source, std::uint64_t step,
                                  std::string intervention_digest, std::uint64_t horizon) {
    if (horizon == 0 || !lower_hex_sha256(intervention_digest)) {
        return {};
    }
    try {
        auto cloned = clone_kernel(source, step);
        auto state = std::make_shared<RuntimeFacadeNativeBranch::State>();
        state->kernel = std::move(cloned.kernel);
        state->step = step;
        state->remaining_steps = horizon;
        state->intervention_digest = std::move(intervention_digest);
        state->entity_remap = std::move(cloned.local_entity_remap);
        state->valid = true;
        return std::unique_ptr<RuntimeFacadeNativeBranch>(new RuntimeFacadeNativeBranch(
            RuntimeFacadeNativeBranch::ConstructionKey{}, std::move(state)));
    } catch (const std::exception &) {
        return {};
    }
}
