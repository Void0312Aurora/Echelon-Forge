#pragma once

#include <string>
#include <type_traits>
#include <utility>
#include <variant>

namespace echelon_forge::kernel {

struct Diagnostic {
    std::string code;
    std::string path;
    std::string subject;
    std::string detail;

    bool operator==(const Diagnostic &) const = default;
};

// One explicit alternative; no default-constructed "neither value nor error".
// Extracted from the existing move-capable Runtime composition result contract.
// A Result return type is not a no-throw guarantee: payload/Diagnostic creation
// and copying can throw. value() requires success; error() requires failure.
// Selecting the inactive alternative throws std::bad_variant_access rather than
// producing a Diagnostic. Check ok() or the explicit Boolean conversion first.
template <typename T> class Result {
    static_assert(std::is_nothrow_move_constructible_v<Diagnostic>);

  public:
    Result(const Result &) = default;
    Result(Result &&) = default;

    // Variant's ordinary assignment may become valueless after a throwing
    // alternative change. Stage copies first and publish only a no-throw move.
    // Throwing-move payloads can still be returned/constructed, but are not
    // assignable Results; reconstruct them at an owning boundary instead.
    Result &operator=(const Result &other)
        requires(std::is_copy_constructible_v<T> && std::is_nothrow_move_constructible_v<T>)
    {
        if (this != &other) {
            Result staged(other);
            *this = std::move(staged);
        }
        return *this;
    }

    Result &operator=(Result &&other) noexcept
        requires std::is_nothrow_move_constructible_v<T>
    {
        if (this != &other) {
            if (other.ok()) {
                storage_.template emplace<0>(std::move(other).value());
            } else {
                storage_.template emplace<1>(std::move(std::get<1>(other.storage_)));
            }
        }
        return *this;
    }

    [[nodiscard]] static Result success(T value) {
        return Result(std::in_place_index<0>, std::move(value));
    }

    [[nodiscard]] static Result success()
        requires std::is_same_v<T, std::monostate>
    {
        return success(std::monostate{});
    }

    [[nodiscard]] static Result failure(Diagnostic error) {
        return Result(std::in_place_index<1>, std::move(error));
    }

    [[nodiscard]] bool ok() const noexcept { return storage_.index() == 0; }
    [[nodiscard]] explicit operator bool() const noexcept { return ok(); }
    [[nodiscard]] T &value() & { return std::get<0>(storage_); }
    [[nodiscard]] const T &value() const & { return std::get<0>(storage_); }
    [[nodiscard]] T &&value() && { return std::move(std::get<0>(storage_)); }
    [[nodiscard]] const Diagnostic &error() const & { return std::get<1>(storage_); }

  private:
    template <std::size_t Index, typename U>
    explicit Result(std::in_place_index_t<Index> index, U &&value)
        : storage_(index, std::forward<U>(value)) {}

    std::variant<T, Diagnostic> storage_;
};

using Status = Result<std::monostate>;

} // namespace echelon_forge::kernel
