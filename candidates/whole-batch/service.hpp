#pragma once
#include <csignal>
#include <memory>
#include <mutex>
#include <sys/eventfd.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <thread>

namespace server {
int wake;
void stop(int) {
    // All slots observe the same readable descriptor and drain current work.
    int saved = errno;
    uint64_t one = 1;
    if (write(wake, &one, sizeof(one)) < 0 && errno != EAGAIN)
        _exit(1);
    errno = saved;
}

struct Service {
    int listener;
    bool serial;
    std::mutex gate;

    void run(int fd, Arena &arena, int slot) {
        using namespace ipc;
        int64_t accepted = now();
        auto deadline = accepted + 3000000;
        ipc::Frame h, expected;
        if (!peer(fd) || !transfer(fd, &h, sizeof(h), deadline, false) ||
            memcmp(h.version, expected.version, sizeof(h.version)) || h.bytes < sizeof(Header) ||
            h.bytes > Limit || h.bytes % 4 || !h.nonce ||
            (h.flags & ~(Stack | SerialPlan | NoOpt | PassBits | Probe)) ||
            ((h.flags & Probe) && (h.flags & PassBits)) || h.pad || h.reserved[0] || h.reserved[1] || h.reserved[2])
            fail("invalid resident envelope");
        std::vector<U> words(h.bytes / 4);
        if (!transfer(fd, words.data(), h.bytes, deadline, false))
            fail("incomplete resident request");
        auto received = now();
        std::unique_lock lock(gate, std::defer_lock);
        if (serial)
            lock.lock();
        auto begin = now();
        U magic = words[0], size = h.bytes;
        auto [obj, request, hash] = compile(arena, words, h.flags);
        auto complete = now();
        if (serial)
            lock.unlock();
        Wide receipt[]{request, hash};
        h.bytes = obj->size + sizeof(receipt);
        deadline = complete + 3000000;
        bool sent =
            transfer(fd, &h, sizeof(h), deadline, true) &&
            transfer(fd, const_cast<Elf64_Ehdr *>(&obj->header), obj->size, deadline, true) &&
            transfer(fd, receipt, sizeof(receipt), deadline, true);
        printf("request nonce=%llu slot=%d tid=%ld magic=%08x flags=%u request=%016llx "
               "object=%016llx upload=%u elf=%u used=%zu sent=%lld accepted=%lld "
               "received=%lld begin=%lld complete=%lld finish=%lld ok=%d\n",
               (unsigned long long)h.nonce, slot, syscall(SYS_gettid), magic, h.flags,
               (unsigned long long)request, (unsigned long long)hash, size, obj->size, arena.cursor,
               (long long)h.sent, (long long)accepted, (long long)received, (long long)begin,
               (long long)complete, (long long)now(), int(sent));
        fflush(stdout);
        if (!sent)
            fail("resident client disconnected");
    }

    void worker(Arena &arena, int slot) {
        CUDA(cudaSetDevice(0));
        for (;;) {
            pollfd fds[] = {{listener, POLLIN, 0}, {wake, POLLIN, 0}};
            int rc = poll(fds, 2, -1);
            if (rc < 0 && errno == EINTR)
                continue;
            if (rc <= 0) {
                perror("poll");
                _Exit(1);
            }
            if (fds[1].revents)
                break;
            int fd = accept4(listener, nullptr, nullptr, SOCK_CLOEXEC | SOCK_NONBLOCK);
            if (fd < 0 && (errno == EAGAIN || errno == EINTR))
                continue;
            if (fd < 0) {
                perror("accept");
                _Exit(1);
            }
            try {
                run(fd, arena, slot);
            } catch (const std::runtime_error &e) {
                // Invalid input is local. CUDA errors instead terminate the service.
                CUDA(cudaStreamSynchronize(arena.stream));
                fprintf(stderr, "resident rejected slot=%d: %s\n", slot, e.what());
            }
            close(fd);
        }
    }
};
} // namespace server
int serve(const char *slots, const char *mode) {
    using namespace server;
    if (strlen(slots) != 1 || *slots < '1' || *slots > '8' ||
        (strcmp(mode, "live") && strcmp(mode, "serial")))
        fail("--serve 1..8 live|serial");
    int n = *slots - '0';
    size_t bytes = getenv("GPU_WHOLE_LARGE") ? 640ull << 20 : 16ull << 20;
    umask(0077);
    auto addr = ipc::address();
    Service s{};
    s.serial = !strcmp(mode, "serial");
    s.listener = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (s.listener < 0 || bind(s.listener, (sockaddr *)&addr, sizeof(addr)) ||
        listen(s.listener, 64))
        fail(strerror(errno));
    wake = eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK);
    if (wake < 0)
        fail("eventfd");
    signal(SIGTERM, stop);
    signal(SIGINT, stop);
    printf("listening pid=%d version=%s\n", getpid(), WHOLE_VERSION);
    fflush(stdout);
    std::vector<std::unique_ptr<Arena>> arenas;
    std::vector<std::thread> pool;
    for (int i = 0; i < n; ++i) {
        arenas.emplace_back(new Arena(bytes));
        if (getenv("GPU_WHOLE_POISON")) {
            Arena &a = *arenas.back();
            CUDA(cudaMemsetAsync(a.base, 0xa5, bytes, a.stream));
            CUDA(cudaStreamSynchronize(a.stream));
            memset(a.reply, 0x55, ipc::Limit + 256);
        }
    }
    printf("ready slots=%d mode=%s device=%zu pinned=%zu\n", n, mode, n * bytes,
           size_t(n) * (2 * ipc::Limit + 256));
    fflush(stdout);
    for (int i = 0; i < n; ++i)
        pool.emplace_back([&, i] { s.worker(*arenas[i], i); });
    for (auto &t : pool)
        t.join();
    close(s.listener);
    if (unlink(addr.sun_path))
        fail("socket cleanup");
    return 0;
}
