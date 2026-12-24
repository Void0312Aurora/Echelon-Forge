#include <echelon_forge/runtime_contracts/runtime_identity_c.h>
#include <echelon_forge/runtime_contracts/runtime_identity.h>

#include <type_traits>

namespace {

namespace rtc = echelon_forge::runtime_contracts::v1;

// Expand the same generated field lists as the C++ value owner. The API never
// reinterprets object memory or duplicates the owner's well_formed/equality
// rules. Each recursively visited scalar is one caller-supplied uint64 value.
template<class Visitor>
constexpr void visit(rtc::RuntimeIdentity128 &value, Visitor &&visitor) {
#define EF_RUNTIME_IDENTITY_128_FIELD(type, name, initial) visitor(value.name);
#include <echelon_forge/runtime_contracts/detail/runtime_identity_128_fields.inc>
}

template<class Visitor>
constexpr void visit(rtc::RuntimeHostIdentity &value, Visitor &&visitor) {
#define EF_RUNTIME_HOST_IDENTITY_FIELD(type, name, initial) visitor(value.name);
#include <echelon_forge/runtime_contracts/detail/runtime_host_identity_fields.inc>
}

template<class Visitor>
constexpr void visit(rtc::RuntimeIncarnationRef &value, Visitor &&visitor) {
#define EF_RUNTIME_INCARNATION_REF_FIELD(type, name, initial) visitor(value.name);
#include <echelon_forge/runtime_contracts/detail/runtime_incarnation_ref_fields.inc>
}

template<class Visitor>
constexpr void visit(rtc::RuntimeWorldRef &value, Visitor &&visitor) {
#define EF_RUNTIME_WORLD_REF_FIELD(type, name, initial) visitor(value.name);
#include <echelon_forge/runtime_contracts/detail/runtime_world_ref_fields.inc>
}

template<class Visitor>
constexpr void visit(rtc::RuntimeEntityRef &value, Visitor &&visitor) {
#define EF_RUNTIME_ENTITY_REF_FIELD(type, name, initial) visitor(value.name);
#include <echelon_forge/runtime_contracts/detail/runtime_entity_ref_fields.inc>
}

template<class Visitor>
constexpr void visit(rtc::RuntimeEpisodeRef &value, Visitor &&visitor) {
#define EF_RUNTIME_EPISODE_REF_FIELD(type, name, initial) visitor(value.name);
#include <echelon_forge/runtime_contracts/detail/runtime_episode_ref_fields.inc>
}

template<class Visitor>
constexpr void visit(rtc::RuntimeRequestRef &value, Visitor &&visitor) {
#define EF_RUNTIME_REQUEST_REF_FIELD(type, name, initial) visitor(value.name);
#include <echelon_forge/runtime_contracts/detail/runtime_request_ref_fields.inc>
}

template<class Visitor>
constexpr void visit(rtc::RuntimeResultRef &value, Visitor &&visitor) {
#define EF_RUNTIME_RESULT_REF_FIELD(type, name, initial) visitor(value.name);
#include <echelon_forge/runtime_contracts/detail/runtime_result_ref_fields.inc>
}

template<class T>
constexpr size_t count_words() noexcept {
    if constexpr (std::is_same_v<T, uint64_t>) {
        return 1;
    } else {
        T value{};
        size_t count = 0;
        visit(value, [&count](auto &field) constexpr {
            count += count_words<std::remove_cvref_t<decltype(field)>>();
        });
        return count;
    }
}

template<class T>
void decode(T &value, const uint64_t *&cursor) noexcept {
    if constexpr (std::is_same_v<T, uint64_t>) {
        value = *cursor++;
    } else {
        visit(value, [&cursor](auto &field) { decode(field, cursor); });
    }
}

// One kind dispatch for count and all actual C++ owner predicates.
template<class Operation>
uint32_t dispatch(uint32_t generation, uint32_t kind, const Operation &operation) noexcept {
    if (generation != EF_RUNTIME_IDENTITY_C_GENERATION_V1) {
        return EF_RUNTIME_IDENTITY_C_UNSUPPORTED_GENERATION;
    }
    switch (kind) {
    case EF_RUNTIME_IDENTITY_C_IDENTITY128: return operation.template operator()<rtc::RuntimeIdentity128>();
    case EF_RUNTIME_IDENTITY_C_HOST: return operation.template operator()<rtc::RuntimeHostIdentity>();
    case EF_RUNTIME_IDENTITY_C_INCARNATION: return operation.template operator()<rtc::RuntimeIncarnationRef>();
    case EF_RUNTIME_IDENTITY_C_WORLD: return operation.template operator()<rtc::RuntimeWorldRef>();
    case EF_RUNTIME_IDENTITY_C_ENTITY: return operation.template operator()<rtc::RuntimeEntityRef>();
    case EF_RUNTIME_IDENTITY_C_EPISODE: return operation.template operator()<rtc::RuntimeEpisodeRef>();
    case EF_RUNTIME_IDENTITY_C_REQUEST: return operation.template operator()<rtc::RuntimeRequestRef>();
    case EF_RUNTIME_IDENTITY_C_RESULT: return operation.template operator()<rtc::RuntimeResultRef>();
    default: return EF_RUNTIME_IDENTITY_C_UNSUPPORTED_KIND;
    }
}

} // namespace

extern "C" uint32_t ef_runtime_identity_c_v1_contract_generation(void) {
    static_assert(rtc::kRuntimeIdentityContractGeneration == 1);
    return rtc::runtime_identity_contract_generation();
}

extern "C" uint32_t ef_runtime_identity_c_v1_word_count(
    uint32_t generation, uint32_t kind, size_t *count_out) {
    return dispatch(generation, kind, [count_out]<class T>() noexcept -> uint32_t {
        if (!count_out) return EF_RUNTIME_IDENTITY_C_INVALID_ARGUMENT;
        *count_out = count_words<T>();
        return EF_RUNTIME_IDENTITY_C_OK;
    });
}

extern "C" uint32_t ef_runtime_identity_c_v1_well_formed(
    uint32_t generation, uint32_t kind, const uint64_t *words,
    size_t count, uint32_t *well_formed_out) {
    return dispatch(generation, kind, [=]<class T>() noexcept -> uint32_t {
        if (!words || !well_formed_out) return EF_RUNTIME_IDENTITY_C_INVALID_ARGUMENT;
        if (count != count_words<T>()) return EF_RUNTIME_IDENTITY_C_WRONG_WORD_COUNT;
        T value{};
        const auto *cursor = words;
        decode(value, cursor);
        *well_formed_out = value.well_formed() ? 1u : 0u;
        return EF_RUNTIME_IDENTITY_C_OK;
    });
}

extern "C" uint32_t ef_runtime_identity_c_v1_equal(
    uint32_t generation, uint32_t kind, const uint64_t *left, size_t left_count,
    const uint64_t *right, size_t right_count, uint32_t *equal_out) {
    return dispatch(generation, kind, [=]<class T>() noexcept -> uint32_t {
        if (!left || !right || !equal_out) return EF_RUNTIME_IDENTITY_C_INVALID_ARGUMENT;
        if (left_count != count_words<T>() || right_count != count_words<T>())
            return EF_RUNTIME_IDENTITY_C_WRONG_WORD_COUNT;
        T lhs{}, rhs{};
        auto *left_cursor = left;
        auto *right_cursor = right;
        decode(lhs, left_cursor);
        decode(rhs, right_cursor);
        *equal_out = lhs == rhs ? 1u : 0u;
        return EF_RUNTIME_IDENTITY_C_OK;
    });
}
