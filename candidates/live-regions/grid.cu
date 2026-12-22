// Single-user GX10 research service. The harness creates a private queue,
// starts one cooperative grid, then runs the compiler children. No host
// pointer crosses processes. Every slot has disjoint input and output.
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <thread>
#include <unistd.h>
using U = unsigned;
constexpr U Slots = 8, Groups = 8, Threads = 128, Capacity = 32 * 1024 * 1024;
struct alignas(128) Mailbox {
    U state;
    unsigned long long completions;
};
struct Shared {
    alignas(128) U used;
    Mailbox boxes[Slots * Groups];
    alignas(128) U arena[Slots][Capacity];
};
static Shared *attach(bool create) {
    auto path = getenv("LIVE_QUEUE");
    if (!path)
        abort();
    int fd = open(path, O_NOFOLLOW | O_RDWR | (create ? O_CREAT | O_EXCL : 0), 0600);
    if (fd < 0 || (create && ftruncate(fd, sizeof(Shared))))
        abort();
    struct stat s{};
    if (fstat(fd, &s) || s.st_size != sizeof(Shared) || !S_ISREG(s.st_mode) ||
        s.st_uid != getuid() || (s.st_mode & 077))
        abort();
    void *p = mmap(nullptr, sizeof(Shared), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (p == MAP_FAILED || close(fd))
        abort();
    return static_cast<Shared *>(p);
}
#ifdef __CUDACC__
#include <cuda/atomic>
#include <cuda_runtime.h>
#define HD __host__ __device__
#ifdef LIVE_BODIES
#include "../hir-bodies/check.cuh"
#elif defined(LIVE_PROOFS)
#include "../crate-proofs/prove.cuh"
#ifdef LIVE_GOALS
#include "../mir-goals/goals.cuh"
#ifdef LIVE_HIR
#include "../hir-reborrow/adjust.cuh"
#endif
#endif
#elif defined(LIVE_TYPES)
#include "../mir-relations/relate.cuh"
#else
#include "../resident-regions/propagate.cuh"
#endif
using Signal = cuda::atomic_ref<U, cuda::thread_scope_system>;
#define CHECK(call)                                                                                \
    do {                                                                                           \
        auto code = (call);                                                                        \
        if (code != cudaSuccess) {                                                                 \
            fprintf(stderr, "%s: %s\n", #call, cudaGetErrorString(code));                          \
            abort();                                                                               \
        }                                                                                          \
    } while (0)

__global__ void serve(Shared *queue, U *wide) {
    auto &m = queue->boxes[blockIdx.x];
    U *p = queue->arena[blockIdx.x / Groups];
    U t = threadIdx.x;
    __shared__ U state;
    for (;;) {
        if (!t) {
            U signal;
            while (!(signal = Signal(m.state).load(cuda::memory_order_acquire)))
                __nanosleep(64);
            state = signal;
        }
        __syncthreads();
        if (state == 2)
            return;
#ifdef LIVE_BODIES
        body_batch(p, blockIdx.x % Groups, t);
#elif defined(LIVE_PROOFS)
#ifdef LIVE_GOALS
#ifdef LIVE_HIR
        if (p[1] == 2 * p[2] && p[3] == 0xfffffffeu)
            adjust_batch(p, blockIdx.x % Groups, t);
        else
#endif
        if (p[1] != p[2])
            solve_batch(p, blockIdx.x % Groups, t);
        else
#endif
            prove_batch(p, blockIdx.x % Groups, t);
#elif defined(LIVE_TYPES)
        relate_batch(p, blockIdx.x % Groups, t);
#else
        Graph g(p, p, p);
        for (U c = blockIdx.x % Groups; c < g.stride; c += Groups) {
            propagate<true>(g, c, t, wide + blockIdx.x * 131072);
            __syncthreads();
        }
#endif
        if (!t) {
            ++m.completions;
            Signal(m.state).store(0, cuda::memory_order_release);
        }
        __syncthreads();
    }
}

int main() {
    Shared *queue = attach(true);
    cudaDeviceProp d{};
    CHECK(cudaGetDeviceProperties(&d, 0));
    int active = 0;
    CHECK(cudaOccupancyMaxActiveBlocksPerMultiprocessor(&active, serve, Threads, 0));
    if (!d.hostNativeAtomicSupported || !d.pageableMemoryAccess ||
        !d.pageableMemoryAccessUsesHostPageTables || !d.cooperativeLaunch ||
        active * d.multiProcessorCount < int(Slots * Groups))
        abort();
    cudaStream_t stream;
    CHECK(cudaStreamCreateWithFlags(&stream, cudaStreamNonBlocking));
    U *wide;
    CHECK(cudaMalloc(&wide, Slots * Groups * 131072ull * sizeof(U)));
    void *args[] = {&queue, &wide};
    CHECK(
        cudaLaunchCooperativeKernel((const void *)serve, Slots * Groups, Threads, args, 0, stream));
    puts("ready");
    fflush(stdout);
    if (getchar() != 'q' || queue->used)
        abort();
    for (auto &m : queue->boxes)
        Signal(m.state).store(2, cuda::memory_order_release);
    CHECK(cudaStreamSynchronize(stream));
    CHECK(cudaStreamDestroy(stream));
    CHECK(cudaFree(wide));
    unsigned long long count = 0;
    for (auto &m : queue->boxes)
        count += m.completions;
    printf("done %llu\n", count);
    if (munmap(queue, sizeof(Shared)))
        abort();
}
#else
#ifdef LIVE_BODIES
#define HD inline
#include "../hir-bodies/check.cuh"
#undef HD
#elif defined(LIVE_SELECTION)
#define HD inline
#include "../crate-proofs/prove.cuh"
#undef HD
extern "C" void host_prove(U *p) {
    for (U i = 0; i < p[2]; ++i)
        p[p[0] + i] = prove(p, p + 3 + i * 5);
}
#endif
using Clock = std::chrono::steady_clock;
static Shared *queue = nullptr;
static_assert(__atomic_always_lock_free(sizeof(U), nullptr));
extern "C" void live_start() {
    if (queue)
        abort();
    queue = attach(false);
}
static std::atomic<unsigned long long> submitted{0};
extern "C" void live_submit(U *data) {
#if defined(LIVE_TYPES) || defined(LIVE_PROOFS) || defined(LIVE_BODIES)
    U width = (data[2] + Threads - 1) / Threads;
    size_t words = data[1];
    size_t inputs = data[0];
#else
    U width = (data[4] + 31) / 32;
    size_t words = size_t(data[2]) * width;
    size_t inputs = data[1];
#endif
    U count = width < Groups ? width : Groups;
    if (inputs > data[0] || data[0] + words > Capacity || !queue || !count)
        abort();
    auto deadline = Clock::now() + std::chrono::seconds(10);
    U slot;
    for (;;) {
        U last = __atomic_load_n(&queue->used, __ATOMIC_RELAXED);
        if (Clock::now() > deadline)
            abort();
        if (last == (1u << Slots) - 1) {
            std::this_thread::yield();
            continue;
        }
        slot = __builtin_ctz(~last);
        if (__atomic_compare_exchange_n(&queue->used, &last, last | (1u << slot), true,
                                        __ATOMIC_ACQUIRE, __ATOMIC_RELAXED))
            break;
    }
    auto first = queue->boxes + slot * Groups;
    auto p = queue->arena[slot];
    memcpy(p, data, inputs * sizeof(U));
#if defined(LIVE_PROOFS) || defined(LIVE_TYPES) || defined(LIVE_BODIES)
    // An unwritten verdict must never look like a rejection or an old success.
    memset(p + inputs, 0xff, words * sizeof(U));
#endif
    for (U i = 0; i < count; i++)
        __atomic_store_n(&first[i].state, 1, __ATOMIC_RELEASE);
    for (U i = 0; i < count; i++) {
        while (__atomic_load_n(&first[i].state, __ATOMIC_ACQUIRE)) {
            if (Clock::now() > deadline) {
                fprintf(stderr, "GPU lifetime service timeout\n");
                abort();
            }
        }
    }
    memcpy(data + data[0], p + data[0], words * sizeof(U));
    submitted.fetch_add(count, std::memory_order_relaxed);
    __atomic_fetch_and(&queue->used, ~(1u << slot), __ATOMIC_RELEASE);
}
extern "C" unsigned long long live_stop() {
    if (!queue || munmap(queue, sizeof(Shared)))
        abort();
    queue = nullptr;
    return submitted.load();
}
#endif
