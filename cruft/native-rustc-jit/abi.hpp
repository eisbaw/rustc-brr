#pragma once
#include "../resident-rustc/vfs.hpp"
#include <cstddef>

// Each continuation has a region number > 0 and a local branch-table index.
// Returns encode end (0), trap (1..4095), tail branch (token), or call
// (continuation in high word, function index in low word).
constexpr U Region = 2048, Stride = 4096, Capacity = 1<<20, Depth = 65536;
struct Entry { U token, type, host; };
struct Element { U function, type; };
struct Resume { U token, base; };
struct State {
    Vfs io;
    L *globals, *stack;
    Resume *frames;
    const Entry *entries;
    const Element *table;
    U depth, offset, token, calls, high;
    U base,transfers;
};
struct Layout { U start, functions, table, globals, pages, limit; };
static_assert(sizeof(L)==8 && sizeof(Element)==8);
