// Independent, non-combat fixed-step example. This file is a standalone
// fixture, not an admitted mechanism, production scheduler, or runtime test.
// Build from tests/fixtures/mechanisms:
//   c++ -std=c++17 room_temperature_publication.cpp -o /tmp/room-temperature
// Execute: /tmp/room-temperature
// Select only the additional representation/publication observations:
//   /tmp/room-temperature --readout-contracts
#include <array>
#include <cmath>
#include <cstddef>
#include <iostream>
#include <limits>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {

using Temperatures = std::array<double, 2>;

struct RoomSnapshot {
    int minute;
    Temperatures temperature_c;
};

// This revision names a specific building-room heat balance, not a graph
// identity or evidence of native runtime admission. The wall heat-flow and
// air temperature update are fixed, domain-specific stages.
constexpr char kEquationRevision[] = "room_temperature.energy_balance.v1";
constexpr double kStepSeconds = 60.0;

struct RoomThermalProperties {
    double wall_conductance_w_per_k;
    double thermal_capacity_j_per_k;
};

using RoomProperties = std::array<RoomThermalProperties, 2>;
using HeaterPower = std::array<double, 2>;
// Synthetic values retain the original 0.25 and 0.5 per-minute responses.
constexpr RoomProperties kRoomProperties{{{500.0, 120000.0}, {1000.0, 120000.0}}};

double wall_heat_flow_w(double indoor_c, double outdoor_c, double conductance_w_per_k) {
    return conductance_w_per_k * (outdoor_c - indoor_c);
}

double temperature_after_heat(double indoor_c, double heat_j, double capacity_j_per_k) {
    return indoor_c + heat_j / capacity_j_per_k;
}

bool advance_one_minute(RoomSnapshot &published, const Temperatures &ambient_c,
                        const RoomProperties &properties, const HeaterPower &heater_w = {}) {
    RoomSnapshot pending = published;
    for (std::size_t room = 0; room < pending.temperature_c.size(); ++room) {
        const auto &thermal = properties[room];
        const double previous = published.temperature_c[room];
        // The explicit passive exchange step must not overshoot ambient.
        if (!std::isfinite(thermal.wall_conductance_w_per_k) ||
            !std::isfinite(thermal.thermal_capacity_j_per_k) ||
            thermal.wall_conductance_w_per_k < 0.0 || thermal.thermal_capacity_j_per_k <= 0.0 ||
            thermal.wall_conductance_w_per_k * kStepSeconds > thermal.thermal_capacity_j_per_k ||
            !std::isfinite(heater_w[room]) || heater_w[room] < 0.0) {
            return false;
        }
        const double flow_w =
            wall_heat_flow_w(previous, ambient_c[room], thermal.wall_conductance_w_per_k);
        const double heat_j = kStepSeconds * (flow_w + heater_w[room]);
        const double next =
            temperature_after_heat(previous, heat_j, thermal.thermal_capacity_j_per_k);
        if (!std::isfinite(next)) {
            return false;
        }
        pending.temperature_c[room] = next;
    }
    ++pending.minute;
    published = pending;
    return true;
}

void require(bool condition, const char *message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

void verify_temperature_sequence() {
    RoomSnapshot rooms{0, {12.0, 28.0}};
    const Temperatures ambient{20.0, 20.0};
    // Exact values from the elementary recurrence, independent of the step code.
    const std::array<Temperatures, 3> expected{{{14.0, 24.0}, {15.5, 22.0}, {16.625, 21.0}}};
    for (std::size_t minute = 0; minute < expected.size(); ++minute) {
        require(advance_one_minute(rooms, ambient, kRoomProperties), "valid room step rejected");
        require(rooms.minute == static_cast<int>(minute + 1), "wrong published minute");
        require(rooms.temperature_c == expected[minute], "wrong published temperatures");
    }
}

void verify_room_isolation() {
    RoomSnapshot unchanged{0, {12.0, 28.0}};
    RoomSnapshot changed = unchanged;
    require(advance_one_minute(unchanged, {20.0, 20.0}, kRoomProperties),
            "reference step rejected");
    require(advance_one_minute(changed, {24.0, 20.0}, kRoomProperties),
            "changed ambient step rejected");
    require(changed.temperature_c[0] == 15.0, "changed ambient was not applied");
    require(changed.temperature_c[1] == unchanged.temperature_c[1], "rooms shared mutable state");
}

void verify_parameter_sets_and_snapshot_isolation() {
    constexpr Temperatures ambient{20.0, 20.0};
    constexpr RoomProperties alternate{{{1500.0, 120000.0}, {1000.0, 120000.0}}};
    RoomSnapshot reference{0, {12.0, 28.0}};
    RoomSnapshot insulated_differently = reference;
    require(advance_one_minute(reference, ambient, kRoomProperties), "reference step rejected");
    require(advance_one_minute(insulated_differently, ambient, alternate),
            "alternate step rejected");
    require(reference.temperature_c == Temperatures{14.0, 24.0}, "wrong reference temperatures");
    require(insulated_differently.temperature_c == Temperatures{18.0, 24.0},
            "changed wall conductance did not produce expected temperatures");
    require(advance_one_minute(reference, ambient, kRoomProperties),
            "second reference step rejected");
    require(insulated_differently.minute == 1 &&
                insulated_differently.temperature_c == Temperatures{18.0, 24.0},
            "reference experiment changed the other snapshot");
    require(advance_one_minute(insulated_differently, ambient, alternate),
            "second alternate step rejected");
    require(reference.temperature_c == Temperatures{15.5, 22.0} &&
                insulated_differently.temperature_c == Temperatures{19.5, 22.0},
            "independent parameter sets did not retain their responses");
}

void verify_heat_balance_with_heater() {
    RoomSnapshot rooms{0, {12.0, 28.0}};
    const auto before = rooms;
    // Room 0 gains 4000 W through its wall and 1000 W from its heater.
    // Room 1 loses 8000 W through its wall and receives 2000 W of heater power.
    // Over one minute, their independently calculated energy changes are
    // +300000 J and -360000 J, respectively.
    require(advance_one_minute(rooms, {20.0, 20.0}, kRoomProperties, {1000.0, 2000.0}),
            "valid heated room step rejected");
    require(rooms.minute == 1 && rooms.temperature_c == Temperatures{14.5, 25.0},
            "heated temperatures disagree with the expected energy balance");
    require((rooms.temperature_c[0] - before.temperature_c[0]) * 120000.0 == 300000.0 &&
                (rooms.temperature_c[1] - before.temperature_c[1]) * 120000.0 == -360000.0,
            "published room energy change disagrees with the independent calculation");
}

void verify_rejection_before_publication() {
    RoomSnapshot rooms{0, {12.0, 28.0}};
    const auto before = rooms;
    // The first room has a valid pending update, but the second does not.
    require(!advance_one_minute(rooms, {20.0, std::numeric_limits<double>::quiet_NaN()},
                                kRoomProperties),
            "invalid ambient input accepted");
    require(rooms.minute == before.minute && rooms.temperature_c == before.temperature_c,
            "failed step published a partial update");
    constexpr RoomProperties unstable{{{500.0, 120000.0}, {2500.0, 120000.0}}};
    require(!advance_one_minute(rooms, {20.0, 20.0}, unstable), "unstable passive step accepted");
    require(rooms.minute == before.minute && rooms.temperature_c == before.temperature_c,
            "unstable passive step published a partial update");
    require(!advance_one_minute(rooms, {20.0, 20.0}, kRoomProperties, {1000.0, -1.0}),
            "negative heater power accepted");
    require(rooms.minute == before.minute && rooms.temperature_c == before.temperature_c,
            "invalid heater input published a partial update");
    require(advance_one_minute(rooms, {20.0, 20.0}, kRoomProperties), "valid retry rejected");
    require(rooms.minute == 1 && rooms.temperature_c == Temperatures{14.0, 24.0},
            "retry started from partial state");
}

// A local building display is a view, not a second temperature state owner.
// Instance names and minute are fixture-local source labels, not runtime IDs.
struct RoomDisplay {
    std::string source;
    int minute;
    Temperatures room_c;
    double mean_c;
};

std::optional<RoomDisplay> read_room_display(std::string_view source, const RoomSnapshot &rooms) {
    if (source.empty() || rooms.minute < 0 || !std::isfinite(rooms.temperature_c[0]) ||
        !std::isfinite(rooms.temperature_c[1])) {
        return std::nullopt;
    }
    return RoomDisplay{std::string(source), rooms.minute, rooms.temperature_c,
                       rooms.temperature_c[0] / 2.0 + rooms.temperature_c[1] / 2.0};
}

void verify_room_readout_representation() {
    const RoomSnapshot first{0, {12.0, 28.0}};
    const RoomSnapshot other{0, {16.0, 24.0}};
    const auto first_display = read_room_display("building-a", first);
    const auto other_display = read_room_display("building-b", other);
    require(first_display && other_display, "valid source snapshot not represented");
    require(first_display->source == "building-a" && first_display->minute == first.minute &&
                first_display->room_c == first.temperature_c,
            "readout lost the source scope, revision, or room correspondence");
    require(other_display->source == "building-b" && other_display->room_c == other.temperature_c,
            "equal mean conflated distinct source readings");
    // The lossy mean is a derived value, not an invertible authoritative state:
    // two different input states produce the same scalar.
    require(first_display->mean_c == 20.0 && other_display->mean_c == first_display->mean_c &&
                first_display->room_c != other_display->room_c,
            "mean was treated as per-room state");
    require(!read_room_display("", first), "unlabelled source accepted");
    require(!read_room_display("building-a", {-1, {12.0, 28.0}}),
            "invalid source revision accepted");
    require(!read_room_display("building-a", {0, {12.0, std::numeric_limits<double>::quiet_NaN()}}),
            "invalid state projected as a valid display");
    require(first.temperature_c == Temperatures{12.0, 28.0} && first.minute == 0,
            "reading affected source state");
}

void verify_readout_cadence_and_publication() {
    RoomSnapshot rooms{0, {12.0, 28.0}};
    const auto retained = read_room_display("building-a", rooms);
    require(retained.has_value(), "initial display unavailable");
    // Explicit display observations at minutes 0 and 2; fixed source step
    // remains one minute. There is no implicit scheduler or shared write path.
    require(advance_one_minute(rooms, {20.0, 20.0}, kRoomProperties),
            "first source publication rejected");
    require(rooms.minute == 1 && rooms.temperature_c == Temperatures{14.0, 24.0} &&
                retained->minute == 0 && retained->mean_c == 20.0,
            "published state and retained readout confused");
    require(!advance_one_minute(rooms, {20.0, 20.0}, kRoomProperties, {0.0, -1.0}),
            "invalid candidate accepted at readout boundary");
    require(rooms.minute == 1 && rooms.temperature_c == Temperatures{14.0, 24.0},
            "invalid candidate changed published source");
    require(advance_one_minute(rooms, {20.0, 20.0}, kRoomProperties),
            "second source publication rejected");
    const auto refreshed = read_room_display("building-a", rooms);
    require(refreshed && refreshed->source == retained->source &&
                refreshed->minute == 2 && refreshed->room_c == Temperatures{15.5, 22.0} &&
                refreshed->mean_c == 18.75 && retained->minute == 0 &&
                retained->room_c == Temperatures{12.0, 28.0},
            "readout freshness or retained observation isolation lost");
}

} // namespace

int main(int argc, char **argv) {
    try {
        const bool readout_only =
            argc == 2 && std::string_view(argv[1]) == "--readout-contracts";
        if (argc != 1 && !readout_only) {
            throw std::runtime_error("usage: room-temperature [--readout-contracts]");
        }
        if (!readout_only) {
            verify_temperature_sequence();
            verify_room_isolation();
            verify_parameter_sets_and_snapshot_isolation();
            verify_heat_balance_with_heater();
            verify_rejection_before_publication();
        }
        verify_room_readout_representation();
        verify_readout_cadence_and_publication();
        std::cout << kEquationRevision
                  << (readout_only ? ": 2 readout contract cases passed\n" : ": 7 cases passed\n");
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
