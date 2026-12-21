#pragma once

// One binding per item. Rebuild on every upload, including warm trials.
// The owner check in Image preserves indexed lookup of other functions.
__global__ void fixup(Unit *units) {
    auto &u = units[blockIdx.y];
    U id = blockIdx.x * blockDim.x + threadIdx.x;
    if (id >= u.image.h().items) return;
    auto &f = u.image.item(id);
    u.table[id] = f.kind == 1
        ? FunctionPointers{&f, reinterpret_cast<Ins *>(u.input + f.body),
                           u.input + f.blocks, u.input + f.types}
        : FunctionPointers{};
}
