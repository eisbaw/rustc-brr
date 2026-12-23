// RUSTC_WRAPPER that compiles large straight-line function bodies outside rustc.
//
// rustc receives the same crate with those bodies replaced by calls. The guess
// of which bodies to replace is made here with a text scan, so rustc can start
// at once. A body worker checks and compiles the untouched source meanwhile.
// Nothing leaves this process before the worker has accepted every guess.
// Any doubt, on either side, runs the original rustc command instead.
#include "result.h"
#include <algorithm>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <elf.h>
#include <fcntl.h>
#include <poll.h>
#include <string>
#include <string_view>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <vector>
#include <dirent.h>
#include <signal.h>

using std::string;
using std::string_view;
static char **original;
static string stub_dir;
static std::vector<string> stub_files;
static pid_t rustc_pid = -1;
static const char *log_path = getenv("BODY_LOG");
static double now() {
    timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e3 + t.tv_nsec / 1e6;
}
static double born = now();
static void note(const string &s) {
    if (!log_path)
        return;
    int fd = open(log_path, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
    string line = s + "\n";
    if (fd >= 0 && write(fd, line.data(), line.size()) < 0) {}
    if (fd >= 0)
        close(fd);
}
static void clean() {
    for (auto it = stub_files.rbegin(); it != stub_files.rend(); ++it)
        if (unlink(it->c_str()) && (errno == EISDIR || errno == EPERM))
            rmdir(it->c_str());
}
[[noreturn]] static void plain(const char *why = nullptr) {
    if (rustc_pid > 0) {
        kill(rustc_pid, SIGKILL);
        waitpid(rustc_pid, nullptr, 0);
    }
    clean();
    if (why)
        note(string("fallback: ") + why);
    execvp(original[1], original + 1);
    perror("exec rustc");
    _exit(127);
}
static bool slurp(const string &path, string &out) {
    int fd = open(path.c_str(), O_RDONLY | O_CLOEXEC);
    struct stat st;
    if (fd < 0)
        return false;
    if (fstat(fd, &st) || !S_ISREG(st.st_mode)) {
        close(fd);
        return false;
    }
    out.resize(st.st_size);
    size_t got = 0;
    for (ssize_t r; got < out.size() && (r = read(fd, &out[got], out.size() - got)) > 0;)
        got += r;
    close(fd);
    return got == out.size();
}
static bool spill(const string &path, std::initializer_list<string_view> parts) {
    int fd = open(path.c_str(), O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
    if (fd < 0)
        return false;
    bool ok = true;
    for (auto p : parts)
        while (ok && !p.empty()) {
            ssize_t w = write(fd, p.data(), p.size());
            ok = w > 0;
            if (ok)
                p.remove_prefix(w);
        }
    return !close(fd) && ok;
}
static bool starts(string_view s, string_view p) { return s.substr(0, p.size()) == p; }

struct Guess {
    uint32_t file, open, close;
};

// Replace the bodies of candidate functions, keeping every line number.
static string outline(const string &s, const string &module, const string &tag, uint32_t file, unsigned least,
                      std::vector<Guess> &guesses, unsigned &arities) {
    static const string_view head = "\n#[inline]\npub const fn ";
    string out;
    out.reserve(s.size() / 4);
    size_t done = 0;
    for (size_t at = 0; (at = s.find(head, at)) != string::npos;) {
        size_t name = at + head.size(), paren = s.find('(', name), open = s.find(") {\n", name);
        at = name;
        if (paren == string::npos || open == string::npos || paren > open)
            continue;
        size_t close = s.find("\n}\n", open);
        if (close == string::npos)
            continue;
        size_t semis = 0, lines = 0;
        for (const char *p = s.data() + open + 3, *e = s.data() + close; (p = (const char *)memchr(p, '\n', e - p + 1)) && p <= e; ++p) {
            ++lines;
            semis += p[-1] == ';';
        }
        if (semis < least) {
            at = close;
            continue;
        }
        string names, sig, fn = s.substr(name, paren - name);
        unsigned n = 0;
        for (size_t p = paren + 1; p < open;) {
            size_t e = std::min(s.find(", ", p), open);
            string_view q(s.data() + p, e - p);
            if (starts(q, "mut "))
                q.remove_prefix(4);
            size_t colon = q.find(": ");
            if (colon == string_view::npos)
                return "";
            names += string(q.substr(0, colon)) + ", ";
            sig += string(q) + ", ";
            ++n;
            p = e + 2;
        }
        arities |= 1u << n;
        string sym = "gpu_" + tag + "_" + module + "_" + fn;
        out.append(s, done, name - done);
        out += fn + "(" + sig + ") { unsafe extern \"Rust\" { safe fn " + sym + "(" + sig +
               "); } ::core::intrinsics::const_eval_select((" + names + "), crate::__body_worker_const" + std::to_string(n) + ", " + sym + ") ";
        out.append(lines, '\n');
        out += "}\n";
        guesses.push_back({file, (uint32_t)open + 2, (uint32_t)close + 1});
        done = close + 3;
        at = close + 1;
    }
    if (!done)
        return "";
    out.append(s, done);
    return out;
}

// Rewrite a GNU archive with one more member and a complete symbol index.
static bool append_object(const string &path, const uint8_t *obj, size_t size) {
    string a;
    if (!slurp(path, a) || a.compare(0, 8, "!<arch>\n"))
        return false;
    auto be = [&](size_t p) { return (uint32_t)(uint8_t)a[p] << 24 | (uint32_t)(uint8_t)a[p + 1] << 16 | (uint32_t)(uint8_t)a[p + 2] << 8 | (uint8_t)a[p + 3]; };
    size_t body = 8;
    std::vector<uint32_t> offsets;
    string names;
    if (a.compare(8, 16, "/               ") == 0) {
        size_t len = strtoul(a.c_str() + 8 + 48, nullptr, 10), p = 68;
        uint32_t n = be(p);
        for (uint32_t i = 0; i < n; ++i)
            offsets.push_back(be(p + 4 + 4 * i));
        const char *s = a.data() + p + 4 + 4 * n;
        const char *e = s;
        for (uint32_t i = 0; i < n; ++i)
            e += strlen(e) + 1;
        names.assign(s, e);
        body = p + len + (len & 1);
    } else if (a.compare(8, 7, "/SYM64/") == 0)
        return false;
    size_t old = offsets.size();
    auto *eh = (const Elf64_Ehdr *)obj;
    auto *sh = (const Elf64_Shdr *)(obj + eh->e_shoff);
    auto *sym = (const Elf64_Sym *)(obj + sh[2].sh_offset);
    size_t count = sh[2].sh_size / sizeof *sym;
    for (size_t i = 1; i < count; ++i) {
        offsets.push_back(0);
        names += (const char *)obj + sh[3].sh_offset + sym[i].st_name;
        names += '\0';
    }
    size_t index = 4 + 4 * offsets.size() + names.size();
    names.append((8 - (index + 68 + 8 * 8 - body) % 8) % 8, '\0');
    index = 4 + 4 * offsets.size() + names.size();
    if (index & 1)
        names += '\0', ++index;
    int64_t delta = (int64_t)(68 + index) - (int64_t)body;
    size_t mine = a.size() + (a.size() & 1) + delta;
    if (mine + size > 0xffffffffu)
        return false;
    string head = "!<arch>\n";
    char h[61];
    snprintf(h, sizeof h, "%-16s%-12d%-6d%-6d%-8d%-10zu`\n", "/", 0, 0, 0, 0, index);
    head += h;
    auto put = [&](uint32_t x) {
        for (int k = 24; k >= 0; k -= 8)
            head += (char)(x >> k);
    };
    put((uint32_t)offsets.size());
    for (size_t i = 0; i < offsets.size(); ++i)
        put(i < old ? (uint32_t)(offsets[i] + delta) : (uint32_t)mine);
    head += names;
    snprintf(h, sizeof h, "%-16s%-12d%-6d%-6d%-8s%-10zu`\n", "bodies.o/", 0, 0, 0, "644", size);
    string tmp = path + ".body";
    if (!spill(tmp, {head, string_view(a).substr(body), a.size() & 1 ? "\n" : "", string_view(h, 60),
                     string_view((const char *)obj, size), size & 1 ? "\n" : ""}))
        return false;
    return !rename(tmp.c_str(), path.c_str());
}

static void mirror(const string &from, const string &to) {
    // Everything the crate may include by relative path, as links to the original.
    DIR *d = opendir(from.c_str());
    if (!d)
        return;
    while (dirent *e = readdir(d)) {
        string n = e->d_name;
        if (n == "." || n == "..")
            continue;
        string t = to + "/" + n;
        if (!symlink((from + "/" + n).c_str(), t.c_str()))
            stub_files.push_back(t);
    }
    closedir(d);
}

int main(int argc, char **argv) {
    original = argv;
    if (argc < 2)
        return 2;
    string name, out_dir, root, extra, tag, edition;
    bool lib = false, opt = false, link = false, meta = false, strict = true;
    std::vector<string> args;
    size_t root_at = 0;
    // Only flags known not to change what the bodies mean are accepted.
    for (int i = 2; i < argc; ++i) {
        string a = argv[i];
        auto value = [&](const char *flag, string &out) {
            string f = flag;
            if (a == f && i + 1 < argc) {
                args.push_back(a);
                out = a = argv[++i];
                return true;
            }
            if (starts(a, f + "=")) {
                out = a.substr(f.size() + 1);
                return true;
            }
            return false;
        };
        string x;
        if (value("--crate-name", name) || value("--out-dir", out_dir) || value("--edition", edition)) {
        } else if (value("--crate-type", x)) {
            if (x != "lib" && x != "rlib")
                plain();
            lib = true;
        } else if (value("--emit", x)) {
            link = ("," + x + ",").find(",link,") != string::npos;
            meta = ("," + x + ",").find(",metadata,") != string::npos;
        } else if (value("--cap-lints", x)) {
            strict = x != "allow";
        } else if (a == "-C" && i + 1 < argc) {
            args.push_back(a);
            a = x = argv[++i];
            if (starts(x, "opt-level="))
                opt = x == "opt-level=3" || x == "opt-level=2";
            else if (starts(x, "extra-filename="))
                extra = x.substr(15);
            else if (starts(x, "metadata="))
                tag = x.substr(9);
            else if (!starts(x, "embed-bitcode=no") && !starts(x, "strip=") && !starts(x, "codegen-units=") && !starts(x, "linker="))
                plain();
        } else if (value("--error-format", x) || value("--json", x) || value("--cfg", x) || value("--check-cfg", x) ||
                   value("--extern", x) || value("-L", x) || value("--color", x) || value("--diagnostic-width", x)) {
        } else if (a.size() > 3 && a[0] != '-' && a.compare(a.size() - 3, 3, ".rs") == 0 && root.empty()) {
            root = a;
            root_at = args.size();
        } else
            plain();
        args.push_back(a);
    }
    if (!lib || !opt || !link || !meta || root.empty() || out_dir.empty() || tag.empty() || (edition != "2021" && edition != "2024" && edition != "2018"))
        plain();
    const char *off = getenv("BODY_WORKER_OFF");
    if (off && *off)
        plain();
    string worker, self(4096, 0);
    if (const char *w = getenv("BODY_WORKER"))
        worker = w;
    else {
        self.resize(std::max<ssize_t>(0, readlink("/proc/self/exe", &self[0], self.size())));
        worker = self.substr(0, self.rfind('/') + 1) + "gpu";
    }
    for (char c : tag)
        if (!isalnum((unsigned char)c))
            plain();

    size_t slash = root.rfind('/');
    string dir = slash == string::npos ? "." : root.substr(0, slash), base = root.substr(slash == string::npos ? 0 : slash + 1);
    string main_text;
    if (!slurp(root, main_text))
        plain();
    // Out-of-line modules declared directly in the crate root.
    unsigned least = 9, arities = 0;
    std::vector<string> files, stubs, stems;
    std::vector<Guess> guesses;
    size_t weight = 0;
    for (size_t p = 0; p < main_text.size();) {
        size_t e = std::min(main_text.find('\n', p), main_text.size());
        string_view l(main_text.data() + p, e - p);
        p = e + 1;
        if (starts(l, "pub "))
            l.remove_prefix(4);
        if (!starts(l, "mod ") || l.back() != ';')
            continue;
        string m(l.substr(4, l.size() - 5)), text;
        if (!slurp(dir + "/" + m + ".rs", text))
            continue;
        string stub = outline(text, m, tag, (uint32_t)files.size(), least, guesses, arities);
        if (stub.empty())
            continue;
        weight += text.size() - stub.size();
        files.push_back(dir + "/" + m + ".rs");
        stubs.push_back(std::move(stub));
        stems.push_back(m);
    }
    if (weight < 200000)
        plain();
    double scanned = now();

    int result = memfd_create("bodies", 0), ready[2], errs[2];
    if (result < 0 || ftruncate(result, ResultBytes) || pipe2(ready, O_CLOEXEC) || pipe2(errs, O_CLOEXEC))
        plain("no shared memory");
    pid_t w = fork();
    if (w < 0)
        plain("fork");
    if (!w) {
        // Detached: device teardown must not delay Cargo.
        if (fork())
            _exit(0);
        setsid();
        int null = open("/dev/null", O_RDWR);
        dup2(null, 0);
        dup2(null, 1);
        const char *err = getenv("BODY_WORKER_LOG");
        int e = err ? open(err, O_WRONLY | O_CREAT | O_APPEND, 0644) : null;
        dup2(e, 2);
        fcntl(ready[1], F_SETFD, 0);
        setenv("CUDA_DEVICE_MAX_CONNECTIONS", "1", 0);
        std::vector<string> a = {worker, std::to_string(result), std::to_string(ready[1]), tag, std::to_string(least), strict ? "1" : "0"};
        a.insert(a.end(), files.begin(), files.end());
        std::vector<char *> p;
        for (auto &s : a)
            p.push_back(&s[0]);
        p.push_back(nullptr);
        execv(p[0], p.data());
        _exit(127);
    }
    waitpid(w, nullptr, 0);
    close(ready[1]);

    // The stub crate, next to the outputs.
    char real[4096];
    if (!realpath(dir.c_str(), real))
        plain("source directory");
    stub_dir = out_dir + "/.bodies-" + name + extra;
    mkdir(stub_dir.c_str(), 0755);
    stub_files.push_back(stub_dir);
    mirror(real, stub_dir);
    string traps;
    for (unsigned n = 0; n < 32; ++n)
        if (arities >> n & 1) {
            string g, p;
            for (unsigned i = 0; i < n; ++i) {
                g += "T" + std::to_string(i) + ",";
                p += "_:T" + std::to_string(i) + ",";
            }
            traps += " #[doc(hidden)] const fn __body_worker_const" + std::to_string(n) + "<" + g + ">(" + p +
                     ") { panic!(\"body compiled outside rustc is not available in const evaluation; rebuild with BODY_WORKER_OFF=1\") }";
        }
    bool ok = true;
    auto replace = [&](const string &file, std::initializer_list<string_view> parts) {
        string to = stub_dir + "/" + file;
        unlink(to.c_str());
        ok = ok && spill(to, parts);
    };
    replace(base, {main_text, traps, "\n"});
    for (size_t i = 0; i < files.size(); ++i)
        replace(stems[i] + ".rs", {stubs[i]});
    if (!ok)
        plain("cannot write stub");
    args[root_at] = stub_dir + "/" + base;
    const char *threads = getenv("BODY_FRONTEND_THREADS");
    for (string s : {string("-Zcrate-attr=feature(core_intrinsics, const_eval_select)"), string("-Zcrate-attr=allow(internal_features, improper_ctypes)"),
                     "-Zthreads=" + string(threads ? threads : "8"), "--remap-path-prefix=" + stub_dir + "=" + dir})
        args.push_back(s);
    double stubbed = now();
    rustc_pid = fork();
    if (!rustc_pid) {
        dup2(errs[1], 2);
        setenv("RUSTC_BOOTSTRAP", "1", 1);
        std::vector<char *> p = {argv[1]};
        for (auto &s : args)
            p.push_back(&s[0]);
        p.push_back(nullptr);
        execvp(p[0], p.data());
        _exit(127);
    }
    close(errs[1]);

    // Hold rustc's messages, including the early metadata notice, until every guess is accepted.
    string held;
    bool accepted = false, open_err = true;
    double verdict = 0;
    auto *res = (const Result *)mmap(nullptr, ResultBytes, PROT_READ, MAP_SHARED, result, 0);
    while (open_err || !accepted) {
        pollfd p[2] = {{open_err ? errs[0] : -1, POLLIN, 0}, {accepted ? -1 : ready[0], POLLIN, 0}};
        if (poll(p, 2, 60000) <= 0)
            plain("timeout");
        if (p[1].revents) {
            char c = 0;
            if (read(ready[0], &c, 1) != 1 || c != 1 || res->magic != ResultMagic)
                plain("worker failed");
            size_t g = 0;
            for (uint32_t i = 0; i < res->fns && g < guesses.size(); ++i) {
                const Entry &e = res->entry[i];
                if (e.file == guesses[g].file && e.open == guesses[g].open && !e.bad && e.close == guesses[g].close)
                    ++g;
            }
            if (g != guesses.size())
                plain(("rejected body in " + files[guesses[g].file] + " at byte " + std::to_string(guesses[g].open)).c_str());
            accepted = true;
            verdict = now();
        }
        if (p[0].revents) {
            char buf[65536];
            ssize_t r = read(errs[0], buf, sizeof buf);
            if (r <= 0)
                open_err = false;
            else
                held.append(buf, r);
        }
        if (accepted && !held.empty()) {
            // Diagnostics about the stub must not be shown. Only pass on artifact notices.
            size_t line;
            while ((line = held.find('\n')) != string::npos) {
                string l = held.substr(0, line + 1);
                held.erase(0, line + 1);
                if (l.find("\"level\":\"error") != string::npos)
                    plain("stub diagnostics");
                if (write(2, l.data(), l.size()) < 0)
                    return 1;
            }
        }
    }
    int status;
    waitpid(rustc_pid, &status, 0);
    rustc_pid = -1;
    if (!WIFEXITED(status) || WEXITSTATUS(status))
        plain("stub compilation failed");
    double compiled = now();
    string stem = out_dir + "/lib" + name + extra;
    if (!append_object(stem + ".rlib", (const uint8_t *)res + ObjectAt, res->object))
        plain("cannot extend rlib");
    // Dependency info names the stub files. Cargo needs the originals.
    string deps, info = out_dir + "/" + name + extra + ".d";
    if (slurp(info, deps)) {
        string fixed;
        size_t p = 0;
        for (size_t q; (q = deps.find(stub_dir, p)) != string::npos; p = q + stub_dir.size()) {
            fixed.append(deps, p, q - p);
            fixed += dir;
        }
        fixed.append(deps, p);
        if (!spill(info, {fixed}))
            plain("cannot fix dependency info");
    }
    clean();
    char line[512];
    snprintf(line, sizeof line,
             "%s %s guesses %zu scan %.1f stub %.1f verdict %.1f rustc %.1f end %.1f | worker init %.1f lex %.1f front %.1f back %.1f total %.1f",
             name.c_str(), res->backend, guesses.size(), scanned - born, stubbed - born, verdict - born, compiled - born, now() - born,
             res->init_ms, res->lex_ms, res->front_ms, res->back_ms, res->total_ms);
    note(line);
    return 0;
}
