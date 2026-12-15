#include "echelon_forge/kernel/result.h"

#include <doctest/doctest.h>

#include <memory>
#include <stdexcept>
#include <string>
#include <type_traits>
#include <variant>

namespace kernel = echelon_forge::kernel;

namespace {
struct ThrowingCopy {
    explicit ThrowingCopy(int number) : number(number) {}
    ThrowingCopy(const ThrowingCopy &) { throw std::runtime_error("copy failed"); }
    ThrowingCopy(ThrowingCopy &&) noexcept = default;
    int number;
};

struct ThrowingMove {
    ThrowingMove() = default;
    ThrowingMove(ThrowingMove &&) noexcept(false) {}
};
} // namespace

TEST_SUITE("kernel_result") {
    TEST_CASE("failed replacement construction retains the original alternative") {
        static_assert(!std::is_move_assignable_v<kernel::Result<ThrowingMove>>);
        auto source = kernel::Result<ThrowingCopy>::success(ThrowingCopy(9));
        const kernel::Diagnostic error{"kernel.original", "$.original", "subject", "detail"};
        auto target = kernel::Result<ThrowingCopy>::failure(error);
        CHECK_THROWS_AS(target = source, std::runtime_error);
        REQUIRE_FALSE(target);
        CHECK(target.error() == error);
        target = std::move(source);
        REQUIRE(target);
        CHECK(target.value().number == 9);
        auto &alias = target;
        target = std::move(alias);
        REQUIRE(target);
        CHECK(target.value().number == 9);
    }

    TEST_CASE("move-only values and checked error access have one explicit alternative") {
        static_assert(!std::is_default_constructible_v<kernel::Result<int>>);
        auto result = kernel::Result<std::unique_ptr<int>>::success(std::make_unique<int>(7));
        REQUIRE(result.ok());
        CHECK(*result.value() == 7);
        CHECK_THROWS_AS(static_cast<void>(result.error()), std::bad_variant_access);
        auto value = std::move(result).value();
        CHECK(*value == 7);

        const kernel::Diagnostic error{"kernel.test.failure", "$.field", "object", "detail"};
        auto failure = kernel::Result<std::unique_ptr<int>>::failure(error);
        REQUIRE_FALSE(failure);
        CHECK(failure.error() == error);
        CHECK_THROWS_AS(static_cast<void>(failure.value()), std::bad_variant_access);
    }

    TEST_CASE("status shares the same result representation") {
        auto status = kernel::Status::success();
        CHECK(status);
        CHECK_NOTHROW(static_cast<void>(status.value()));
        const kernel::Diagnostic error{"kernel.test.status", {}, {}, {}};
        status = kernel::Status::failure(error);
        CHECK_FALSE(status);
        CHECK(status.error().code == "kernel.test.status");
    }

    TEST_CASE("value and diagnostic payload types do not alias the storage alternatives") {
        const kernel::Diagnostic diagnostic{"a", "b", "c", "d"};
        auto result = kernel::Result<kernel::Diagnostic>::success(diagnostic);
        REQUIRE(result);
        CHECK(result.value() == diagnostic);
        auto failure = kernel::Result<kernel::Diagnostic>::failure(diagnostic);
        REQUIRE_FALSE(failure);
        CHECK(failure.error() == diagnostic);
    }
}
