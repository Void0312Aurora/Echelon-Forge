#pragma once

#include "runtime/contracts/environment/terrain_elevation_region.h"

#include <algorithm>
#include <array>
#include <cstddef>
#include <limits>
#include <optional>
#include <stdexcept>
#include <vector>

namespace environment {

// Disposable exact range index of one admitted raster's logical cells. Bounds
// are half-open column/row coordinates, independent of physical storage order.
// Children partition their parent without overlap or omission. Min/max are
// lossy summaries, never reconstructed elevation or independently owned State.
// Only the Environment owner pairs this index with its original cell accessor.
class ElevationPartitionIndex {
  public:
    using Bounds = runtime::environment::TerrainCellBounds;

    static constexpr std::size_t kNoChild = std::numeric_limits<std::size_t>::max();
    struct Node {
        Bounds bounds;
        double minimum_m, maximum_m;
        std::array<std::size_t, 2> children{kNoChild, kNoChild};

        [[nodiscard]] bool leaf() const noexcept { return children[0] == kNoChild; }
    };

    template <class CellAt> ElevationPartitionIndex(int columns, int rows, const CellAt &at) {
        if (columns <= 0 || rows <= 0)
            throw std::invalid_argument("elevation index requires nonempty admitted cells");
        build({0, 0, columns, rows}, at);
    }

    [[nodiscard]] const std::vector<Node> &nodes() const noexcept { return nodes_; }

    // Exact extrema over the requested cell rectangle. Partly covered leaves
    // consult authoritative cells; full nodes use their conservative summaries.
    // No clamping, extrapolation, resampling or implicit coverage extension.
    template <class CellAt>
    [[nodiscard]] std::optional<std::array<double, 2>> range(Bounds bounds,
                                                             const CellAt &at) const {
        const auto &root = nodes_.front().bounds;
        if (bounds.first_column < 0 || bounds.first_row < 0 ||
            bounds.end_column > root.end_column || bounds.end_row > root.end_row ||
            bounds.end_column <= bounds.first_column || bounds.end_row <= bounds.first_row)
            return std::nullopt;
        return range_in(0, bounds, at);
    }

  private:
    std::vector<Node> nodes_;

    template <class CellAt> std::size_t build(Bounds bounds, const CellAt &at) {
        const auto index = nodes_.size();
        nodes_.push_back({bounds, std::numeric_limits<double>::infinity(),
                          -std::numeric_limits<double>::infinity()});
        const int width = bounds.end_column - bounds.first_column;
        const int height = bounds.end_row - bounds.first_row;
        // Bounded leaves avoid a per-cell tree on the selected million-cell
        // raster. This threshold changes work only, not numerical resolution.
        if (width <= 16 && height <= 16) {
            for (int row = bounds.first_row; row < bounds.end_row; ++row) {
                for (int column = bounds.first_column; column < bounds.end_column; ++column) {
                    const double value = at(column, row);
                    nodes_[index].minimum_m = std::min(nodes_[index].minimum_m, value);
                    nodes_[index].maximum_m = std::max(nodes_[index].maximum_m, value);
                }
            }
        } else {
            auto first = bounds, second = bounds;
            if (width >= height) {
                first.end_column = second.first_column = bounds.first_column + width / 2;
            } else {
                first.end_row = second.first_row = bounds.first_row + height / 2;
            }
            const auto left = build(first, at);
            const auto right = build(second, at);
            nodes_[index].children = {left, right};
            nodes_[index].minimum_m = std::min(nodes_[left].minimum_m, nodes_[right].minimum_m);
            nodes_[index].maximum_m = std::max(nodes_[left].maximum_m, nodes_[right].maximum_m);
        }
        return index;
    }

    template <class CellAt>
    std::array<double, 2> range_in(std::size_t index, Bounds query, const CellAt &at) const {
        const auto &node = nodes_[index];
        const auto &b = node.bounds;
        const Bounds clipped{
            std::max(b.first_column, query.first_column), std::max(b.first_row, query.first_row),
            std::min(b.end_column, query.end_column), std::min(b.end_row, query.end_row)};
        if (clipped.first_column >= clipped.end_column || clipped.first_row >= clipped.end_row)
            return {std::numeric_limits<double>::infinity(),
                    -std::numeric_limits<double>::infinity()};
        if (clipped == b) return {node.minimum_m, node.maximum_m};
        if (!node.leaf()) {
            const auto first = range_in(node.children[0], clipped, at);
            const auto second = range_in(node.children[1], clipped, at);
            return {std::min(first[0], second[0]), std::max(first[1], second[1])};
        }
        std::array<double, 2> result{std::numeric_limits<double>::infinity(),
                                     -std::numeric_limits<double>::infinity()};
        for (int row = clipped.first_row; row < clipped.end_row; ++row) {
            for (int column = clipped.first_column; column < clipped.end_column; ++column) {
                const double value = at(column, row);
                result[0] = std::min(result[0], value);
                result[1] = std::max(result[1], value);
            }
        }
        return result;
    }
};

} // namespace environment
