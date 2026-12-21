#pragma once
// Each edge is a direct pointer into the current batch's result arena.
// Keep the original packed form for input transfers and fix up after upload.
__global__ void fix_edges(Result **resolved, Result *out, const U *ids, U n) {
    U i = blockDim.x * blockIdx.x + threadIdx.x;
    if (i < n) resolved[i] = out + ids[i];
}
struct Pointers : Indexed {
    static constexpr auto name = "pointers";
    Result **resolved = nullptr;
    using Indexed::Indexed;
    void fix(Result *out, U n) {
        fix_edges<<<(n + 127) / 128, 128>>>(resolved, out, edges, n);
        CUDA(cudaGetLastError());
    }
    __device__ Result *child(U, Row r, U j, Result *) const {
        return resolved[r.start + j];
    }
};
