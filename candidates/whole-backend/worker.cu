#include "object.hpp"
#include <cuda_runtime.h>

#define CUDA(expr)                                                                                 \
    do {                                                                                           \
        cudaError_t status = (expr);                                                               \
        if (status != cudaSuccess)                                                                 \
            fail(cudaGetErrorString(status));                                                      \
    } while (0)
template <class T> T *device(size_t count) {
    T *p = nullptr;
    CUDA(cudaMalloc(&p, count * sizeof(T)));
    return p;
}
// Final publication only. The output size stays on device until the ELF is complete.
// On GB10 these mapped host pages support direct coalesced writes.
__global__ void publish(const Object *obj, unsigned char *dest) {
    auto src = reinterpret_cast<const unsigned char *>(obj);
    for (U i = blockDim.x * blockIdx.x + threadIdx.x; i < obj->size + 8;
         i += gridDim.x * blockDim.x)
        dest[i] = src[i];
}
#ifndef WHOLE_VERSION
#error "Use build.sh so the worker is tied to the native source digest"
#endif
int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "--version")) {
        puts(WHOLE_VERSION);
        return 0;
    }
    if (argc != 1)
        fail("expected no arguments");
    Header h;
    if (fread(&h, sizeof(h), 1, stdin) != 1 || h.words < 6 || h.words > 16 * 1024 * 1024)
        fail("invalid request size");
    std::vector<U> words(h.words);
    memcpy(words.data(), &h, sizeof(h));
    if (fread(words.data() + 6, 4, h.words - 6, stdin) != h.words - 6 || fgetc(stdin) != EOF ||
        ferror(stdin))
        fail("framing");
    size_t bytes = words.size() * 4;
    size_t capacity = validate({words.data()}, words.size());
    auto *input = device<U>(h.words);
    auto *pieces = device<SectionPiece>(h.items);
    auto *code = device<Fragment>(h.ops);
    auto *output = reinterpret_cast<Object *>(device<unsigned char>(capacity));
    unsigned char *reply = nullptr, *mapped = nullptr;
    CUDA(cudaHostAlloc(&reply, capacity, cudaHostAllocMapped));
    CUDA(cudaHostGetDevicePointer(&mapped, reply, 0));
    cudaEvent_t ev[6];
    for (auto &e : ev)
        CUDA(cudaEventCreate(&e));
    CUDA(cudaMemset(output, 0, capacity));
    CUDA(cudaEventRecord(ev[0]));
    CUDA(cudaMemcpy(input, words.data(), bytes, cudaMemcpyHostToDevice));
    CUDA(cudaEventRecord(ev[1]));
    lower<<<h.items, 128>>>({input}, code, pieces);
    CUDA(cudaGetLastError());
    CUDA(cudaEventRecord(ev[2]));
    plan<<<1, 1>>>({input}, pieces, output);
    CUDA(cudaGetLastError());
    CUDA(cudaEventRecord(ev[3]));
    write_object<<<h.items, 128>>>({input}, pieces, code, output);
    CUDA(cudaGetLastError());
    CUDA(cudaEventRecord(ev[4]));
    publish<<<min(h.ops, 1024u), 256>>>(output, mapped);
    CUDA(cudaGetLastError());
    CUDA(cudaEventRecord(ev[5]));
    CUDA(cudaEventSynchronize(ev[5]));
    float ms[5];
    for (int i = 0; i < 5; i++)
        CUDA(cudaEventElapsedTime(&ms[i], ev[i], ev[i + 1]));
    for (auto &e : ev)
        CUDA(cudaEventDestroy(e));
    CUDA(cudaFree(input));
    CUDA(cudaFree(code));
    CUDA(cudaFree(pieces));
    CUDA(cudaFree(output));
    const auto *obj = reinterpret_cast<const Object *>(reply);
    if (!obj->size || obj->size > capacity - 8)
        fail("object capacity");
    Wide receipt[] = {digest(words.data(), bytes), digest(&obj->header, obj->size)};
    fprintf(stderr,
            "GPU whole cgus=%u items=%u ops=%u grid=%u threads=128 upload=%zu reserved=%zu "
            "readback=%u elf=%u times_ms=%.6f,%.6f,%.6f,%.6f,%.6f\n",
            h.cgus, h.items, h.ops, h.items, bytes, capacity, obj->size + 8, obj->size, ms[0],
            ms[1], ms[2], ms[3], ms[4]);
    if (fwrite(&obj->header, 1, obj->size, stdout) != obj->size ||
        fwrite(receipt, sizeof(receipt), 1, stdout) != 1 || fflush(stdout))
        fail("output failed");
    CUDA(cudaFreeHost(reply));
}
