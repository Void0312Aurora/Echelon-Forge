#include "echelon_forge/kernel/graph.h"

#include "echelon_forge/kernel/text.h"

#include <cstddef>
#include <map>
#include <set>
#include <utility>

namespace echelon_forge::kernel {
namespace {

struct EdgeLess {
    bool operator()(const std::pair<std::string, std::string> &lhs,
                    const std::pair<std::string, std::string> &rhs) const noexcept {
        if (lhs.first != rhs.first) {
            return Utf8Less{}(lhs.first, rhs.first);
        }
        return Utf8Less{}(lhs.second, rhs.second);
    }
};

} // namespace

DagReport order_dependencies(std::span<const std::string> nodes,
                             std::span<const DependencyEdge> edges) {
    DagReport result;
    std::map<std::string, std::set<std::string, Utf8Less>, Utf8Less> successors;
    std::map<std::string, std::size_t, Utf8Less> indegree;
    for (std::size_t ordinal = 0; ordinal < nodes.size(); ++ordinal) {
        const auto &node = nodes[ordinal];
        const std::string path = "$.nodes[" + std::to_string(ordinal) + "]";
        if (!valid_utf8_name(node)) {
            result.issues.push_back({"kernel.graph.invalid_node", path, node,
                                     "node must be nonempty UTF-8 without NUL"});
            continue;
        }
        if (!indegree.emplace(node, 0).second) {
            result.issues.push_back(
                {"kernel.graph.duplicate_node", path, node, "node is already declared"});
            continue;
        }
        successors.emplace(node, std::set<std::string, Utf8Less>{});
    }

    std::set<std::pair<std::string, std::string>, EdgeLess> seen_edges;
    for (std::size_t ordinal = 0; ordinal < edges.size(); ++ordinal) {
        const auto &edge = edges[ordinal];
        if (!seen_edges.emplace(edge.prerequisite, edge.dependent).second) {
            continue;
        }
        const auto source = successors.find(edge.prerequisite);
        const auto target = indegree.find(edge.dependent);
        const std::string path = "$.edges[" + std::to_string(ordinal) + "]";
        if (source == successors.end()) {
            result.issues.push_back({"kernel.graph.unknown_endpoint", path + ".prerequisite",
                                     edge.prerequisite, "prerequisite is not a declared node"});
        }
        if (target == indegree.end()) {
            result.issues.push_back({"kernel.graph.unknown_endpoint", path + ".dependent",
                                     edge.dependent, "dependent is not a declared node"});
        }
        if (source == successors.end() || target == indegree.end()) {
            continue;
        }
        source->second.emplace(edge.dependent);
        ++target->second;
    }

    // Extracted from Runtime's stable_topological_order: only the neutral
    // ingress diagnostics differ; ready-node and residual ordering are retained.
    std::set<std::string, Utf8Less> ready;
    for (const auto &[node, degree] : indegree) {
        if (degree == 0) {
            ready.emplace(node);
        }
    }
    while (!ready.empty()) {
        auto iterator = ready.begin();
        std::string node = *iterator;
        ready.erase(iterator);
        result.order.push_back(node);
        for (const auto &successor : successors.at(node)) {
            auto &degree = indegree.at(successor);
            --degree;
            if (degree == 0) {
                ready.emplace(successor);
            }
        }
    }
    for (const auto &[node, degree] : indegree) {
        if (degree > 0) {
            result.residual.push_back(node);
        }
    }
    if (!result.residual.empty()) {
        result.issues.push_back({"kernel.graph.cycle",
                                 "$.edges",
                                 {},
                                 "dependency cycle leaves positive-indegree residual nodes; "
                                 "the residual includes downstream blocked nodes"});
    }
    return result;
}

} // namespace echelon_forge::kernel
