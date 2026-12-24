#pragma once

/* Opt-in C11/FFI candidate for the existing detached v1 identity values.
 * No owner handles, allocation, wire/storage representation or authority.
 * Build and consume the exact matching standalone package. This is not a
 * stable cross-release ABI guarantee. */
#include <stddef.h>
#include <stdint.h>

#if defined(_WIN32)
#  if defined(EF_RUNTIME_IDENTITY_C_BUILD)
#    define EF_RUNTIME_IDENTITY_C_API __declspec(dllexport)
#  else
#    define EF_RUNTIME_IDENTITY_C_API __declspec(dllimport)
#  endif
#elif defined(__GNUC__) || defined(__clang__)
#  define EF_RUNTIME_IDENTITY_C_API __attribute__((visibility("default")))
#else
#  define EF_RUNTIME_IDENTITY_C_API
#endif

#ifdef __cplusplus
extern "C" {
#endif

/* Fixed-width call parameters; these named constants are not C enum types
 * carried over an ABI. Generation identifies this candidate C call contract. */
#define EF_RUNTIME_IDENTITY_C_GENERATION_V1 UINT32_C(1)
#define EF_RUNTIME_IDENTITY_C_OK UINT32_C(0)
#define EF_RUNTIME_IDENTITY_C_UNSUPPORTED_GENERATION UINT32_C(1)
#define EF_RUNTIME_IDENTITY_C_UNSUPPORTED_KIND UINT32_C(2)
#define EF_RUNTIME_IDENTITY_C_INVALID_ARGUMENT UINT32_C(3)
#define EF_RUNTIME_IDENTITY_C_WRONG_WORD_COUNT UINT32_C(4)

#define EF_RUNTIME_IDENTITY_C_IDENTITY128 UINT32_C(1)
#define EF_RUNTIME_IDENTITY_C_HOST UINT32_C(2)
#define EF_RUNTIME_IDENTITY_C_INCARNATION UINT32_C(3)
#define EF_RUNTIME_IDENTITY_C_WORLD UINT32_C(4)
#define EF_RUNTIME_IDENTITY_C_ENTITY UINT32_C(5)
#define EF_RUNTIME_IDENTITY_C_EPISODE UINT32_C(6)
#define EF_RUNTIME_IDENTITY_C_REQUEST UINT32_C(7)
#define EF_RUNTIME_IDENTITY_C_RESULT UINT32_C(8)

/* Field order: recursively expand the canonical generated identity fields in
 * declaration order, depth first. A caller provides native uint64_t VALUES,
 * never a byte buffer, C++ memory layout, or serialization of this array.
 * identity128: high, low
 * host: host_id, boot_id (both identity128)
 * incarnation: host, incarnation_epoch
 * world: incarnation, world_slot, world_generation
 * entity: world, entity_id, entity_generation
 * episode: world, episode_id (identity128), episode_generation
 * request: episode, request_sequence
 * result: request
 *
 * All functions are synchronous and allocate/retain nothing. Non-null input
 * arrays must be readable for the supplied correct length and non-null output
 * pointers writable for one value. The caller owns memory and synchronization.
 * On non-OK status the output is not modified. OK + 0 from well_formed is a
 * structurally malformed value, not an error in calling the API. Neither
 * well_formed nor equal establishes freshness, owner admission or permission.
 * Equal is value equality, including malformed values. */
EF_RUNTIME_IDENTITY_C_API uint32_t ef_runtime_identity_c_v1_contract_generation(void);
EF_RUNTIME_IDENTITY_C_API uint32_t ef_runtime_identity_c_v1_word_count(
    uint32_t generation, uint32_t kind, size_t *count_out);
EF_RUNTIME_IDENTITY_C_API uint32_t ef_runtime_identity_c_v1_well_formed(
    uint32_t generation, uint32_t kind, const uint64_t *words,
    size_t count, uint32_t *well_formed_out);
EF_RUNTIME_IDENTITY_C_API uint32_t ef_runtime_identity_c_v1_equal(
    uint32_t generation, uint32_t kind, const uint64_t *left, size_t left_count,
    const uint64_t *right, size_t right_count, uint32_t *equal_out);

#ifdef __cplusplus
} /* extern "C" */
#endif

#undef EF_RUNTIME_IDENTITY_C_API
