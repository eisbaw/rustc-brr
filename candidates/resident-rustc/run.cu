#include "vm.hpp"
#include <chrono>
#ifdef __CUDACC__
#include "native.hpp"
void check(cudaError_t s) { ensure(s == cudaSuccess, cudaGetErrorString(s)); }
__device__ L timer() {
    L t;
    asm volatile("mov.u64 %0, %%globaltimer;" : "=l"(t));
    return t;
}
#else
struct Bridge;
#endif
// Only explicitly requested final Cargo files can cross this boundary.
// The guest's private filesystem directory (including GPU7) stays on CUDA.
struct Product {
    char path[PathSize];
    U offset, size;
};
struct Guest {
    Vm vm;
    Bridge *bridge;
    L begin, end;
    Product products[3]; // dep-info, metadata, link request
    L nonce, receipt;
    bool empty;
};
#ifdef __CUDACC__
__device__ void compile_guest(Guest &g, U entry, L fuel) {
    auto &v = g.vm;
    g.begin = timer();
    v.run(entry, fuel);
    if (g.bridge && !v.exitcode && !v.trap) {
        int id = v.find_file("/program.idx");
        if (id >= 0) {
            auto &n = v.fs->nodes[id];
            if (n.kind == 4 && n.capacity && n.size <= sizeof(g.bridge->data)) {
                memcpy(g.bridge->data, v.data(n), n.size);
                g.bridge->size = n.size;
            }
        }
        int marker = v.find_file("/empty");
        if (marker >= 0 && g.nonce && id < 0) {
            auto &n = v.fs->nodes[marker];
            g.empty = n.kind == 4 && n.capacity && n.size == 1 && *v.data(n) == '1';
        }
        if (!g.bridge->size && !g.empty)
            v.trap = 105;
    }
    if (g.nonce) {
        for (auto &product : g.products) {
            if (!product.path[0] || v.trap || v.exitcode)
                break;
            int id = v.find_file(product.path);
            if (id < 0 || !v.fs->nodes[id].capacity || v.fs->nodes[id].kind != 4) {
                v.trap = 107;
                break;
            }
            auto &n = v.fs->nodes[id];
            product.size = n.size;
            product.offset = n.offset;
        }
        g.receipt = g.nonce ^ v.steps;
    }
    g.end = timer();
}

// Each block owns complete compiler instances. In graph mode the same
// lane also builds a dependency and installs its metadata on device.
__global__ void execute(Guest *guests, U entry, L fuel, bool graph) {
    Guest &target = guests[blockIdx.x];
    if (graph) {
        auto &dep = guests[blockIdx.x + gridDim.x];
        compile_guest(dep, entry, fuel);
        auto &v = dep.vm;
        auto &to = target.vm;
        int from = v.find_file("/result.rmeta");
        if (v.trap || v.exitcode || from < 0) {
            to.trap = 106;
            return;
        }
        auto &file = v.fs->nodes[from];
        int dest = to.make("/libbench_input.rmeta", 4);
        if (dest < 0 || !file.capacity || !file.size || file.size > OutputCapacity) {
            to.trap = 106;
            return;
        }
        auto &node = to.fs->nodes[dest];
        node.size = file.size;
        memcpy(to.data(node), v.data(file), file.size);
    }
    compile_guest(target, entry, fuel);
}
#endif
template <class T> T *allocate(size_t n, const T *src = nullptr) {
    T *p;
#ifdef __CUDACC__
    check(cudaMalloc(&p, n * sizeof(T)));
    if (src)
        check(cudaMemcpy(p, src, n * sizeof(T), cudaMemcpyHostToDevice));
    else
        check(cudaMemset(p, 0, n * sizeof(T)));
#else
    p = static_cast<T *>(calloc(n, sizeof(T)));
    ensure(p, "allocation");
    if (src)
        memcpy(p, src, n * sizeof(T));
#endif
    return p;
}
template <class T> T *upload(vector<T> &v) { return allocate<T>(v.size(), v.data()); }
template <class T> void receive(T *dst, T *src, U count) {
#ifdef __CUDACC__
    check(cudaMemcpy(dst, src, count * sizeof(T), cudaMemcpyDeviceToHost));
#else
    memcpy(dst, src, count * sizeof(T));
#endif
}
void copy_string(char *dst, const string &s) {
    ensure(s.size() < PathSize, "path too long");
    strcpy(dst, s.c_str());
}
void stage(Vm &v, Module &m, const fs::path &root, bool object, bool graph, bool dependency,
           const vector<string> &cargo_args = {}) {
    vector<B> blob;
    Files files{};
    vector<string> args{"rustc",
                        "--sysroot",
                        "/sys",
                        "--target",
                        "aarch64-unknown-linux-gnu",
                        "--edition=2021",
                        "--crate-name",
                        dependency ? "bench_input"
                        : graph    ? "tiny"
                                   : "sample"};
    if (object)
        args.insert(args.end(), {"--crate-type", "bin", "-O", "-Cembed-bitcode=no", "--emit=obj"});
    else
        args.insert(args.end(), {"--crate-type", "rlib", "--emit=metadata", "-o", "/result.rmeta"});
    if (graph && object)
        args.insert(args.end(), {"--extern", "bench_input=/libbench_input.rmeta"});
    if (dependency)
        args.insert(args.end(), {"-O", "-Cembed-bitcode=no"});
    args.push_back(dependency ? "/lib.rs" : graph ? "/main.rs" : "/test.rs");
    if (!cargo_args.empty())
        args = cargo_args;
    ensure(args.size() <= MaxArgs, "arguments");
    for (auto &arg : args)
        copy_string(files.argv[files.argc++], arg);
    files.nodes[0].kind = 3;
    files.count = 1;
    files.fd[3].file = 1;
    copy_string(files.nodes[0].path, "/");
    ensure(!fs::is_symlink(root), "VFS input must be a directory");
    for (auto &file : fs::recursive_directory_iterator(root)) {
        ensure(!file.is_symlink() && files.count < MaxNodes, "VFS input");
        auto &node = files.nodes[files.count++];
        string path = "/" + file.path().lexically_relative(root).string();
        ensure(path != "/libbench_input.rmeta" && path != "/program.idx" &&
                   path != "/result.rmeta" && path != "/result.o" && path != "/empty",
               "reserved VFS output");
        copy_string(node.path, path);
        node.kind = file.is_directory() ? 3 : 4;
        if (node.kind == 4) {
            ensure(file.is_regular_file(), "VFS regular files only");
            Reader r(file.path());
            ensure(blob.size() + r.bytes.size() < 1ull << 31, "blob size");
            node.offset = blob.size();
            node.size = r.bytes.size();
            blob.insert(blob.end(), r.bytes.begin(), r.bytes.end());
        }
    }
    ensure(!blob.empty(), "empty input");
    v.fs = allocate<Files>(1, &files);
    v.blob = upload(blob);
    v.output = allocate<B>(OutputCapacity * OutputSlots);
    v.limit = m.limit;
    v.pages = m.memory.size() / 65536;
    v.memory = allocate<B>(65536ull * v.limit);
#ifdef __CUDACC__
    check(cudaMemcpy(v.memory, m.memory.data(), m.memory.size(), cudaMemcpyHostToDevice));
#else
    memcpy(v.memory, m.memory.data(), m.memory.size());
#endif
    v.globals = upload(m.globals);
    v.values = allocate<L>(MaxValues);
    v.labels = allocate<Label>(MaxLabels);
    v.frames = allocate<Frame>(MaxFrames);
}

// The private Cargo transport receives normalized arguments from driver.py.
// Keep target and codegen options closed even when invoked directly.
bool check_bin_metadata(const vector<string> &args, bool link) {
    ensure(args.size() > 8 && args[1] == "--sysroot" && args[3] == "--target" &&
               args[4] == "aarch64-unknown-linux-gnu" &&
               args[5] == "-Zcross-crate-inline-threshold=never" &&
               fs::path(args.back()).is_absolute() && fs::path(args.back()).extension() == ".rs",
           "Cargo target");
    bool bin = false;
    size_t end = args.size() - 1;
    if (link)
        ensure(args[--end] == "-Zno-link", "Cargo link mode");
    for (size_t j = 6; j < end; ++j) {
        auto &key = args[j];
        if (key == "--edition=2018" || key == "--edition=2021" || key == "--edition=2024" ||
            key == "--error-format=json" || key == "--emit=dep-info,link" ||
            key == "--emit=dep-info,metadata" || key == "--emit=dep-info,metadata,link" ||
            key == "--json=diagnostic-rendered-ansi,artifacts,future-incompat")
            continue;
        ensure(++j < end && !args[j].empty() && args[j][0] != '@' && args[j][0] != '-',
               "Cargo argument value");
        auto &value = args[j];
        if (key == "-C")
            ensure(value == "opt-level=3" || value == "embed-bitcode=no" ||
                       value == "codegen-units=16" || value == "strip=debuginfo" ||
                       value.rfind("metadata=", 0) == 0 || value.rfind("extra-filename=", 0) == 0,
                   "Cargo codegen option");
        else if (key == "--crate-type") {
            bin = value == "bin";
            ensure(bin || value == "lib" || value == "rlib", "Cargo crate type");
        } else
            ensure(key == "--crate-name" || key == "--extern" || key == "--check-cfg" ||
                       key == "--cfg" || key == "--cap-lints" || key == "--out-dir" || key == "-L",
                   "Cargo option");
    }
    return bin && !link;
}

void publish(const fs::path &path, const vector<B> &buf, bool allow_empty = false) {
    ensure(allow_empty || !buf.empty(), "missing compiler output");
    ofstream result(path, ios::binary);
    result.write((char *)buf.data(), buf.size());
    result.close();
    ensure(bool(result), "output write");
}

int main(int argc, char **argv) try {
    bool cargo = argc >= 9 && (!strcmp(argv[1], "cargo-link") || !strcmp(argv[1], "cargo-check"));
    ensure(cargo || (argc >= 4 && argc <= 10 && argc % 2 == 0),
           "usage: guest metadata|object|graph input output [input output]...");
    bool graph = !strcmp(argv[1], "graph");
    bool object = graph || !strcmp(argv[1], "cargo-link") || !strcmp(argv[1], "object");
    ensure(cargo || object || !strcmp(argv[1], "metadata"), "unsupported compilation mode");
    using clock = chrono::steady_clock;
    auto begin = clock::now();
    size_t count = cargo ? 1 : (argc - 2) / 2;
    ensure(!graph || count <= 2, "graph capacity");
    // Reserve disjoint publication paths before any guest is staged.
    vector<fs::path> outputs;
    for (size_t i = 0; i < count; ++i) {
        fs::path requested = fs::absolute(argv[i * 2 + 3]);
        auto parent = fs::canonical(requested.parent_path());
        auto dest = parent / requested.filename();
        ensure(fs::is_directory(parent) && requested.has_filename() &&
                   !fs::exists(fs::symlink_status(dest)),
               "output must be fresh");
        ensure(find(outputs.begin(), outputs.end(), dest) == outputs.end(), "duplicate output");
        outputs.push_back(dest);
    }
    Module m;
    vector<Guest> guests(graph ? 2 * count : count);
    vector<string> cargo_args;
    bool bin_metadata = false;
    if (cargo) {
        auto &g = guests.front();
        g.nonce = stoull(argv[4]);
        ensure(g.nonce, "missing request ID");
        int j = 5;
        for (; j < argc && strcmp(argv[j], "--"); ++j) {
            fs::path path(argv[j]);
            auto ext = path.extension();
            ensure(j < 8 && path.is_absolute() &&
                       (ext == ".d" || ext == ".rmeta" || ext == ".rlink"),
                   "invalid output request");
            copy_string(g.products[j - 5].path, path.string());
        }
        ensure(j >= 7 && j + 1 < argc, "invalid Cargo request");
        cargo_args.push_back("rustc");
        cargo_args.insert(cargo_args.end(), argv + j + 1, argv + argc);
        bin_metadata = check_bin_metadata(cargo_args, object);
    }
    auto ops = upload(m.code);
    auto table = upload(m.table);
    auto functions = upload(m.functions);
#ifdef __CUDACC__
    vector<Backend *> native;
#else
    ensure(!object && !cargo, "use CUDA for native compilation or Cargo");
#endif
    for (size_t i = 0; i < count; ++i) {
        auto &v = guests[i].vm;
        v.ops = ops;
        v.table = table;
        v.fn = functions;
        v.size = m.table.size();
        stage(v, m, argv[i * 2 + 2], object, graph, false, cargo_args);
        if (graph) {
            auto &dep = guests[count + i].vm;
            dep.ops = ops;
            dep.table = table;
            dep.fn = functions;
            dep.size = m.table.size();
            stage(dep, m, argv[i * 2 + 2], false, true, true);
        }
#ifdef __CUDACC__
        if (object) {
            guests[i].bridge = allocate<Bridge>(1);
            native.push_back(reserve_backend(guests[i].bridge));
        }
#endif
    }
    L fuel = 10000000000ull;
    if (const char *n = getenv("GUEST_FUEL"))
        fuel = stoull(n);
    auto *machine = upload(guests);
    auto loaded = clock::now();
#ifdef __CUDACC__
    execute<<<count, 1>>>(machine, m.start, fuel, graph);
    check(cudaGetLastError());
    for (auto *b : native)
        enqueue_backend(b);
    check(cudaDeviceSynchronize());
#else
    for (size_t i = 0; i < count; ++i)
        machine[i].vm.run(m.start, fuel);
#endif
    auto end = clock::now();
    receive(guests.data(), machine, guests.size());
    FILE *metrics = cargo ? stdout : stderr;
    bool failed = false;
    for (size_t i = 0; i < guests.size(); ++i) {
        auto &g = guests[i];
        auto &v = g.vm;
        Files files{};
        // Native requests publish only diagnostics and the final ELF. In
        // particular the private VFS index and its size never cross back.
        if (object || cargo) {
            receive(&files.log_size, &v.fs->log_size, 1);
            ensure(files.log_size <= sizeof(files.log), "diagnostic capacity");
            if (files.log_size)
                receive(files.log, v.fs->log, files.log_size);
        } else {
            receive(&files, v.fs, 1);
        }
        fwrite(files.log, 1, files.log_size, stderr);
        if (cargo) {
            ensure(g.receipt == (g.nonce ^ v.steps) && g.nonce && g.end > g.begin,
                   "missing CUDA receipt");
            fprintf(metrics, "request=%llu empty=%u ", g.nonce, unsigned(g.empty));
        }
        fprintf(metrics,
                "guest=%zu status=%u trap=%u steps=%llu calls=%u depth=%u pages=%u pc=%u opcode=%u "
                "last=%s begin_ns=%llu end_ns=%llu\n",
                i, v.exitcode, v.trap, v.steps, v.called, v.high, v.pages, v.pc,
                v.pc ? m.code.at(v.pc - 1).code : 0, imports[v.service], g.begin, g.end);
        if (v.trap || v.exitcode) {
            failed = true;
            continue;
        }
        if (i >= count)
            continue;
        vector<B> buf;
        if (object && !g.empty) {
#ifdef __CUDACC__
            buf = final_elf(native[i]);
#endif
        } else if (!cargo)
            for (U j = 0; j < files.count; ++j) {
                auto &node = files.nodes[j];
                if (node.capacity && node.kind == 4 && !strcmp(node.path, "/result.rmeta")) {
                    ensure(node.size <= OutputCapacity, "metadata capacity");
                    buf.resize(node.size);
                    receive(buf.data(), v.output + node.offset, node.size);
                }
            }
        const auto &dest = outputs[i];
        ensure(fs::create_directory(dest), "output directory");
        if (!cargo || (object && !g.empty))
            publish(dest / (object ? "result.o" : "result.rmeta"), buf);
        for (auto &product : g.products) {
            if (!product.path[0])
                break;
            ensure(product.size <= OutputCapacity &&
                       product.offset % OutputCapacity == 0 &&
                       product.offset / OutputCapacity < OutputSlots,
                   "invalid Cargo product");
            buf.resize(product.size);
            if (product.size)
                receive(buf.data(), v.output + product.offset, product.size);
            auto name = fs::path(product.path).filename();
            publish(dest / name, buf, bin_metadata && name.extension() == ".rmeta");
        }
    }
    fprintf(metrics, "load_ms=%.2f run_ms=%.2f publish_ms=%.2f\n",
            chrono::duration<double, milli>(loaded - begin).count(),
            chrono::duration<double, milli>(end - loaded).count(),
            chrono::duration<double, milli>(clock::now() - end).count());
    return failed ? 1 : 0;
} catch (const exception &e) {
    fprintf(stderr, "resident compiler: %s\n", e.what());
    return 2;
}
