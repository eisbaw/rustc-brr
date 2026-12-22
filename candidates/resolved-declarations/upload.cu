// Transport-only control. Check every byte after the timed H2D copies.
#include <cuda_runtime.h>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <vector>

static void check(cudaError_t result) {
    if (result != cudaSuccess) {
        fprintf(stderr, "%s\n", cudaGetErrorString(result));
        exit(1);
    }
}

int main(int argc, char **argv) {
    if (argc != 2)
        return 2;
    std::ifstream in(argv[1], std::ios::binary | std::ios::ate);
    auto size = in.tellg();
    if (size < 44 || size > UINT32_MAX)
        return 2;
    using Clock = std::chrono::steady_clock;
    auto init = Clock::now();
    char *host, *device;
    check(cudaMallocHost(&host, size));
    check(cudaMalloc(&device, size));
    cudaEvent_t start, stop;
    check(cudaEventCreate(&start));
    check(cudaEventCreate(&stop));
    printf("setup_us %.3f\n", std::chrono::duration<double, std::micro>(Clock::now() - init).count());
    if (!in.seekg(0).read(host, size))
        return 2;
    for (int i = 0; i <= 31; ++i) {
        auto at = Clock::now();
        check(cudaEventRecord(start));
        check(cudaMemcpyAsync(device, host, size, cudaMemcpyHostToDevice));
        check(cudaEventRecord(stop));
        check(cudaEventSynchronize(stop));
        std::chrono::duration<double, std::micro> wall = Clock::now() - at;
        float ms;
        check(cudaEventElapsedTime(&ms, start, stop));
        printf("event_us %.3f wall_us %.3f\n", ms * 1000, wall.count());
    }
    std::vector<char> received(size);
    check(cudaMemcpy(received.data(), device, size, cudaMemcpyDeviceToHost));
    if (memcmp(received.data(), host, size)) {
        fprintf(stderr, "upload readback differs\n");
        return 3;
    }
    check(cudaEventDestroy(stop));
    check(cudaEventDestroy(start));
    check(cudaFree(device));
    check(cudaFreeHost(host));
}
