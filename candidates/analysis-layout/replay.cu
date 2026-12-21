#include <cuda_runtime.h>
#include <algorithm>
#include <chrono>
#include <cstring>
#include <cstdio>
#include <fstream>
#include <random>
#include <stdexcept>
#include <type_traits>
#include <vector>

#define CUDA(op) do { auto err = (op); if (err != cudaSuccess) \
    throw std::runtime_error(std::string(#op) + " " + cudaGetErrorString(err)); } while (0)
using U = unsigned;
using Weight = unsigned long long;
struct Row { Weight weight; U start, count; };
struct Result { Weight sum; U count, id; };
struct Graph {
    std::vector<Row> rows;
    std::vector<U> edges, ends;
    std::vector<Result> expected;
};

#include "indexed/graph.cuh"
#include "pointers/graph.cuh"
#include "tiled/graph.cuh"

Graph load(const char *file) {
    std::ifstream in(file);
    in.exceptions(std::ios::badbit | std::ios::failbit);
    Graph g;
    U waves;
    in >> waves;
    if (!waves || waves > 10000) throw std::runtime_error("invalid wave count");
    while (waves--) {
        U size;
        in >> size;
        U prior = g.rows.size();
        if (!size || size > 1000000 - prior) throw std::runtime_error("invalid wave size");
        while (size--) {
            Row row{};
            row.start = g.edges.size();
            in >> row.weight >> row.count;
            if (row.count > prior || row.count > 10000000 - row.start)
                throw std::runtime_error("invalid dependency count");
            Weight total = row.weight;
            for (U j = 0; j < row.count; ++j) {
                U k;
                in >> k;
                if (k >= prior) throw std::runtime_error("edge outside prior waves");
                g.edges.push_back(k);
                total += g.expected[k].sum * (j + 1);
            }
            g.expected.push_back({total, row.count, U(g.rows.size())});
            g.rows.push_back(row);
        }
        g.ends.push_back(g.rows.size());
    }
    if (g.edges.empty()) throw std::runtime_error("missing edges");
    return g;
}

template<class Layout>
__global__ void traverse(Layout layout, U first, U end, Result *out, U *visited) {
    U i = (first & ~31u) + blockIdx.x * blockDim.x + threadIdx.x;
    if (i < first || i >= end) return;
    Row row = layout.get(i);
    Weight total = row.weight;
    for (U j = 0; j < row.count; ++j) {
        auto dep = layout.child(i, row, j, out);
        visited[row.start + j] = dep->id;
        total += dep->sum * (j + 1);
    }
    out[i] = {total, row.count, i};
}

using Clock = std::chrono::steady_clock;
double elapsed(Clock::time_point a, Clock::time_point b) {
    return std::chrono::duration<double, std::micro>(b - a).count();
}

template<class Layout>
struct Trial {
    size_t input, output, extra;
    void *host, *device;
    Result *results, *copy;
    Result **resolved = nullptr;
    cudaEvent_t events[4];

    explicit Trial(const Graph &g) {
        input = Layout::bytes(g);
        output = sizeof(Result) * g.rows.size() + sizeof(U) * g.edges.size();
        extra = std::is_same_v<Layout, Pointers> ? sizeof(Result *) * g.edges.size() : 0;
        CUDA(cudaMallocHost(&host, input));
        CUDA(cudaMalloc(&device, input));
        CUDA(cudaMallocHost(&copy, output));
        CUDA(cudaMalloc(&results, output));
        if (extra) CUDA(cudaMalloc(&resolved, extra));
        for (auto &e : events) CUDA(cudaEventCreate(&e));
    }
    ~Trial() {
        for (auto e : events) cudaEventDestroy(e);
        cudaFree(device);
        cudaFree(results);
        if (resolved) cudaFree(resolved);
        cudaFreeHost(host);
        cudaFreeHost(copy);
    }
    float stage(U i) {
        float ms;
        CUDA(cudaEventElapsedTime(&ms, events[i], events[i+1]));
        return ms * 1000;
    }
    bool run(const Graph &g, const Graph &reference, int round) {
        U n = g.rows.size();
        auto start = Clock::now();
        Layout packed(host, n), gpu(device, n);
        packed.pack(g);
        if constexpr (std::is_same_v<Layout, Pointers>)
            gpu.resolved = resolved;
        auto built = Clock::now();
        CUDA(cudaEventRecord(events[0]));
        CUDA(cudaMemcpyAsync(device, host, input, cudaMemcpyHostToDevice));
        CUDA(cudaMemsetAsync(results, 0xff, output));
        CUDA(cudaEventRecord(events[1]));
        gpu.fix(results, g.edges.size());
        CUDA(cudaEventRecord(events[2]));
        U first = 0;
        for (U end : g.ends) {
            U blocks = (end - (first & ~31u) + 127) / 128;
            traverse<<<blocks,128>>>(gpu, first, end, results, reinterpret_cast<U *>(results + n));
            CUDA(cudaGetLastError());
            first = end;
        }
        CUDA(cudaEventRecord(events[3]));
        CUDA(cudaMemcpyAsync(copy, results, output, cudaMemcpyDeviceToHost));
        CUDA(cudaStreamSynchronize(0));
        auto finish = Clock::now();
        auto *ids = reinterpret_cast<U *>(copy + n);
        bool match = std::equal(reference.edges.begin(), reference.edges.end(), ids);
        for (U i = 0; i < n; ++i) {
            auto a = reference.expected[i], b = copy[i];
            match &= a.id == b.id && a.count == b.count && a.sum == b.sum;
        }
        if (round > 0)
            printf("%d,%s,%u,%zu,%zu,%zu,%zu,%.3f,%.3f,%.3f,%.3f,%.3f\n", round, Layout::name,
                n, g.edges.size(), input, output, input+output+extra, elapsed(start,built),
                stage(0), extra ? stage(1) : 0.0f, stage(2), elapsed(start,finish));
        return match;
    }
};

int main(int argc, char **argv) {
    if (argc != 2) throw std::runtime_error("expected a projected graph");
    auto g = load(argv[1]);
    Trial<Indexed> dense(g);
    Trial<Pointers> pointers(g);
    Trial<Tiled> tiled(g);
    Graph broken = g;
    for (auto &row : broken.rows) {
        if (row.count) { --row.count; break; }
    }
    if (dense.run(broken, g, -1) || pointers.run(broken, g, -1) || tiled.run(broken, g, -1))
        throw std::runtime_error("missing edge accepted");
    fprintf(stderr, "All three missing-edge probes rejected\n");
    printf("round,layout,nodes,edges,upload_bytes,return_bytes,device_bytes,pack_us,upload_reset_us,fix_us,traverse_us,wall_us\n");
    std::mt19937 rng(520023);
    int order[] = {0, 1, 2};
    for (int round = 0; round <= 13; ++round) {
        std::shuffle(order, order + 3, rng);
        for (int layout : order) {
            bool correct = layout == 0 ? dense.run(g,g,round) :
                           layout == 1 ? pointers.run(g,g,round) : tiled.run(g,g,round);
            if (!correct) throw std::runtime_error("GPU result or edge mismatch");
        }
    }
}
