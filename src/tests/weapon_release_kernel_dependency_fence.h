#pragma once

// Force-included only when compiling the real weapon-release service/factory
// for the test boundary target. An orchestration include, forward declaration,
// pointer/reference, or call through SimulationKernel must fail compilation.
// Other leaf types such as SimulationKernelRngStream remain available.
#define SimulationKernel                                                                           \
    static_assert(false, "weapon-release service must not depend on SimulationKernel")
