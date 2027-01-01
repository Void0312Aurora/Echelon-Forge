#include "simulation_kernel.h"
#if defined(EF_RUNTIME_COMPOSITION_TESTING)
#include "core/engine/testing/simulation_kernel_composition_test_access.h"
#endif
#include "state_transfer_component_reflection.h"
#include "process_environment.h"

#include "components/basic/stable_identity.h"
#include "components/physics/instruments.h"
#include "components/physics/reference_physics.h"
#include "core/interfaces/acoustic_model.h"
#include "core/interfaces/control_model.h"
#include "core/interfaces/effects_model.h"
#include "core/interfaces/engagement_event_store.h"
#include "core/interfaces/environment_model.h"
#include "core/interfaces/guidance_model.h"
#include "core/interfaces/sensor_model.h"
#include "core/interfaces/stochastic_draw.h"
#include "core/interfaces/unit_factory.h"
#include "models/environment/default_environment_resources.h"
#include "models/weapons/missile_guidance_types.h"
#include "runtime/providers/default_simulation_provider_catalog.h"
#include "runtime/contracts/authority/runtime_authority_contract.h"
#include "runtime/contracts/composition/resolved_execution_plan.v1.generated.h"
#include "runtime/contracts/mechanisms/reference_physics.v1.generated.h"
#include "runtime/contracts/world_batch_contracts.h"
#include "systems/domains/ground/movement_effects.h"
#include "systems/domains/air/aero_state_system.h"
#include "systems/domains/air/aerodynamics_system.h"
#include "systems/systems/sensor_system.h"
#include "systems/domains/air/propulsion_system.h"
#include "systems/physics/force_system.h"
#include "systems/domains/naval/ship_motion_system.h"
#include "systems/domains/naval/submarine_motion_system.h"

#include <spdlog/spdlog.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <exception>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

#if defined(EF_RUNTIME_COMPOSITION_TESTING)
namespace {
thread_local const SimulationKernel *fail_reset_allocation_for = nullptr;
}

void SimulationKernelCompositionTestAccess::fail_next_reset_allocation(SimulationKernel &kernel) {
    fail_reset_allocation_for = &kernel;
}
#endif

namespace {
constexpr const char *kTransferReflectionSpawnReservation =
    "__echelon_forge_transfer_reflection_spawn_reservation";

void require_fixed_builtin_physics_environment() {
    constexpr const char *overrides[] = {
        "CMO_ROT_MAX_RATE_CROSS_RAD_S",      "CMO_ROT_MAX_TORQUE_NM",
        "CMO_ROT_MAX_ANG_ACCEL_RAD_S2",      "CMO_ROT_MAX_RATE_RAD_S",
        "CMO_ROT_SINGULARITY_MIN_PITCH_DEG", "CMO_ROT_PITCH_LIMIT_DEG",
        "CMO_FBW_PROTECTION_MODE",
    };
    for (const char *name : overrides) {
        if (process_environment::read(name).has_value()) {
            throw std::invalid_argument(
                std::string("builtin.default_physics.v1 refuses process override ") + name +
                "; unset it before constructing a runtime");
        }
    }
}
} // namespace

std::uint64_t next_native_runtime_lifecycle_generation() {
    static std::atomic<std::uint64_t> next{1};
    auto value = next.load(std::memory_order_relaxed);
    for (;;) {
        if (value == std::numeric_limits<std::uint64_t>::max()) {
            throw std::overflow_error("native runtime lifecycle generation exhausted");
        }
        if (next.compare_exchange_weak(value, value + 1, std::memory_order_relaxed)) {
            return value;
        }
    }
}

SimulationKernel::SimulationKernel() : SimulationKernel(SimulationKernelCompositionOptions{}) {}

SimulationKernel::SimulationKernel(SimulationKernelCompositionOptions options)
    : SimulationKernel(
          std::string(runtime::contracts::generated::kDefaultResolvedExecutionPlanJson), options) {}

SimulationKernel::SimulationKernel(std::string resolved_manifest_json)
    : SimulationKernel(std::move(resolved_manifest_json), {},
                       SimulationKernelCompositionOptions{}) {}

SimulationKernel::SimulationKernel(std::string resolved_manifest_json,
                                   SimulationKernelCompositionOptions options)
    : SimulationKernel(std::move(resolved_manifest_json), {}, options) {}

SimulationKernel::SimulationKernel(
    std::string resolved_manifest_json,
    std::vector<std::shared_ptr<runtime::composition::RuntimeFactory>>
        additional_provider_factories,
    SimulationKernelCompositionOptions options)
    : domain_mask_(options.domain_mask | runtime::systems::ContributionDomain::Core),
      phase_policy_(options.phase_policy) {
    require_fixed_builtin_physics_environment();
    if (auto manifest = runtime::authority_contracts::resolved_manifest_from_execution_plan_json(
            resolved_manifest_json)) {
        resolved_manifest_json = std::move(manifest).value();
    }
    const auto admission =
        runtime::providers::admit_simulation_composition_profile(resolved_manifest_json);
    if (!admission) {
        const auto &error = admission.error();
        throw std::runtime_error("default simulation composition failed: " + error.code + ":" +
                                 error.subject + ":" + error.detail);
    }
    execution_profile_ = admission.value();
    if (execution_profile_ != runtime::systems::BuiltinExecutionProfile::DefaultCompatibility &&
        domain_mask_ != runtime::systems::ContributionDomain::All) {
        throw std::invalid_argument(
            "domain-scoped composition is supported only for the DefaultCompatibility profile");
    }
    register_components_and_systems();
    auto composition = runtime::providers::build_default_simulation_composition(
        *this, ecs, missile_tuning_, rng, resolved_manifest_json, additional_provider_factories);
    if (!composition) {
        const auto &error = composition.error();
        throw std::runtime_error("default simulation composition failed: " + error.code + ":" +
                                 error.subject + ":" + error.detail);
    }
    composition_ = std::move(composition).value();
    if (auto resupply_logic = ecs.lookup("ResupplyLogic"); resupply_logic.is_valid()) {
        ecs_enable(ecs.c_ptr(), resupply_logic.id(), false);
    }
    auto transfer_reservation = ecs.entity();
    transfer_reservation.set_name(kTransferReflectionSpawnReservation);
    ensure_state_transfer_component_reflection();
    reset(42); // Default reset
    // Capture the realized, owner-installed scheduler after kernel defaults
    // (including the disabled ResupplyLogic), never from a later raw lease.
    admitted_scheduler_topology_ = cpu_scheduler_topology_digest(nullptr);
    // Constructor initialization establishes generation 1's clean baseline;
    // later explicit resets are truth mutations and close the rebuild barrier.
    world_state_mutated_ = false;
}

SimulationKernel::~SimulationKernel() {
    shutdown();
}

void SimulationKernel::ensure_active(const char *operation) const {
    if (shutdown_complete_) {
        throw std::logic_error(std::string("SimulationKernel::") + operation +
                               " cannot be used after shutdown");
    }
}

void SimulationKernel::ensure_state_transfer_component_reflection() {
    if (state_transfer_reflection_registered_) {
        return;
    }
    register_state_transfer_component_reflection(ecs);
    state_transfer_reflection_registered_ = true;
}

void SimulationKernel::shutdown() {
    auto composition_lock = acquire_composition_operation();
    if (shutdown_complete_) {
        return;
    }
    shutdown_complete_ = true;
    native_snapshot_incarnation_.reset();
    child_of_partition_cache_.clear();
    station_relation_cache_.clear();
    station_relation_writers_.clear();

    if (exact_stage_trace_frame_active_) {
        ecs_frame_end(ecs.c_ptr());
        exact_stage_trace_frame_active_ = false;
    }

    ecs.delete_with<SimObject>();
    if (composition_) {
        composition_->stop();
        composition_.reset();
    }
    ecs.reset();
}

bool SimulationKernel::load_unit_definitions(const std::string &path, std::string *error) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("load_unit_definitions");
    world_state_mutated_ = true;
    IUnitFactory *factory = unit_factory();
    if (factory == nullptr) {
        if (error) *error = "Unit factory not set.";
        return false;
    }
    return factory->load_definitions(path, error);
}

void SimulationKernel::set_missile_tuning(const MissileTuning &tuning) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("set_missile_tuning");
    validate_missile_tuning(tuning);
    missile_tuning_ = tuning;
    world_state_mutated_ = true;
}

void SimulationKernel::validate_missile_tuning(const MissileTuning &tuning) {
    if (tuning.pn_los_rate_source < -1 ||
        tuning.pn_los_rate_source > static_cast<int>(MissilePnLosRateSource::WorldLosHistory)) {
        throw std::invalid_argument("pn_los_rate_source must be -1, 0, or 1");
    }
    if (tuning.target_kinematics_estimator < -1 ||
        tuning.target_kinematics_estimator >
            static_cast<int>(MissileTargetKinematicsEstimator::WorldCva)) {
        throw std::invalid_argument("target_kinematics_estimator must be -1, 0, 1, or 2");
    }
    if (tuning.capture_guidance_mode < -1 ||
        tuning.capture_guidance_mode >
            static_cast<int>(MissileCaptureGuidanceMode::LegacyPursuit)) {
        throw std::invalid_argument("capture_guidance_mode must be -1, 0, or 1");
    }
    if (std::isfinite(tuning.target_tracker_alpha) &&
        (tuning.target_tracker_alpha < 0.0 || tuning.target_tracker_alpha > 1.0)) {
        throw std::invalid_argument("target_tracker_alpha must be in [0, 1]");
    }
    if (std::isfinite(tuning.target_tracker_beta) &&
        (tuning.target_tracker_beta < 0.0 || tuning.target_tracker_beta > 2.0)) {
        throw std::invalid_argument("target_tracker_beta must be in [0, 2]");
    }
    if (std::isfinite(tuning.target_tracker_gamma) &&
        (tuning.target_tracker_gamma < 0.0 || tuning.target_tracker_gamma > 1.0)) {
        throw std::invalid_argument("target_tracker_gamma must be in [0, 1]");
    }
}

bool SimulationKernel::has_unfinished_native_pipeline() const {
    auto composition_lock = acquire_composition_operation();
    ensure_active("has_unfinished_native_pipeline");
    return ecs.is_readonly() || ecs.is_deferred();
}

SimulationKernel::CompositionOperationLock SimulationKernel::begin_destructive_setup() {
    auto lock = acquire_composition_operation();
    ensure_active("begin_destructive_setup");
    // Admitted setup configures the replacement before reset retires entities.
    // Retire the outgoing reservations under the same lock as configuration and
    // reset. Ordinary wind, terrain and frame setters never bypass a live writer.
    terrain_resource_writer_.reset();
    terrain_resource_writer_source_.reset();
    wind_field_writer_.reset();
    wind_field_writer_source_.reset();
    return lock;
}

void SimulationKernel::reset_for_analytic_setup(unsigned int seed) {
    // Both setup paths hold the composition lock from begin_destructive_setup.
    // Finish configuration and reset preflight before retiring selected terrain.
    reset(seed);
    if (auto *model = environment_model()) environment::discard_selected_terrain_for_setup(*model);
}

void SimulationKernel::reset(unsigned int seed) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("reset");
    // C++ exceptions escaping a Flecs callback can bypass its C cleanup and
    // leave a readonly world or an open defer scope. Clearing episode entities
    // cannot repair those pipeline/iterator internals. Keep this world fenced;
    // its hosting process must be retired instead of certifying a reset.
    if (ecs.is_readonly() || ecs.is_deferred()) {
        throw std::logic_error(
            "SimulationKernel::reset cannot recover an unfinished native pipeline; "
            "recreate the host process");
    }
    // Preflight every installed owner without clearing any failure. System
    // contexts outlive the SimObjects retired below, under this operation lock.
    const std::array publication_latches{
        aero_state::prepare_reset(ecs),       flight_dynamics::propulsion::prepare_reset(ecs),
        force_projection::prepare_reset(ecs), aerodynamics::prepare_reset(ecs),
        sensor_scan::prepare_reset(ecs),      ship_motion::prepare_reset(ecs),
        submarine_motion::prepare_reset(ecs),
    };
#if defined(EF_RUNTIME_COMPOSITION_TESTING)
    if (fail_reset_allocation_for == this) {
        fail_reset_allocation_for = nullptr;
        throw std::bad_alloc();
    }
#endif
    // Retire prior expectations at the episode mutation boundary, after
    // native preflight. This also covers world setup/layout resets.
    native_snapshot_incarnation_ =
        std::make_shared<const std::uint64_t>(next_native_runtime_lifecycle_generation());
    child_of_partition_cache_.clear();
    station_relation_cache_.clear();
    station_relation_writers_.clear();
    if (IEngagementEventStore *store = engagement_event_store()) {
        store->clear();
    }

    // Delete all simulation entities (tagged with SimObject)
    // This is safer than delete_with<Transform> as it won't affect
    // potential non-simulation entities (e.g., UI, config singletons)
    ecs.delete_with<SimObject>();

    if (execution_profile_ == runtime::systems::BuiltinExecutionProfile::MechanismReferenceV1) {
        ecs.set<runtime::mechanisms::reference_physics::FailureState>({});
    }

    // Reset simulation time so resets are reproducible and episode-local.
    ecs_reset_clock(ecs.c_ptr());

    rng.seed(seed);
    // Episode identity restarts with the episode: serials are 1..N in creation order after
    // every reset, and draws mix the reset seed. The constructor reaches this through its
    // default reset(42), which is also the seed `rng` is given there, so a kernel used before
    // any explicit reset already stamps.
    ecs.set<StableIdentityState>({1, static_cast<std::uint64_t>(seed)});
    world_state_mutated_ = true;

    spdlog::info("Simulation Reset with seed {}", seed);
    // No lookups, allocations or callbacks remain. A failed reset must leave
    // every previous failure fenced, even if part of the episode was retired.
    for (auto *latch : publication_latches) {
        if (latch) latch->commit_reset();
    }
}

void SimulationKernel::step() {
    auto composition_lock = acquire_composition_operation();
    ensure_active("step");
    if (exact_stage_trace_frame_active_) {
        throw std::logic_error(
            "SimulationKernel::step() cannot run while an exact-stage trace frame is active");
    }
    if (ecs.is_readonly() || ecs.is_deferred()) {
        throw std::logic_error(
            "SimulationKernel::step cannot resume an unfinished native pipeline; "
            "recreate the host process");
    }
    const auto require_reference_healthy = [&] {
        if (execution_profile_ == runtime::systems::BuiltinExecutionProfile::MechanismReferenceV1) {
            const auto *failure = ecs.get<runtime::mechanisms::reference_physics::FailureState>();
            if (failure == nullptr || failure->failed) {
                const std::string reason = failure != nullptr && !failure->reason.empty()
                                               ? failure->reason
                                               : "reference stage failure";
                throw std::runtime_error("reference_physics execution failed: " + reason);
            }
        }
    };
    // Direct native callers share the batch fail-stop rule: a latched reference
    // fault must not run legacy systems or advance the world clock on retry.
    require_reference_healthy();
    aero_state::require_quiescent(ecs);
    flight_dynamics::propulsion::require_quiescent(ecs);
    force_projection::require_quiescent(ecs);
    aerodynamics::require_quiescent(ecs);
    sensor_scan::require_quiescent(ecs);
    ship_motion::require_quiescent(ecs);
    submarine_motion::require_quiescent(ecs);
    // Fixed timestep update
    // We pass the fixed delta_time to progress
    // This overrides the internal clock measuring
    const auto *world_info = ecs_get_world_info(ecs.c_ptr());
    const double current_time = world_info ? world_info->world_time_total : 0.0;
    if (!stochastic_draw::valid_time(current_time + static_cast<float>(time_step))) {
        throw std::invalid_argument(
            "SimulationKernel step exceeds the stochastic draw clock range");
    }
    if (ecs.get<StableIdentityState>() == nullptr) {
        throw std::logic_error("SimulationKernel step requires StableIdentityState");
    }
    world_state_mutated_ = true;
    // Flecs uses ecs_ftime_t (float); set_time_step already validates this
    // representation, including finite range and positive nonzero magnitude.
    ecs.progress(static_cast<ecs_ftime_t>(time_step));
    aero_state::require_quiescent(ecs);
    flight_dynamics::propulsion::require_quiescent(ecs);
    force_projection::require_quiescent(ecs);
    aerodynamics::require_quiescent(ecs);
    sensor_scan::require_quiescent(ecs);
    ship_motion::require_quiescent(ecs);
    submarine_motion::require_quiescent(ecs);
    require_reference_healthy();
}

bool SimulationKernel::load_database(const std::string &path) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("load_database");
    world_state_mutated_ = true;
    std::string error;
    IUnitFactory *factory = unit_factory();
    if (factory != nullptr && factory->load_definitions(path, &error)) {
        spdlog::info("Database loaded from: {}", path);
        return true;
    }
    spdlog::error("Failed to load database: {}", error);
    return false;
}

void SimulationKernel::set_time_step(double dt) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("set_time_step");
    if (!std::isfinite(dt) || dt <= 0.0) {
        throw std::invalid_argument(
            "SimulationKernel time step must be finite and greater than zero");
    }
    if (!stochastic_draw::valid_time(dt) || static_cast<float>(dt) <= 0.0f) {
        throw std::invalid_argument(
            "SimulationKernel time step is outside the supported clock range");
    }
    time_step = dt;
    world_state_mutated_ = true;
}

flecs::entity SimulationKernel::spawn_unit(Side side, const std::string &unit_name, double x,
                                           double y, double z, double heading, double pitch,
                                           double roll, double vx, double vy, double vz) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("spawn_unit");
    IUnitFactory *factory = unit_factory();
    if (factory == nullptr) {
        spdlog::error("Unit factory not set; cannot spawn unit.");
        return flecs::entity::null();
    }

    SpawnParams params{side, x, y, z, heading, pitch, roll, vx, vy, vz};
    return materialize_unit([&] { return factory->spawn(ecs, unit_name, params); });
}

flecs::entity
SimulationKernel::spawn_typed_platform_unit(const TypedPlatformSpawnRequest &request) {
    using runtime::platform_capabilities::PlatformSpawnAdmissionError;
    auto composition_lock = acquire_composition_operation();
    ensure_active("spawn_typed_platform_unit");
    const auto surface = classify_typed_platform_spawn_setup_surface(request);
    const auto validation =
        surface.maintained_typed_setup
            ? validate_maintained_typed_platform_spawn_request_structure(request)
            : validate_typed_platform_spawn_request_structure(request);
    if (!validation.valid) {
        throw PlatformSpawnAdmissionError(validation.rejection_reason);
    }
    const double values[] = {request.x,    request.y,  request.z,  request.heading, request.pitch,
                             request.roll, request.vx, request.vy, request.vz};
    if (!std::all_of(std::begin(values), std::end(values),
                     [](double value) { return std::isfinite(value); })) {
        throw PlatformSpawnAdmissionError("typed_platform_spawn_nonfinite_placement");
    }
    IUnitFactory *factory = unit_factory();
    if (factory == nullptr) {
        throw PlatformSpawnAdmissionError("resolved_spawn_plan_unit_factory_unavailable");
    }
    const auto admission = factory->admit_spawn_plan(request.resolved_spawn_plan);
    const SpawnParams params{request.side,  request.x,    request.y,  request.z,  request.heading,
                             request.pitch, request.roll, request.vx, request.vy, request.vz};
    return materialize_unit([&] { return factory->spawn(ecs, admission, params); });
}

flecs::entity SimulationKernel::materialize_unit(const std::function<flecs::entity()> &spawn) {
    using runtime::platform_capabilities::PlatformSpawnAdmissionError;
    try {
        world_state_mutated_ = true;
        auto reserved_spawn_entity = ecs.lookup(kTransferReflectionSpawnReservation);
        const bool created_reservation = !reserved_spawn_entity.is_valid();
        if (created_reservation) {
            reserved_spawn_entity = ecs.entity();
            reserved_spawn_entity.set_name(kTransferReflectionSpawnReservation);
        }
        auto e = spawn();
        if (e.is_valid()) {
            if (e.id() == reserved_spawn_entity.id()) {
                ecs_set_name(ecs.c_ptr(), e.id(), nullptr);
            } else if (ecs_is_alive(ecs.c_ptr(), reserved_spawn_entity.id())) {
                reserved_spawn_entity.destruct();
            }
            e.add<SimObject>(); // Tag for cleanup
            // Factory-owned ChildOf descendants (for example an embarked helo)
            // are part of the native ECS truth closure.  Tag them after the
            // factory returns so the same world/type registration is used as the
            // parent and the transfer query cannot lose their state.
            std::vector<ecs_entity_t> descendants;
            e.children([&](flecs::entity child) { descendants.push_back(child.id()); });
            for (std::size_t index = 0; index < descendants.size(); ++index) {
                auto descendant = ecs.entity(descendants[index]);
                descendant.children([&](flecs::entity child) {
                    if (std::find(descendants.begin(), descendants.end(), child.id()) ==
                        descendants.end()) {
                        descendants.push_back(child.id());
                    }
                });
                descendant.add<SimObject>();
            }
        }
        if (!e.is_valid() && created_reservation &&
            ecs_is_alive(ecs.c_ptr(), reserved_spawn_entity.id())) {
            reserved_spawn_entity.destruct();
        }
        return e;
    } catch (const PlatformSpawnAdmissionError &error) {
        // Even this exception type is a fault once reservation/mutation began.
        std::throw_with_nested(std::runtime_error(error.what()));
    }
}

void SimulationKernel::clear_zones() {
    auto composition_lock = acquire_composition_operation();
    ensure_active("clear_zones");
    world_state_mutated_ = true;
    if (IEnvironmentModel *model = environment_model()) {
        model->clear_zones();
    }
}

void SimulationKernel::add_zone(const std::string &name, double x, double y, double width,
                                double height, double heading, int surface_type) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("add_zone");
    world_state_mutated_ = true;
    if (IEnvironmentModel *model = environment_model()) {
        model->add_zone(name, x, y, width, height, heading,
                        static_cast<IEnvironmentModel::SurfaceType>(surface_type));
    }
}

void SimulationKernel::set_wind(double speed_mps, double dir_from_deg, double shear_mps_per_km) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("set_wind");
    if (!runtime::environment::WindFieldParameters{speed_mps, dir_from_deg, shear_mps_per_km}
             .finite())
        throw std::invalid_argument("wind Field requires finite parameters");
    if (IEnvironmentModel *model = environment_model()) {
        const auto source = model->wind_field_source_reference();
        if (!wind_field_writer_.expired() && source && wind_field_writer_source_ &&
            wind_field_writer_source_->same_current_source(
                source->within_scope(native_snapshot_incarnation_)))
            throw std::logic_error("wind Field already has an admitted setup writer");
        // A custom provider can mutate before throwing. Invalidate the clean
        // world after preflight, before handing control to the provider.
        world_state_mutated_ = true;
        model->set_wind(speed_mps, dir_from_deg, shear_mps_per_km);
    }
}

void SimulationKernel::set_sun_direction(double azimuth_deg, double elevation_deg) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("set_sun_direction");
    world_state_mutated_ = true;
    if (IEnvironmentModel *model = environment_model()) {
        model->set_sun_direction(azimuth_deg, elevation_deg);
    }
}

Vec3 SimulationKernel::get_sun_direction() const {
    auto composition_lock = acquire_composition_operation();
    ensure_active("get_sun_direction");
    if (IEnvironmentModel *model = environment_model()) {
        return model->get_sun_direction();
    }
    return {0.0, 0.7071, 0.7071};
}

void SimulationKernel::set_terrain_type(const std::string &terrain_type) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("set_terrain_type");
    require_terrain_resource_unreserved();
    world_state_mutated_ = true;
    if (IEnvironmentModel *model = environment_model()) {
        model->set_terrain_type(terrain_type);
    }
}

bool SimulationKernel::load_eastern_plain_terrain_fixture(const std::string &fixture_root) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("load_eastern_plain_terrain_fixture");
    require_terrain_resource_unreserved();
    if (IEnvironmentModel *model = environment_model()) {
        const bool loaded = environment::load_eastern_plain_terrain_fixture(*model, fixture_root);
        if (loaded) {
            world_state_mutated_ = true;
        }
        return loaded;
    }
    return false;
}

bool SimulationKernel::load_eastern_plain_field_overlay(const std::string &fixture_root) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("load_eastern_plain_field_overlay");
    if (IEnvironmentModel *model = environment_model()) {
        const bool loaded = environment::load_eastern_plain_field_overlay(*model, fixture_root);
        if (loaded) {
            world_state_mutated_ = true;
        }
        return loaded;
    }
    return false;
}

bool SimulationKernel::set_terrain_raster_layout(IEnvironmentModel::TerrainRasterLayout layout) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("set_terrain_raster_layout");
    if (IEnvironmentModel *model = environment_model()) {
        const auto before = model->terrain_elevation_source_reference();
        if (!model->set_terrain_raster_layout(layout)) return false;
        const auto after = model->terrain_elevation_source_reference();
        if (!before || !after || !before->same_current_source(*after)) {
            world_state_mutated_ = true;
        }
        return true;
    }
    return false;
}

std::array<double, 5> SimulationKernel::get_ground_terrain_observation(double x, double y) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("get_ground_terrain_observation");
    if (IEnvironmentModel *model = environment_model()) {
        const IEnvironmentModel::TerrainCell cell = model->get_terrain_at(x, y);
        return {cell.elevation, static_cast<double>(cell.type), cell.friction_mult, cell.roughness,
                cell.vegetation_density};
    }
    return {std::numeric_limits<double>::quiet_NaN(),
            static_cast<double>(IEnvironmentModel::SurfaceType::Obstacle), 0.0, 1.0, 1.0};
}

double SimulationKernel::get_ground_slope_deg(double x, double y) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("get_ground_slope_deg");
    if (IEnvironmentModel *model = environment_model()) {
        return model->get_ground_slope_deg(x, y);
    }
    return std::numeric_limits<double>::quiet_NaN();
}

std::array<double, 8> SimulationKernel::get_ground_movement_effect_observation(double x, double y,
                                                                               int stance_code) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("get_ground_movement_effect_observation");
    if (IEnvironmentModel *model = environment_model()) {
        const auto terrain = model->get_terrain_at(x, y);
        const auto observation = ground_infantry_movement_detail::evaluate_movement_effects(
            terrain, model->get_ground_slope_deg(x, y), static_cast<GroundStance>(stance_code));
        return {static_cast<double>(observation.surface),
                observation.slope_deg,
                observation.vegetation_density,
                observation.surface_multiplier,
                observation.slope_multiplier,
                observation.vegetation_multiplier,
                observation.stance_multiplier,
                observation.combined_multiplier};
    }
    return {static_cast<double>(IEnvironmentModel::SurfaceType::Obstacle),
            0.0,
            1.0,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0};
}

std::array<double, 7> SimulationKernel::get_ground_field_semantic_observation(double x, double y) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("get_ground_field_semantic_observation");
    if (IEnvironmentModel *model = environment_model()) {
        const auto observation = model->get_ground_field_semantic_observation(x, y);
        return {
            observation.configured ? 1.0 : 0.0,         observation.nearest_tree_line_distance_m,
            observation.nearest_tree_line_bearing_deg,  observation.nearest_settlement_distance_m,
            observation.nearest_settlement_bearing_deg, observation.in_tree_line ? 1.0 : 0.0,
            observation.in_settlement ? 1.0 : 0.0};
    }
    return {0.0, -1.0, 0.0, -1.0, 0.0, 0.0, 0.0};
}

std::array<double, 7> SimulationKernel::get_ground_transition_observation(double from_x,
                                                                          double from_y,
                                                                          double to_x,
                                                                          double to_y) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("get_ground_transition_observation");
    if (IEnvironmentModel *model = environment_model()) {
        const auto observation =
            model->get_ground_transition_observation(from_x, from_y, to_x, to_y);
        return {observation.configured ? 1.0 : 0.0,
                observation.passable ? 1.0 : 0.0,
                static_cast<double>(observation.destination_surface),
                observation.water_blocked ? 1.0 : 0.0,
                observation.obstacle_blocked ? 1.0 : 0.0,
                observation.bridge_admitted ? 1.0 : 0.0,
                observation.distance_m};
    }
    return {0.0, 0.0, static_cast<double>(IEnvironmentModel::SurfaceType::Obstacle), 0.0, 1.0,
            0.0, 0.0};
}

std::array<double, 10> SimulationKernel::get_ground_transition_movement_observation(
    double from_x, double from_y, double to_x, double to_y, int stance_code) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("get_ground_transition_movement_observation");
    if (IEnvironmentModel *model = environment_model()) {
        const auto observation =
            ground_infantry_movement_detail::evaluate_transition_movement_effects(
                *model, from_x, from_y, to_x, to_y, static_cast<GroundStance>(stance_code));
        return {observation.transition.configured ? 1.0 : 0.0,
                observation.transition.passable ? 1.0 : 0.0,
                static_cast<double>(observation.transition.destination_surface),
                observation.transition.water_blocked ? 1.0 : 0.0,
                observation.transition.obstacle_blocked ? 1.0 : 0.0,
                observation.transition.bridge_admitted ? 1.0 : 0.0,
                observation.transition.distance_m,
                observation.minimum_combined_multiplier,
                observation.average_combined_multiplier,
                static_cast<double>(observation.sample_count)};
    }
    return {0.0, 0.0, static_cast<double>(IEnvironmentModel::SurfaceType::Obstacle),
            0.0, 1.0, 0.0,
            0.0, 0.0, 0.0,
            0.0};
}

void SimulationKernel::set_maritime_state(double sea_state, double wave_heading_deg,
                                          double wave_period_s) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("set_maritime_state");
    world_state_mutated_ = true;
    if (IEnvironmentModel *model = environment_model()) {
        model->set_maritime_state(sea_state, wave_heading_deg, wave_period_s);
    }
}

void SimulationKernel::set_maritime_thermocline(double sonic_layer_depth_m,
                                                double thermocline_loss_db) {
    if (!IEnvironmentModel::is_valid_maritime_thermocline(sonic_layer_depth_m,
                                                          thermocline_loss_db)) {
        throw std::invalid_argument(
            "set_maritime_thermocline requires finite sonic_layer_depth_m > 0 and "
            "thermocline_loss_db >= 0");
    }
    auto composition_lock = acquire_composition_operation();
    ensure_active("set_maritime_thermocline");
    world_state_mutated_ = true;
    if (IEnvironmentModel *model = environment_model()) {
        model->set_maritime_thermocline(sonic_layer_depth_m, thermocline_loss_db);
    }
}

void SimulationKernel::clear_maritime_thermocline() {
    auto composition_lock = acquire_composition_operation();
    ensure_active("clear_maritime_thermocline");
    world_state_mutated_ = true;
    if (IEnvironmentModel *model = environment_model()) {
        model->clear_maritime_thermocline();
    }
}

void SimulationKernel::clear_maritime_state() {
    auto composition_lock = acquire_composition_operation();
    ensure_active("clear_maritime_state");
    world_state_mutated_ = true;
    if (IEnvironmentModel *model = environment_model()) {
        model->clear_maritime_state();
    }
}

void SimulationKernel::set_geodetic_anchor(double latitude_deg, double longitude_deg,
                                           double height_m) {
    const geodesy::GeodeticAnchor anchor{latitude_deg, longitude_deg, height_m};
    if (!geodesy::is_valid_anchor(anchor)) {
        throw std::invalid_argument(
            "set_geodetic_anchor requires finite values and a latitude inside (-90, 90)");
    }
    auto composition_lock = acquire_composition_operation();
    ensure_active("set_geodetic_anchor");
    require_terrain_resource_unreserved();
    if (const auto *model = environment_model()) {
        const auto source = model->wind_field_source_reference();
        if (!wind_field_writer_.expired() && source && wind_field_writer_source_ &&
            wind_field_writer_source_->same_current_source(
                source->within_scope(native_snapshot_incarnation_)))
            throw std::logic_error("frame change conflicts with an admitted wind Field writer");
    }
    world_state_mutated_ = true;
    if (IEnvironmentModel *model = environment_model()) {
        model->set_geodetic_anchor(anchor);
    }
}

geodesy::GeodeticAnchor SimulationKernel::get_geodetic_anchor() const {
    auto composition_lock = acquire_composition_operation();
    ensure_active("get_geodetic_anchor");
    if (IEnvironmentModel *model = environment_model()) {
        return model->get_geodetic_anchor();
    }
    return geodesy::kDefaultGeodeticAnchor;
}

IEnvironmentModel::MaritimeState SimulationKernel::get_maritime_state() const {
    auto composition_lock = acquire_composition_operation();
    ensure_active("get_maritime_state");
    if (IEnvironmentModel *model = environment_model()) {
        return model->get_maritime_state();
    }
    return {};
}

std::string SimulationKernel::requested_composition_sha256() const {
    auto composition_lock = acquire_composition_operation();
    return composition_ ? composition_->requested_manifest_sha256() : std::string{};
}

std::string SimulationKernel::resolved_composition_sha256() const {
    auto composition_lock = acquire_composition_operation();
    return composition_ ? composition_->resolved_manifest_sha256() : std::string{};
}

runtime::platform_capabilities::ResolvedPlatformSpawnPlan
SimulationKernel::resolve_platform_spawn_plan_for_type_name(const std::string &type_name) const {
    auto composition_lock = acquire_composition_operation();
    ensure_active("resolve_platform_spawn_plan_for_type_name");
    IUnitFactory *factory = unit_factory();
    if (factory == nullptr) {
        runtime::platform_capabilities::ResolvedPlatformSpawnPlan plan{};
        plan.source_request_kind = std::string(
            runtime::platform_capabilities::kPlatformSpawnRequestKindTypeNameProjection);
        plan.source_type_name = type_name;
        plan.type_name_projection_preserved = true;
        plan.admitted = false;
        plan.rejection_reason = "resolved_platform_spawn_plan_unit_factory_unavailable";
        plan.diagnostics_reason = plan.rejection_reason;
        return plan;
    }
    return factory->resolve_platform_spawn_plan_for_type_name(type_name);
}

std::uint64_t SimulationKernel::native_runtime_world_generation() const {
    auto operation_lock = acquire_composition_operation();
    ensure_active("native_runtime_world_generation");
    if (!native_snapshot_incarnation_) {
        throw std::logic_error("native world has no active incarnation");
    }
    return *native_snapshot_incarnation_;
}

std::uint64_t SimulationKernel::world_composition_generation() const noexcept {
    auto composition_lock = acquire_composition_operation();
    return composition_ ? composition_->world_generation() : 0;
}

std::array<std::uint64_t, 5> SimulationKernel::composition_scope_generations() const noexcept {
    auto composition_lock = acquire_composition_operation();
    return composition_ ? composition_->scope_generations() : std::array<std::uint64_t, 5>{};
}

SimulationKernel::WorldLease SimulationKernel::acquire_world_lease() {
    auto composition_lock = acquire_composition_operation();
    ensure_active("acquire_world_lease");
    raw_world_access_exposed_ = true;
    return WorldLease(std::move(composition_lock), ecs);
}

SimulationKernel::ConstWorldLease SimulationKernel::acquire_world_lease() const {
    auto composition_lock = acquire_composition_operation();
    ensure_active("acquire_world_lease");
    raw_world_access_exposed_ = true;
    return ConstWorldLease(std::move(composition_lock), ecs);
}

bool SimulationKernel::owns_reference_physics_state(std::uint64_t entity_id) const {
    auto lock = acquire_composition_operation();
    ensure_active("owns_reference_physics_state");
    // Never resolve profile-specific type IDs in a default Flecs world.
    if (execution_profile_ != runtime::systems::BuiltinExecutionProfile::MechanismReferenceV1)
        return false;
    namespace reference = runtime::mechanisms::reference_physics;
    const auto entity = ecs.entity(entity_id);
    return entity.is_valid() &&
           (entity.has<reference::ThermalModel>() || entity.has<reference::MotionModel>());
}

std::optional<runtime::mechanisms::reference_physics::RoomTemperatureReadout>
SimulationKernel::capture_room_temperature_readout(const WorldEntityRef &ref) const {
    auto operation_lock = acquire_composition_operation();
    ensure_active("capture_room_temperature_readout");
    // Reject before looking up reference-only component IDs in a default world.
    if (execution_profile_ != runtime::systems::BuiltinExecutionProfile::MechanismReferenceV1 ||
        !native_snapshot_incarnation_ || ref.entity_id == 0 || exact_stage_trace_frame_active_ ||
        ecs.is_readonly() || ecs.is_deferred()) {
        return std::nullopt;
    }
    namespace reference = runtime::mechanisms::reference_physics;
    const auto *failure = ecs.get<reference::FailureState>();
    if (failure == nullptr || failure->failed) {
        return std::nullopt;
    }
    const auto entity = ecs.entity(ref.entity_id);
    if (!entity.is_valid()) {
        return std::nullopt;
    }
    const auto *serial = entity.get<StableEntitySerial>();
    const auto *model = entity.get<reference::ThermalModel>();
    const auto *state = entity.get<reference::ThermalState>();
    // This projection is only for the admitted ordinary room definition.
    // No other graph, arbitrary temperature component or stage scratch can
    // supply a published temperature.
    if (serial == nullptr || serial->value == 0 || model == nullptr || state == nullptr ||
        model->graph_identity_digest != reference::kRoomGraphSha256 || model->binding_id.empty() ||
        !runtime::platform_capabilities::is_sha256_hex(model->parameter_overrides_sha256) ||
        !runtime::platform_capabilities::is_sha256_hex(model->identity_digest) ||
        !std::isfinite(state->temperature_k) || state->temperature_k < 0.0) {
        return std::nullopt;
    }
    const auto interval = state->last_publication_interval_seconds;
    if ((state->publication_index == 0 && interval.has_value()) ||
        (state->publication_index != 0 &&
         (!interval || !std::isfinite(*interval) || *interval <= 0.0))) {
        return std::nullopt;
    }
    return reference::RoomTemperatureReadout{
        ref,
        serial->value,
        model->binding_id,
        model->graph_identity_digest,
        model->parameter_overrides_sha256,
        model->identity_digest,
        state->publication_index,
        state->temperature_k,
        interval,
        native_snapshot_incarnation_,
    };
}

std::optional<runtime::environment::TerrainElevationReadout>
SimulationKernel::capture_terrain_elevation_readout(std::uint64_t world_index, double x_m,
                                                    double y_m) const {
    auto operation_lock = acquire_composition_operation();
    ensure_active("capture_terrain_elevation_readout");
    if (!std::isfinite(x_m) || !std::isfinite(y_m)) {
        throw std::invalid_argument("terrain elevation readout requires finite coordinates");
    }
    if (!native_snapshot_incarnation_ || exact_stage_trace_frame_active_ || ecs.is_readonly() ||
        ecs.is_deferred()) {
        return std::nullopt;
    }
    auto *model = environment_model();
    if (model == nullptr) return std::nullopt;
    const auto source = model->terrain_elevation_source_reference();
    if (!source) return std::nullopt;
    const double elevation = model->get_terrain_elevation(x_m, y_m);
    if (!std::isfinite(elevation)) return std::nullopt;
    return runtime::environment::TerrainElevationReadout{
        world_index, source->within_scope(native_snapshot_incarnation_), x_m, y_m, elevation};
}

std::optional<runtime::environment::TerrainElevationRegion>
SimulationKernel::capture_terrain_elevation_region(
    std::uint64_t world_index, runtime::environment::TerrainCellBounds bounds) const {
    auto operation_lock = acquire_composition_operation();
    ensure_active("capture_terrain_elevation_region");
    if (!bounds.nonempty() || !native_snapshot_incarnation_ || exact_stage_trace_frame_active_ ||
        ecs.is_readonly() || ecs.is_deferred())
        return std::nullopt;
    auto *model = environment_model();
    if (!model) return std::nullopt;
    auto region = model->read_terrain_elevation_region(bounds);
    if (!region || region->bounds() != bounds) return std::nullopt;
    const auto current = model->terrain_elevation_source_reference();
    if (!current || !region->source().same_current_source(*current)) return std::nullopt;
    return region->within_scope(world_index, native_snapshot_incarnation_);
}

std::optional<runtime::environment::WindFieldReadout>
SimulationKernel::capture_wind_field(std::uint64_t world_index, double altitude_m) const {
    auto lock = acquire_composition_operation();
    ensure_active("capture_wind_field");
    if (!std::isfinite(altitude_m))
        throw std::invalid_argument("wind readout requires finite altitude in metres");
    if (!native_snapshot_incarnation_ || exact_stage_trace_frame_active_ || ecs.is_readonly() ||
        ecs.is_deferred())
        return std::nullopt;
    auto *model = environment_model();
    if (!model) return std::nullopt;
    const auto source = model->wind_field_source_reference();
    if (!source) return std::nullopt;
    const auto wind = model->get_atmosphere_at(0.0, 0.0, altitude_m).wind_velocity;
    if (!std::isfinite(wind.x) || !std::isfinite(wind.y) || !std::isfinite(wind.z))
        return std::nullopt;
    return runtime::environment::WindFieldReadout{
        world_index, source->within_scope(native_snapshot_incarnation_), altitude_m, wind};
}

runtime::environment::WindFieldWriter
SimulationKernel::bind_wind_field_writer(std::string writer_id,
                                         const runtime::environment::WindFieldReadout &expected) {
    auto lock = acquire_composition_operation();
    ensure_active("bind_wind_field_writer");
    if (writer_id.empty()) throw std::invalid_argument("wind writer requires an explicit label");
    const auto current = capture_wind_field(expected.world_index(), expected.altitude_m());
    if (!current || !current->same_current_source(expected))
        throw std::invalid_argument("wind writer source is not current");
    if (!wind_field_writer_.expired() && wind_field_writer_source_ &&
        wind_field_writer_source_->same_current_source(current->source()))
        throw std::logic_error("wind Field already has an admitted setup writer");
    auto authority = std::make_shared<const int>(0);
    auto source = current->source();
    runtime::environment::WindFieldWriter writer(std::move(writer_id), *current, authority);
    wind_field_writer_source_ = std::move(source);
    wind_field_writer_ = authority;
    return writer;
}

runtime::environment::WindFieldAdmission
SimulationKernel::commit_wind_field(const runtime::environment::WindFieldParameters &parameters,
                                    const runtime::environment::WindFieldWriter &writer) {
    using Admission = runtime::environment::WindFieldAdmission;
    auto lock = acquire_composition_operation();
    ensure_active("commit_wind_field");
    const auto authority = wind_field_writer_.lock();
    if (!authority || authority != writer.authority_) return Admission::SourceNotCurrent;
    const auto current = capture_wind_field(writer.world_index(), writer.expected_.altitude_m());
    if (!current || !current->same_current_source(writer.expected_))
        return Admission::SourceNotCurrent;
    if (!parameters.finite()) return Admission::InvalidParameters;
    // The actual provider is the sole final publisher. Bypass the compatibility
    // setter's reservation check only for this exact current owner-issued writer.
    // As with set_wind, a provider may mutate before throwing.
    world_state_mutated_ = true;
    environment_model()->set_wind(parameters.speed_mps, parameters.direction_from_deg,
                                  parameters.shear_mps_per_km);
    wind_field_writer_.reset();
    wind_field_writer_source_.reset();
    return Admission::Admitted;
}

void SimulationKernel::require_terrain_resource_unreserved() const {
    const auto *model = environment_model();
    const auto source = model ? model->terrain_elevation_source_reference() : std::nullopt;
    if (!terrain_resource_writer_.expired() && source && terrain_resource_writer_source_ &&
        terrain_resource_writer_source_->same_current_source(
            source->within_scope(native_snapshot_incarnation_)))
        throw std::logic_error("terrain Field already has an admitted setup writer");
}

runtime::environment::TerrainResourceAdmission SimulationKernel::admit_terrain_resource(
    const runtime::environment::TerrainResourceRequest &request,
    const runtime::environment::TerrainElevationReadout &expected) {
    auto operation_lock = acquire_composition_operation();
    ensure_active("admit_terrain_resource");
    // The compatibility setup operation must not bypass an explicitly admitted
    // writer for this same current Field publication. It grants no second writer.
    const auto current =
        capture_terrain_elevation_readout(expected.world_index(), expected.x_m(), expected.y_m());
    if (!current || !current->same_current_source(expected)) {
        return runtime::environment::TerrainResourceAdmission::SourceNotCurrent;
    }
    if (!terrain_resource_writer_.expired() && terrain_resource_writer_source_ && current &&
        terrain_resource_writer_source_->same_current_source(current->source())) {
        return runtime::environment::TerrainResourceAdmission::ResourceRejected;
    }
    // Existing ordinary facade/Scenario setup is a trusted native setup caller.
    // It selects the same scoped binding, never a readout-as-permission shortcut.
    const auto writer = bind_terrain_resource_writer("runtime.terrain_resource_setup", expected);
    return commit_terrain_resource(request, writer);
}

runtime::environment::TerrainResourceAdmission SimulationKernel::publish_terrain_resource(
    const runtime::environment::TerrainResourceRequest &request,
    const runtime::environment::TerrainElevationReadout &expected) {
    using Admission = runtime::environment::TerrainResourceAdmission;
    // The same operation lock covers precondition, owned resource reads and the
    // provider's single raster publication. A detached source label is not enough.
    const auto current =
        capture_terrain_elevation_readout(expected.world_index(), expected.x_m(), expected.y_m());
    if (!current || !current->same_current_source(expected)) return Admission::SourceNotCurrent;
    auto *model = environment_model();
    if (model == nullptr) return Admission::UnsupportedBackend;
    const auto result = environment::admit_terrain_resource(*model, request);
    if (result == Admission::Admitted) world_state_mutated_ = true;
    return result;
}

runtime::environment::TerrainResourceWriter SimulationKernel::bind_terrain_resource_writer(
    std::string writer_id, const runtime::environment::TerrainElevationReadout &expected) {
    auto operation_lock = acquire_composition_operation();
    ensure_active("bind_terrain_resource_writer");
    if (writer_id.empty()) throw std::invalid_argument("terrain writer requires an explicit label");
    const auto current =
        capture_terrain_elevation_readout(expected.world_index(), expected.x_m(), expected.y_m());
    if (!current || !current->same_current_source(expected)) {
        throw std::invalid_argument("terrain writer source is not current");
    }
    if (!terrain_resource_writer_.expired() && terrain_resource_writer_source_ &&
        terrain_resource_writer_source_->same_current_source(current->source())) {
        throw std::logic_error("terrain Field already has an admitted setup writer");
    }
    // Prepare all fallible values before publishing the one selected binding.
    auto authority = std::make_shared<const int>(0);
    auto source = current->source();
    runtime::environment::TerrainResourceWriter writer(std::move(writer_id), *current, authority);
    terrain_resource_writer_source_ = std::move(source);
    terrain_resource_writer_ = authority;
    return writer;
}

runtime::environment::TerrainResourceAdmission SimulationKernel::commit_terrain_resource(
    const runtime::environment::TerrainResourceRequest &request,
    const runtime::environment::TerrainResourceWriter &writer) {
    auto operation_lock = acquire_composition_operation();
    ensure_active("commit_terrain_resource");
    const auto current_authority = terrain_resource_writer_.lock();
    if (!current_authority || current_authority != writer.authority_) {
        return runtime::environment::TerrainResourceAdmission::SourceNotCurrent;
    }
    // The existing Environment decoder is the sole final publisher. The writer
    // can select only its bounded resource setup, not arbitrary Field values or
    // layout, read/decision rights, another partition or native callbacks.
    const auto outcome = publish_terrain_resource(request, writer.expected_);
    if (outcome == runtime::environment::TerrainResourceAdmission::Admitted) {
        terrain_resource_writer_.reset();
        terrain_resource_writer_source_.reset();
    }
    return outcome;
}

double SimulationKernel::get_time_step() const {
    auto composition_lock = acquire_composition_operation();
    ensure_active("get_time_step");
    return time_step;
}

MissileTuning SimulationKernel::get_missile_tuning() const {
    auto composition_lock = acquire_composition_operation();
    ensure_active("get_missile_tuning");
    return missile_tuning_;
}

bool SimulationKernel::rebuild_world_composition(std::string_view barrier, std::string *error) {
    auto composition_lock = acquire_composition_operation();
    ensure_active("rebuild_world_composition");
    if (!composition_) {
        if (error) *error = "default simulation composition is unavailable";
        return false;
    }
    if (exact_stage_trace_frame_active_) {
        if (error) {
            *error = std::string(runtime::composition::kErrorRebuildBarrierRejected) +
                     ":world:exact-stage trace frame is active";
        }
        return false;
    }
    if (raw_world_access_exposed_) {
        if (error) {
            *error =
                std::string(runtime::composition::kErrorRebuildBarrierRejected) +
                ":world:raw Flecs world access has been exposed; rebuild requires a world lease";
        }
        return false;
    }
    if (ecs.count<SimObject>() != 0) {
        if (error) {
            *error = std::string(runtime::composition::kErrorRebuildBarrierRejected) +
                     ":world:non-quiescent world contains SimObject entities";
        }
        return false;
    }
    if (world_state_mutated_) {
        if (error) {
            *error = std::string(runtime::composition::kErrorRebuildBarrierRejected) +
                     ":world:world state has been mutated since composition construction";
        }
        return false;
    }
    auto status = composition_->rebuild_world(barrier);
    if (!status) {
        if (error) {
            const auto &failure = status.error();
            *error = failure.code + ":" + failure.subject + ":" + failure.detail;
        }
        return false;
    }
    return true;
}

IEnvironmentModel *SimulationKernel::environment_model() const noexcept {
    return composition_ ? composition_->environment_model() : nullptr;
}

IUnitFactory *SimulationKernel::unit_factory() const noexcept {
    return composition_ ? composition_->unit_factory() : nullptr;
}

IEffectsModel *SimulationKernel::effects_model() const noexcept {
    return composition_ ? composition_->effects_model() : nullptr;
}

ISensorModel *SimulationKernel::sensor_model() const noexcept {
    return composition_ ? composition_->sensor_model() : nullptr;
}

IAcousticModel *SimulationKernel::acoustic_model() const noexcept {
    return composition_ ? composition_->acoustic_model() : nullptr;
}

IControlModel *SimulationKernel::control_model() const noexcept {
    return composition_ ? composition_->control_model() : nullptr;
}

IGuidanceModel *SimulationKernel::guidance_model() const noexcept {
    return composition_ ? composition_->guidance_model() : nullptr;
}

IEngagementEventStore *SimulationKernel::engagement_event_store() const noexcept {
    return composition_ ? composition_->engagement_event_store() : nullptr;
}

IWeaponReleaseService *SimulationKernel::weapon_release_service() const noexcept {
    return composition_ ? composition_->weapon_release_service() : nullptr;
}
