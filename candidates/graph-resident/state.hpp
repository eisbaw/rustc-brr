#pragma once
#include <map>
#include <memory>
#include <mutex>
#include <set>

// Same-user worker. IDs are single-use within one worker generation. A slot
// retains its lease across the final stream fence even if the owner cancels.
namespace graph_store {
constexpr U Control = 0x31505247, Resident = 0x32454950;
struct Graph {
    U id;
    bool ready[3]{}, consumed = false;
    Wide digest[3]{};
    pie::Blob objects[2]{};
    std::shared_ptr<unsigned char> storage[2];
    explicit Graph(U id) : id(id) {}
    static void release(unsigned char *data) {
#ifdef __CUDACC__
        CUDA(cudaFree(data));
#else
        delete[] data;
#endif
    }
};
inline std::mutex gate;
inline std::map<U, std::shared_ptr<Graph>> builds;
inline std::set<U> issued;
inline thread_local Graph *active = nullptr;

inline bool control(int fd, ipc::Frame h, const std::vector<U> &words) {
    if (words[0] != Control)
        return false;
    if (!h.pad || h.flags || words.size() != 6 || words[1] != 6 || words[2] < 1 || words[2] > 3 || words[5] ||
        (words[2] != 3 && (words[3] || words[4])))
        fail("bad graph control");
    bool open = words[2] != 2;
    std::shared_ptr<Graph> retired;
    {
        std::lock_guard lock(gate);
        if (open) {
            if (builds.size() >= 8 || !issued.insert(h.pad).second)
                fail("duplicate or excess graph");
            auto next = std::make_shared<Graph>(h.pad);
            if (words[2] == 3) {
                // Only immutable products may outlive their producer. The
                // consumer still has to present the selected product digests.
                auto parent = builds.find(words[3]);
                U mask = words[4];
                if (parent == builds.end() || !parent->second->consumed || !mask || mask > 7 ||
                    ((mask & 1) && !(mask & 2)))
                    fail("invalid graph inheritance");
                auto &prev = *parent->second;
                for (U j = 0; j < 3; j++) {
                    if (!(mask & (1u << j)))
                        continue;
                    next->digest[j] = prev.digest[j];
                    next->ready[j] = true;
                    if (j < 2) {
                        next->storage[j] = prev.storage[j];
                        next->objects[j] = prev.objects[j];
                    }
                }
                printf("inherited graph=%u parent=%u mask=%u\n", h.pad, prev.id, mask);
            }
            builds.emplace(h.pad, std::move(next));
        } else {
            auto it = builds.find(h.pad);
            if (it == builds.end())
                fail("unknown graph close");
            retired = std::move(it->second);
            builds.erase(it);
        }
    }
    retired.reset();
    h.bytes = 0;
    if (!ipc::transfer(fd, &h, sizeof h, ipc::now() + 3000000, true)) {
        if (open) {
            std::lock_guard lock(gate);
            builds.erase(h.pad);
        }
        fail("lost graph acknowledgement");
    }
    return true;
}
struct Lease {
    std::shared_ptr<Graph> graph;
    Lease(U id, U magic) {
        if (!id) {
            if (magic == Resident)
                fail("missing graph handle");
            return;
        }
        if (magic != Resident && magic != 0x3142504c && magic != bundle::Magic && magic != constants::Magic)
            fail("bad graph request");
        std::lock_guard lock(gate);
        auto it = builds.find(id);
        if (it == builds.end())
            fail("expired graph handle");
        graph = it->second;
        if (graph->consumed)
            fail("consumed graph handle");
        active = graph.get();
    }
    ~Lease() { active = nullptr; }
};

// Retain just the linker inputs, independently of arena and slot reuse.
// SRC5 publishes a scalar interface, so only its receipt travels to the link.
inline void keep(U role, const void *device, const void *host, U bytes) {
    if (!active)
        return;
    if (role == 2 ? bytes != 56 : bytes < sizeof(Elf64_Ehdr))
        fail("bad graph product");
    Wide key = ::digest(host, bytes);
    unsigned char *copy = nullptr;
    if (role < 2) {
#ifdef __CUDACC__
        CUDA(cudaMalloc(&copy, bytes));
        CUDA(cudaMemcpy(copy, device, bytes, cudaMemcpyDeviceToDevice));
        CUDA(cudaStreamSynchronize(0));
#else
        copy = new unsigned char[bytes];
        memcpy(copy, device, bytes);
#endif
    }
    {
        std::lock_guard lock(gate);
        if (!active->ready[role] && !active->consumed && builds.count(active->id)) {
            if (role < 2) {
                active->storage[role].reset(copy, Graph::release);
                active->objects[role] = {copy, bytes};
            }
            active->digest[role] = key;
            active->ready[role] = true;
            printf("retained graph=%u role=%u bytes=%u checksum=%016llx\n", active->id, role,
                   role < 2 ? bytes : 0, (unsigned long long)key);
            return;
        }
    }
#ifdef __CUDACC__
    if (copy)
        CUDA(cudaFree(copy));
#else
    delete[] copy;
#endif
    fail("duplicate or cancelled graph product");
}

inline void consume(const std::vector<U> &words) {
    std::lock_guard lock(gate);
    if (!active || active->id != words[3] || active->consumed || !builds.count(active->id))
        fail("crossed or expired graph");
    for (U j = 0; j < 3; j++) {
        Wide expected = words[6 + 2 * j] | (Wide(words[7 + 2 * j]) << 32);
        if (!active->ready[j] || active->digest[j] != expected)
            fail("stale or absent graph product");
    }
    active->consumed = true;
}
} // namespace graph_store

extern "C" void retainGraphLexer(const void *device, const void *host, unsigned n) {
    if (!graph_store::active)
        return;
    U trailer[2];
    if (n < 8)
        fail("missing LRM1 trailer");
    memcpy(trailer, static_cast<const unsigned char *>(host) + n - 8, 8);
    if (trailer[1] != 0x314d524c || trailer[0] > n - 8)
        fail("invalid LRM1 trailer");
    graph_store::keep(0, device, host, trailer[0]);
}
