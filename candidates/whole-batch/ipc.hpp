#pragma once
#include <cerrno>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <poll.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

// One connection, one request, one response. Trusted, same-user peers only.
// Options are per request. Never inherit the service process's experiment flags.
namespace ipc {
using Clock = std::chrono::steady_clock;
inline int64_t now() {
    return std::chrono::duration_cast<std::chrono::microseconds>(Clock::now().time_since_epoch())
        .count();
}
constexpr uint32_t Limit = 1024 * 1024;
enum Flag : uint32_t { Stack = 1, SerialPlan = 2, NoOpt = 4 };
constexpr unsigned PassShift = 3;
constexpr unsigned Probe = 256; // instrumented baseline with no new passes
constexpr unsigned PassBits = 31u << PassShift;
inline unsigned passes() {
    const char *s = getenv("GPU_SSA_MASK");
    if (!s) return 0;
    if (*s == '+') ++s;
    unsigned mask = 0;
    if (*s) {
        while (*s >= '0' && *s <= '9' && mask <= 31)
            mask = 10*mask + unsigned(*s++ - '0');
        if (!*s && mask <= 31) return mask ? mask << PassShift : Probe;
    }
    fprintf(stderr, "expected GPU_SSA_MASK from 0 to 31\n");
    exit(1);
}
struct Frame {
    char version[65] = WHOLE_VERSION;
    unsigned char reserved[3]{};
    uint32_t bytes = 0;
    uint64_t nonce = 0;
    int64_t sent = 0;
    uint32_t flags = 0, pad = 0;
};
static_assert(sizeof(Frame) == 96);

inline bool peer(int fd) {
    ucred creds{};
    socklen_t n = sizeof(creds);
    return !getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &creds, &n) && creds.uid == geteuid();
}

inline sockaddr_un address() {
    sockaddr_un addr{};
    addr.sun_family = AF_UNIX;
    auto path = getenv("GPU_WHOLE_SOCKET");
    if (!path || path[0] != '/' || strlen(path) >= sizeof(addr.sun_path)) {
        fprintf(stderr, "expected absolute GPU_WHOLE_SOCKET\n");
        exit(1);
    }
    strcpy(addr.sun_path, path);
    return addr;
}

// An absolute deadline also bounds slow partial requests during shutdown.
inline bool transfer(int fd, void *data, size_t size, int64_t deadline, bool writing) {
    auto p = static_cast<char *>(data);
    while (size) {
        auto left = deadline - now();
        if (left <= 0)
            return false;
        pollfd fds{fd, short(writing ? POLLOUT : POLLIN), 0};
        int ready = poll(&fds, 1, int((left + 999) / 1000));
        if (ready < 0 && errno == EINTR)
            continue;
        if (ready <= 0)
            return false;
        ssize_t n = writing ? send(fd, p, size, MSG_NOSIGNAL | MSG_DONTWAIT)
                            : recv(fd, p, size, MSG_DONTWAIT);
        if (n < 0 && (errno == EINTR || errno == EAGAIN))
            continue;
        if (n <= 0)
            return false;
        size -= n;
        p += n;
    }
    return true;
}
} // namespace ipc
