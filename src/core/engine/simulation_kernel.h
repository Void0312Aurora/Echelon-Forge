#pragma once

#include <flecs.h>
#include <array>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <memory>
#include <mutex>
#include <optional>
#include <random>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <map>
#include <vector>
#include "components/basic/common.h"
#include "components/combat/common/weapon_common.h"
#include "components/command/command_link.h"
#include "components/command/common/mission_command_control_state.h"
#include "components/command/mission_command.h"
#include "components/command/pilot_action.h"
#include "components/physics/instruments.h"
#include "components/tasking/leader_intent.h"
#include "components/tasking/pilot_report.h"
#include "components/tasking/task_order.h"
#include "components/systems/navigation.h"
#include "components/systems/sensor.h"
#include "components/systems/comm.h"
#include "components/basic/tags.h"
#include "core/engine/engagement_event_types.h"
#include "core/engine/simulation_kernel_missile_tuning.h"
#include "core/engine/simulation_kernel_rng_stream.h"
#include "core/interfaces/unit_data.h"
#include "core/interfaces/observation.h"
#include "core/interfaces/environment_model.h"
#include "core/interfaces/weapon_release_service.h"
#include "runtime/contracts/platform_capability_contracts.h"
#include "runtime/contracts/mechanisms/room_temperature_readout.h"
#include "runtime/contracts/environment/terrain_elevation_region.h"
#include "runtime/contracts/environment/terrain_elevation_readout.h"
#include "runtime/contracts/environment/terrain_resource_admission.h"
#include "runtime/contracts/environment/terrain_resource_writer.h"
#include "runtime/contracts/environment/wind_field.h"
#include "runtime/contracts/naval_station_relation.h"
#include "runtime/contracts/child_of_partition_readout.h"
#include "systems/system_contribution_registry.h"
#include "components/domains/ground/physiology/endurance_ground.h"

class IUnitFactory;
class IEffectsModel;
class ISensorModel;
class IAcousticModel;
class IControlModel;
class IGuidanceModel;
struct UnitDefinition;
class IEngagementEventStore;
class SimulationKernelCompositionTestAccess;
class SimulationKernelTerrainTestAccess;
class WorldBatchRuntime;
struct TypedPlatformSpawnRequest;

namespace runtime::composition {
class RuntimeFactory;
} // namespace runtime::composition

namespace echelon_forge::kernel {
template <typename T> class BorrowedService;
}

namespace runtime::providers {
class DefaultSimulationComposition;
}

namespace runtime::contracts {
struct NativeWorldStateCodec;
}

struct ExactStepStageDescriptor {
    int order = 0;
    std::string name;
    std::string flecs_kind;
    std::string domain;
    std::string notes;
    bool gpu_migration_scope = false;
    bool manual_trace_supported = false;
};

struct ExactStepStageContractDescriptor {
    int order = 0;
    std::string name;
    std::string flecs_kind;
    std::string domain;
    bool gpu_migration_scope = false;
    bool manual_trace_supported = false;
    std::vector<std::string> reads;
    std::vector<std::string> writes;
    std::vector<std::string> trace_surfaces;
    std::vector<std::string> depends_on_stages;
    std::string contract_summary;
    std::string exact_dependency_notes;
};

struct SimulationKernelCompositionOptions {
    runtime::systems::ContributionDomain domain_mask = runtime::systems::ContributionDomain::All;
    runtime::systems::PipelinePhasePolicy phase_policy =
        runtime::systems::PipelinePhasePolicy::SemanticCausalPhases;
};

// One monotonic generation allocator for the maintained native host image.
// Values are never reused or derived from object addresses or source artifacts.
[[nodiscard]] std::uint64_t next_native_runtime_lifecycle_generation();

class SimulationKernel {
  public:
    static constexpr double kDefaultTimeStepS = 1.0 / 60.0;

    class WorldLease {
      public:
        WorldLease(WorldLease &&other) noexcept
            : lock_(std::move(other.lock_)), world_(std::exchange(other.world_, nullptr)) {}
        WorldLease &operator=(WorldLease &&other) noexcept {
            if (this != &other) {
                lock_ = std::move(other.lock_);
                world_ = std::exchange(other.world_, nullptr);
            }
            return *this;
        }
        WorldLease(const WorldLease &) = delete;
        WorldLease &operator=(const WorldLease &) = delete;

        // The returned reference is valid only while this lease remains alive.
        [[nodiscard]] flecs::world &world() const {
            if (world_ == nullptr || !lock_.owns_lock()) {
                throw std::logic_error("SimulationKernel WorldLease is not active");
            }
            return *world_;
        }

      private:
        friend class SimulationKernel;
        WorldLease(std::unique_lock<std::recursive_mutex> lock, flecs::world &world) noexcept
            : lock_(std::move(lock)), world_(&world) {}

        std::unique_lock<std::recursive_mutex> lock_;
        flecs::world *world_ = nullptr;
    };

    class ConstWorldLease {
      public:
        ConstWorldLease(ConstWorldLease &&other) noexcept
            : lock_(std::move(other.lock_)), world_(std::exchange(other.world_, nullptr)) {}
        ConstWorldLease &operator=(ConstWorldLease &&other) noexcept {
            if (this != &other) {
                lock_ = std::move(other.lock_);
                world_ = std::exchange(other.world_, nullptr);
            }
            return *this;
        }
        ConstWorldLease(const ConstWorldLease &) = delete;
        ConstWorldLease &operator=(const ConstWorldLease &) = delete;

        // Flecs const-world access is not mutation-proof; the reference must not escape this lease.
        [[nodiscard]] const flecs::world &world() const {
            if (world_ == nullptr || !lock_.owns_lock()) {
                throw std::logic_error("SimulationKernel ConstWorldLease is not active");
            }
            return *world_;
        }

      private:
        friend class SimulationKernel;
        ConstWorldLease(std::unique_lock<std::recursive_mutex> lock,
                        const flecs::world &world) noexcept
            : lock_(std::move(lock)), world_(&world) {}

        std::unique_lock<std::recursive_mutex> lock_;
        const flecs::world *world_ = nullptr;
    };

    SimulationKernel();
    explicit SimulationKernel(SimulationKernelCompositionOptions options);
    explicit SimulationKernel(std::string resolved_manifest_json);
    SimulationKernel(std::string resolved_manifest_json,
                     SimulationKernelCompositionOptions options);
    SimulationKernel(std::string resolved_manifest_json,
                     std::vector<std::shared_ptr<runtime::composition::RuntimeFactory>>
                         additional_provider_factories,
                     SimulationKernelCompositionOptions options = {});
    ~SimulationKernel();
    SimulationKernel(const SimulationKernel &) = delete;
    SimulationKernel &operator=(const SimulationKernel &) = delete;
    SimulationKernel(SimulationKernel &&) = delete;
    SimulationKernel &operator=(SimulationKernel &&) = delete;

    // Reset the simulation to initial state with a specific random seed
    void reset(unsigned int seed);

    // Diagnostic only; unfinished Flecs scopes after a callback exception
    // cannot be repaired by episode reset.
    [[nodiscard]] bool has_unfinished_native_pipeline() const;

    // Advance the simulation by one fixed time step
    void step();
    std::vector<ExactStepStageDescriptor> exact_gpu_migration_stage_inventory() const;
    std::vector<ExactStepStageContractDescriptor>
    exact_gpu_migration_stage_contract_inventory() const;
    void begin_exact_stage_trace_frame();
    void end_exact_stage_trace_frame();
    bool run_exact_stage_trace_stage(const std::string &stage_name);
    bool run_exact_stage_direct(const std::string &stage_name);
    void step_exact_stage_traceable_pipeline();
    void restore_exact_replay_world_time(double world_time_s);

    // Spawn a basic unit (for testing/gym API)
    flecs::entity spawn_unit(Side side, const std::string &unit_name, double x, double y, double z,
                             double heading, double pitch, double roll, double vx, double vy,
                             double vz);
    // Owner preflight and plan consumption share one composition operation.
    flecs::entity spawn_typed_platform_unit(const TypedPlatformSpawnRequest &request);
    // A closed reference binding has no legacy pose writer or pilot actuator.
    [[nodiscard]] bool owns_reference_physics_state(std::uint64_t entity_id) const;

    // Compatibility/quarantine access for systems and bindings that still require raw Flecs.
    // Rebuild and shutdown are serialized for the lease lifetime, and acquiring any raw-world
    // lease closes the fail-closed world-provider rebuild barrier for this kernel instance.
    [[nodiscard]] WorldLease acquire_world_lease();
    [[nodiscard]] ConstWorldLease acquire_world_lease() const;

    double get_time_step() const;
    void set_time_step(double dt);
    [[nodiscard]] std::string requested_composition_sha256() const;
    [[nodiscard]] std::string resolved_composition_sha256() const;
    [[nodiscard]] std::uint64_t world_composition_generation() const noexcept;
    [[nodiscard]] std::uint64_t native_runtime_world_generation() const;
    [[nodiscard]] std::array<std::uint64_t, 5> composition_scope_generations() const noexcept;
    [[nodiscard]] std::string executable_composition_graph_sha256() const;
    [[nodiscard]] runtime::systems::BuiltinExecutionProfile execution_profile() const noexcept {
        return execution_profile_;
    }
    [[nodiscard]] runtime::systems::ContributionDomain domain_mask() const noexcept {
        return domain_mask_;
    }
    [[nodiscard]] runtime::systems::PipelinePhasePolicy pipeline_phase_policy() const noexcept {
        return phase_policy_;
    }

    // Retrieve an explicitly admitted provider/service pair. The returned
    // handle is non-owning and generation checked; it is not a lease pinning the
    // service across shutdown or rebuild. Serialize use with lifecycle operations
    // and do not cache a raw pointer across them. Native callers must dereference
    // within the owner operation boundary. Native callers include
    // core/engine/simulation_kernel_provider_access.h for the definition.
    template <typename T>
    [[nodiscard]] echelon_forge::kernel::BorrowedService<T>
    provider_service(std::string_view provider_id, std::string_view service_key) const;
    [[nodiscard]] std::string realized_cpu_scheduler_topology_json() const;
    [[nodiscard]] runtime::platform_capabilities::ResolvedPlatformSpawnPlan
    resolve_platform_spawn_plan_for_type_name(const std::string &type_name) const;
    // Configuration
    bool load_database(const std::string &path);
    void clear_zones();
    void add_zone(const std::string &name, double x, double y, double width, double height,
                  double heading, int surface_type);
    void set_wind(double speed_mps, double dir_from_deg, double shear_mps_per_km = 0.0);
    void set_sun_direction(double azimuth_deg, double elevation_deg);
    Vec3 get_sun_direction() const;
    void set_terrain_type(const std::string &terrain_type);
    bool load_eastern_plain_terrain_fixture(const std::string &fixture_root);
    bool load_eastern_plain_field_overlay(const std::string &fixture_root);
    bool set_terrain_raster_layout(IEnvironmentModel::TerrainRasterLayout layout);
    std::array<double, 5> get_ground_terrain_observation(double x, double y);
    double get_ground_slope_deg(double x, double y);
    std::array<double, 8> get_ground_movement_effect_observation(double x, double y,
                                                                 int stance_code);
    std::array<double, 7> get_ground_field_semantic_observation(double x, double y);
    std::array<double, 7> get_ground_transition_observation(double from_x, double from_y,
                                                            double to_x, double to_y);
    std::array<double, 10> get_ground_transition_movement_observation(double from_x, double from_y,
                                                                      double to_x, double to_y,
                                                                      int stance_code);
    void set_maritime_state(double sea_state, double wave_heading_deg = 0.0,
                            double wave_period_s = 8.0);
    void set_maritime_thermocline(double sonic_layer_depth_m, double thermocline_loss_db = 0.0);
    void clear_maritime_thermocline();
    void clear_maritime_state();
    IEnvironmentModel::MaritimeState get_maritime_state() const;
    // Geodetic anchor of the local frame (Geodetic Frame P3-B). Throws
    // std::invalid_argument for a non-finite or polar anchor.
    void set_geodetic_anchor(double latitude_deg, double longitude_deg, double height_m = 0.0);
    geodesy::GeodeticAnchor get_geodetic_anchor() const;

    // Compatibility-only legacy command API retained while typed setup stays blocked.
    void set_unit_command(uint64_t entity_id, double heading_deg, double speed_mps,
                          double altitude_m);
    void set_unit_stick_command(uint64_t entity_id, double stick_roll, double stick_pitch,
                                double throttle, bool gear_down);
    void set_unit_action(uint64_t entity_id, double turn_rate_cmd, double accel_cmd,
                         double climb_rate_cmd, double fire_cmd, bool release_chaff = false,
                         bool release_flare = false, bool jettison_tanks = false);
    void set_command_link(uint64_t entity_id, double latency_s, double drop_prob);
    void set_action_space_config(uint64_t entity_id, double max_turn_rate_deg_s,
                                 double max_accel_mps2, double max_climb_rate_mps,
                                 double min_speed_mps, double max_speed_mps, double min_alt_m,
                                 double max_alt_m);
    void set_command_lag(uint64_t entity_id, double heading_tau_s, double speed_tau_s,
                         double altitude_tau_s);

    // [NEW] Digital Pilot Interface
    void set_pilot_action(uint64_t entity_id, const PilotAction &action);
    void set_mission_command(uint64_t entity_id, const MissionCommand &cmd);
    void set_task_order(uint64_t entity_id, const TaskOrder &order);
    void set_leader_intent(uint64_t entity_id, const LeaderIntent &intent);
    void set_pilot_report(uint64_t entity_id, const PilotReport &report);
    TaskOrder get_task_order(uint64_t entity_id) const;
    LeaderIntent get_leader_intent(uint64_t entity_id) const;
    MissionCommand get_mission_command(uint64_t entity_id) const;
    PilotReport get_pilot_report(uint64_t entity_id) const;
    [[nodiscard]] bool has_command_link(uint64_t entity_id) const;

    // Observation Interface
    std::vector<double> get_unit_position(uint64_t entity_id);        // Returns [x, y, z]
    std::vector<UnitData> get_all_units();                            // Bulk observation
    AgentObservation get_agent_observation(uint64_t entity_id) const; // RL Observation
    std::vector<float> get_visual_observation(uint64_t entity_id);    // ARB Visual Observation
    std::vector<float> get_visual_observation_downsampled(uint64_t entity_id,
                                                          int factor); // ARB downsampled visual
    std::vector<Detection> get_detections(uint64_t entity_id);         // Sensor Output
    void set_contact_list(uint64_t entity_id, const std::vector<Detection> &detections);
    InstrumentState get_instrument_state(uint64_t entity_id); // Returns instrument state or default
    std::vector<double> get_unit_velocity(uint64_t entity_id); // Returns [vx, vy, vz]
    double get_unit_heading(uint64_t entity_id);               // Returns heading
    int get_unit_type(uint64_t entity_id);                     // Returns UnitType enum value or 0
    bool is_unit_active(uint64_t entity_id);                   // Returns whether entity exists
    std::vector<double> get_unit_health(uint64_t entity_id);   // Returns [current, max]
    std::vector<double>
    get_unit_damage_state(uint64_t entity_id); // [mission, mobility, sensor, survivability]
    [[nodiscard]] bool has_ground_infantry_endurance(uint64_t entity_id) const;
    [[nodiscard]] GroundInfantryEnduranceState
    get_ground_infantry_endurance_state(uint64_t entity_id) const;
    [[nodiscard]] GroundInfantryWorkSample
    get_ground_infantry_work_sample(uint64_t entity_id) const;
    std::vector<double> debug_get_aircraft_damage_state(
        uint64_t
            entity_id); // [structure, flight_control, hydraulic, hydraulic_pressure, roll_control,
                        // pitch_control, yaw_control, control_asymmetry, propulsion, fuel,
                        // avionics, crew, pilot, mission_crew, command_navigation, fire, fuel_leak,
                        // fuel_imbalance, flammable_fluid, ignition_source, fire_suppression,
                        // smoke_heat, engine_fire_zone, wing_fire_zone, fuselage_fire_zone,
                        // mission_fire_zone, structural_overstress, flutter_exposure,
                        // forced_landing, flight_control_kill, propulsion_kill, crew_kill]
    std::vector<double> debug_get_aircraft_vulnerability_evidence_state(
        uint64_t entity_id); // [present, synthetic, calibrated_evidence, pk_authority,
                             // deterministic_fuze_authority, evidence_dataset_valid]
    std::vector<double> debug_get_aircraft_vulnerability_authority_state(
        uint64_t entity_id); // [present, synthetic, calibrated_evidence, effect_scale_authority,
                             // component_failure_probability_authority, pk_authority,
                             // deterministic_fuze_authority, evidence_dataset_valid]
    std::vector<double>
    debug_get_naval_weapon_counts(uint64_t entity_id); // [mounts, total_ready_vls, total_ready_gun,
                                                       // total_ready_ciws, total_ready_torpedo]
    std::vector<double> debug_get_naval_weapon_provenance_state(
        uint64_t entity_id); // [mounts_with_provenance, mounts_with_proxy_note,
                             // mounts_with_sourced_note]
    void debug_set_naval_weapon_mount_state(uint64_t entity_id, int weapon_type_code,
                                            int ready_count, double last_fire_time);
    void debug_set_naval_weapon_mount_envelope(uint64_t entity_id, int mount_index,
                                               double engagement_range_m);
    std::vector<double>
    get_ground_weapon_state(uint64_t entity_id); // [present, selected_type, ammo, max_ammo, damage,
                                                 // range, hit_prob, cooldown_remaining]
    std::vector<double>
    get_unit_fuel(uint64_t entity_id); // Returns [internal, max_internal, external, max_external]
    std::vector<double> debug_get_naval_stores(
        uint64_t entity_id); // [fuel_cur, fuel_max, missile_cur, missile_max, dry_cur, dry_max]
    std::vector<double> debug_get_logistics_node(
        uint64_t entity_id); // [supply_radius, infinite, underway_enabled, min_sep, max_sep,
                             // max_rel_speed, fuel_rate, missile_rate, dry_rate]
    std::vector<double>
    debug_get_resupply_state(uint64_t entity_id); // [active, kind, partner_id, stage,
                                                  // time_remaining, is_refueling, is_rearming]
    std::vector<double> debug_get_data_link_state(
        uint64_t
            entity_id); // [report_budget, message_budget, reports_sent_last, messages_sent_last,
                        // reports_dropped_last, messages_dropped_last, reports_sent_total,
                        // messages_sent_total, reports_dropped_total, messages_dropped_total]
    std::vector<double> debug_get_ground_contact_state(
        uint64_t entity_id); // [on_ground, terrain_z, lifecycle, impact_h_speed, impact_sink_rate,
                             // impact_severity, gear_stress, gear_collapsed, on_runway]
    std::vector<CommPacket> get_unit_messages(uint64_t entity_id) const;
    void send_message_command(uint64_t entity_id, uint64_t recipient_id, int msg_type,
                              uint64_t msg_arg);
    void set_unit_ammo(uint64_t entity_id, int missiles_remaining, int max_missiles);
    void set_weapon_cooldown(uint64_t entity_id, double cooldown_s, double last_fire_time);
    std::uint64_t debug_get_embarked_helo(uint64_t entity_id) const;

    double debug_get_last_scan_time(uint64_t entity_id);
    int debug_get_contact_count(uint64_t entity_id);
    std::vector<double>
    debug_get_countermeasure_state(uint64_t entity_id); // [chaff_count, flare_count,
                                                        //  release_interval, last_release_time,
                                                        //  auto_mode]
    std::vector<double>
    debug_get_mass_state(uint64_t entity_id); // [mass_empty, mass_fuel, mass_stores, mass_total,
                                              // props_empty, props_total]

    // Weapon Interface: Fire missile
    flecs::entity fire_missile(uint64_t attacker_id, uint64_t target_id);
    bool fire_naval_weapon(uint64_t attacker_id, uint64_t target_id, int weapon_type_code);
    bool fire_ground_weapon(uint64_t attacker_id, uint64_t target_id, int weapon_type_code);
    bool fire_ground_weapon_from_mission_command(uint64_t attacker_id);
    bool debug_apply_proximity_hit(uint64_t attacker_id, uint64_t target_id, double damage,
                                   double fuse_distance);
    bool debug_apply_local_proximity_hit(uint64_t attacker_id, uint64_t target_id,
                                         double local_forward_m, double local_right_m,
                                         double local_up_m, double damage, double fuse_distance);
    bool debug_apply_profiled_local_proximity_hit(uint64_t attacker_id, uint64_t target_id,
                                                  double local_forward_m, double local_right_m,
                                                  double local_up_m,
                                                  const WarheadProfile &warhead_profile);
    bool debug_apply_profiled_local_proximity_hit_with_velocity(
        uint64_t attacker_id, uint64_t target_id, double local_forward_m, double local_right_m,
        double local_up_m, const WarheadProfile &warhead_profile, double missile_vx_mps,
        double missile_vy_mps, double missile_vz_mps);
    bool debug_apply_profiled_local_proximity_hit_with_velocity_and_attitude(
        uint64_t attacker_id, uint64_t target_id, double local_forward_m, double local_right_m,
        double local_up_m, const WarheadProfile &warhead_profile, double missile_vx_mps,
        double missile_vy_mps, double missile_vz_mps, double detonation_heading_deg,
        double detonation_pitch_deg, double detonation_roll_deg);
    RecentEngagementEvents export_recent_engagement_events() const;

    bool load_unit_definitions(const std::string &path, std::string *error = nullptr);
    void set_missile_tuning(const MissileTuning &tuning);
    MissileTuning get_missile_tuning() const;
    void shutdown();

  private:
    friend class SimulationKernelCompositionTestAccess;
    friend class SimulationKernelTerrainTestAccess;
    friend class WorldBatchRuntime;
    friend struct runtime::contracts::NativeWorldStateCodec;
    // The batch owner selects the world slot; only this kernel reads its
    // admitted room model/state under the owner operation lock.
    [[nodiscard]] std::optional<runtime::mechanisms::reference_physics::RoomTemperatureReadout>
    capture_room_temperature_readout(const WorldEntityRef &ref) const;
    [[nodiscard]] std::optional<runtime::environment::TerrainElevationReadout>
    capture_terrain_elevation_readout(std::uint64_t world_index, double x_m, double y_m) const;
    [[nodiscard]] std::optional<runtime::environment::TerrainElevationRegion>
    capture_terrain_elevation_region(std::uint64_t world_index,
                                     runtime::environment::TerrainCellBounds bounds) const;
    [[nodiscard]] std::optional<runtime::environment::WindFieldReadout>
    capture_wind_field(std::uint64_t world_index, double altitude_m) const;
    [[nodiscard]] runtime::environment::WindFieldWriter
    bind_wind_field_writer(std::string writer_id,
                           const runtime::environment::WindFieldReadout &expected);
    runtime::environment::WindFieldAdmission
    commit_wind_field(const runtime::environment::WindFieldParameters &parameters,
                      const runtime::environment::WindFieldWriter &writer);
    [[nodiscard]] std::optional<runtime::state::ChildOfPartitionReadout>
    capture_child_of_partition(const WorldEntityRef &root) const;
    [[nodiscard]] std::optional<runtime::naval::StationRelationReadout>
    capture_station_relations(std::uint64_t world_index,
                              std::vector<std::uint64_t> source_ids) const;
    [[nodiscard]] runtime::naval::StationRelationWriter
    bind_station_relation_writer(std::string writer_id,
                                 const runtime::naval::StationRelationReadout &expected);
    void
    commit_station_relations(const runtime::naval::StationRelationWriter &writer,
                             const std::vector<runtime::naval::StationRelationUpdate> &updates);
    void require_station_relation_unreserved(std::uint64_t entity_id) const;
    runtime::environment::TerrainResourceAdmission
    admit_terrain_resource(const runtime::environment::TerrainResourceRequest &request,
                           const runtime::environment::TerrainElevationReadout &expected);
    [[nodiscard]] runtime::environment::TerrainResourceWriter
    bind_terrain_resource_writer(std::string writer_id,
                                 const runtime::environment::TerrainElevationReadout &expected);
    runtime::environment::TerrainResourceAdmission
    commit_terrain_resource(const runtime::environment::TerrainResourceRequest &request,
                            const runtime::environment::TerrainResourceWriter &writer);
    runtime::environment::TerrainResourceAdmission
    publish_terrain_resource(const runtime::environment::TerrainResourceRequest &request,
                             const runtime::environment::TerrainElevationReadout &expected);
    void require_terrain_resource_unreserved() const;
    void ensure_active(const char *operation) const;
    static void validate_missile_tuning(const MissileTuning &tuning);
    void ensure_state_transfer_component_reflection();
    // The in-place composition rebuild is retired from the production API.
    // The test accessor is the only remaining caller so rollback/fault-injection
    // coverage can exercise the shared realizer without restoring production
    // authority.
    [[nodiscard]] bool rebuild_world_composition(std::string_view barrier,
                                                 std::string *error = nullptr);
    using CompositionOperationLock = std::unique_lock<std::recursive_mutex>;
    [[nodiscard]] CompositionOperationLock acquire_composition_operation() const {
        return CompositionOperationLock(composition_lifecycle_mutex_);
    }
    [[nodiscard]] CompositionOperationLock begin_destructive_setup();
    void reset_for_analytic_setup(unsigned int seed);
    void register_components_and_systems();
    // Called during construction or with the operation lock held. The optional
    // report also describes activity, which is not a scheduling contract.
    [[nodiscard]] std::string cpu_scheduler_topology_digest(std::string *report) const;
    void require_transfer_population() const;
    flecs::entity materialize_unit(const std::function<flecs::entity()> &spawn);
    [[nodiscard]] IEnvironmentModel *environment_model() const noexcept;
    [[nodiscard]] IUnitFactory *unit_factory() const noexcept;
    [[nodiscard]] IEffectsModel *effects_model() const noexcept;
    [[nodiscard]] ISensorModel *sensor_model() const noexcept;
    [[nodiscard]] IAcousticModel *acoustic_model() const noexcept;
    [[nodiscard]] IControlModel *control_model() const noexcept;
    [[nodiscard]] IGuidanceModel *guidance_model() const noexcept;
    [[nodiscard]] IEngagementEventStore *engagement_event_store() const noexcept;
    [[nodiscard]] IWeaponReleaseService *weapon_release_service() const noexcept;

    flecs::world ecs;
    runtime::systems::BuiltinExecutionProfile execution_profile_ =
        runtime::systems::BuiltinExecutionProfile::DefaultCompatibility;
    runtime::systems::ContributionDomain domain_mask_ = runtime::systems::ContributionDomain::All;
    runtime::systems::PipelinePhasePolicy phase_policy_ =
        runtime::systems::PipelinePhasePolicy::SemanticCausalPhases;
    std::vector<std::pair<std::string, std::string>> installed_system_nodes_;
    std::string admitted_scheduler_topology_;
    double time_step = kDefaultTimeStepS;

    // Deterministic reset-seeded mt19937 stream plus its state-transfer draw position.
    SimulationKernelRngStream rng;

    MissileTuning missile_tuning_;
    std::unique_ptr<runtime::providers::DefaultSimulationComposition> composition_;
    mutable std::recursive_mutex composition_lifecycle_mutex_;
    mutable bool raw_world_access_exposed_ = false;
    bool world_state_mutated_ = false;
    bool state_transfer_reflection_registered_ = false;
    bool exact_stage_trace_frame_active_ = false;
    bool shutdown_complete_ = false;
    // The native state-transfer codec and detached room readout use this
    // owner epoch. It owns no world resources; replacement retires expectations even when
    // a reset or world restore reconstructs byte-identical state.
    std::shared_ptr<const std::uint64_t> native_snapshot_incarnation_;
    mutable std::map<std::uint64_t, runtime::state::ChildOfPartitionReadout>
        child_of_partition_cache_;
    std::weak_ptr<const void> terrain_resource_writer_;
    std::optional<runtime::state::StateSourceReference> terrain_resource_writer_source_;
    std::weak_ptr<const void> wind_field_writer_;
    std::optional<runtime::state::StateSourceReference> wind_field_writer_source_;
    mutable std::map<std::vector<std::uint64_t>, runtime::naval::StationRelationReadout>
        station_relation_cache_;
    std::map<std::uint64_t, std::weak_ptr<const void>> station_relation_writers_;
};
