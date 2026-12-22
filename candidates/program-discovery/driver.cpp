// Cargo's outer wrapper. Every source-bearing invocation keeps the original
// command, stdin and client. Only complete toolchain probes can return here.
#include "target-discovery/discovery.hpp"
#include <filesystem>

using direct::check;
using std::string;
using std::to_string;
using Args = std::vector<string>;
namespace fs = std::filesystem;

namespace {
string setting(const char *key) {
    auto value = getenv(key);
    if (!value)
        throw std::runtime_error(string("missing ") + key);
    return value;
}

string quote(const string &s) {
    string out = "\"";
    for (unsigned char c : s) {
        if (c == '"' || c == '\\')
            out += '\\';
        if (c < 32) {
            char escaped[7];
            snprintf(escaped, sizeof escaped, "\\u%04x", c);
            out += escaped;
        } else
            out += c;
    }
    return out + '"';
}

const char *probe(const Args &args) {
    static const Args target{"-",
                             "--crate-name",
                             "___",
                             "--print=file-names",
                             "--crate-type",
                             "bin",
                             "--crate-type",
                             "rlib",
                             "--crate-type",
                             "dylib",
                             "--crate-type",
                             "cdylib",
                             "--crate-type",
                             "staticlib",
                             "--crate-type",
                             "proc-macro",
                             "--print=sysroot",
                             "--print=split-debuginfo",
                             "--print=crate-name",
                             "--print=cfg",
                             "-Wwarnings"};
    if (args == Args{"-vV"})
        return "version";
    if (args == Args{"--print=sysroot"})
        return "sysroot";
    return args == target ? "target" : nullptr;
}

// Record only probe-relevant environment, excluding per-attempt paths such
// as CARGO_TARGET_DIR. JSON distinguishes unset, empty and embedded separators.
string environment() {
    string out = "{";
    for (const char *key : {"RUSTC",
                            "RUSTC_WRAPPER",
                            "RUSTC_WORKSPACE_WRAPPER",
                            "RUSTC_BOOTSTRAP",
                            "RUSTC_LOG",
                            "RUSTC_FORCE_UNSTABLE",
                            "RUSTFLAGS",
                            "RUSTUP_TOOLCHAIN",
                            "RUST_TARGET_PATH",
                            "RUST_SYSROOT",
                            "RUSTC_SYSROOT",
                            "SYSROOT",
                            "HOST",
                            "TARGET",
                            "CARGO_BUILD_TARGET",
                            "CARGO_BUILD_RUSTFLAGS",
                            "CARGO_ENCODED_RUSTFLAGS",
                            "CARGO_TARGET_AARCH64_UNKNOWN_LINUX_GNU_RUSTFLAGS",
                            "LD_LIBRARY_PATH",
                            "LD_PRELOAD",
                            "PATH",
                            "LANG",
                            "LC_ALL",
                            "GPU_WHOLE_SERVER",
                            "GPU_WHOLE_DIGEST",
                            "DISCOVERY_NEXT",
                            "DISCOVERY_RUSTC",
                            "DISCOVERY_SYSROOT",
                            "DISCOVERY_TARGET"}) {
        if (auto value = getenv(key)) {
            if (out.size() > 1)
                out += ',';
            out += quote(key) + ":" + quote(value);
        }
    }
    return out + "}";
}

string identity(const string &env, const string &next) {
    auto root = fs::canonical(setting("DISCOVERY_SYSROOT"));
    auto target = setting("DISCOVERY_TARGET");
    check(fs::canonical(setting("DISCOVERY_RUSTC")).parent_path().parent_path() == root,
          "compiler and sysroot disagree");
    auto lib = root / "lib/rustlib" / target / "lib";
    struct stat s{};
    check(!stat(lib.c_str(), &s) && S_ISDIR(s.st_mode), "missing discovery target libraries");
    string key = env + quote(root.string()) + " " + to_string(s.st_dev) + " " + to_string(s.st_ino) + " " +
                 to_string(s.st_ctim.tv_sec) + " " + to_string(s.st_ctim.tv_nsec);
    if (!next.empty())
        key += quote(discovery::tool(next));
    return key;
}

void record(const string &fields) {
    auto name = setting("DISCOVERY_LOG") + "/discovery-XXXXXX";
    direct::File fd{mkstemp(name.data())};
    check(fd.fd >= 0, "cannot create discovery action");
    auto data = fields + "}\n";
    check(write(fd.fd, data.data(), data.size()) == ssize_t(data.size()), "short discovery action");
}

void forward(char **argv, const string &next) {
    for (const char *key : {"DISCOVERY_RUSTC", "DISCOVERY_LOG", "DISCOVERY_NEXT", "DISCOVERY_SYSROOT",
                            "DISCOVERY_TARGET", "DISCOVERY_CACHE"})
        check(!unsetenv(key), "cannot remove discovery override");
    if (next.empty()) {
        check(!unsetenv("RUSTC_WRAPPER"), "cannot restore stock invocation");
        execv(argv[1], argv + 1);
    } else {
        check(!setenv("RUSTC_WRAPPER", next.c_str(), 1), "cannot restore compiler wrapper");
        argv[0] = const_cast<char *>(next.c_str());
        execv(argv[0], argv);
    }
    throw std::runtime_error(string("exec failed: ") + strerror(errno));
}
} // namespace

int main(int argc, char **argv) try {
    auto begin = ipc::now();
    if (argc == 2 && string(argv[1]) == "--version") {
        puts(WHOLE_VERSION);
        return 0;
    }
    check(argc >= 2 && argv[1] == setting("DISCOVERY_RUSTC"), "unexpected rustc");
    auto next = setting("DISCOVERY_NEXT");
    auto kind = probe(Args(argv + 2, argv + argc));
    string fields = "{\"begin_us\":" + to_string(begin) + ",\"command\":[";
    for (int i = 1; i < argc; ++i) {
        if (i > 1)
            fields += ',';
        fields += quote(argv[i]);
    }
    fields += "]";
    if (!kind) {
        record(fields + ",\"kind\":\"exec\"");
        forward(argv, next);
        return 1;
    }
    if (string(kind) == "target") {
        char c;
        check(read(STDIN_FILENO, &c, 1) == 0, "expected empty discovery stdin");
    }
    auto cache = setting("DISCOVERY_CACHE");
    auto env = environment();
    string reply, result;
    int64_t probe_us = 0;
    if (cache.empty()) {
        auto start = ipc::now();
        reply = discovery::run(argv + 1);
        probe_us = ipc::now() - start;
        check(fwrite(reply.data(), 1, reply.size(), stdout) == reply.size() && !fflush(stdout),
              "cannot send probe reply");
        result = "pass";
    } else {
        auto worker = next.empty() ? setting("DISCOVERY_RUSTC") : setting("GPU_WHOLE_SERVER");
        bool hit =
            discovery::answer(cache, kind, argv + 1, argv[0], worker, identity(env, next), &reply, &probe_us);
        result = hit ? "hit" : "miss";
    }
    record(fields + ",\"kind\":" + quote(kind) + ",\"result\":" + quote(result) +
           ",\"end_us\":" + to_string(ipc::now()) + ",\"probe_us\":" + to_string(probe_us) +
           ",\"env\":" + env + ",\"reply\":" + quote(reply));
    return 0;
} catch (const std::exception &error) {
    fprintf(stderr, "program-discovery: %s\n", error.what());
    return 1;
}
