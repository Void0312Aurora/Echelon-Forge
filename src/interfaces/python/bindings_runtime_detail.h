#pragma once

#include "interfaces/python/binding_utils.h"

// Per-domain slices of bind_runtime().
//
// bindings_runtime.cpp calls these in the order declared below.  That order is
// the module's nanobind type-registration order: a signature registered later
// resolves against the types registered before it, so the sequence is part of
// the Python-facing contract and must not be reordered.
void bind_runtime_runtime(nb::module_ &m);
void bind_runtime_fidelity(nb::module_ &m);
void bind_runtime_platform(nb::module_ &m);
void bind_runtime_engagement(nb::module_ &m);
void bind_runtime_kill_chain(nb::module_ &m);
void bind_runtime_policy(nb::module_ &m);
void bind_runtime_batch_setup(nb::module_ &m);
void bind_runtime_experiment(nb::module_ &m);
void bind_runtime_batch_request(nb::module_ &m);
void bind_runtime_learning(nb::module_ &m);
void bind_runtime_batch_packet(nb::module_ &m);
void bind_runtime_tasking(nb::module_ &m);
void bind_runtime_window(nb::module_ &m);
void bind_runtime_platform_world(nb::module_ &m);
void bind_runtime_tasking_world(nb::module_ &m);
void bind_runtime_engine(nb::module_ &m);
void bind_runtime_facade(nb::module_ &m);
// Production package registration omits raw engine and GPU bindings.
void bind_runtime_facade_only(nb::module_ &m);

// Shared ordered registration spine. The production facade-only module and
// the diagnostic module must use the same DTO sequence; only the raw engine
// registration is mode-specific and remains in its historical position.
template <bool IncludeRawEngine> inline void bind_runtime_shared_order(nb::module_ &m) {
    bind_runtime_runtime(m);
    bind_runtime_fidelity(m);
    bind_runtime_platform(m);
    bind_runtime_engagement(m);
    bind_runtime_kill_chain(m);
    bind_runtime_policy(m);
    bind_runtime_batch_setup(m);
    bind_runtime_experiment(m);
    bind_runtime_batch_request(m);
    bind_runtime_learning(m);
    bind_runtime_batch_packet(m);
    bind_runtime_tasking(m);
    bind_runtime_window(m);
    bind_runtime_platform_world(m);
    bind_runtime_tasking_world(m);
    if constexpr (IncludeRawEngine) {
        bind_runtime_engine(m);
    }
    bind_runtime_facade(m);
}

// bind_runtime_engagement() sub-slices.
//
// bindings_runtime_engagement.cpp calls these in the order declared below,
// which is the order the single pre-split bind_runtime_engagement() used.
// Same registration-order contract as above: it must not be reordered.
void bind_runtime_engagement_events(nb::module_ &m);
void bind_runtime_engagement_damage(nb::module_ &m);
void bind_runtime_engagement_track_launch(nb::module_ &m);
void bind_runtime_engagement_munition(nb::module_ &m);
