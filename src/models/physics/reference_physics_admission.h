#pragma once

#include <cmath>
#include <map>
#include <set>
#include <string>
#include <string_view>
#include <vector>

#include <nlohmann/json.hpp>

#include "components/physics/reference_physics.h"
#include "runtime/contracts/mechanisms/reference_physics.v1.generated.h"
#include "runtime/contracts/platform_capability_contracts.h"
#include "echelon_forge/kernel/hash.h"

namespace runtime::mechanisms::reference_physics {
namespace admission_detail {

using Json = nlohmann::json;
using platform_capabilities::PlatformSpawnAdmissionError;

[[noreturn]] inline void reject(std::string_view reason) {
    throw PlatformSpawnAdmissionError("reference_physics." + std::string(reason));
}

inline void require(bool condition, std::string_view reason) {
    if (!condition) reject(reason);
}

// Hash the supplied bytes, not a double-roundtripped reserialization. Native
// DTO admission accepts ordered, unique-key compact JSON including alternate
// finite number spellings. Python authoring is a stricter subset: its own
// canonical encoder additionally selects one spelling per Python number.
// Different native lexical spellings deliberately retain different identities;
// accepting a DTO is not certification that it passed that Python encoder.
inline Json parse_parameters(std::string_view bytes) {
    require(!bytes.empty() && bytes.size() <= 16384, "parameter_size_invalid");
    bool quoted = false;
    bool escaped = false;
    for (const unsigned char ch : bytes) {
        if (quoted) {
            if (escaped)
                escaped = false;
            else if (ch == '\\')
                escaped = true;
            else if (ch == '"')
                quoted = false;
        } else {
            if (ch == '"') quoted = true;
            require(ch != ' ' && ch != '\t' && ch != '\r' && ch != '\n',
                    "parameters_not_canonical");
        }
    }
    std::vector<std::string> last_key;
    std::vector<bool> has_key;
    bool ordered_unique = true;
    auto callback = [&](int, Json::parse_event_t event, Json &parsed) {
        if (event == Json::parse_event_t::object_start) {
            last_key.emplace_back();
            has_key.push_back(false);
        } else if (event == Json::parse_event_t::key) {
            const auto key = parsed.get<std::string>();
            if (has_key.back() && key <= last_key.back()) ordered_unique = false;
            last_key.back() = key;
            has_key.back() = true;
        } else if (event == Json::parse_event_t::object_end) {
            last_key.pop_back();
            has_key.pop_back();
        }
        return true;
    };
    Json result = Json::parse(bytes.begin(), bytes.end(), callback);
    require(ordered_unique && result.is_object(), "parameters_not_canonical_object");
    return result;
}

inline void verify_nodes(const Json &graph,
                         const std::map<std::string, std::string> &implementations) {
    require(graph.at("schema_version") == "echelon_forge.mechanism_ports.v1" &&
                graph.at("nodes").size() == implementations.size(),
            "native_package_shape_mismatch");
    for (const auto &[node_id, implementation] : implementations) {
        const auto &node = graph.at("nodes").at(node_id);
        require(node.at("implementation_ref") == implementation && node.at("version") == "1" &&
                    node.at("backend_ref") == "cpu_exact.reference" &&
                    node.at("clock") == "per_second" && node.at("stateful") == true &&
                    node.at("required_capabilities").empty(),
                "native_implementation_contract_mismatch");
    }
}

inline Json graph_package(std::string_view bytes, std::string_view expected_digest) {
    require(echelon_forge::kernel::sha256_hex(bytes) == expected_digest,
            "generated_graph_digest_mismatch");
    return Json::parse(bytes.begin(), bytes.end());
}

// The native owner pin is intentionally independent of the generator and of
// the caller's selected artifact metadata.
inline constexpr std::string_view kRoomOwnerPinnedDigest =
    "2592cc8dab387ab7206c52e8280d41f9b78861c8b8227bea161f4c7624b12e39";

inline void verify_room_package(std::string_view bytes) {
    const auto room = graph_package(bytes, kRoomOwnerPinnedDigest);
    require(room.at("graph_id") == std::string(kRoomGraphId), "native_graph_id_mismatch");
    verify_nodes(room, {{"sample_environment", "reference_physics::sample_temperature"},
                        {"wall_heat_flow", "reference_physics::wall_heat_flow"},
                        {"thermal_integrate", "reference_physics::thermal_integrate"},
                        {"publish", "reference_physics::publish_temperature"}});
}

// This is the sole reproducible compiled selection. Both ingress and a
// same-build receiver must agree on its full key, format, pin and exact bytes.
inline const platform_capabilities::CompiledDefinitionArtifact &pinned_room_artifact() {
    static const platform_capabilities::CompiledDefinitionArtifact artifact{
        .key_namespace = "reference_physics",
        .local_id = "room_temperature",
        .exact_version = "1",
        .kind = "static.compiled_definition",
        .owner_ref = "python.mechanisms.reference_physics.room_temperature_graph",
        .media_type = "application/json",
        .format_version = "reference-physics-graph-identity.v1",
        .digest_profile = "raw-file-sha256.v1",
        .digest = std::string(kRoomOwnerPinnedDigest),
        .data = std::string(kRoomGraphJson)};
    return artifact;
}

inline void verify_room_artifact(const platform_capabilities::MechanismBindingDescriptor &binding) {
    if (!binding.compiled_definition_artifact) return;
    const auto &artifact = *binding.compiled_definition_artifact;
    const auto &expected = pinned_room_artifact();
    // Only the independently selected ordinary room definition has artifact
    // ingress; no caller-directed package, graph interpretation or new owner.
    require(binding.graph_id == kRoomGraphId, "compiled_definition_owner_not_admitted");
    require(artifact.key_namespace == expected.key_namespace &&
                artifact.local_id == expected.local_id &&
                artifact.exact_version == expected.exact_version &&
                artifact.kind == expected.kind && artifact.owner_ref == expected.owner_ref,
            "compiled_definition_selection_mismatch");
    require(artifact.media_type == expected.media_type &&
                artifact.format_version == expected.format_version &&
                artifact.digest_profile == expected.digest_profile,
            "compiled_definition_compatibility_mismatch");
    require(artifact.digest == expected.digest &&
                binding.graph_identity_digest == kRoomOwnerPinnedDigest,
            "compiled_definition_pin_mismatch");
    // Size/equality are checked before parsing; no re-open, decode/encode,
    // additional product selection or graph outside the closed package.
    require(artifact.data == expected.data, "compiled_definition_bytes_mismatch");
    verify_room_package(artifact.data);
}

inline void verify_native_packages() {
    // This closed package is mapped to fixed native functions, never interpreted
    // as caller-supplied executable code. Generated identities alone are not an
    // implementation lookup or execution permit.
    // Owner pins cover the complete edge/port/schema/unit/frame/freshness/state/
    // clock/default closure, not only implementation names. Regenerating an
    // authoring graph must not silently change the native functions' contract.
    static_assert(kRoomGraphSha256 == kRoomOwnerPinnedDigest);
    static_assert(kDragGraphSha256 ==
                  "922853cfbced70421901b88cbd65a93fcbdc6fd1a7a8712c3e5e5dd6e98b4847");
    static_assert(kHeatedRoomGraphSha256 ==
                  "fe8782182c92af0842b98700f9dc7078459e0fb5a7ff0e19a9019190990178b1");
    static const bool verified = [] {
        verify_room_package(kRoomGraphJson);
        const auto drag = graph_package(kDragGraphJson, kDragGraphSha256);
        const auto heated = graph_package(kHeatedRoomGraphJson, kHeatedRoomGraphSha256);
        require(drag.at("graph_id") == std::string(kDragGraphId) &&
                    heated.at("graph_id") == std::string(kHeatedRoomGraphId),
                "native_graph_id_mismatch");
        verify_nodes(drag, {{"sample_environment", "reference_physics::sample_wind"},
                            {"linear_drag_force", "reference_physics::linear_drag_force"},
                            {"motion_integrate", "reference_physics::motion_integrate"},
                            {"publish", "reference_physics::publish_motion"}});
        verify_nodes(heated, {{"heater_source", "reference_physics::heater_source"},
                              {"room", std::string(kHeatedRoomCompositeRef)}});
        const auto &composite = heated.at("nodes").at("room");
        require(kHeatedRoomInnerGraphSha256 == kRoomGraphSha256 &&
                    composite.at("clock_policy").at("derived_from_graph") ==
                        std::string(kRoomGraphSha256) &&
                    composite.at("delay_windows") == 1 && composite.at("parameters").empty(),
                "composite_child_contract_mismatch");
        const auto inputs = Json::parse(kHeatedRoomInputBindingsJson);
        const auto outputs = Json::parse(kHeatedRoomOutputBindingsJson);
        require(inputs == Json{{"ambient_temperature", "sample_environment.ambient_temperature"},
                               {"heater_power", "thermal_integrate.heater_power"}} &&
                    outputs == Json{{"temperature", "publish.temperature"}},
                "composite_boundary_mismatch");
        Json input_pairs = Json::array(), output_pairs = Json::array();
        for (const auto &[key, value] : inputs.items())
            input_pairs.push_back({key, value});
        for (const auto &[key, value] : outputs.items())
            output_pairs.push_back({key, value});
        const Json composite_identity = {
            {"graph", kRoomGraphSha256},          {"mechanism_id", composite.at("mechanism_id")},
            {"version", composite.at("version")}, {"inputs", composite.at("inputs")},
            {"outputs", composite.at("outputs")}, {"input_bindings", input_pairs},
            {"output_bindings", output_pairs},
        };
        require("composite:" + echelon_forge::kernel::sha256_hex(composite_identity.dump()) ==
                    kHeatedRoomCompositeRef,
                "composite_identity_mismatch");
        require(Json::parse(kRoomNativeStageBindingsJson) ==
                        Json{{"sample_environment", "EFReferenceSampleEnvironment"},
                             {"wall_heat_flow", "EFReferenceThermalFlow"},
                             {"thermal_integrate", "EFReferenceThermalIntegrate"},
                             {"publish", "EFReferencePublish"}} &&
                    Json::parse(kDragNativeStageBindingsJson) ==
                        Json{{"sample_environment", "EFReferenceSampleEnvironment"},
                             {"linear_drag_force", "EFReferenceMotionForce"},
                             {"motion_integrate", "EFReferenceMotionIntegrate"},
                             {"publish", "EFReferencePublish"}},
                "native_stage_mapping_mismatch");
        return true;
    }();
    (void)verified;
}

inline void validate_parameter_keys(const Json &parameters,
                                    const std::map<std::string, std::set<std::string>> &allowed) {
    for (const auto &[node_id, values] : parameters.items()) {
        const auto node = allowed.find(node_id);
        require(node != allowed.end() && values.is_object(), "parameter_node_not_admitted");
        for (const auto &[name, value] : values.items()) {
            require(node->second.contains(name), "parameter_not_owned_by_model");
            require(value.is_number() && std::isfinite(value.get<double>()),
                    "parameter_finite_number_required");
        }
    }
}

inline double parameter(const Json &parameters, const char *node, const char *name,
                        double fallback) {
    if (!parameters.contains(node) || !parameters.at(node).contains(name)) return fallback;
    return parameters.at(node).at(name).get<double>();
}

template <typename Model>
inline void stamp(Model &model, const platform_capabilities::MechanismBindingDescriptor &binding) {
    model.binding_id = binding.binding_id;
    model.graph_identity_digest = binding.graph_identity_digest;
    model.parameter_overrides_sha256 = binding.parameter_overrides_sha256;
    model.identity_digest = binding.identity_digest;
    model.source = {binding.graph_id, binding.parameter_overrides_json,
                    binding.compiled_definition_artifact.has_value()};
}

} // namespace admission_detail

[[nodiscard]] inline ReferencePhysicsSpawnPlan lower_reference_physics_bindings(
    const std::vector<platform_capabilities::MechanismBindingDescriptor> &bindings) {
    using namespace admission_detail;
    verify_native_packages();
    // One complete footprint per entity. The models coexist in a world, not
    // share an entity's sampling/pose ownership.
    require(bindings.size() == 1, "binding_count_not_admitted");
    ReferencePhysicsSpawnPlan lowered;
    try {
        for (const auto &binding : bindings) {
            require(!binding.binding_id.empty() && binding.binding_id.size() <= 256,
                    "binding_id_invalid");
            require(echelon_forge::kernel::sha256_hex(binding.parameter_overrides_json) ==
                        binding.parameter_overrides_sha256,
                    "parameter_digest_mismatch");
            const Json identity = {
                {"binding_id", binding.binding_id},
                {"graph_id", binding.graph_id},
                {"graph_identity_digest", binding.graph_identity_digest},
                {"parameter_overrides_sha256", binding.parameter_overrides_sha256}};
            require(echelon_forge::kernel::sha256_hex(identity.dump()) == binding.identity_digest,
                    "binding_identity_mismatch");
            verify_room_artifact(binding);
            const auto parameters = parse_parameters(binding.parameter_overrides_json);
            if (binding.graph_id == kRoomGraphId || binding.graph_id == kHeatedRoomGraphId) {
                require(!lowered.thermal.has_value(), "ambiguous_temperature_state_owner");
                const bool heated = binding.graph_id == kHeatedRoomGraphId;
                require(binding.graph_identity_digest ==
                            (heated ? kHeatedRoomGraphSha256 : kRoomGraphSha256),
                        "graph_identity_not_admitted");
                validate_parameter_keys(
                    parameters, heated
                                    ? std::map<std::string, std::set<std::string>>{{"heater_source",
                                                                                    {"power_w"}}}
                                    : std::map<std::string, std::set<std::string>>{
                                          {"wall_heat_flow", {"conductance_w_per_k"}},
                                          {"thermal_integrate",
                                           {"thermal_capacity_j_per_k", "initial_temperature_k"}},
                                          {"sample_environment", {}},
                                          {"publish", {}}});
                ThermalModel model;
                model.conductance_w_per_k =
                    parameter(parameters, "wall_heat_flow", "conductance_w_per_k", 500.0);
                model.thermal_capacity_j_per_k = parameter(parameters, "thermal_integrate",
                                                           "thermal_capacity_j_per_k", 120000.0);
                model.initial_temperature_k =
                    parameter(parameters, "thermal_integrate", "initial_temperature_k", 285.15);
                model.heater_power_w =
                    heated ? parameter(parameters, "heater_source", "power_w", 100.0) : 0.0;
                require(model.conductance_w_per_k >= 0.0 && model.thermal_capacity_j_per_k > 0.0 &&
                            model.initial_temperature_k > 0.0 && model.heater_power_w >= 0.0,
                        "thermal_parameter_range_invalid");
                stamp(model, binding);
                lowered.thermal = std::move(model);
            } else if (binding.graph_id == kDragGraphId) {
                require(!lowered.motion.has_value(), "ambiguous_motion_state_owner");
                require(binding.graph_identity_digest == kDragGraphSha256,
                        "graph_identity_not_admitted");
                validate_parameter_keys(parameters,
                                        {{"linear_drag_force", {"drag_coefficient_kg_per_s"}},
                                         {"motion_integrate", {"mass_kg"}},
                                         {"sample_environment", {}},
                                         {"publish", {}}});
                MotionModel model;
                model.drag_coefficient_kg_per_s =
                    parameter(parameters, "linear_drag_force", "drag_coefficient_kg_per_s", 2.0);
                model.mass_kg = parameter(parameters, "motion_integrate", "mass_kg", 10.0);
                require(model.drag_coefficient_kg_per_s >= 0.0 && model.mass_kg > 0.0,
                        "motion_parameter_range_invalid");
                stamp(model, binding);
                lowered.motion = std::move(model);
            } else {
                reject("graph_implementation_not_admitted");
            }
        }
    } catch (const PlatformSpawnAdmissionError &) {
        throw;
    } catch (const Json::exception &) {
        reject("parameter_json_invalid");
    }
    return lowered;
}

} // namespace runtime::mechanisms::reference_physics
