#pragma once
#include "../resident-mir/wire.hpp"
#include <cstdio>
#include <cstdlib>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

// One request per local connection. The build identifier covers the shared
// compiler sources as well as both ends of this protocol. No result cache.
struct Header {
    char version[65] = BATCH_VERSION;
    unsigned char reserved[3] = {};
    U bytes = 0;
    Wide nonce = 0;
};
static_assert(sizeof(Header) == 80);

inline sockaddr_un address() {
    sockaddr_un addr{};
    addr.sun_family = AF_UNIX;
    auto path = getenv("GPU_BATCH_SOCKET");
    if (!path || path[0] != '/' || strlen(path) >= sizeof(addr.sun_path)) {
        fprintf(stderr, "GPU_BATCH_SOCKET must be an absolute Unix socket path\n");
        exit(1);
    }
    strcpy(addr.sun_path, path);
    return addr;
}

inline bool timeouts(int fd, int seconds) {
    timeval timeout{seconds, 0};
    return !setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout))
        && !setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout));
}

inline bool receive(int fd, void *data, size_t size) {
    return recv(fd, data, size, MSG_WAITALL) == ssize_t(size);
}

inline bool transmit(int fd, const void *data, size_t size) {
    return send(fd, data, size, MSG_NOSIGNAL) == ssize_t(size);
}
