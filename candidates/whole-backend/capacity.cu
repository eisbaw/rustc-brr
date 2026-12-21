// Exercise the exact fragment type used by GPU7 on independent CUDA lanes.
// The final lane must remain healthy after either counter goes over capacity.
#include "object.hpp"
#include "../whole-memory/select.hpp"
#include "../device-ssa/optimize.hpp"
#include <cuda_runtime.h>

struct Guarded {
    unsigned before;
    MemoryFragment fragment;
    unsigned after, overflow, projected;
    ssa::Counts stats;
};

__global__ void limits(Guarded *rows) {
    auto &row = rows[threadIdx.x];
    row.before = row.after = 0xdecafbad;
    auto &f = row.fragment;
    f.n = f.nr = 0;
    for (U i = 0; i < 192; ++i) f.emit(i + 1);
    for (U i = 0; i < 16; ++i) f.relocate(i, R_AARCH64_CALL26);
    if (threadIdx.x == 1) f.emit(0xbad);
    if (threadIdx.x == 2) f.relocate(0xbad, R_AARCH64_CALL26);
    row.overflow = f.overflowed();
}

// Distinguish a valid field promotion from exact, partial and escaped aliases.
__global__ void projections(Guarded *rows) {
    __shared__ ssa::Facts facts;
    U lane = threadIdx.x;
    U words[32]{Typed};
    Item item{};
    item.types = 6;
    item.locals = 5;
    auto fields = reinterpret_cast<Field *>(words + item.types + item.locals);
    fields[0] = {0, {1, 21, 0, 0, 8}};
    fields[1] = {lane == 1 ? 0u : lane == 2 ? 4u : 8u, {1, 42, 0, 0, 8}};
    Image x{words};
    x.stats = &rows[lane].stats;
    Ins aggregate{Aggregate, 0, 2};
    Arg field{8, lane + 1, 0, 0, 8};
    facts.defs[field.a] = 1;
    facts.uses[field.a] = 1;
    if (lane == 3) facts.use(field, true);
    facts.project(x, item, &aggregate, field);
    rows[lane].projected = field.tag;
}

static void checked(cudaError_t status, const char *what) {
    if (status != cudaSuccess) {
        fprintf(stderr, "%s: %s\n", what, cudaGetErrorString(status));
        exit(1);
    }
}

int main() {
    Guarded *device, host[4];
    checked(cudaMalloc(&device, sizeof(host)), "allocate test rows");
    checked(cudaMemset(device, 0, sizeof(host)), "clear test rows");
    limits<<<1, 4>>>(device);
    checked(cudaGetLastError(), "launch fragment test");
    projections<<<1, 4>>>(device);
    checked(cudaGetLastError(), "launch overlapping field test");
    checked(cudaMemcpy(host, device, sizeof(host), cudaMemcpyDeviceToHost), "read fragment counters");
    checked(cudaFree(device), "free test rows");
    for (U i = 0; i < 4; ++i) {
        auto &row = host[i];
        auto &f = row.fragment;
        if (row.before != 0xdecafbad || row.after != 0xdecafbad || f.n != 192 + (i == 1) ||
            row.overflow != (i == 1 || i == 2) || f.nr != 16 + (i == 2) ||
            f.words[191] != 192 || f.relocs[15].symbol != 16) {
            fprintf(stderr, "fragment lane %u corrupted: words=%u relocs=%u\n", i, f.n, f.nr);
            return 1;
        }
        if (row.projected != (i ? 8u : 1u) || row.stats.promoted != !i) {
            fprintf(stderr, "incorrect field promotion in lane %u\n", i);
            return 1;
        }
    }
    puts("PASS exact fit, word overflow, relocation overflow, healthy peer");
}
