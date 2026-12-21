// QIN1 transport probe. Only the diagnostic status word leaves the device.
#include <cuda_runtime.h>
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <vector>

using u32 = uint32_t;
#define CUDA(call) do { cudaError_t e = (call); if (e != cudaSuccess) { \
    std::fprintf(stderr, "%s: %s\n", #call, cudaGetErrorString(e)); std::exit(1); } } while (0)

__global__ void verify(const u32* data, u32 lo, u32 hi, u32 expected, u32* failed) {
    u32 i = blockDim.x * blockIdx.x + threadIdx.x;
    const auto crates = data + 9;
    const auto owners = crates + 5 * data[1];
    const auto nodes = owners + 5 * data[2];
    const auto bodies = nodes + 16 * data[3];
    const auto args = bodies + 7 * data[4];
    const auto traits = args + 3 * data[5];
    if (i == 0 && (crates[0] != 0 || crates[1] != lo || crates[2] != hi || data[4] != expected))
        atomicOr(failed, 1u);
    if (i < data[2]) {
        auto row = owners + 5 * i;
        if (row[2] >= data[3] || row[3] > data[3] - row[2] || nodes[16 * row[2]] != row[0])
            atomicOr(failed, 2u);
    }
    if (i < data[3]) {
        auto row = nodes + 16 * i;
        if (row[2] >= data[3] || row[3] > row[4] || row[6] >= data[7] ||
            row[7] >= data[7] || row[8] >= data[7] || (row[10] == 2 && row[12] >= data[3])
            || row[13] > data[6] || row[14] > data[6] - row[13])
            atomicOr(failed, 4u);
    }
    if (i < data[4]) {
        auto row = bodies + 7 * i;
        if (row[3] >= data[3] || row[4] >= data[3] ||
            nodes[16 * row[3]] != nodes[16 * row[4]])
            atomicOr(failed, 8u);
    }
    if (i < data[5] && (args[3*i] >= data[3] || args[3*i+1] >= data[3]))
        atomicOr(failed, 16u);
    if (i < data[6] && traits[3*i] >= data[3])
        atomicOr(failed, 32u);
}

int main(int argc, char** argv) {
    if (argc != 5) return 2;
    std::ifstream in(argv[1], std::ios::binary | std::ios::ate);
    auto size = in.tellg();
    if (size < 36 || size > UINT32_MAX) return 2;
    u32* h;
    CUDA(cudaMallocHost(&h, size));
    if (!in.seekg(0).read(reinterpret_cast<char*>(h), size)) return 2;
    size_t bytes = 36 + 20ull * (h[1] + uint64_t(h[2])) + 64ull * h[3]
                     + 28ull * h[4] + 12ull * (h[5] + uint64_t(h[6])) + h[7] + 16ull * h[8];
    if (h[0] != 0x314e4951 || !h[1] || !h[2] || !h[3] || bytes != size_t(size)) return 2;
    u32 *d, *failed;
    u32 lo = std::stoul(argv[2]), hi = std::stoul(argv[3]), expected = std::stoul(argv[4]);
    CUDA(cudaMalloc(&d, bytes));
    CUDA(cudaMalloc(&failed, 4));
    CUDA(cudaMemset(failed, 0, 4));
    cudaEvent_t start, stop;
    CUDA(cudaEventCreate(&start));
    CUDA(cudaEventCreate(&stop));
    u32 n = *std::max_element(h+2, h+7);
    std::vector<float> events, walls;
    for (int i = 0; i <= 31; ++i) {
        auto at = std::chrono::steady_clock::now();
        CUDA(cudaEventRecord(start));
        CUDA(cudaMemcpyAsync(d, h, bytes, cudaMemcpyHostToDevice));
        CUDA(cudaEventRecord(stop));
        CUDA(cudaEventSynchronize(stop));
        std::chrono::duration<float, std::micro> wall = std::chrono::steady_clock::now() - at;
        float ms;
        CUDA(cudaEventElapsedTime(&ms, start, stop));
        if (i) {
            events.push_back(ms * 1000);
            walls.push_back(wall.count());
        }
    }
    verify<<<(n + 255) / 256, 256>>>(d, lo, hi, expected, failed);
    CUDA(cudaGetLastError());
    u32 result;
    CUDA(cudaMemcpy(&result, failed, 4, cudaMemcpyDeviceToHost));
    if (result) {
        std::fprintf(stderr, "QIN1 device validation failed: %u\n", result);
        return 1;
    }
    std::sort(events.begin(), events.end());
    std::sort(walls.begin(), walls.end());
    std::printf("{\"bytes\":%zu,\"event_us\":%.3f,\"sync_wall_us\":%.3f}\n",
                bytes, events[15], walls[15]);
    CUDA(cudaFreeHost(h));
    CUDA(cudaFree(d));
    CUDA(cudaFree(failed));
    CUDA(cudaEventDestroy(start));
    CUDA(cudaEventDestroy(stop));
}
