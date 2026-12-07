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

// This revision names only the elementary equation in this room-temperature
// example. It is not a graph identity or evidence of native runtime admission.
constexpr char kEquationRevision[] = "room_temperature.linear_exchange.v1";

// One fixed minute, with the ambient temperature held constant. The experiment
// supplies immutable per-room coefficients separately from its mutable snapshot.
using ExchangeFractions = std::array<double, 2>;
constexpr ExchangeFractions kExchangeFraction{0.25, 0.5};

bool advance_one_minute(RoomSnapshot &published, const Temperatures &ambient_c,
                        const ExchangeFractions &exchange_fraction) {
    RoomSnapshot pending = published;
    for (std::size_t room = 0; room < pending.temperature_c.size(); ++room) {
        const double previous = published.temperature_c[room];
        const double fraction = exchange_fraction[room];
        // A passive room approaches the ambient temperature without overshoot.
        if (!(fraction >= 0.0 && fraction <= 1.0)) {
            return false;
        }
        const double next = previous + fraction * (ambient_c[room] - previous);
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
        require(advance_one_minute(rooms, ambient, kExchangeFraction), "valid room step rejected");
        require(rooms.minute == static_cast<int>(minute + 1), "wrong published minute");
        require(rooms.temperature_c == expected[minute], "wrong published temperatures");
    }
}

void verify_room_isolation() {
    RoomSnapshot unchanged{0, {12.0, 28.0}};
    RoomSnapshot changed = unchanged;
    require(advance_one_minute(unchanged, {20.0, 20.0}, kExchangeFraction),
            "reference step rejected");
    require(advance_one_minute(changed, {24.0, 20.0}, kExchangeFraction),
            "changed ambient step rejected");
    require(changed.temperature_c[0] == 15.0, "changed ambient was not applied");
    require(changed.temperature_c[1] == unchanged.temperature_c[1], "rooms shared mutable state");
}

void verify_parameter_sets_and_snapshot_isolation() {
    constexpr Temperatures ambient{20.0, 20.0};
    constexpr ExchangeFractions alternate{0.75, 0.5};
    RoomSnapshot reference{0, {12.0, 28.0}};
    RoomSnapshot insulated_differently = reference;
    require(advance_one_minute(reference, ambient, kExchangeFraction), "reference step rejected");
    require(advance_one_minute(insulated_differently, ambient, alternate),
            "alternate step rejected");
    require(reference.temperature_c == Temperatures{14.0, 24.0}, "wrong reference temperatures");
    require(insulated_differently.temperature_c == Temperatures{18.0, 24.0},
            "changed coefficient did not produce expected temperatures");
    require(advance_one_minute(reference, ambient, kExchangeFraction),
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

void verify_rejection_before_publication() {
    RoomSnapshot rooms{0, {12.0, 28.0}};
    const auto before = rooms;
    // The first room has a valid pending update, but the second does not.
    require(!advance_one_minute(rooms, {20.0, std::numeric_limits<double>::quiet_NaN()},
                                kExchangeFraction),
            "invalid ambient input accepted");
    require(rooms.minute == before.minute && rooms.temperature_c == before.temperature_c,
            "failed step published a partial update");
    require(!advance_one_minute(rooms, {20.0, 20.0}, {0.25, 1.25}),
            "invalid room coefficient accepted");
    require(rooms.minute == before.minute && rooms.temperature_c == before.temperature_c,
            "invalid coefficient published a partial update");
    require(advance_one_minute(rooms, {20.0, 20.0}, kExchangeFraction), "valid retry rejected");
    require(rooms.minute == 1 && rooms.temperature_c == Temperatures{14.0, 24.0},
            "retry started from partial state");
}

} // namespace

int main() {
    try {
        verify_temperature_sequence();
        verify_room_isolation();
        verify_parameter_sets_and_snapshot_isolation();
        verify_rejection_before_publication();
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
    std::cout << kEquationRevision << ": 4 cases passed\n";
}
