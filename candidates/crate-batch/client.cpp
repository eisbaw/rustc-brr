#include "protocol.hpp"
#include "../resident-mir/object.hpp"
#include <sys/random.h>
#include <vector>

int main() {
    auto addr = address();
    Header request;
    std::vector<U> words;
    if (!read_request(words) || getrandom(&request.nonce, sizeof(Wide), 0) != sizeof(Wide)) {
        fprintf(stderr, "GPU invalid input or missing request identity\n");
        return 1;
    }
    // Paired control for the linked experiment. The frontend still runs at O3.
    if (const char *old = getenv("GPU_BATCH_ORIGINAL_SELECTOR")) {
        if (strcmp(old, "1") || words[4] != 3) {
            fprintf(stderr, "expected GPU_BATCH_ORIGINAL_SELECTOR=1 with opt-level=3\n");
            return 1;
        }
        words[4] = 0;
        fprintf(stderr, "GPU original selector\n");
    }
    request.bytes = words.size() * sizeof(U);
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0 || !timeouts(fd, 10) || connect(fd, (sockaddr*)&addr, sizeof(addr))) {
        perror("GPU batch connect");
        return 1;
    }
    Header response;
    if (!transmit(fd, &request, sizeof(request)) || !transmit(fd, words.data(), request.bytes)
        || !receive(fd, &response, sizeof(response))
        || memcmp(request.version, response.version, sizeof(request.version))
        || request.nonce != response.nonce || !response.bytes || response.bytes > ObjectLimit) {
        fprintf(stderr, "GPU batch request failed, invalid reply or incompatible worker\n");
        return 1;
    }
    std::vector<char> object(response.bytes);
    if (!receive(fd, object.data(), object.size())) {
        fprintf(stderr, "GPU incomplete reply\n");
        return 1;
    }
    close(fd);
    fprintf(stderr, "GPU batch nonce=%llu bytes=%u\n", (unsigned long long)request.nonce,
            response.bytes);
    return fwrite(object.data(), 1, object.size(), stdout) != object.size() || fflush(stdout);
}
