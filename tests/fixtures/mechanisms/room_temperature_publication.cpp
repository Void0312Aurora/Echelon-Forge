// Independent, non-combat fixed-step example. This file is a standalone
// fixture, not an admitted mechanism, production scheduler, or runtime test.
// Build from tests/fixtures/mechanisms:
//   c++ -std=c++17 room_temperature_publication.cpp -o /tmp/room-temperature
// Execute: /tmp/room-temperature
#include <array>
#include <cmath>
#include <cstddef>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace {

using Temperatures = std::array<double, 2>;

struct RoomSnapshot {
    int minute;
    Temperatures temperature_c;
};

// Two rooms use the same passive heating/cooling equation with independent
// constants. Each step represents one minute, with ambient values held fixed
// over that minute. These constants and states are specific to this example.
constexpr Temperatures kExchangeFraction{0.25, 0.5};

bool advance_one_minute(RoomSnapshot &published, const Temperatures &ambient_c) {
    RoomSnapshot pending = published;
    for (std::size_t room = 0; room < pending.temperature_c.size(); ++room) {
        const double previous = published.temperature_c[room];
        const double next = previous + kExchangeFraction[room] * (ambient_c[room] - previous);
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
        require(advance_one_minute(rooms, ambient), "valid room step rejected");
        require(rooms.minute == static_cast<int>(minute + 1), "wrong published minute");
        require(rooms.temperature_c == expected[minute], "wrong published temperatures");
    }
}

void verify_room_isolation() {
    RoomSnapshot unchanged{0, {12.0, 28.0}};
    RoomSnapshot changed = unchanged;
    require(advance_one_minute(unchanged, {20.0, 20.0}), "reference step rejected");
    require(advance_one_minute(changed, {24.0, 20.0}), "changed ambient step rejected");
    require(changed.temperature_c[0] == 15.0, "changed ambient was not applied");
    require(changed.temperature_c[1] == unchanged.temperature_c[1], "rooms shared mutable state");
}

void verify_rejection_before_publication() {
    RoomSnapshot rooms{0, {12.0, 28.0}};
    const auto before = rooms;
    // The first room has a valid pending update, but the second does not.
    require(!advance_one_minute(rooms, {20.0, std::numeric_limits<double>::quiet_NaN()}),
            "invalid ambient input accepted");
    require(rooms.minute == before.minute && rooms.temperature_c == before.temperature_c,
            "failed step published a partial update");
    require(advance_one_minute(rooms, {20.0, 20.0}), "valid retry rejected");
    require(rooms.minute == 1 && rooms.temperature_c == Temperatures{14.0, 24.0},
            "retry started from partial state");
}

} // namespace

int main() {
    try {
        verify_temperature_sequence();
        verify_room_isolation();
        verify_rejection_before_publication();
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
    std::cout << "Standalone room-temperature fixture: 3 cases passed\n";
}
