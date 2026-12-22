#pragma once
#include "../program-link/link.cuh"
#undef D
#include <fstream>
#include <string>

#ifdef GPU_GRAPH_XID
#include "../graph-resident/state.hpp"
#endif
namespace linked {
struct Job {
    std::vector<U> frame;
    Wide digest = 0;
    explicit Job(std::vector<U> &words) {
#ifdef GPU_GRAPH_XID
        if (words[0] == graph_store::Resident) {
            if (words.size() < 18 || words[1] != words.size() || words[2] != (words.size()-12)*4 ||
                words[4] || words[5] || words[12] != WideMir || words[13] != words.size()-12 ||
                !(words[16] >> 31))
                fail("PIE2 header");
            graph_store::consume(words);
            digest = ::digest(words.data(), words.size()*4);
            // Keep the same six-word prefix as PIE1 in staging. Only the GPU7
            // payload after this prefix goes over the device boundary.
            words.swap(frame);
            frame.erase(frame.begin()+6,frame.begin()+12);
            words.assign(frame.begin()+6,frame.end());
            return;
        }
#endif
        if (words[0] != 0x31454950)
            return;
        size_t bytes = words.size() * 4, n = 24;
        if (words.size() < 12 || words[1] != words.size() || words[2] % 4 || words[2] < 24 ||
            words[6] != WideMir || words[7] != words[2] / 4 || !(words[10] >> 31))
            fail("PIE1 header");
        for (unsigned i = 2; i < 6; ++i) {
            if (!words[i] || words[i] > ipc::Limit)
                fail("PIE1 input");
            n += words[i];
        }
        if ((n + 3) / 4 != words.size() || bytes > ipc::Limit)
            fail("PIE1 length");
        digest = ::digest(words.data(), bytes);
        words.swap(frame);
        words.assign(frame.begin() + 6, frame.begin() + 6 + frame[2] / 4);
    }
    bool enabled() const { return !frame.empty(); }
    size_t bytes() const { return (frame.size() - 6) * 4; }
};

template <size_t N> void field(char (&dst)[N], const std::string &value) {
    if (value.empty() || value.size() >= N)
        fail("PIE1 runtime path");
    memcpy(dst, value.c_str(), value.size() + 1);
}

// Libraries belong to the private service process. Never cache an application input.
struct Toolchain {
    pie::Inputs in{};
    std::vector<unsigned char> owned[3];
    Toolchain() {
        const char *names[]{"PIE_STD", "PIE_GCC", "PIE_LIBC"};
        auto loader = getenv("PIE_LOADER");
        if (!loader || *loader != '/')
            fail("PIE1 interpreter");
        field(in.loader, loader);
        std::string search;
        for (unsigned i = 0; i < 3; i++) {
            const char *path = getenv(names[i]);
            if (!path || *path != '/')
                fail("PIE1 runtime");
            std::string full(path);
            size_t sep = full.rfind('/');
            if (!i)
                field(in.stdname, full.substr(sep + 1));
            search += (i ? ":" : "") + full.substr(0, sep);
            std::ifstream f(path, std::ios::binary | std::ios::ate);
            auto n = f.tellg();
            if (n <= 0 || n > 16 * 1024 * 1024)
                fail("PIE1 DSO size");
            owned[i].resize(n);
            f.seekg(0);
            if (!f.read((char *)owned[i].data(), n))
                fail("PIE1 DSO");
            auto ptr = owned[i].data();
#ifdef __CUDACC__
            CUDA(cudaMalloc(&ptr, n));
            CUDA(cudaMemcpy(ptr, owned[i].data(), n, cudaMemcpyHostToDevice));
#endif
            in.libraries[i] = {ptr, unsigned(n)};
        }
#ifdef __CUDACC__
        // The arena streams are nonblocking. Publish the shared DSO pointers
        // only after the default stream has finished all pageable uploads.
        CUDA(cudaStreamSynchronize(0));
#endif
        field(in.search, search);
    }
};

inline pie::Inputs inputs(const Job &job, const U *base) {
    static const Toolchain runtime;
    auto in = runtime.in;
#ifdef GPU_GRAPH_XID
    if (job.frame[0] == graph_store::Resident) {
        in.resident = true;
        in.objects[1] = graph_store::active->objects[0];
        in.objects[2] = graph_store::active->objects[1];
        return in;
    }
#endif
    auto p = reinterpret_cast<const unsigned char *>(base) + job.frame[2];
    for (unsigned i = 1; i <= 3; i++) {
        unsigned n = job.frame[2 + i];
        in.objects[i] = {p, n};
        p += n;
    }
    return in;
}

#ifdef __CUDACC__
__global__ void selectArchives(pie::Link *link, pie::Inputs in, const Object *obj, unsigned capacity) {
    if (!obj->size || obj->size > capacity - 8 || obj->fragment_overflow) {
        link->out.error = 30;
        return;
    }
    in.objects[0] = {reinterpret_cast<const unsigned char *>(&obj->header), obj->size};
    pie::begin(*link, in);
}
__global__ void catalogDefinitions(pie::Link *l) { pie::catalog(*l, blockIdx.x * 128 + threadIdx.x); }
__global__ void resolveSymbols(pie::Link *l, pie::Inputs in) {
    pie::resolve(*l, in, blockIdx.x * 128 + threadIdx.x);
}
__global__ void emitDynamic(pie::Link *l, pie::Inputs in) { pie::plan(*l, in); }
__global__ void copySections(pie::Link *l) { pie::materialize(*l, blockIdx.x * 128 + threadIdx.x); }
__global__ void applyRelocations(pie::Link *l) { pie::relocate(*l, blockIdx.x * 128 + threadIdx.x); }
__global__ void indexFrames(pie::Link *l) { pie::unwind(*l, blockIdx.x * 128 + threadIdx.x); }
__global__ void commitImage(const pie::Link *link, Object *obj, unsigned capacity) {
    auto &out = link->out;
    unsigned id = blockIdx.x * 128 + threadIdx.x;
    if (out.error || !out.size || out.size > capacity - 8) {
        if (!id) {
            obj->fragment_overflow = out.error ? out.error : 31;
            obj->size = 0;
        }
        return;
    }
    if (!id)
        obj->size = out.size;
    for (unsigned i = id; i < out.size; i += gridDim.x * 128)
        reinterpret_cast<unsigned char *>(&obj->header)[i] = out.image[i];
}
inline void finish(Arena &arena, pie::Inputs in, Object *obj, unsigned capacity) {
    auto stream = arena.stream;
    auto link = arena.device<pie::Link>(1);
    CUDA(cudaMemsetAsync(link, 0, sizeof(*link), stream));
    selectArchives<<<1, 1, 0, stream>>>(link, in, obj, capacity);
    catalogDefinitions<<<16, 128, 0, stream>>>(link);
    resolveSymbols<<<16, 128, 0, stream>>>(link, in);
    emitDynamic<<<1, 1, 0, stream>>>(link, in);
    copySections<<<256, 128, 0, stream>>>(link);
    applyRelocations<<<256, 128, 0, stream>>>(link);
    indexFrames<<<2, 128, 0, stream>>>(link);
    commitImage<<<256, 128, 0, stream>>>(link, obj, capacity);
    CUDA(cudaGetLastError());
}
#else
inline Object *finish(Arena &arena, const Job &job, const Object *obj) {
    auto in = inputs(job, job.frame.data() + 6);
    auto l = arena.allocate<pie::Link>(1);
    memset(l, 0, sizeof(*l));
    in.objects[0] = {reinterpret_cast<const unsigned char *>(&obj->header), obj->size};
    pie::begin(*l, in);
    for (unsigned i = 0; i < 8 * pie::MaxSymbols; i++)
        pie::catalog(*l, i);
    for (unsigned i = 0; i < 8 * pie::MaxSymbols; i++)
        pie::resolve(*l, in, i);
    pie::plan(*l, in);
    for (unsigned i = 0; i < 8 * 32 * 128; i++)
        pie::materialize(*l, i);
    for (unsigned i = 0; i < 8 * 32 * 128; i++)
        pie::relocate(*l, i);
    for (unsigned i = 0; i < pie::MaxFdes; ++i)
        pie::unwind(*l, i);
    if (l->out.error || !l->out.size)
        fail("PIE1 link");
    auto result = reinterpret_cast<Object *>(arena.allocate<unsigned char>(8 + l->out.size));
    result->size = l->out.size;
    result->fragment_overflow = 0;
    memcpy(&result->header, l->out.image, l->out.size);
    return result;
}
#endif
} // namespace linked
