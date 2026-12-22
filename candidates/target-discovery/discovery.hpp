#pragma once
#include "../source-executable/client.hpp"
#include <sys/file.h>
#include <sys/mman.h>
#include <sys/wait.h>

// A trusted local directory lives for exactly one benchmark service.
// The caller admits only complete, source-free probe argument lists.
namespace discovery {
using direct::check;
using std::string;
using std::to_string;

inline string tool(const string &path) {
    struct stat s{};
    check(!stat(path.c_str(), &s) && S_ISREG(s.st_mode) && !access(path.c_str(), X_OK),
          "missing discovery executable");
    return path + " " + to_string(s.st_dev) + " " + to_string(s.st_ino) + " " +
           to_string(s.st_size) + " " + to_string(s.st_mtim.tv_sec) + " " +
           to_string(s.st_mtim.tv_nsec) + " " + to_string(s.st_ctim.tv_sec) + " " +
           to_string(s.st_ctim.tv_nsec) + "\n";
}

inline string read_all(int fd) {
    struct stat s{};
    check(!fstat(fd, &s) && S_ISREG(s.st_mode) && s.st_size >= 0 && s.st_size <= 65536,
          "invalid discovery file");
    string data(size_t(s.st_size), '\0');
    size_t pos = 0;
    while (pos < data.size()) {
        auto n = pread(fd, data.data() + pos, data.size() - pos, pos);
        if (n < 0 && errno == EINTR) continue;
        check(n > 0, "short discovery file");
        pos += n;
    }
    return data;
}

// Capture the original command's two streams separately. Memory-backed
// files allow rustc to write either stream without blocking the other.
inline string run(char **argv) {
    direct::File out{memfd_create("probe-output", MFD_CLOEXEC)};
    direct::File err{memfd_create("probe-diagnostics", MFD_CLOEXEC)};
    check(out.fd >= 0 && err.fd >= 0, "cannot capture discovery probe");
    pid_t child = fork();
    check(child >= 0, "cannot start discovery probe");
    if (!child) {
        if (dup2(out.fd, STDOUT_FILENO) >= 0 && dup2(err.fd, STDERR_FILENO) >= 0)
            execv(argv[0], argv);
        _exit(127);
    }
    int status;
    pid_t done;
    do {
        done = waitpid(child, &status, 0);
    } while (done < 0 && errno == EINTR);
    check(done == child, "cannot wait for discovery probe");
    string errors = read_all(err.fd);
    if (!errors.empty()) fwrite(errors.data(), 1, errors.size(), stderr);
    check(errors.empty() && WIFEXITED(status) && WEXITSTATUS(status) == 0,
          "discovery probe failed or produced diagnostics");
    string reply = read_all(out.fd);
    check(!reply.empty(), "empty discovery reply");
    return reply;
}

// The checksum detects accidental damage. Executable identity and the exact
// arguments are also compared in full on each hit, before emitting any bytes.
inline string checksum(const string &body) {
    char text[18];
    snprintf(text, sizeof text, "%016llx\n",
             (unsigned long long)direct::fingerprint(body.data(), body.size()));
    return text;
}

inline bool answer(const string &directory, const char *name, char **argv, const string &driver,
                   const string &worker, const string &digest, string *observed = nullptr,
                   int64_t *probe_us = nullptr) {
    // Serialize first discovery across simultaneous Cargo invocations. No
    // extra lock file is needed, and the descriptor is replaced atomically.
    direct::File dir{open(directory.c_str(), O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)};
    struct stat owner{};
    check(dir.fd >= 0 && !fstat(dir.fd, &owner) && owner.st_uid == geteuid() &&
              !(owner.st_mode & 0022) && !flock(dir.fd, LOCK_EX),
          "expected private, owned discovery directory");
    auto identity = [&] {
        string key = "discovery1 " WHOLE_VERSION "\n" + tool(argv[0]) + tool(driver) +
                     tool(worker) + digest + "\n";
        // Every admitted argument is nonempty and contains no newline.
        for (auto arg = argv; *arg; ++arg) key += string(*arg) + "\n";
        return key + "\n";
    };
    string key = identity(), reply;
    direct::File entry{openat(dir.fd, name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)};
    bool hit = entry.fd >= 0;
    if (hit) {
        string data = read_all(entry.fd);
        check(data.size() > 17 + key.size() && data.compare(17, key.size(), key) == 0,
              "stale discovery descriptor");
        check(data.substr(0, 17) == checksum(data.substr(17)), "damaged discovery descriptor");
        reply = data.substr(17 + key.size());
    } else {
        check(errno == ENOENT, "cannot open discovery descriptor");
        auto started = ipc::now();
        reply = run(argv);
        if (probe_us) *probe_us = ipc::now() - started;
        check(identity() == key, "discovery tools changed during probe");
        string body = key + reply;
        string data = checksum(body) + body;
        check(data.size() <= 65536, "oversize discovery descriptor");
        direct::install(directory + "/" + name,
                        reinterpret_cast<const unsigned char *>(data.data()), data.size(), 0600);
    }
    if (observed) *observed = reply;
    check(fwrite(reply.data(), 1, reply.size(), stdout) == reply.size() && !fflush(stdout),
          "cannot write discovery reply");
    return hit;
}
} // namespace discovery
