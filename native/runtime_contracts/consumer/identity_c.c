#include <echelon_forge/runtime_contracts/runtime_identity_c.h>
#include <stdint.h>
#include <string.h>

#define EF_CHECK(expr) do { if (!(expr)) return __LINE__; } while (0)

int main(void) {
    const uint32_t generation = EF_RUNTIME_IDENTITY_C_GENERATION_V1;
    const size_t counts[] = {2, 4, 5, 7, 9, 10, 11, 11};
    /* All recursively expanded fields are distinct; preserve full uint64
       precision and demonstrate the legal zero world slot. */
    uint64_t words[] = {UINT64_MAX, UINT64_C(9007199254740993), 3, 4, 5, 0, 7, 8, 9, 10, 11};
    uint64_t zero[] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0};
    uint64_t changed[11];
    uint32_t outcome = 97;
    size_t count = 97;
    uint32_t kind;
    EF_CHECK(ef_runtime_identity_c_v1_contract_generation() == generation);
    for (kind = EF_RUNTIME_IDENTITY_C_IDENTITY128; kind <= EF_RUNTIME_IDENTITY_C_RESULT; ++kind) {
        size_t index;
        EF_CHECK(ef_runtime_identity_c_v1_word_count(generation, kind, &count) == EF_RUNTIME_IDENTITY_C_OK);
        EF_CHECK(count == counts[kind - 1]);
        EF_CHECK(ef_runtime_identity_c_v1_well_formed(generation, kind, words, count, &outcome) == EF_RUNTIME_IDENTITY_C_OK);
        EF_CHECK(outcome == 1);
        EF_CHECK(ef_runtime_identity_c_v1_well_formed(generation, kind, zero, count, &outcome) == EF_RUNTIME_IDENTITY_C_OK);
        EF_CHECK(outcome == 0);
        EF_CHECK(ef_runtime_identity_c_v1_equal(generation, kind, words, count, words, count, &outcome) == EF_RUNTIME_IDENTITY_C_OK);
        EF_CHECK(outcome == 1);
        EF_CHECK(ef_runtime_identity_c_v1_equal(generation, kind, zero, count, zero, count, &outcome) == EF_RUNTIME_IDENTITY_C_OK);
        EF_CHECK(outcome == 1); /* equality is not validity */
        for (index = 0; index < count; ++index) {
            memcpy(changed, words, sizeof(words));
            changed[index] ^= UINT64_C(1);
            EF_CHECK(ef_runtime_identity_c_v1_equal(generation, kind, words, count, changed, count, &outcome) == EF_RUNTIME_IDENTITY_C_OK);
            EF_CHECK(outcome == 0);
        }
        outcome = 97;
        EF_CHECK(ef_runtime_identity_c_v1_well_formed(generation, kind, words, count - 1, &outcome) == EF_RUNTIME_IDENTITY_C_WRONG_WORD_COUNT);
        EF_CHECK(outcome == 97);
        EF_CHECK(ef_runtime_identity_c_v1_equal(generation, kind, words, count, words, count + 1, &outcome) == EF_RUNTIME_IDENTITY_C_WRONG_WORD_COUNT);
        EF_CHECK(outcome == 97);
    }
    count = 97;
    EF_CHECK(ef_runtime_identity_c_v1_word_count(generation + 1, EF_RUNTIME_IDENTITY_C_HOST, &count) == EF_RUNTIME_IDENTITY_C_UNSUPPORTED_GENERATION);
    EF_CHECK(count == 97);
    EF_CHECK(ef_runtime_identity_c_v1_word_count(generation, 0, &count) == EF_RUNTIME_IDENTITY_C_UNSUPPORTED_KIND);
    EF_CHECK(count == 97);
    EF_CHECK(ef_runtime_identity_c_v1_word_count(generation, EF_RUNTIME_IDENTITY_C_HOST, NULL) == EF_RUNTIME_IDENTITY_C_INVALID_ARGUMENT);
    EF_CHECK(ef_runtime_identity_c_v1_well_formed(generation, EF_RUNTIME_IDENTITY_C_HOST, NULL, 4, &outcome) == EF_RUNTIME_IDENTITY_C_INVALID_ARGUMENT);
    EF_CHECK(ef_runtime_identity_c_v1_well_formed(generation, EF_RUNTIME_IDENTITY_C_HOST, words, 4, NULL) == EF_RUNTIME_IDENTITY_C_INVALID_ARGUMENT);
    EF_CHECK(ef_runtime_identity_c_v1_equal(generation, EF_RUNTIME_IDENTITY_C_HOST, words, 4, NULL, 4, &outcome) == EF_RUNTIME_IDENTITY_C_INVALID_ARGUMENT);
    EF_CHECK(outcome == 97);
    /* Generation and kind checks in all calls, with no pointer dereference. */
    EF_CHECK(ef_runtime_identity_c_v1_well_formed(0, 0, NULL, 0, NULL) == EF_RUNTIME_IDENTITY_C_UNSUPPORTED_GENERATION);
    EF_CHECK(ef_runtime_identity_c_v1_equal(generation, 0, NULL, 0, NULL, 0, NULL) == EF_RUNTIME_IDENTITY_C_UNSUPPORTED_KIND);
    return 0;
}
