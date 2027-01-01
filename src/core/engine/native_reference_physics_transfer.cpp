#include "core/engine/native_reference_physics_transfer.h"

#include "components/basic/common.h"
#include "components/basic/tags.h"
#include "core/interfaces/stochastic_draw.h"
#include "models/physics/reference_physics_admission.h"

#include <nlohmann/json.hpp>

#include <cmath>
#include <limits>
#include <stdexcept>
#include <utility>

namespace runtime::contracts::reference_transfer {
namespace {
using Json = nlohmann::json;
using namespace runtime::mechanisms::reference_physics;
constexpr auto schema = "reference_physics.publication.v1";

void check(bool ok, const char *detail) {
    if (!ok) throw std::runtime_error(std::string("reference_physics.transfer.") + detail);
}

double number(const Json &value) {
    check(value.is_number() && std::isfinite(value.get<double>()), "invalid_number");
    return value.get<double>();
}

std::uint64_t index(const Json &value) {
    check(value.is_number_unsigned(), "invalid_index");
    return value.get<std::uint64_t>();
}

template <class Model> Json binding_of(const Model &model) {
    return {{"binding_id", model.binding_id},
            {"graph_id", model.source.graph_id},
            {"graph_identity_digest", model.graph_identity_digest},
            {"parameter_overrides_json", model.source.parameter_overrides_json},
            {"parameter_overrides_sha256", model.parameter_overrides_sha256},
            {"identity_digest", model.identity_digest},
            {"selected_room_artifact", model.source.selected_room_artifact}};
}

ReferencePhysicsSpawnPlan admit(const Json &value) {
    check(value.is_object() && value.size() == 7, "invalid_binding");
    platform_capabilities::MechanismBindingDescriptor binding;
    value.at("binding_id").get_to(binding.binding_id);
    value.at("graph_id").get_to(binding.graph_id);
    value.at("graph_identity_digest").get_to(binding.graph_identity_digest);
    value.at("parameter_overrides_json").get_to(binding.parameter_overrides_json);
    value.at("parameter_overrides_sha256").get_to(binding.parameter_overrides_sha256);
    value.at("identity_digest").get_to(binding.identity_digest);
    check(value.at("selected_room_artifact").is_boolean(), "invalid_artifact_selection");
    if (value.at("selected_room_artifact").get<bool>())
        binding.compiled_definition_artifact = admission_detail::pinned_room_artifact();
    return lower_reference_physics_bindings({binding});
}

// The reflected projections already carry the exact ENU doubles. A motion
// publication may use them as its wire representation only after checking that
// the source has no divergence between the owner state and these projections.
Vec3 position(const Json &components) {
    const auto &pose = components.at("Transform");
    return {number(pose.at("x")), number(pose.at("y")), number(pose.at("z"))};
}

Vec3 velocity(const Json &components) {
    const auto &speed = components.at("Velocity");
    return {number(speed.at("vx")), number(speed.at("vy")), number(speed.at("vz"))};
}

bool same(const Vec3 &a, const Vec3 &b) {
    return a.x == b.x && a.y == b.y && a.z == b.z;
}

// Only consume the exact unreflected columns we just read through typed ECS
// storage. An unsupported component on any other owner still fails normally.
template <class T> void take_column(flecs::world &world, Json &components) {
    const char *name = ecs_get_name(world.c_ptr(), world.id<T>());
    check(name && components.contains(name) && components.at(name).is_null(), "invalid_column");
    components.erase(name);
}

template <class Model, class State, class Workspace>
const State &take_body(flecs::world &world, flecs::entity entity, const Model &model, Json &row) {
    const auto *state = entity.get<State>();
    check(state && entity.has<Workspace>(), "incomplete_body");
    auto &components = row.at("components");
    take_column<Model>(world, components);
    take_column<State>(world, components);
    take_column<Workspace>(world, components);
    row["reference_physics"] = {{"binding", binding_of(model)},
                                {"publication_index", state->publication_index}};
    return *state;
}

void check_footprint(const Json &row) {
    const auto &components = row.at("components");
    // ReferencePhysicsBody is a Facility with no legacy mass/force/flight
    // writer. A typed agent may additionally have the normal command link.
    check(components.contains("Health") && components.contains("Alliance") &&
              index(components.at("KeyEntity").at("type")) ==
                  static_cast<std::uint64_t>(UnitType::Facility) &&
              index(components.at("StableEntitySerial").at("value")) > 0 &&
              row.at("tags") == Json::array({"SimObject"}),
          "invalid_body_identity");
    for (const auto &[key, unused] : components.items()) {
        check(key == "Transform" || key == "Velocity" || key == "Health" || key == "Alliance" ||
                  key == "KeyEntity" || key == "StableEntitySerial" || key == "CommandLink",
              "unsupported_body_component");
    }
}

} // namespace

void require_quiescent(flecs::world &world) {
    const auto *history = world.get<physics::FailureState>();
    const auto *info = ecs_get_world_info(world.c_ptr());
    check(!world.is_readonly() && !world.is_deferred() && history && !history->window_open &&
              !history->failed && history->failed_entity_id == 0 && history->reason.empty(),
          "not_quiescent");
    check(info && info->time_scale == 1 && info->frame_count_total >= 0 &&
              stochastic_draw::valid_time(info->world_time_total) &&
              (history->last_publication_time_s
                   ? *history->last_publication_time_s == info->world_time_total &&
                         info->world_time_total > 0 && info->frame_count_total > 0
                   : info->world_time_total == 0),
          "inconsistent_clock");
}

void capture(flecs::world &world, double time_step, Json &document) {
    const auto *info = ecs_get_world_info(world.c_ptr());
    const auto last = world.get<FailureState>()->last_publication_time_s;
    std::int32_t thermal_count = 0, motion_count = 0;
    for (auto &row : document.at("results")) {
        const auto entity = world.entity(row.at("id").get<std::uint64_t>());
        if (const auto *model = entity.get<ThermalModel>()) {
            const auto &state =
                take_body<ThermalModel, ThermalState, ThermalWorkspace>(world, entity, *model, row);
            auto &body = row.at("reference_physics");
            body["temperature_k"] = state.temperature_k;
            const auto interval = state.last_publication_interval_seconds;
            body["interval_s"] = interval ? Json(*interval) : Json(nullptr);
            ++thermal_count;
        } else if (const auto *model = entity.get<MotionModel>()) {
            const auto &state =
                take_body<MotionModel, MotionState, MotionWorkspace>(world, entity, *model, row);
            const auto &components = row.at("components");
            check(same(state.position, position(components)) &&
                      same(state.velocity, velocity(components)),
                  "divergent_projection");
            ++motion_count;
        }
    }
    // Catch orphan state, ambiguous owners, and live models omitted by the
    // SimObject query. Scratch values themselves are disposable on resampling.
    check(world.count<ThermalModel>() == thermal_count &&
              world.count<ThermalState>() == thermal_count &&
              world.count<ThermalWorkspace>() == thermal_count &&
              world.count<MotionModel>() == motion_count &&
              world.count<MotionState>() == motion_count &&
              world.count<MotionWorkspace>() == motion_count && world.count<FailureState>() == 1,
          "incomplete_population");
    document["reference_physics"] = {
        {"schema", schema},
        {"last_time_s", last ? Json(*last) : Json(nullptr)},
        {"frame_count", static_cast<std::uint64_t>(info->frame_count_total)},
        {"time_step", time_step},
        {"body_count", static_cast<std::uint64_t>(thermal_count + motion_count)}};
    // The retained bytes must also reproduce the actual running coefficients,
    // not just a plausible model with a well-formed digest.
    const auto admitted = stage(document);
    for (const auto &body : admitted.bodies) {
        const auto &row = document.at("results").at(body.row);
        const auto entity = world.entity(row.at("id").get<std::uint64_t>());
        if (body.model.thermal) {
            const auto *model = entity.get<ThermalModel>();
            check(model && *model == *body.model.thermal, "thermal_binding_mismatch");
        } else {
            const auto *model = entity.get<MotionModel>();
            check(model && *model == *body.model.motion, "motion_binding_mismatch");
        }
    }
}

Publication stage(const Json &document) {
    const auto &header = document.at("reference_physics");
    check(header.is_object() && header.size() == 5 && header.at("schema") == schema,
          "invalid_header");
    Publication publication{};
    const auto frames = index(header.at("frame_count"));
    check(frames < std::numeric_limits<std::int64_t>::max(), "invalid_frame_count");
    publication.frame_count = static_cast<std::int64_t>(frames);
    publication.time_step = number(header.at("time_step"));
    check(stochastic_draw::valid_time(publication.time_step) &&
              static_cast<float>(publication.time_step) > 0,
          "invalid_step");
    if (!header.at("last_time_s").is_null()) {
        publication.last_time_s = number(header.at("last_time_s"));
        check(frames && *publication.last_time_s > 0 &&
                  stochastic_draw::valid_time(*publication.last_time_s),
              "invalid_time");
    }
    // The outer World codec checks episode-wide serials for every profile.
    std::optional<double> last_interval;
    const auto &rows = document.at("results");
    for (std::size_t i = 0; i < rows.size(); ++i) {
        const auto &row = rows.at(i);
        const auto &components = row.at("components");
        if (!row.contains("reference_physics")) continue;
        check_footprint(row);
        const auto &body = row.at("reference_physics");
        const auto version = index(body.at("publication_index"));
        check(version <= frames && (!version || publication.last_time_s), "invalid_version");
        Body staged{.row = i, .model = admit(body.at("binding")), .thermal = {}, .motion = {}};
        const auto pose = position(components), speed = velocity(components);
        if (staged.model.thermal) {
            check(body.size() == 4, "invalid_thermal_shape");
            const double kelvin = number(body.at("temperature_k"));
            const auto &interval = body.at("interval_s");
            check(kelvin >= 0 && (version == 0) == interval.is_null(), "invalid_temperature");
            staged.thermal = {kelvin, version};
            if (version) {
                const double dt = number(interval);
                check(dt > 0 && dt <= *publication.last_time_s &&
                          static_cast<double>(static_cast<float>(dt)) == dt &&
                          (!last_interval || *last_interval == dt),
                      "invalid_interval");
                last_interval = staged.thermal.last_publication_interval_seconds = dt;
            } else {
                check(kelvin == staged.model.thermal->initial_temperature_k, "invalid_initializer");
            }
        } else {
            check(body.size() == 2 && staged.model.motion.has_value(), "invalid_motion_shape");
            staged.motion = {pose, speed, version};
        }
        publication.bodies.push_back(std::move(staged));
    }
    check(index(header.at("body_count")) == publication.bodies.size(), "body_count_mismatch");
    return publication;
}

void install(flecs::world &world, const std::vector<flecs::entity> &entities,
             Publication &&publication) {
    for (auto &body : publication.bodies) {
        const auto entity = entities.at(body.row);
        if (body.model.thermal) {
            entity.set<ThermalModel>(std::move(*body.model.thermal))
                .set<ThermalState>(body.thermal)
                .set<ThermalWorkspace>({});
        } else {
            entity.set<MotionModel>(std::move(*body.model.motion))
                .set<MotionState>(body.motion)
                .set<MotionWorkspace>({});
        }
    }
    world.get_mut<FailureState>()->last_publication_time_s = publication.last_time_s;
}

} // namespace runtime::contracts::reference_transfer
