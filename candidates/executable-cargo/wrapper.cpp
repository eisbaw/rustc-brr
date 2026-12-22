#include "../source-executable/client.hpp"
#include "../target-discovery/discovery.hpp"
#include <filesystem>
#include <fstream>

namespace fs = std::filesystem;
using direct::check;
using std::string;
using std::to_string;
using Args = std::vector<string>;

namespace {
string env(const char *key) {
    auto value = getenv(key);
    if (!value || !*value) throw std::runtime_error(string("missing ") + key);
    return value;
}

// Cargo parses Make-style dep-info. Limit this experiment to plain paths,
// including the paths supplied through environment dependencies.
string path(const char *key) {
    auto p = env(key);
    check(p[0] == '/' && p.find_first_not_of(
              "/._-0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz") == string::npos,
          "expected simple absolute path");
    return p;
}

string quote(const string &s) {
    string value = "\"";
    for (unsigned char c : s) {
        check(c >= 32 && c <= 126, "expected printable ASCII compiler command");
        if (c == '"' || c == '\\') value += '\\';
        value += c;
    }
    return value + '"';
}

void write_text(const string &file, const string &text) {
    direct::install(file, reinterpret_cast<const unsigned char *>(text.data()), text.size(), 0644);
}

string hex64(uint64_t value) {
    char text[17];
    snprintf(text, sizeof text, "%016llx", (unsigned long long)value);
    return text;
}

bool hex(const string &s, size_t n) {
    return s.size() == n && s.find_first_not_of("0123456789abcdef") == string::npos;
}

// Only Cargo's source-free queries execute rustc. In particular a command
// that appends a print option to a compile cannot enter this branch.
const char *probe(const Args &args) {
    static const Args target{
        "-", "--crate-name", "___", "--print=file-names", "--crate-type", "bin",
        "--crate-type", "rlib", "--crate-type", "dylib", "--crate-type", "cdylib",
        "--crate-type", "staticlib", "--crate-type", "proc-macro", "--print=sysroot",
        "--print=split-debuginfo", "--print=crate-name", "--print=cfg", "-Wwarnings"};
    if (args == Args{"-vV"}) return "version";
    if (args == Args{"--print=sysroot"}) return "sysroot";
    return args == target ? "target" : nullptr;
}

struct Action {
    string file, fields;

    Action(const string &kind, const string &cwd, int64_t begin, int argc, char **argv) {
        fields = "{\"kind\":" + quote(kind) + ",\"begin_us\":" + to_string(begin) +
                 ",\"cwd\":" + quote(cwd) + ",\"command\":[";
        for (int i = 1; i < argc; ++i) {
            if (i != 1) fields += ',';
            fields += quote(argv[i]);
        }
        fields += "]";
        file = path("GPU_ACTIONS") + "/action-XXXXXX.json";
        direct::File reserved{mkstemps(file.data(), 5)};
        check(reserved.fd >= 0, "cannot reserve action log");
    }

    void record(const string &extra) const { write_text(file, fields + extra + "}\n"); }
};

// The original experiment stays at eight targets. Only the throughput
// protocol may select one of the larger pre-registered graphs.
bool registered(const string &name) {
    string count = getenv("GPU_MODEL_COUNT") ? env("GPU_MODEL_COUNT") : "8";
    check(count == "8" || count == "32" || count == "64", "unregistered model count");
    if (name.size() < 6 || name.size() > 7 || name.compare(0, 5, "model") != 0 ||
        name.find_first_not_of("0123456789", 5) != string::npos)
        return false;
    int index = std::stoi(name.substr(5));
    return index < std::stoi(count) && name == "model" + to_string(index);
}

struct Bin {
    string name, source, output, dep_info, public_link;

    Bin(const Args &args, const string &cwd) {
        name = env("CARGO_BIN_NAME");
        check(registered(name) && env("CARGO_CRATE_NAME") == name &&
                  env("CARGO_PKG_NAME") == "models" && env("CARGO_PRIMARY_PACKAGE") == "1",
              "unexpected Cargo target");
        check(path("CARGO_MANIFEST_DIR") == cwd &&
                  path("CARGO_MANIFEST_PATH") == cwd + "/Cargo.toml",
              "wrong Cargo workspace");
        source = "src/bin/" + name + ".rs";
        check(fs::canonical(source) == cwd + "/" + source, "unexpected Rust source path");
        string release = path("CARGO_TARGET_DIR") + "/release";
        string out = release + "/deps";
        check(fs::canonical(out) == out, "unexpected target directory");

        // Match every argument of the pinned, dependency-free release job.
        // Metadata and the artifact hash are Cargo's only variable options.
        const string metadata = "metadata=", suffix = "extra-filename=-";
        check(args.size() == 29 && args[20].compare(0, metadata.size(), metadata) == 0 &&
                  hex(args[20].substr(metadata.size()), 16) &&
                  args[22].compare(0, suffix.size(), suffix) == 0 &&
                  hex(args[22].substr(suffix.size()), 16), "invalid Cargo artifact name");
        Args expected{
            "--crate-name", name, "--edition=2021", source, "--error-format=json",
            "--json=diagnostic-rendered-ansi,artifacts,future-incompat", "--crate-type", "bin",
            "--emit=dep-info,link", "-C", "opt-level=3", "-C", "embed-bitcode=no", "-C",
            "codegen-units=1", "--check-cfg", "cfg(docsrs,test)", "--check-cfg",
            "cfg(feature, values())", "-C", args[20], "-C", args[22], "--out-dir", out,
            "-C", "strip=debuginfo", "-L", "dependency=" + out};
        check(args == expected, "unsupported Cargo command");
        public_link = release + "/" + name;
        output = out + "/" + name + "-" + args[22].substr(suffix.size());
        dep_info = output + ".d";
    }

    void clear_old() const {
        // Cargo may already have unlinked the hashed binary. Its public
        // hard link survives a failed compile unless we invalidate it too.
        // Check the previous Cargo dep-info before touching public files.
        auto pub_dep = public_link + ".d";
        for (auto &file : {output, dep_info, public_link, pub_dep}) {
            auto status = fs::symlink_status(file);
            check(!fs::exists(status) || fs::is_regular_file(status), "unexpected output type");
        }
        if (fs::exists(public_link) || fs::exists(pub_dep)) {
            std::ifstream f(pub_dep);
            string line;
            check(std::getline(f, line) && line.rfind(public_link + ": ", 0) == 0 &&
                      (line + " ").find(" " + fs::absolute(source).string() + " ") != string::npos,
                  "unrecognized public artifact");
            fs::remove(public_link);
            fs::remove(pub_dep);
        }
        fs::remove(output);
        fs::remove(dep_info);
    }

    string dependencies(const string &driver, const string &worker) const {
        string deps = ": " + source + " " + driver + " " + worker + "\n\n";
        string text = dep_info + deps + output + deps + source + ":\n" +
                      driver + ":\n" + worker + ":\n\n";
        for (auto key : {"GPU_WHOLE_DIGEST", "GPU_SSA_MASK", "GPU_WHOLE_SERVER", "RUSTC_WRAPPER"})
            text += string("# env-dep:") + key + "=" + env(key) + "\n";
        if (getenv("GPU_MODEL_COUNT"))
            text += "# env-dep:GPU_MODEL_COUNT=" + env("GPU_MODEL_COUNT") + "\n";
        return text;
    }
};

void compile(const Bin &bin, const Action &log, const string &driver) {
    bin.clear_old();
    auto worker = path("GPU_WHOLE_SERVER");
    check(fs::is_regular_file(worker) && !access(worker.c_str(), X_OK) &&
              hex(env("GPU_WHOLE_DIGEST"), 64), "invalid worker identity");
    auto mask = env("GPU_SSA_MASK");
    check(mask.size() <= 2 && mask.find_first_not_of("0123456789") == string::npos &&
              std::stoi(mask) <= 31, "invalid GPU_SSA_MASK");
    string deps = bin.dependencies(driver, worker);
    auto raw = direct::input(bin.name, bin.source.c_str());
    auto p = direct::submit(raw);
    check(raw == direct::input(bin.name, bin.source.c_str()), "source changed during compilation");
    try {
        write_text(bin.dep_info, deps);
        direct::install(bin.output, p.file.data(), p.file.size(), 0755);
        log.record(",\"ok\":true,\"nonce\":" + to_string(p.nonce) +
                   ",\"request\":" + quote(hex64(p.request)) + ",\"object\":" + quote(hex64(p.object)) +
                   ",\"bytes\":" + to_string(p.file.size()) + ",\"end_us\":" + to_string(ipc::now()));
    } catch (...) {
        bin.clear_old();
        throw;
    }
    fprintf(stderr, "{\"$message_type\":\"artifact\",\"artifact\":\"%s\",\"emit\":\"dep-info\"}\n"
                    "{\"$message_type\":\"artifact\",\"artifact\":\"%s\",\"emit\":\"link\"}\n",
            bin.dep_info.c_str(), bin.output.c_str());
}
} // namespace

int main(int argc, char **argv) try {
    auto begin = ipc::now();
    if (argc == 2 && !strcmp(argv[1], "--version")) {
        puts(WHOLE_VERSION);
        return 0;
    }
    auto driver = path("RUSTC_WRAPPER");
    check(argc >= 3 && path("RUSTC") == argv[1] && driver == argv[0] &&
              fs::equivalent(driver, "/proc/self/exe"), "compiler or wrapper mismatch");
    Args args(argv + 2, argv + argc);
    string cwd = fs::current_path();
    if (auto name = probe(args)) {
        Action log("probe", cwd, begin, argc, argv);
        check(freopen("/dev/null", "r", stdin), "probe stdin");
        if (getenv("GPU_DISCOVERY")) {
            try {
                string digest = env("GPU_WHOLE_DIGEST");
                check(hex(digest, 64), "invalid discovery worker digest");
                bool hit = discovery::answer(path("GPU_DISCOVERY"), name, argv + 1, driver,
                                             path("GPU_WHOLE_SERVER"), digest);
                log.record(",\"discovery\":" + quote(hit ? "hit" : "miss") +
                           ",\"end_us\":" + to_string(ipc::now()));
                return 0;
            } catch (...) {
                log.record(",\"discovery\":\"error\",\"end_us\":" + to_string(ipc::now()));
                throw;
            }
        }
        log.record("");
        execv(argv[1], argv + 1);
        throw std::runtime_error("cannot run rustc probe");
    }
    Bin bin(args, cwd);
    Action log("selected", cwd, begin, argc, argv);
    log.fields += ",\"crate\":" + quote(bin.name) + ",\"output\":" + quote(bin.output) +
                  ",\"dep_info\":" + quote(bin.dep_info);
    log.record(",\"ok\":false");
    compile(bin, log, driver);
    return 0;
} catch (const std::exception &e) {
    fprintf(stderr, "error: executable-cargo: %s\n", e.what());
    return 1;
}
