#pragma once

// The first five bits of the device policy are independent experiments.
// Absence of the policy preserves historical code and counter layouts.
namespace ssa {
enum Group : unsigned { Calls = 1, Scalars = 2, Loops = 4, Registers = 8, Schedule = 16 };
struct Counts {
    unsigned inlined, promoted, propagated, erased, threaded, reduced, fallthrough;
    unsigned reordered, direct, spills, frame, largest;
};
} // namespace ssa
