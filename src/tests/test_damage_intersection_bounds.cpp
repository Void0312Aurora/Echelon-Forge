#include "systems/combat/damage_system_common.h"

#include <doctest/doctest.h>

#include <array>
#include <cmath>

namespace {

Hitbox intersection_box() {
    Hitbox box{};
    box.dim_l = 2.0;
    box.dim_w = 2.0;
    box.dim_h = 2.0;
    return box;
}

void check_fraction(const std::array<double, 3> &start, const std::array<double, 3> &finish,
                    const Hitbox &box, double tolerance, double expected) {
    const double fraction = damage_segment_hitbox_fraction(start, finish, box, tolerance);
    REQUIRE(std::isfinite(fraction));
    CHECK(fraction >= 0.0);
    CHECK(fraction <= 1.0);
    // The zero-tolerance path deliberately adds a 1e-9 interval inset.
    CHECK(fraction == doctest::Approx(expected).epsilon(1e-8).scale(1.0));
}

} // namespace

TEST_SUITE("damage_intersection_bounds") {

    TEST_CASE("disjoint and parallel segments preserve rounded rather than expanded corners") {
        const auto box = intersection_box();
        for (double tolerance : {0.0, 0.25}) {
            CAPTURE(tolerance);
            CHECK(std::isinf(
                damage_segment_hitbox_fraction({-3.0, 2.0, 0.0}, {3.0, 2.0, 0.0}, box, tolerance)));
            CHECK(std::isinf(damage_segment_hitbox_fraction({-3.0, 0.0, 0.0}, {-2.0, 0.0, 0.0}, box,
                                                            tolerance)));
        }
        // Both stationary coordinates lie in the expanded AABB, but their
        // Euclidean distance from its edge is sqrt(0.2^2 + 0.2^2) > 0.25.
        CHECK(std::isinf(
            damage_segment_hitbox_fraction({-3.0, 1.2, 1.2}, {3.0, 1.2, 1.2}, box, 0.25)));
        // A parallel tangent to the rounded edge first touches at x == -1.
        check_fraction({-3.0, 1.25, 0.0}, {3.0, 1.25, 0.0}, box, 0.25, 1.0 / 3.0);
    }

    TEST_CASE("endpoint contacts and interior starts return the earliest closed-segment hit") {
        const auto box = intersection_box();
        check_fraction({-3.0, 0.0, 0.0}, {-1.0, 0.0, 0.0}, box, 0.0, 1.0);
        check_fraction({-3.0, 0.0, 0.0}, {-1.25, 0.0, 0.0}, box, 0.25, 1.0);
        for (double tolerance : {0.0, 0.25}) {
            CAPTURE(tolerance);
            check_fraction({-1.0, 0.0, 0.0}, {-3.0, 0.0, 0.0}, box, tolerance, 0.0);
            check_fraction({0.0, 0.0, 0.0}, {3.0, 2.0, 4.0}, box, tolerance, 0.0);
            check_fraction({0.0, 0.0, 0.0}, {0.0, 0.0, 0.0}, box, tolerance, 0.0);
            CHECK(std::isinf(
                damage_segment_hitbox_fraction({3.0, 0.0, 0.0}, {3.0, 0.0, 0.0}, box, tolerance)));
        }
        check_fraction({-1.25, 0.0, 0.0}, {-3.0, 0.0, 0.0}, box, 0.25, 0.0);
    }

    TEST_CASE("each translated body axis crosses in both directions") {
        auto box = intersection_box();
        box.offset_x = 4.0;
        box.offset_y = -5.0;
        box.offset_z = 6.0;
        box.dim_l = 2.0;
        box.dim_w = 4.0;
        box.dim_h = 6.0;
        const std::array<double, 3> center{4.0, -5.0, 6.0};
        const std::array<double, 3> half{1.0, 2.0, 3.0};
        for (std::size_t axis = 0; axis < center.size(); ++axis) {
            for (double direction : {-1.0, 1.0}) {
                CAPTURE(axis);
                CAPTURE(direction);
                auto start = center;
                auto finish = center;
                start[axis] -= direction * (half[axis] + 2.0);
                finish[axis] += direction * (half[axis] + 2.0);
                const double length = 2.0 * (half[axis] + 2.0);
                check_fraction(start, finish, box, 0.0, 2.0 / length);
                check_fraction(start, finish, box, 0.25, 1.75 / length);
            }
        }
    }

    TEST_CASE("coincident slab cuts retain rounded corner entry in both directions") {
        const auto box = intersection_box();
        // Six face crossings occupy all eight cut slots, with three equal
        // entries at each of t == 1/3 and t == 2/3.
        const double expected = (2.0 - 0.3 / std::sqrt(3.0)) / 6.0;
        check_fraction({-3.0, -3.0, -3.0}, {3.0, 3.0, 3.0}, box, 0.3, expected);
        check_fraction({3.0, 3.0, 3.0}, {-3.0, -3.0, -3.0}, box, 0.3, expected);
        check_fraction({-3.0, -3.0, -3.0}, {3.0, 3.0, 3.0}, box, 0.0, 1.0 / 3.0);
    }

    TEST_CASE("eight distinct cuts are sorted before choosing the first rounded hit") {
        const auto box = intersection_box();
        // x: 1/5, 2/5; y: 1/4, 3/4; z: 3/5, 4/5.
        // The append order is deliberately unsorted. The only overlap is
        // rounded: at t == 0.5 the x/z gaps are both 1, giving sqrt(2).
        const std::array<double, 3> start{-3.0, -2.0, -7.0};
        const std::array<double, 3> finish{7.0, 2.0, 3.0};
        CHECK(std::isinf(damage_segment_hitbox_fraction(start, finish, box, 0.0)));
        CHECK(std::isinf(damage_segment_hitbox_fraction(start, finish, box, 1.0)));
        // Around the corner, distance^2 == (10t-4)^2 + (10t-6)^2.
        const double delta = std::sqrt((1.5 * 1.5 - 2.0) / 200.0);
        check_fraction(start, finish, box, 1.5, 0.5 - delta);
        check_fraction(finish, start, box, 1.5, 0.5 - delta);
    }

} // TEST_SUITE("damage_intersection_bounds")
