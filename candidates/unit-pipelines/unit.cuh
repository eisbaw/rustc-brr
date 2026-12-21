#pragma once
// Fixed GPU7 MIR, independent mutable storage. Only binding and scheduling vary.
#define GPU7_LAYOUT_SCREEN
#include "../whole-backend/object.hpp"
#include "../whole-memory/select.hpp"
#include "../whole-lexer/compile.hpp"
#include "../device-ssa/optimize.hpp"
#include <cuda_runtime.h>
#include <fstream>
#include <random>
#include <memory>
#include <string>

#define CUDA(expr) do { auto err = (expr); if (err != cudaSuccess) \
    { fprintf(stderr, "CUDA %s: %s\n", #expr, cudaGetErrorString(err)); _Exit(1); } } while (0)
#include "../whole-batch/arena.hpp"

struct SpanTime { Wide begin, end; };
struct Unit {
    Image image;
    U *input;
    MemoryFragment *code;
    SectionPiece *pieces;
    Counts *counts;
    Object *output;
    size_t capacity;
    unsigned char *mapped;
    FunctionPointers *table;
    SpanTime *trace;
};
#include "../unit-pointers/fixup.cuh"
#include "../unit-grids/stages.cuh"
#include "../unit-pipelines/queue.cuh"
