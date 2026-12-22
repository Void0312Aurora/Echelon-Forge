#include "interfaces/python/bindings_runtime_detail.h"

#include <nanobind/stl/optional.h>

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

#include "runtime/facade/runtime_facade.h"

void bind_runtime_platform(nb::module_ &m) {
    nb::class_<runtime::platform_capabilities::Capability> platform_capability_class(
        m, "PlatformCapability");
    platform_capability_class.def(nb::init<>());
#define EF_PLATFORM_CAPABILITY_FIELD(type, name, default_value)                                    \
    platform_capability_class.def_rw(#name, &runtime::platform_capabilities::Capability::name);
#include "runtime/contracts/detail/platform/platform_capability.inc"

    nb::class_<runtime::platform_capabilities::CapabilityBundle> capability_bundle_class(
        m, "CapabilityBundle");
    capability_bundle_class.def(nb::init<>());
#define EF_CAPABILITY_BUNDLE_FIELD(type, name, default_value)                                      \
    capability_bundle_class.def_rw(#name, &runtime::platform_capabilities::CapabilityBundle::name);
#include "runtime/contracts/detail/platform/capability_bundle.inc"

    using CompiledDefinitionArtifact = runtime::platform_capabilities::CompiledDefinitionArtifact;
    nb::class_<CompiledDefinitionArtifact>(m, "CompiledDefinitionArtifact")
        .def(nb::init<>())
        .def_rw("key_namespace", &CompiledDefinitionArtifact::key_namespace)
        .def_rw("local_id", &CompiledDefinitionArtifact::local_id)
        .def_rw("exact_version", &CompiledDefinitionArtifact::exact_version)
        .def_rw("kind", &CompiledDefinitionArtifact::kind)
        .def_rw("owner_ref", &CompiledDefinitionArtifact::owner_ref)
        .def_rw("media_type", &CompiledDefinitionArtifact::media_type)
        .def_rw("format_version", &CompiledDefinitionArtifact::format_version)
        .def_rw("digest_profile", &CompiledDefinitionArtifact::digest_profile)
        .def_rw("digest", &CompiledDefinitionArtifact::digest)
        .def_prop_rw(
            "data",
            [](const CompiledDefinitionArtifact &artifact) {
                return nb::bytes(artifact.data.data(), artifact.data.size());
            },
            [](CompiledDefinitionArtifact &artifact, nb::bytes data) {
                artifact.data.assign(data.c_str(), data.size());
            });

    nb::class_<runtime::platform_capabilities::MechanismBindingDescriptor> mechanism_binding_class(
        m, "MechanismBindingDescriptor");
    mechanism_binding_class.def(nb::init<>())
        .def_rw("binding_id",
                &runtime::platform_capabilities::MechanismBindingDescriptor::binding_id)
        .def_rw("graph_id", &runtime::platform_capabilities::MechanismBindingDescriptor::graph_id)
        .def_rw("graph_identity_digest",
                &runtime::platform_capabilities::MechanismBindingDescriptor::graph_identity_digest)
        .def_rw(
            "parameter_overrides_json",
            &runtime::platform_capabilities::MechanismBindingDescriptor::parameter_overrides_json)
        .def_rw(
            "parameter_overrides_sha256",
            &runtime::platform_capabilities::MechanismBindingDescriptor::parameter_overrides_sha256)
        .def_rw("identity_digest",
                &runtime::platform_capabilities::MechanismBindingDescriptor::identity_digest)
        .def_rw("compiled_definition_artifact",
                &runtime::platform_capabilities::MechanismBindingDescriptor::
                    compiled_definition_artifact);

    nb::class_<runtime::platform_capabilities::ResolvedPlatformSpawnPlan>
        resolved_platform_spawn_plan_class(m, "ResolvedPlatformSpawnPlan");
    resolved_platform_spawn_plan_class.def(nb::init<>());
#define EF_RESOLVED_PLATFORM_SPAWN_PLAN_FIELD(type, name, default_value)                           \
    resolved_platform_spawn_plan_class.def_rw(                                                     \
        #name, &runtime::platform_capabilities::ResolvedPlatformSpawnPlan::name);
#include "runtime/contracts/detail/platform/resolved_platform_spawn_plan.inc"

    nb::class_<TypedPlatformSpawnRequest> typed_platform_spawn_request_class(
        m, "TypedPlatformSpawnRequest");
    typed_platform_spawn_request_class.def(nb::init<>());
#define EF_TYPED_PLATFORM_SPAWN_REQUEST_FIELD(type, name, default_value)                           \
    typed_platform_spawn_request_class.def_rw(#name, &TypedPlatformSpawnRequest::name);
#include "runtime/contracts/detail/platform/typed_platform_spawn_request.inc"

    nb::class_<TypedPlatformSpawnValidationResult> typed_platform_spawn_validation_result_class(
        m, "TypedPlatformSpawnValidationResult");
    typed_platform_spawn_validation_result_class.def(nb::init<>());
#define EF_TYPED_PLATFORM_SPAWN_VALIDATION_RESULT_FIELD(type, name, default_value)                 \
    typed_platform_spawn_validation_result_class.def_rw(                                           \
        #name, &TypedPlatformSpawnValidationResult::name);
#include "runtime/contracts/detail/platform/typed_platform_spawn_validation_result.inc"

    nb::class_<BatchResetRequest> batch_reset_request_class(m, "BatchResetRequest");
    batch_reset_request_class.def(nb::init<>());
#define EF_BATCH_RESET_REQUEST_FIELD(type, name, default_value)                                    \
    batch_reset_request_class.def_rw(#name, &BatchResetRequest::name);
#include "runtime/facade/detail/batch/batch_reset_request.inc"
}
