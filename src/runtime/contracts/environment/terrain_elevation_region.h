#pragma once

#include "runtime/contracts/state_source_reference.h"

#include <cmath>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>

class IEnvironmentModel;

namespace runtime::environment {

// Half-open logical source-cell coverage, not storage offsets or a write shard.
struct TerrainCellBounds {
    int first_column, first_row, end_column, end_row;
    bool operator==(const TerrainCellBounds &) const = default;

    [[nodiscard]] bool nonempty() const noexcept {
        return first_column >= 0 && first_row >= 0 && end_column > first_column &&
               end_row > first_row;
    }
    [[nodiscard]] bool contains(TerrainCellBounds child) const noexcept {
        return nonempty() && child.nonempty() && first_column <= child.first_column &&
               first_row <= child.first_row && end_column >= child.end_column &&
               end_row >= child.end_row;
    }
};

struct TerrainRegionSemantics {
    std::string horizontal_frame;
    std::string vertical_datum;
    double origin_x_m, origin_y_m, step_x_m, step_y_m;
    int columns, rows;
    std::string elevation_source, tile_id;
    // Empty on unpinned provider data. Never inferred from grid geometry.
    std::string descriptor_sha256;
    bool operator==(const TerrainRegionSemantics &) const = default;
};

enum class TerrainRegionRelation {
    Incompatible,
    SameCoverage,
    StrictRefinement, // this is a proper subset of other
    Contains,
    Overlap,
    Disjoint
};

// Immutable, lossy range view of one actual measured elevation publication.
// Min/max are metres in semantics().vertical_datum, not reconstructed cells or
// a new physical surface. No read/decision/write/commit grant is carried here.
class TerrainElevationRegion {
  public:
    [[nodiscard]] const state::StateSourceReference &source() const noexcept { return source_; }
    // An enclosing owner adds its own lifetime without teaching the provider
    // about the orchestration type. Only that live owner can check the result.
    [[nodiscard]] TerrainElevationRegion within_scope(std::uint64_t world_index,
                                                      std::weak_ptr<const void> scope_epoch) const {
        if (world_index_ || scope_epoch.expired())
            throw std::invalid_argument("terrain region needs a fresh enclosing scope");
        auto scoped = *this;
        scoped.source_ = source_.within_scope(std::move(scope_epoch));
        scoped.world_index_ = world_index;
        return scoped;
    }
    [[nodiscard]] std::optional<std::uint64_t> world_index() const noexcept { return world_index_; }
    [[nodiscard]] TerrainCellBounds bounds() const noexcept { return bounds_; }
    [[nodiscard]] const TerrainRegionSemantics &semantics() const noexcept { return semantics_; }
    [[nodiscard]] double minimum_m() const noexcept { return minimum_m_; }
    [[nodiscard]] double maximum_m() const noexcept { return maximum_m_; }

    [[nodiscard]] bool same_logical_region(const TerrainElevationRegion &other) const noexcept {
        return world_index_ == other.world_index_ && source_.same_logical_revision(other.source_) &&
               bounds_ == other.bounds_ && semantics_ == other.semantics_ &&
               minimum_m_ == other.minimum_m_ && maximum_m_ == other.maximum_m_;
    }

    // Detached geometry comparison only; the provider still checks currentness.
    // An overlap can have several containing regions; it is not a ChildOf edge
    // or build dependency. Proper refinement strictly decreases coverage.
    [[nodiscard]] TerrainRegionRelation
    relation_to(const TerrainElevationRegion &other) const noexcept {
        if (world_index_ != other.world_index_ || !source_.same_current_source(other.source_) ||
            semantics_ != other.semantics_)
            return TerrainRegionRelation::Incompatible;
        if (bounds_ == other.bounds_) return TerrainRegionRelation::SameCoverage;
        if (other.bounds_.contains(bounds_)) return TerrainRegionRelation::StrictRefinement;
        if (bounds_.contains(other.bounds_)) return TerrainRegionRelation::Contains;
        if (bounds_.end_column <= other.bounds_.first_column ||
            other.bounds_.end_column <= bounds_.first_column ||
            bounds_.end_row <= other.bounds_.first_row ||
            other.bounds_.end_row <= bounds_.first_row)
            return TerrainRegionRelation::Disjoint;
        return TerrainRegionRelation::Overlap;
    }

    // Same sufficient condition as the original LOS index consumer, using its
    // actual rounded ray extrema. A false result requires original-cell tests;
    // it is not a visibility failure or a reconstruction of the field.
    [[nodiscard]] bool proves_no_sample_above(double lowest_ray_m) const noexcept {
        return std::isfinite(lowest_ray_m) && maximum_m_ <= lowest_ray_m;
    }

  private:
    friend class ::IEnvironmentModel;
    TerrainElevationRegion(state::StateSourceReference source, TerrainCellBounds bounds,
                           TerrainRegionSemantics semantics, double minimum_m, double maximum_m)
        : source_(std::move(source)), bounds_(bounds), semantics_(std::move(semantics)),
          minimum_m_(minimum_m), maximum_m_(maximum_m) {}

    state::StateSourceReference source_;
    TerrainCellBounds bounds_;
    TerrainRegionSemantics semantics_;
    double minimum_m_, maximum_m_;
    std::optional<std::uint64_t> world_index_;
};

} // namespace runtime::environment
