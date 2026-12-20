#include "protocol.hpp"
#include <cerrno>
#include <chrono>
#include <csignal>
#include <poll.h>
#include <sys/stat.h>
#include <vector>
#include <cuda_runtime.h>
#include "../resident-mir/kernels.hpp"

#define CUDA(expr) do { cudaError_t e = (expr); if (e != cudaSuccess) { \
    fprintf(stderr, "GPU %s: %s\n", #expr, cudaGetErrorString(e)); return 1; } } while (0)

using Clock = std::chrono::steady_clock;
static long long now() {
    return std::chrono::duration_cast<std::chrono::microseconds>(Clock::now().time_since_epoch()).count();
}

static volatile sig_atomic_t stopping = 0;
static void stop(int) { stopping = 1; }

struct Listener {
    int fd;
    const char *path;
    ~Listener() { close(fd); unlink(path); }
};

struct Job {
    Header header;
    int fd;
    long long arrival;

    bool read_input(U *words) {
        Header expected;
        return timeouts(fd, 1) && receive(fd, &header, sizeof(header))
            && !memcmp(header.version, expected.version, sizeof(header.version))
            && header.bytes && header.bytes <= MaxWords * sizeof(U) && header.bytes % sizeof(U) == 0
            && receive(fd, words, header.bytes) && valid(words, header.bytes / sizeof(U));
    }

    bool reply(const Result &out) {
        if (out.error || !out.size || out.size > ObjectLimit) return false;
        Header response = header;
        response.bytes = out.size;
        return transmit(fd, &response, sizeof(response)) && transmit(fd, out.bytes, out.size);
    }
};

// Bound both queueing and memory. A closed connection cancels its own reply.
// Once launched, its device work finishes with the rest of the batch.
int main(int argc, char **argv) {
    auto start = now();
    auto addr = address();
    char *end = nullptr;
    long capacity = argc == 3 ? strtol(argv[1], &end, 10) : 0;
    if (capacity < 1 || capacity > 16 || *end) {
        fprintf(stderr, "usage: batchd SLOTS(1..16) WAIT_US(0..100000)\n");
        return 1;
    }
    long delay = strtol(argv[2], &end, 10);
    if (delay < 0 || delay > 100000 || *end || !argv[2][0]) {
        fprintf(stderr, "invalid queue delay\n");
        return 1;
    }
    umask(0077);
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0 || bind(fd, (sockaddr*)&addr, sizeof(addr))) {
        perror("GPU batch bind");
        return 1;
    }
    Listener listener{fd, addr.sun_path};
    signal(SIGTERM, stop);
    signal(SIGINT, stop);
    std::vector<Job> jobs(capacity);
    std::vector<U> words(capacity * MaxWords);
    std::vector<Result> results(capacity);
    UnitSchedule schedule;
    if (!unit_schedule(schedule)) return 1;
    U *device;
    Arena *arena;
    U *scratch = nullptr;
    size_t reserved = 0;
    CUDA(cudaMalloc(&device, words.size() * sizeof(U)));
    CUDA(cudaMalloc(&arena, capacity * sizeof(Arena)));
    if (listen(fd, 64)) { perror("GPU batch listen"); return 1; }
    printf("ready %lld %zu %s\n", now()-start, capacity * sizeof(Arena) + words.size()*sizeof(U),
           BATCH_VERSION);
    fflush(stdout);
    while (!stopping) {
        U n = 0;
        while (n < capacity && !stopping) {
            long long wait = n ? jobs[0].arrival + delay - now() : 100000;
            if (wait < 0) wait = 0;
            timespec timeout{0, wait * 1000};
            pollfd fds{fd, POLLIN, 0};
            int ready = ppoll(&fds, 1, &timeout, nullptr);
            if (ready < 0 && errno == EINTR) continue;
            if (ready < 0) { perror("GPU batch poll"); return 1; }
            if (!ready) break;
            auto &job = jobs[n];
            job.fd = accept4(fd, nullptr, nullptr, SOCK_CLOEXEC);
            job.arrival = now();
            if (job.fd < 0 && errno == EINTR) continue;
            if (job.fd < 0) { perror("GPU batch accept"); return 1; }
            if (!job.read_input(words.data() + n * MaxWords)) {
                fprintf(stderr, "GPU rejected invalid or interrupted request\n");
                close(job.fd);
                if (n) break;
                continue;
            }
            ++n;
        }
        if (!n) continue;
        auto dispatch = now();
        Capacity cap;
        U bytes = 0;
        for (U i = 0; i < n; ++i) {
            cap.include(words.data() + i * MaxWords);
            if (bytes < jobs[i].header.bytes) bytes = jobs[i].header.bytes;
        }
        if (cap.bytes(n) > reserved) {
            if (scratch) CUDA(cudaFree(scratch));
            reserved = cap.bytes(n);
            CUDA(cudaMalloc(&scratch, reserved));
            fprintf(stderr, "GPU scratch bytes=%zu\n", reserved);
        }
        CUDA(cudaMemcpy2D(device, MaxWords * sizeof(U), words.data(), MaxWords * sizeof(U),
                          bytes, n, cudaMemcpyHostToDevice));
        auto launch = now();
        CUDA(launch_pipeline({device}, arena, scratch, cap, schedule, n));
        auto submitted = now();
        CUDA(download(results.data(), arena, n));
        auto completed = now();
        for (U i = 0; i < n; ++i) {
            auto &job = jobs[i];
            bool sent = job.reply(results[i]);
            close(job.fd);
            printf("%llu %u %u %lld %lld %lld %lld %lld %lld %d\n",
                   (unsigned long long)job.header.nonce, i, n, job.arrival, dispatch, launch,
                   submitted, completed, now(), int(sent));
        }
        fflush(stdout);
    }
    if (scratch) CUDA(cudaFree(scratch));
    CUDA(cudaFree(arena));
    CUDA(cudaFree(device));
}
