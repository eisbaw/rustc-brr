// One thread, one socket, one independent device stream per slot. Never
// recycle an input or output buffer while a copy could still be pending.
#include "../crate-batch/protocol.hpp"
#include <chrono>
#include <condition_variable>
#include <csignal>
#include <mutex>
#include <thread>
#include <vector>
#include <poll.h>
#include <sys/stat.h>
#include <sys/eventfd.h>
#include <sys/syscall.h>
#include <cuda_runtime.h>
#include "../resident-mir/kernels.hpp"

using namespace std::chrono;
static long long now() {
    return duration_cast<microseconds>(steady_clock::now().time_since_epoch()).count();
}
#define CUDA(expr) do { cudaError_t e = (expr); if (e != cudaSuccess) { \
    fprintf(stderr, "GPU %s: %s\n", #expr, cudaGetErrorString(e)); _Exit(1); } } while (0)

static int wake;
static void stop(int) {
    // All workers observe readability. Leave the counter set until exit.
    uint64_t one = 1;
    int saved = errno;
    if (write(wake, &one, sizeof(one)) < 0 && errno != EAGAIN) _exit(1);
    errno = saved;
}

// Partial writes and trickled reads share a single absolute deadline per direction.
static bool transfer_bytes(int fd, void *data, size_t size, long long deadline, bool write) {
    auto p = static_cast<char *>(data);
    while (size) {
        auto left = deadline - now();
        if (left <= 0) return false;
        pollfd fds{fd, short(write ? POLLOUT : POLLIN), 0};
        int ready = poll(&fds, 1, int((left + 999)/1000));
        if (ready < 0 && errno == EINTR) continue;
        if (ready <= 0) return false;
        ssize_t n = write ? send(fd, p, size, MSG_NOSIGNAL) : recv(fd, p, size, 0);
        if (n < 0 && (errno == EINTR || errno == EAGAIN)) continue;
        if (n <= 0) return false;
        size -= n;
        p += n;
    }
    return true;
}

struct Service {
    int listener;
    UnitSchedule schedule;
    int slots;
    bool replay, serial;
    std::mutex gate, execution;
    std::condition_variable start;
    int arrived = 0, generation = 0;

    // Replay-only rendezvous after upload. Never delay natural builds.
    void synchronize_replay() {
        std::unique_lock lock(gate);
        int current = generation;
        if (++arrived == slots) {
            arrived = 0;
            ++generation;
            start.notify_all();
        } else if (!start.wait_for(lock, seconds(5), [&]{ return current != generation; })) {
            fprintf(stderr, "incomplete replay group\n");
            _Exit(1);
        }
    }
};

constexpr size_t InputBytes = MaxWords * sizeof(U);
constexpr size_t ScratchBytes = MaxInstances * Capacity::stride(MaxOps) * sizeof(U);
constexpr size_t DeviceBytes = InputBytes + sizeof(Arena) + ScratchBytes;

struct Slot {
    U *words, *device, *scratch;
    Result *out;
    Arena *arena;
    cudaStream_t stream;
    cudaEvent_t event;

    void init() {
        CUDA(cudaStreamCreateWithFlags(&stream, cudaStreamNonBlocking));
        CUDA(cudaEventCreateWithFlags(&event, cudaEventDisableTiming));
        CUDA(cudaMallocHost(&words, InputBytes));
        CUDA(cudaMallocHost(&out, sizeof(Result)));
        CUDA(cudaMalloc(&device, InputBytes));
        CUDA(cudaMalloc(&arena, sizeof(Arena)));
        CUDA(cudaMalloc(&scratch, ScratchBytes));
    }

    void wait() {
        CUDA(cudaEventRecord(event, stream));
        CUDA(cudaEventSynchronize(event));
    }

    void run(Service &server, int index, int fd) {
        auto arrival = now();
        Header header, expected;
        auto deadline = arrival + 1000000;
        if (!transfer_bytes(fd, &header, sizeof(header), deadline, false)
            || memcmp(header.version, expected.version, sizeof(header.version))
            || !header.bytes || header.bytes > InputBytes || header.bytes % sizeof(U)
            || !transfer_bytes(fd, words, header.bytes, deadline, false)
            || !valid(words, header.bytes / sizeof(U))) {
            fprintf(stderr, "slot %d rejected invalid or interrupted request\n", index);
            return;
        }
        Capacity cap;
        cap.include(words);
        auto dispatch = now();
        CUDA(cudaMemcpyAsync(device, words, header.bytes, cudaMemcpyHostToDevice, stream));
        if (server.replay) {
            wait();
            server.synchronize_replay();
        }
        std::unique_lock lock(server.execution, std::defer_lock);
        if (server.serial) lock.lock();
        auto launch = now();
        CUDA(launch_pipeline({device}, arena, scratch, cap, server.schedule, 1, stream));
        auto submitted = now();
        CUDA(cudaMemcpyAsync(out, &arena->out, HeaderBytes, cudaMemcpyDeviceToHost, stream));
        wait();
        if (server.serial) lock.unlock();
        bool ok = !out->error && out->size && out->size <= ObjectLimit;
        if (ok) {
            CUDA(cudaMemcpyAsync(out->bytes, arena->out.bytes, out->size, cudaMemcpyDeviceToHost, stream));
            wait();
        }
        auto completed = now();
        header.bytes = ok ? out->size : 0;
        deadline = completed + 1000000;
        bool sent = ok && transfer_bytes(fd, &header, sizeof(header), deadline, true)
                       && transfer_bytes(fd, out->bytes, out->size, deadline, true);
        if (!sent) fprintf(stderr, "slot %d request %llu failed, device status=%u\n",
                           index, (unsigned long long)header.nonce, out->error);
        printf("%llu %d 1 %lld %lld %lld %lld %lld %lld %d %ld\n",
               (unsigned long long)header.nonce, index, arrival, dispatch, launch, submitted,
               completed, now(), int(sent), syscall(SYS_gettid));
        fflush(stdout);
    }

    void serve(Service &server, int index) {
        CUDA(cudaSetDevice(0));
        for (;;) {
            pollfd fds[] = {{server.listener, POLLIN, 0}, {wake, POLLIN, 0}};
            int ready = poll(fds, 2, -1);
            if (!ready || (ready < 0 && errno == EINTR)) continue;
            if (ready < 0) { perror("stream poll"); _Exit(1); }
            if (fds[1].revents) break;
            int fd = accept4(server.listener, nullptr, nullptr, SOCK_CLOEXEC | SOCK_NONBLOCK);
            if (fd < 0 && (errno == EAGAIN || errno == EINTR)) continue;
            if (fd < 0) { perror("stream accept"); _Exit(1); }
            run(server, index, fd);
            close(fd);
        }
    }

    ~Slot() {
        CUDA(cudaFree(scratch));
        CUDA(cudaFree(arena));
        CUDA(cudaFree(device));
        CUDA(cudaFreeHost(words));
        CUDA(cudaFreeHost(out));
        CUDA(cudaEventDestroy(event));
        CUDA(cudaStreamDestroy(stream));
    }
};

int main(int argc, char **argv) {
    auto start = now();
    Service server{};
    if (argc != 3 || strlen(argv[1]) != 1 || argv[1][0] < '1' || argv[1][0] > '4'
        || (strcmp(argv[2], "live") && strcmp(argv[2], "replay") && strcmp(argv[2], "serial"))) {
        fprintf(stderr, "usage: streamd SLOTS(1..4) live|replay|serial\n");
        return 1;
    }
    if (!unit_schedule(server.schedule)) return 1;
    server.slots = argv[1][0] - '0';
    server.replay = strcmp(argv[2], "live") != 0;
    server.serial = !strcmp(argv[2], "serial");
    umask(0077);
    auto addr = address();
    server.listener = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (server.listener < 0 || bind(server.listener, (sockaddr*)&addr, sizeof(addr))
        || listen(server.listener, 64)) { perror("stream listen"); return 1; }
    wake = eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK);
    if (wake < 0) { perror("eventfd"); return 1; }
    signal(SIGTERM, stop);
    signal(SIGINT, stop);
    fprintf(stderr, "listening pid=%d slots=%d mode=%s pinned_bytes=%zu\n",
            getpid(), server.slots, argv[2], server.slots * (InputBytes + sizeof(Result)));
    std::vector<Slot> slots(server.slots);
    for (auto &slot : slots) slot.init();
    printf("ready %lld %zu %s\n", now()-start, server.slots * DeviceBytes, BATCH_VERSION);
    fflush(stdout);
    std::vector<std::thread> threads;
    for (int i = 0; i < server.slots; ++i)
        threads.emplace_back([&, i]{ slots[i].serve(server, i); });
    for (auto &thread : threads) thread.join();
    close(server.listener);
    unlink(addr.sun_path);
}
