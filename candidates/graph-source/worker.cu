#include "caller.cuh"
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <fstream>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <unistd.h>
#include <vector>

namespace source_graph {
using Ns = long long;
Ns now() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
               std::chrono::steady_clock::now().time_since_epoch())
        .count();
}
Word read_source(const std::string &path, char *p, Word limit) {
    std::ifstream file(path, std::ios::binary);
    if (!file)
        throw std::runtime_error(path);
    file.read(p, limit);
    if (!file.eof() || file.bad() || !file.gcount())
        throw std::runtime_error(path);
    return file.gcount();
}
void load(const std::string &root, Request &request) {
    std::memset(&request, 0, sizeof(request));
    auto &lexer = request.lexer;
    Word i = 0, bytes = 0;
    for (auto file : {"lib.rs", "cursor.rs", "unescape.rs"}) {
        lexer.start[i++] = bytes;
        bytes +=
            read_source(root + "/lexer/" + file, lexer.bytes + bytes, syntax::MaxBytes - bytes);
    }
    lexer.start[i] = bytes;
    auto &other = request.rest;
    other.length = read_source(root + "/main.rs", other.main, sizeof(other.main));
    Word *bias = other.bias;
    bias[2] = read_source(root + "/bias.rs", reinterpret_cast<char *>(bias + 14), 256);
    // SRC4 framing only. The namespace is unused outside the graph.
    auto *header = other.xid;
    std::memset(header + 6, '_', 32);
    char *data = reinterpret_cast<char *>(header + 14);
    Word at = 0;
    auto push = [&](Word v) {
        std::memcpy(data + at, &v, 4);
        at += 4;
    };
    push(4);
    push(1);
    for (std::string name : {"lib", "tables", "tests", "slice"}) {
        if (at + 8 + name.size() >= BundleBytes)
            throw std::runtime_error("bundle capacity");
        push(name.size());
        Word begin = at + 4 + name.size();
        Word size = read_source(root + "/unicode/" + name + (name == "slice" ? ".tmpl" : ".rs"),
                                data + begin, BundleBytes - begin);
        push(size);
        std::memcpy(data + at, name.data(), name.size());
        at = begin + size;
    }
    header[2] = at;
}

#ifdef __CUDACC__
void check(cudaError_t result) {
    if (result != cudaSuccess)
        throw std::runtime_error(cudaGetErrorString(result));
}
__global__ void link_program(const Request *input, const Exports *api, Product *out) {
    finish(*input, *api, *out);
}
#ifdef GRAPH_MAPPED
#include "../graph-mapped/transfer.cuh"
#endif
struct Slot {
    Compiler *compiler = create();
    Request *host, *device;
    Product *result, *output;
    Exports *api;
    void *scratch;
    cudaStream_t main = cudaStreamPerThread, side;
    cudaEvent_t fork, join;
    cudaGraphExec_t executable{};
    Word shapes[3]{};
#ifdef GRAPH_MAPPED
    Request *source;
    Product *destination;
#endif
    Slot() {
#ifdef GRAPH_MAPPED
        map_buffer(&host, &source);
        map_buffer(&result, &destination);
#else
        check(cudaMallocHost(&host, sizeof(Request)));
        check(cudaMallocHost(&result, sizeof(Product)));
#endif
        check(cudaMalloc(&device, sizeof(Request)));
        check(cudaMalloc(&output, sizeof(Product)));
        check(cudaMalloc(&api, sizeof(Exports)));
        check(cudaMalloc(&scratch, dependency_bytes()));
        check(cudaStreamCreateWithFlags(&side, cudaStreamNonBlocking));
        check(cudaEventCreateWithFlags(&fork, cudaEventDisableTiming));
        check(cudaEventCreateWithFlags(&join, cudaEventDisableTiming));
    }
    void run() {
        Word shape[] = {host->lexer.start[syntax::Files], host->rest.xid[2], host->rest.bias[2]};
        if (!executable || std::memcmp(shape, shapes, sizeof(shape))) {
            if (executable)
                check(cudaGraphExecDestroy(executable));
            std::memcpy(shapes, shape, sizeof(shape));
            check(cudaStreamBeginCapture(main, cudaStreamCaptureModeThreadLocal));
#ifdef GRAPH_MAPPED
            ingest<<<blocks<Request>, Lanes, 0, main>>>(source, device);
#else
            check(cudaMemcpyAsync(device, host, sizeof(Request), cudaMemcpyHostToDevice, main));
#endif
            check(cudaMemsetAsync(output, 0, sizeof(Product), main));
            check(cudaEventRecord(fork, main));
            check(cudaStreamWaitEvent(side, fork));
            dependencies(scratch, &device->rest, output, shape[1], shape[2], side);
            check(cudaEventRecord(join, side));
            compile(compiler, &device->lexer, shape[0], api, output);
            check(cudaStreamWaitEvent(main, join));
            link_program<<<1, 1, 0, main>>>(device, api, output);
            check(cudaGetLastError());
#ifdef GRAPH_MAPPED
            deliver<<<blocks<Product>, Lanes, 0, main>>>(output, destination);
            check(cudaGetLastError());
#else
            check(cudaMemcpyAsync(result, output, sizeof(Product), cudaMemcpyDeviceToHost, main));
#endif
            cudaGraph_t graph;
            check(cudaStreamEndCapture(main, &graph));
#ifdef GRAPH_MAPPED
            if (std::getenv("GRAPH_AUDIT_DELIVERY"))
                audit_delivery(graph);
#endif
            check(cudaGraphInstantiate(&executable, graph, 0));
            check(cudaGraphDestroy(graph));
        }
        check(cudaGraphLaunch(executable, main));
        check(cudaStreamSynchronize(main));
    }
    ~Slot() {
        if (executable)
            cudaGraphExecDestroy(executable);
        cudaEventDestroy(fork);
        cudaEventDestroy(join);
        cudaStreamDestroy(side);
        cudaFree(scratch);
        cudaFree(api);
        cudaFree(output);
        cudaFree(device);
        cudaFreeHost(result);
        cudaFreeHost(host);
        destroy(compiler);
    }
};
#else
struct Slot {
    Compiler *compiler = create();
    std::unique_ptr<Request> host{new Request};
    std::unique_ptr<Product> result{new Product};
    std::unique_ptr<unsigned char[]> scratch{new unsigned char[dependency_bytes()]};
    void run() {
        *result = {};
        Exports exports{};
        dependencies(scratch.get(), &host->rest, result.get(), host->rest.xid[2],
                     host->rest.bias[2], nullptr);
        compile(compiler, &host->lexer, host->lexer.start[syntax::Files], &exports, result.get());
        finish(*host, exports, *result);
    }
    ~Slot() { destroy(compiler); }
};
#endif
struct Barrier {
    std::mutex guard;
    std::condition_variable changed;
    const int count;
    int active, arrived = 0, phase = 0;
    explicit Barrier(int n) : count(n), active(n) {}
    void wait(bool leave = false) {
        std::unique_lock lock(guard);
        auto p = phase;
        if (leave)
            --active;
        else
            ++arrived;
        if (arrived == active) {
            phase++;
            arrived = 0;
            changed.notify_all();
        } else if (!leave)
            changed.wait(lock, [&] { return p != phase; });
    }
};
void publish(const std::string &path, const Product &out) {
    if (out.xid_error || out.program_error || !out.size || out.size > Capacity) {
        std::fprintf(stderr, "rejection xid=%u program=%u owners=%u accepted=%u bytes=%u\n",
                     out.xid_error, out.program_error, out.owners, out.accepted, out.size);
        throw std::runtime_error("incomplete product");
    }
    auto tmp = path + ".tmp";
    int fd = open(tmp.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0700);
    if (fd < 0)
        throw std::runtime_error(tmp);
    auto n = write(fd, out.image, out.size);
    if (close(fd) || n != out.size || link(tmp.c_str(), path.c_str()) || unlink(tmp.c_str()))
        throw std::runtime_error(path);
}
void client(char **roots, int id, int count, Barrier &gate, bool rotate) try {
    Slot slot;
    std::string root = roots[id];
    for (int i = 0; i < count; i++) {
        gate.wait();
        Ns a = now();
        // The audit changes sources under already-initialized slots. Output
        // directories belong to the client even when its input changes.
        load(rotate ? roots[(id + i) % gate.count] : root, *slot.host);
        Ns b = now();
        slot.run();
        Ns c = now();
        auto &r = *slot.result;
        publish(root + "/program-" + std::to_string(i), r);
        Ns d = now();
        std::printf("%d %d %lld %lld %lld %lld %u %u %u %u %u %u %u %u %u\n", id, i, a, b, c, d,
                    r.size, r.owners, r.accepted, r.words, r.factory, r.tag, r.bias, r.xid_items,
                    r.relocations);
    }
} catch (const std::exception &e) {
    std::fprintf(stderr, "client %d failed: %s\n", id, e.what());
    gate.wait(true);
}
} // namespace source_graph
int main(int argc, char **argv) {
    using namespace source_graph;
    if (argc < 3)
        return 1;
    bool rotate = !std::strcmp(argv[2], "--rotate");
    int start = rotate ? 3 : 2;
    if (argc <= start || argc > start + 8)
        return 1;
    int count = std::atoi(argv[1]);
    if (count < 1 || count > 100)
        return 1;
    Barrier gate(argc - start);
    std::vector<std::thread> clients;
    std::fprintf(stderr, "request=%zu reply=%zu scratch=%zu\n", sizeof(Request), sizeof(Product),
                 dependency_bytes() + lexer_bytes() + sizeof(Exports));
    for (int i = start; i < argc; i++)
        clients.emplace_back(client, argv + start, i - start, count, std::ref(gate), rotate);
    for (auto &c : clients)
        c.join();
    return gate.active == gate.count ? 0 : 2;
}
