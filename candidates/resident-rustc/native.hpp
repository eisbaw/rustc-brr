#pragma once
#include <cstdint>
#include <vector>
struct Bridge {
    uint32_t size;
    uint32_t data[2 << 20];
};
struct Backend;
Backend *reserve_backend(Bridge *input);
void enqueue_backend(Backend *backend);
std::vector<uint8_t> final_elf(Backend *backend);
void check(cudaError_t result);
