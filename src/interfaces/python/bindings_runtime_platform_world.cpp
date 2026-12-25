#include "interfaces/python/bindings_runtime_detail.h"

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

#include "runtime/facade/runtime_facade.h"

namespace {

// Pinned nanobind 1.9.2 does not GC-track an ordinary native value instance.
// This value is also held as a Python default argument by a bound method.
// Expose the instance's owned heap-type reference to CPython GC so that
// removing the module cannot strand the default -> type -> module cycle.
// The scalar native value owns no Python references other than its type.
int traverse_value_type(PyObject *self, visitproc visit, void *arg) {
    Py_VISIT(Py_TYPE(self));
    return 0;
}

PyType_Slot value_type_slots[] = {
    {Py_tp_traverse, reinterpret_cast<void *>(traverse_value_type)},
    {0, nullptr},
};

} // namespace

void bind_runtime_platform_world(nb::module_ &m) {
    nb::class_<WorldTerrainAssignment> world_terrain_assignment_class(m, "WorldTerrainAssignment");
    world_terrain_assignment_class.def(nb::init<>());
#define EF_WORLD_TERRAIN_ASSIGNMENT_FIELD(type, name, default_value)                               \
    world_terrain_assignment_class.def_rw(#name, &WorldTerrainAssignment::name);
#include "runtime/contracts/detail/platform/world_terrain_assignment.inc"

    nb::class_<WorldWindAssignment> world_wind_assignment_class(m, "WorldWindAssignment");
    world_wind_assignment_class.def(nb::init<>());
#define EF_WORLD_WIND_ASSIGNMENT_FIELD(type, name, default_value)                                  \
    world_wind_assignment_class.def_rw(#name, &WorldWindAssignment::name);
#include "runtime/contracts/detail/platform/world_wind_assignment.inc"

    nb::class_<WorldSunAssignment>(m, "WorldSunAssignment")
        .def(nb::init<>())
        .def_rw("world_index", &WorldSunAssignment::world_index)
        .def_rw("azimuth_deg", &WorldSunAssignment::azimuth_deg)
        .def_rw("elevation_deg", &WorldSunAssignment::elevation_deg);

    nb::class_<WorldGeodeticAnchorAssignment>(m, "WorldGeodeticAnchorAssignment",
                                              nb::type_slots(value_type_slots))
        .def(nb::init<>())
        .def_rw("world_index", &WorldGeodeticAnchorAssignment::world_index)
        .def_rw("latitude_deg", &WorldGeodeticAnchorAssignment::latitude_deg)
        .def_rw("longitude_deg", &WorldGeodeticAnchorAssignment::longitude_deg)
        .def_rw("height_m", &WorldGeodeticAnchorAssignment::height_m);

    nb::class_<WorldMaritimeAssignment>(m, "WorldMaritimeAssignment")
        .def(nb::init<>())
        .def_rw("world_index", &WorldMaritimeAssignment::world_index)
        .def_rw("configured", &WorldMaritimeAssignment::configured)
        .def_rw("sea_state", &WorldMaritimeAssignment::sea_state)
        .def_rw("wave_heading_deg", &WorldMaritimeAssignment::wave_heading_deg)
        .def_rw("wave_period_s", &WorldMaritimeAssignment::wave_period_s);

    nb::class_<WorldZoneDefinition> world_zone_definition_class(m, "WorldZoneDefinition");
    world_zone_definition_class.def(nb::init<>());
#define EF_WORLD_ZONE_DEFINITION_FIELD(type, name, default_value)                                  \
    world_zone_definition_class.def_rw(#name, &WorldZoneDefinition::name);
#include "runtime/contracts/detail/platform/world_zone_definition.inc"

    nb::class_<WorldGeometryReadout>(m, "WorldGeometryReadout")
        .def_ro("flat_terrain", &WorldGeometryReadout::flat_terrain)
        .def_ro("zones", &WorldGeometryReadout::zones)
        .def_prop_ro("frame_anchor",
                     [](const WorldGeometryReadout &value) {
                         return nb::make_tuple(value.frame_anchor.latitude_deg,
                                               value.frame_anchor.longitude_deg,
                                               value.frame_anchor.height_m);
                     })
        .def_ro("wind_speed_mps", &WorldGeometryReadout::wind_speed_mps)
        .def_ro("wind_dir_from_deg", &WorldGeometryReadout::wind_dir_from_deg)
        .def_ro("wind_shear_mps_per_km", &WorldGeometryReadout::wind_shear_mps_per_km)
        .def_ro("sun_azimuth_deg", &WorldGeometryReadout::sun_azimuth_deg)
        .def_ro("sun_elevation_deg", &WorldGeometryReadout::sun_elevation_deg)
        .def_ro("maritime_configured", &WorldGeometryReadout::maritime_configured)
        .def_ro("sea_state", &WorldGeometryReadout::sea_state)
        .def_ro("wave_heading_deg", &WorldGeometryReadout::wave_heading_deg)
        .def_ro("wave_period_s", &WorldGeometryReadout::wave_period_s)
        .def_ro("thermocline_configured", &WorldGeometryReadout::thermocline_configured);

    nb::class_<WorldSpawnRequest> world_spawn_request_class(m, "WorldSpawnRequest");
    world_spawn_request_class.def(nb::init<>());
#define EF_WORLD_SPAWN_REQUEST_FIELD(type, name, default_value)                                    \
    world_spawn_request_class.def_rw(#name, &WorldSpawnRequest::name);
#include "runtime/contracts/detail/platform/world_spawn_request.inc"
}
