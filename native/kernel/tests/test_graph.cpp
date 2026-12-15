#include "echelon_forge/kernel/graph.h"
#include "echelon_forge/kernel/text.h"

#include <doctest/doctest.h>

#include <algorithm>
#include <array>
#include <cstddef>
#include <string>
#include <vector>

namespace {

namespace kernel = echelon_forge::kernel;
using kernel::DependencyEdge;

TEST_SUITE("kernel dependency graph") {

    TEST_CASE("empty and disconnected graphs have complete unsigned byte lexical orders") {
        const auto empty = kernel::order_dependencies({}, {});
        CHECK(empty.valid());
        CHECK(empty.order.empty());
        CHECK(empty.residual.empty());

        // The E000/10000 pair deliberately differs from UTF-16 code-unit order.
        const std::string e_acute = "\xc3\xa9";
        const std::string private_use = "\xee\x80\x80";
        const std::string supplementary = "\xf0\x90\x80\x80";
        std::vector<std::string> nodes{supplementary, "z", private_use, "A", e_acute};
        const std::vector<std::string> expected{"A", "z", e_acute, private_use, supplementary};
        auto report = kernel::order_dependencies(nodes, {});
        REQUIRE(report.valid());
        CHECK(report.order == expected);
        CHECK(report.residual.empty());
        std::reverse(nodes.begin(), nodes.end());
        report = kernel::order_dependencies(nodes, {});
        REQUIRE(report.valid());
        CHECK(report.order == expected);
        CHECK(kernel::Utf8Less{}("z", e_acute));
        CHECK_FALSE(kernel::Utf8Less{}(e_acute, "z"));
        CHECK_FALSE(kernel::Utf8Less{}(e_acute, e_acute));
    }

    TEST_CASE("newly ready nodes participate immediately and duplicate edges are inert") {
        std::vector<std::string> nodes{"z", "b", "a", "c"};
        std::vector<DependencyEdge> edges{{"a", "b"}, {"b", "c"}, {"a", "b"}, {"b", "c"}};
        const std::vector<std::string> expected{"a", "b", "c", "z"};
        auto report = kernel::order_dependencies(nodes, edges);
        REQUIRE(report.valid());
        CHECK(report.order == expected);
        CHECK(report.residual.empty());
        std::reverse(nodes.begin(), nodes.end());
        std::reverse(edges.begin(), edges.end());
        report = kernel::order_dependencies(nodes, edges);
        REQUIRE(report.valid());
        CHECK(report.order == expected);
    }

    TEST_CASE("tiny graphs agree with exhaustive independent permutation constraints") {
        // This oracle enumerates candidate total orders and checks edge
        // inequalities. It does not reproduce indegrees, a ready set, or Kahn.
        const std::array<DependencyEdge, 6> possible{
            DependencyEdge{"a", "b"}, DependencyEdge{"a", "c"}, DependencyEdge{"b", "a"},
            DependencyEdge{"b", "c"}, DependencyEdge{"c", "a"}, DependencyEdge{"c", "b"}};
        for (unsigned int mask = 0; mask < (1U << possible.size()); ++mask) {
            CAPTURE(mask);
            std::vector<DependencyEdge> edges;
            for (std::size_t bit = 0; bit < possible.size(); ++bit) {
                if ((mask & (1U << bit)) != 0) {
                    edges.push_back(possible[bit]);
                }
            }
            std::vector<std::string> candidate{"a", "b", "c"};
            std::vector<std::string> expected;
            do {
                const bool satisfies =
                    std::all_of(edges.begin(), edges.end(), [&](const auto &edge) {
                        return std::find(candidate.begin(), candidate.end(), edge.prerequisite) <
                               std::find(candidate.begin(), candidate.end(), edge.dependent);
                    });
                if (satisfies) {
                    expected = candidate; // First feasible lexical permutation.
                    break;
                }
            } while (std::next_permutation(candidate.begin(), candidate.end()));

            std::vector<std::string> nodes{"c", "a", "b"};
            const auto report = kernel::order_dependencies(nodes, edges);
            CHECK(report.valid() == !expected.empty());
            if (!expected.empty()) {
                CHECK(report.order == expected);
                CHECK(report.residual.empty());
            } else {
                CHECK_FALSE(report.residual.empty());
                REQUIRE(report.issues.size() == 1);
                CHECK(report.issues[0].code == "kernel.graph.cycle");
            }

            std::reverse(nodes.begin(), nodes.end());
            std::reverse(edges.begin(), edges.end());
            if (!edges.empty()) {
                edges.push_back(edges.front());
            }
            const auto reordered = kernel::order_dependencies(nodes, edges);
            CHECK(reordered.valid() == report.valid());
            CHECK(reordered.order == report.order);
            CHECK(reordered.residual == report.residual);
        }
    }

    TEST_CASE("duplicate nodes are rejected instead of silently becoming a set") {
        const std::vector<std::string> nodes{"b", "a", "b", "a"};
        const auto report = kernel::order_dependencies(nodes, {});
        CHECK_FALSE(report.valid());
        REQUIRE(report.issues.size() == 2);
        CHECK(report.issues[0].code == "kernel.graph.duplicate_node");
        CHECK(report.issues[0].path == "$.nodes[2]");
        CHECK(report.issues[0].subject == "b");
        CHECK(report.issues[1].path == "$.nodes[3]");
        CHECK(report.issues[1].subject == "a");
        CHECK(report.order == std::vector<std::string>{"a", "b"});
        CHECK(report.residual.empty());
    }

    TEST_CASE("unknown endpoints retain source edge paths and are never inserted as nodes") {
        const std::vector<std::string> nodes{"b", "a"};
        const std::vector<DependencyEdge> edges{{"missing", "a"},
                                                {"a", "unknown"},
                                                {"missing", "unknown"},
                                                {"missing", "a"},
                                                {"a", "b"}};
        const auto report = kernel::order_dependencies(nodes, edges);
        CHECK_FALSE(report.valid());
        REQUIRE(report.issues.size() == 4);
        CHECK(report.issues[0].code == "kernel.graph.unknown_endpoint");
        CHECK(report.issues[0].path == "$.edges[0].prerequisite");
        CHECK(report.issues[0].subject == "missing");
        CHECK(report.issues[1].path == "$.edges[1].dependent");
        CHECK(report.issues[1].subject == "unknown");
        CHECK(report.issues[2].path == "$.edges[2].prerequisite");
        CHECK(report.issues[3].path == "$.edges[2].dependent");
        CHECK(report.order == std::vector<std::string>{"a", "b"});
        CHECK(report.residual.empty());
    }

    TEST_CASE("self edges are cycles with downstream residuals rather than a full order") {
        const std::vector<std::string> nodes{"tail", "self", "free"};
        const std::vector<DependencyEdge> edges{
            {"self", "self"}, {"self", "tail"}, {"self", "self"}};
        const auto report = kernel::order_dependencies(nodes, edges);
        CHECK_FALSE(report.valid());
        CHECK(report.order == std::vector<std::string>{"free"});
        CHECK(report.residual == std::vector<std::string>{"self", "tail"});
        REQUIRE(report.issues.size() == 1);
        CHECK(report.issues[0].code == "kernel.graph.cycle");
    }

    TEST_CASE("cycle residual includes blocked downstream nodes but excludes ordered ancestors") {
        const std::vector<std::string> nodes{"tail", "b", "root", "a", "independent"};
        const std::vector<DependencyEdge> edges{
            {"root", "a"}, {"a", "b"}, {"b", "a"}, {"b", "tail"}};
        const auto report = kernel::order_dependencies(nodes, edges);
        CHECK_FALSE(report.valid());
        CHECK(report.order == std::vector<std::string>{"independent", "root"});
        CHECK(report.residual == std::vector<std::string>{"a", "b", "tail"});
        REQUIRE(report.issues.size() == 1);
        CHECK(report.issues[0].code == "kernel.graph.cycle");
        CHECK(report.issues[0].detail.find("downstream") != std::string::npos);
    }

    TEST_CASE("typed graph ingress rejects empty NUL malformed and non-scalar UTF8 names") {
        const std::vector<std::string> bad_names{
            "", std::string("a\0b", 3), "\x80", "\xc0\xaf", "\xed\xa0\x80", "\xf4\x90\x80\x80"};
        for (const auto &name : bad_names) {
            CAPTURE(name);
            const std::array nodes{std::string("valid"), name};
            const auto report = kernel::order_dependencies(nodes, {});
            CHECK_FALSE(report.valid());
            REQUIRE(report.issues.size() == 1);
            CHECK(report.issues[0].code == "kernel.graph.invalid_node");
            CHECK(report.issues[0].path == "$.nodes[1]");
            CHECK(report.order == std::vector<std::string>{"valid"});
        }
    }
}

} // namespace
