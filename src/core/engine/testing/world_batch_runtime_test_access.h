#pragma once

#include "core/engine/world_batch_runtime.h"

#include <functional>
#include <thread>
#include <utility>

namespace runtime::engine::detail::world_batch_test_seam {
void set_worker_thread_factory(std::function<std::jthread(std::function<void()>)> factory);
void set_mutation_hook(std::function<void()> hook);
} // namespace runtime::engine::detail::world_batch_test_seam

// Deterministic fault injection for native qualification tests only. Kept out
// of the production WorldBatchRuntime class definition (#429); absent from
// facade/binding APIs and must be changed only while the batch is idle.
class WorldBatchRuntimeTestAccess {
  public:
    static void
    set_worker_thread_factory(WorldBatchRuntime &runtime,
                              std::function<std::jthread(std::function<void()>)> factory) {
        (void)runtime;
        runtime::engine::detail::world_batch_test_seam::set_worker_thread_factory(
            std::move(factory));
    }

    static void set_mutation_hook(WorldBatchRuntime &runtime, std::function<void()> hook) {
        (void)runtime;
        runtime::engine::detail::world_batch_test_seam::set_mutation_hook(std::move(hook));
    }
};
