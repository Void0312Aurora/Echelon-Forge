#pragma once

#ifndef EF_ENVIRONMENT_TESTING
#error "Environment test access requires the source-test target definition"
#endif

#include "models/environment/default_environment_resources.h"

namespace environment {

// Defined only in the test-enabled Environment translation unit. Calls the same
// private validate/candidate/commit as the fixed production fixture reader.
class DefaultEnvironmentTestAccess {
  public:
    static bool replace_raster(IEnvironmentModel &model, TerrainRasterData data);
};

} // namespace environment
