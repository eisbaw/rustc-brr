// A single private link service, with the three runtime DSOs resident across jobs.
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <sstream>
#include <vector>
#include <memory>
#include <chrono>
#include <filesystem>
#include <stdexcept>
#ifdef __CUDACC__
#include <cuda_runtime.h>
#endif
#include "link.cuh"

using namespace pie;
namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;
using Bytes = std::vector<Byte>;

Bytes readFile(const std::string &path) {
    std::ifstream f(path, std::ios::binary | std::ios::ate);
    auto n = f.tellg();
    if (n <= 0 || n > 16 * 1024 * 1024)
        throw std::runtime_error(path);
    Bytes b(static_cast<size_t>(n));
    f.seekg(0);
    if (!f.read((char *)b.data(), n))
        throw std::runtime_error(path);
    return b;
}
template <size_t N> void field(char (&dst)[N], const std::string &arg) {
    if (arg.empty() || arg.size() >= N)
        throw std::runtime_error("runtime path");
    std::memcpy(dst, arg.c_str(), arg.size() + 1);
}
#ifdef __CUDACC__
void check(cudaError_t s) {
    if (s != cudaSuccess)
        throw std::runtime_error(cudaGetErrorString(s));
}
__global__ void selectArchives(Link *l, Inputs in) { begin(*l, in); }
__global__ void catalogDefinitions(Link *l) { catalog(*l, blockIdx.x * 128 + threadIdx.x); }
__global__ void resolveSymbols(Link *l, Inputs in) { resolve(*l, in, blockIdx.x * 128 + threadIdx.x); }
__global__ void emitDynamic(Link *l, Inputs in) { plan(*l, in); }
__global__ void copySections(Link *l) { materialize(*l, blockIdx.x * 128 + threadIdx.x); }
__global__ void applyRelocations(Link *l) { relocate(*l, blockIdx.x * 128 + threadIdx.x); }
__global__ void indexFrames(Link *l) { unwind(*l, blockIdx.x * 128 + threadIdx.x); }
#endif

struct Service {
    Inputs in{};
    Bytes library[3], pack;
    static constexpr unsigned Capacity = 1024 * 1024;
#ifdef __CUDACC__
    Link *device;
    Byte *input;
    Byte *dso[3];
    Result result;
#else
    Link state;
#endif
    Service(char **argv) {
        field(in.loader, argv[1]);
        field(in.stdname, fs::path(argv[2]).filename().string());
        std::string search;
        for (unsigned i = 0; i < 3; i++) {
            fs::path path(argv[i + 2]);
            search += (i ? ":" : "") + path.parent_path().string();
            library[i] = readFile(path.string());
            auto ptr = library[i].data();
            unsigned n = library[i].size();
#ifdef __CUDACC__
            check(cudaMalloc(dso + i, n));
            check(cudaMemcpy(dso[i], ptr, n, cudaMemcpyHostToDevice));
            ptr = dso[i];
#endif
            in.libraries[i] = {ptr, n};
        }
        field(in.search, search);
        pack.reserve(Capacity);
#ifdef __CUDACC__
        check(cudaMalloc(&device, sizeof(Link)));
        check(cudaMalloc(&input, Capacity));
#endif
    }
    ~Service() {
#ifdef __CUDACC__
        for (auto p : dso)
            cudaFree(p);
        cudaFree(input);
        cudaFree(device);
#endif
    }
    Result &run(const std::string paths[4]) {
        pack.clear();
        for (unsigned i = 0; i < 4; i++) {
            auto b = readFile(paths[i]);
            if (pack.size() + b.size() > Capacity)
                throw std::runtime_error("input size");
#ifdef __CUDACC__
            auto ptr = input;
#else
            auto ptr = pack.data();
#endif
            in.objects[i] = {ptr + pack.size(), unsigned(b.size())};
            pack.insert(pack.end(), b.begin(), b.end());
        }
#ifdef __CUDACC__
        check(cudaMemset(device, 0, sizeof(Link)));
        check(cudaMemcpy(input, pack.data(), pack.size(), cudaMemcpyHostToDevice));
        selectArchives<<<1, 1>>>(device, in);
        catalogDefinitions<<<16, 128>>>(device);
        resolveSymbols<<<16, 128>>>(device, in);
        emitDynamic<<<1, 1>>>(device, in);
        copySections<<<256, 128>>>(device);
        applyRelocations<<<256, 128>>>(device);
        indexFrames<<<2, 128>>>(device);
        check(cudaGetLastError());
        check(cudaMemcpy(&result, &device->out, sizeof(Result), cudaMemcpyDeviceToHost));
        return result;
#else
        std::memset(&state, 0, sizeof(state));
        begin(state, in);
        for (unsigned i = 0; i < 8 * MaxSymbols; i++)
            catalog(state, i);
        for (unsigned i = 0; i < 8 * MaxSymbols; i++)
            resolve(state, in, i);
        plan(state, in);
        for (unsigned i = 0; i < 8 * 32 * 128; i++)
            materialize(state, i);
        for (unsigned i = 0; i < 8 * 32 * 128; i++)
            relocate(state, i);
        for (unsigned i = 0; i < MaxFdes; ++i)
            unwind(state, i);
        return state.out;
#endif
    }
};

int main(int argc, char **argv) try {
    if (argc != 5)
        return 2;
    auto service = std::make_unique<Service>(argv);
    std::cout << "ready " << sizeof(Result) << " " << sizeof(Link) << std::endl;
    std::string line;
    while (std::getline(std::cin, line)) {
        std::istringstream job(line);
        std::string inputs[4], dest;
        for (auto &path : inputs)
            if (!std::getline(job, path, '\t'))
                return 3;
        if (!std::getline(job, dest) || dest.empty() || fs::exists(dest))
            return 4;
        auto start = Clock::now();
        auto &r = service->run(inputs);
        if (!r.error) {
            if (!r.size || r.size > Limit)
                return 5;
            std::ofstream out(dest, std::ios::binary);
            out.write((char *)r.image, r.size);
            out.close();
            if (!out)
                throw std::runtime_error(dest);
            fs::permissions(dest, fs::perms::owner_all);
        }
        auto elapsed = std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start).count();
        std::cout << r.error << " " << r.size << " " << r.objects << " " << r.imports << " " << r.fdes << " "
                  << r.relocations << " " << r.main_pc << " " << r.lexer_pc << " " << service->pack.size()
                  << " " << elapsed << std::endl;
    }
    return 0;
} catch (const std::exception &e) {
    std::cerr << e.what() << "\n";
    return 1;
}
