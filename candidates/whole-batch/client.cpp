#include "ipc.hpp"
#include <sys/random.h>
#include <vector>

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "--version")) {
        puts(WHOLE_VERSION);
        return 0;
    }
    using namespace ipc;
    Frame request;
    uint32_t header[6];
    if (argc != 1 || fread(header, 4, 6, stdin) != 6 || header[1] < 6 || header[1] > Limit / 4 ||
        getrandom(&request.nonce, 8, 0) != 8 || !request.nonce) {
        fprintf(stderr, "invalid whole request header or no nonce\n");
        return 1;
    }
    request.bytes = header[1] * 4;
    if (auto id = getenv("GPU_GRAPH_ID")) {
        char *end;
        unsigned long value = strtoul(id, &end, 10);
        if (!value || *end || value > UINT32_MAX || *id < '1' || *id > '9') {
            fprintf(stderr, "invalid GPU_GRAPH_ID\n");
            return 1;
        }
        request.pad = value;
    }
    request.flags = passes();
    if (getenv("GPU_TYPED_NO_OPT"))
        request.flags |= NoOpt;
    if (getenv("GPU_STACK_ONLY"))
        request.flags |= Stack;
    if (getenv("GPU_SERIAL_PLAN"))
        request.flags |= SerialPlan;
    std::vector<char> input(request.bytes);
    memcpy(input.data(), header, 24);
    if (fread(input.data() + 24, 1, input.size() - 24, stdin) != input.size() - 24 ||
        fgetc(stdin) != EOF || ferror(stdin)) {
        fprintf(stderr, "invalid whole request framing\n");
        return 1;
    }
    auto addr = address();
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    request.sent = now();
    timeval timeout{30, 0};
    if (fd < 0 || setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout)) ||
        connect(fd, (sockaddr *)&addr, sizeof(addr)) || !peer(fd)) {
        perror("whole batch connect");
        return 1;
    }
    int64_t deadline = request.sent + 30000000;
    Frame result;
    if (!transfer(fd, &request, sizeof(request), deadline, true) ||
        !transfer(fd, input.data(), input.size(), deadline, true) || shutdown(fd, SHUT_WR) ||
        !transfer(fd, &result, sizeof(result), deadline, false) || result.bytes <= 16 ||
        result.bytes > Limit + 16) {
        fprintf(stderr, "whole batch failed or incompatible service\n");
        return 1;
    }
    request.bytes = result.bytes;
    if (memcmp(&request, &result, sizeof(result))) {
        fprintf(stderr, "whole batch response identity mismatch\n");
        return 1;
    }
    std::vector<char> bytes(result.bytes);
    if (!transfer(fd, bytes.data(), bytes.size(), deadline, false)) {
        fprintf(stderr, "short whole batch reply\n");
        return 1;
    }
    close(fd);
    fprintf(stderr, "GPU resident nonce=%llu bytes=%u\n", (unsigned long long)request.nonce,
            result.bytes);
    return fwrite(bytes.data(), 1, bytes.size(), stdout) != bytes.size() || fflush(stdout);
}
