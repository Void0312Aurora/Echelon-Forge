#pragma once

#include <flecs.h>
#include <stdexcept>
#include <string>

namespace runtime::systems {

// One instance per registered stage. Only callback health is shared policy:
// inputs, candidate storage and the publication barrier stay with each system.
struct PublicationLatch {
    bool active = false;
    bool failed = false;
    std::string reason;

    void fail(const char *detail) noexcept {
        if (failed) return;
        failed = true;
        try {
            reason = detail;
        } catch (...) {
            reason.clear();
        }
    }

    // Only for stages registered with a PublicationLatch as their Flecs context.
    static PublicationLatch *find(const flecs::world &world, const char *stage) {
        const auto id = ecs_lookup(world.c_ptr(), stage);
        if (!id) return nullptr;
        const auto *system = ecs_system_get(world.c_ptr(), id);
        if (!system || !system->ctx)
            throw std::logic_error(std::string(stage) + " execution context is missing");
        return static_cast<PublicationLatch *>(system->ctx);
    }

    void require_quiescent(const char *owner) const {
        if (active) throw std::logic_error(std::string(owner) + " publication is active");
        if (failed)
            throw std::runtime_error(std::string(owner) + " execution failed: " +
                                     (reason.empty() ? "latched owner failure" : reason));
    }

    void require_resettable(const char *owner) const {
        if (active) throw std::runtime_error(std::string(owner) + " reset during publication");
    }

    // Only after all owners have passed preflight and episode reset succeeded.
    void commit_reset() noexcept {
        failed = false;
        reason.clear();
    }
};

} // namespace runtime::systems
