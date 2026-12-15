#pragma once

#include "echelon_forge/kernel/result.h"

#include <span>
#include <string>
#include <vector>

namespace echelon_forge::kernel {

struct DependencyEdge {
    std::string prerequisite;
    std::string dependent;

    bool operator==(const DependencyEdge &) const = default;
};

struct DagReport {
    std::vector<std::string> order;
    // Sorted positive-indegree nodes, including downstream blocked nodes.
    // This is neither an SCC decomposition nor a minimal cycle witness.
    std::vector<std::string> residual;
    std::vector<Diagnostic> issues;

    [[nodiscard]] bool valid() const noexcept { return issues.empty(); }
};

// Kahn ordering with unsigned UTF-8 byte lexical ready-node selection.
// Duplicate nodes and unknown endpoints are issues; equal edges are deduplicated.
// On any issue, order is analysis only and must not be scheduled as a full order.
[[nodiscard]] DagReport order_dependencies(std::span<const std::string> nodes,
                                           std::span<const DependencyEdge> edges);

} // namespace echelon_forge::kernel
