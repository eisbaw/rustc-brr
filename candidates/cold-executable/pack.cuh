#pragma once
#include "../source-scan/scan.cuh"

namespace cold {
// A single CTA assigns dense scratch offsets after SSA. The checked
// per-function bound and <=2048 descriptors keep the scan in 32 bits.
// The original MIR body, block map and type indices remain unchanged.
__global__ void pack_offsets(U *input, U slots, U budget, hir::Status *error) {
    if (__syncthreads_or(*error != ~0ull)) return;
    U n = reinterpret_cast<const Header *>(input)->items;
    if (!n || n > slots) {
        if (!threadIdx.x) source::reject(error, 0, 0, hir::Limit);
        return;
    }
    auto *items = reinterpret_cast<Item *>(input + 6);
    U width = (n + source::Threads - 1) / source::Threads;
    U first = threadIdx.x * width, stop = min(first + width, n);
    U count = 0;
    bool invalid = false;
    for (U i = first; i < stop; ++i) {
        const auto &f = items[i];
        if (f.kind != 1 || !f.nblocks || f.nblocks > f.count ||
            f.count > hir::capacity(source::Nodes, 1)) {
            source::reject(error, i, 0, hir::Limit);
            invalid = true;
            break;
        }
        count += f.count;
    }
    if (__syncthreads_or(invalid)) return;
    U total, offset = source_scan::prefix(count, total);
    if (total > budget) {
        // Report the first function that did not fit. No offsets are
        // changed on error, and the next kernels see a rejected image.
        for (U i = first; i < stop; ++i) {
            offset += items[i].count;
            if (offset > budget) {
                source::reject(error, i, 0, hir::Limit);
                break;
            }
        }
        return;
    }
    for (U i = first; i < stop; ++i) {
        items[i].first = offset;
        offset += items[i].count;
    }
}
} // namespace cold
