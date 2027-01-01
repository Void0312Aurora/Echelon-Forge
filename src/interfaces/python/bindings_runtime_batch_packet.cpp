#include "interfaces/python/bindings_runtime_detail.h"

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

#include "runtime/facade/runtime_facade.h"

void bind_runtime_batch_packet(nb::module_ &m) {
    nb::class_<ObservationBatchPacket> observation_batch_packet_class(m, "ObservationBatchPacket");
    observation_batch_packet_class.def(nb::init<>());
#define EF_OBSERVATION_BATCH_PACKET_FIELD(type, name, default_value)                               \
    observation_batch_packet_class.def_rw(#name, &ObservationBatchPacket::name);
#include "runtime/facade/detail/batch/observation_batch_packet.inc"

    nb::class_<RuntimeObservationPublication>(m, "RuntimeObservationPublication")
        // Return a detached copy: Python's mutable legacy packet DTO must not
        // mutate the immutable publication retained by its actual owner.
        .def_prop_ro("packet",
                     [](const RuntimeObservationPublication &value) {
                         return ObservationBatchPacket(value.packet());
                     })
        .def_prop_ro("process_id", &RuntimeObservationPublication::process_id)
        .def_prop_ro("implementation_id", &RuntimeObservationPublication::implementation_id)
        .def_prop_ro("configuration_sha256", &RuntimeObservationPublication::configuration_sha256)
        .def_prop_ro("binding_generation", &RuntimeObservationPublication::binding_generation)
        .def_prop_ro("publication_index", &RuntimeObservationPublication::publication_index)
        .def_prop_ro("source_step", &RuntimeObservationPublication::source_step);

    nb::class_<TaskingBatchPacket> tasking_batch_packet_class(m, "TaskingBatchPacket");
    tasking_batch_packet_class.def(nb::init<>());
#define EF_TASKING_BATCH_PACKET_FIELD(type, name, default_value)                                   \
    tasking_batch_packet_class.def_rw(#name, &TaskingBatchPacket::name);
#include "runtime/facade/detail/batch/tasking_batch_packet.inc"

    nb::class_<EngagementEventPacket> engagement_event_packet_class(m, "EngagementEventPacket");
    engagement_event_packet_class.def(nb::init<>());
#define EF_ENGAGEMENT_EVENT_PACKET_FIELD(type, name, default_value)                                \
    engagement_event_packet_class.def_rw(#name, &EngagementEventPacket::name);
#include "runtime/facade/detail/batch/engagement_event_packet.inc"
}
