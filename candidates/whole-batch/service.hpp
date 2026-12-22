#pragma once
#include <csignal>
#include <memory>
#include <mutex>
#include <sys/eventfd.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <thread>

#ifdef GPU_COMPILER_PROGRAM
#include "../compiler-program/dispatch.hpp"
#endif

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

// Do not consume the connection. A slot will accept it after initialization.
bool pending(int listener) {
    pollfd fds[] = {{listener, POLLIN, 0}, {wake, POLLIN, 0}};
    int rc;
    do {
        rc = poll(fds, 2, -1);
    } while (rc < 0 && errno == EINTR);
    if (rc < 0) {
        perror("poll");
        _Exit(1);
    }
    if (fds[1].revents)
        return false;
    if (!(fds[0].revents & POLLIN)) {
        fprintf(stderr, "resident listener error: %d\n", fds[0].revents);
        _Exit(1);
    }
    return true;
}

template<class Compiler> struct Service {
    Compiler &compiler;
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
            ((h.flags & Probe) && (h.flags & PassBits)) ||
#ifndef GPU_GRAPH_XID
            h.pad ||
#endif
            h.reserved[0] || h.reserved[1] || h.reserved[2])
            fail("invalid resident envelope");
        std::vector<U> words(h.bytes / 4);
        if (!transfer(fd, words.data(), h.bytes, deadline, false))
            fail("incomplete resident request");
#ifdef GPU_COMPILER_PROGRAM
#ifdef GPU_GRAPH_XID
        if (graph_store::control(fd,h,words)) return;
        graph_store::Lease lease(h.pad,words[0]);
#endif
        if (libraryRequest(fd,h,words,slot,accepted,now())) return;
#endif
        auto received = now();
        std::unique_lock lock(gate, std::defer_lock);
        if (serial)
            lock.lock();
        auto begin = now();
        U magic = words[0], size = h.bytes;
        auto [obj, request, hash] = compiler(arena, words, h.flags, h.nonce, received);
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
               "%s=%016llx upload=%u %s=%u used=%zu sent=%lld accepted=%lld "
               "received=%lld begin=%lld complete=%lld finish=%lld ok=%d\n",
               (unsigned long long)h.nonce, slot, syscall(SYS_gettid), magic, h.flags,
               (unsigned long long)request, magic == constants::Magic ? "interface" : "object",
               (unsigned long long)hash, size, magic == constants::Magic ? "metadata" : "elf",
               obj->size, arena.cursor, (long long)h.sent, (long long)accepted, (long long)received,
               (long long)begin, (long long)complete, (long long)now(), int(sent));
        fflush(stdout);
        if (!sent)
            fail("resident client disconnected");
    }

    void worker(Arena &arena, int slot) {
        arena.activate();
        while (pending(listener)) {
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
                arena.drain();
                fprintf(stderr, "resident rejected slot=%d: %s\n", slot, e.what());
            }
            close(fd);
        }
    }
};
} // namespace server
template<class Compiler> int serve(const char *slots, const char *mode, Compiler &compiler) {
    using namespace server;
    if (strlen(slots) != 1 || *slots < '1' || *slots > '8' ||
        (strcmp(mode, "live") && strcmp(mode, "serial") && strcmp(mode, "deferred")))
        fail("--serve 1..8 live|serial|deferred");
    int n = *slots - '0';
    size_t bytes = getenv("GPU_WHOLE_LARGE") ? 640ull << 20 : 16ull << 20;
#ifdef __CUDACC__
    if (cold::packing_limit() && getenv("GPU_WHOLE_LARGE"))
        bytes = 192ull << 20;
#else
    if (getenv("GPU_COLD_PACK") || getenv("GPU_COLD_OP_LIMIT"))
        fail("compact scratch requires CUDA");
#endif
    umask(0077);
    auto addr = ipc::address();
    Service<Compiler> s{compiler};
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
    auto cleanup = [&] {
        close(s.listener);
        if (unlink(addr.sun_path))
            fail("socket cleanup");
    };
    if (!strcmp(mode, "deferred") && !pending(s.listener)) {
        cleanup();
        puts("idle mode=deferred");
        return 0;
    }
    auto init = ipc::now();
    std::vector<std::unique_ptr<Arena>> arenas;
    std::vector<std::thread> pool;
#ifdef __CUDACC__
    cold::Storage storage;
#endif
    for (int i = 0; i < n; ++i) {
#ifdef __CUDACC__
        arenas.emplace_back(new Arena(bytes, &storage));
#else
        arenas.emplace_back(new Arena(bytes));
#endif
        if (getenv("GPU_WHOLE_POISON")) {
            arenas.back()->poison();
        }
    }
#ifdef __CUDACC__
    storage.ready();
#endif
    printf("startup begin_us=%lld ready_us=%lld\n", (long long)init, (long long)ipc::now());
    Arena::ready(n, mode, bytes);
    fflush(stdout);
    for (int i = 0; i < n; ++i)
        pool.emplace_back([&, i] { s.worker(*arenas[i], i); });
    for (auto &t : pool)
        t.join();
#ifdef __CUDACC__
    storage.drained();
#endif
    cleanup();
    return 0;
}
