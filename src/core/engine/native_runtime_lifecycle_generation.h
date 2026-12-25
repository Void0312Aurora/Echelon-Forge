#pragma once

#include <atomic>
#include <cstdint>

namespace native_runtime_lifecycle {

// Engine-private counter; all maintained hosts still use the single instance
// behind next_native_runtime_lifecycle_generation().
class GenerationCounter {
  public:
    [[nodiscard]] std::uint64_t next();

  private:
    friend struct GenerationCounterTestAccess;

    // Claim from a previously observed value, refreshing it after a failed
    // CAS. A local counter can exercise this path without mutating the host's
    // process-wide generation sequence.
    [[nodiscard]] std::uint64_t claim(std::uint64_t observed);
    std::atomic<std::uint64_t> next_{1};
};

} // namespace native_runtime_lifecycle
