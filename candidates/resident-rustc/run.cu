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
struct Guest {
    Vm vm;
    Bridge *bridge;
    L begin, end;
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
        if (!g.bridge->size)
            v.trap = 105;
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
void stage(Vm &v, Module &m, const fs::path &root, bool object, bool graph, bool dependency) {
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
                   path != "/result.rmeta" && path != "/result.o",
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

int main(int argc, char **argv) try {
    ensure(argc >= 4 && argc <= 10 && argc % 2 == 0,
           "usage: guest metadata|object|graph input output [input output]...");
    bool graph = !strcmp(argv[1], "graph");
    bool object = graph || !strcmp(argv[1], "object");
    ensure(object || !strcmp(argv[1], "metadata"), "unsupported compilation mode");
    using clock = chrono::steady_clock;
    auto begin = clock::now();
    size_t count = (argc - 2) / 2;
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
    auto ops = upload(m.code);
    auto table = upload(m.table);
    auto functions = upload(m.functions);
#ifdef __CUDACC__
    vector<Backend *> native;
#else
    ensure(!object, "use CUDA for native compilation");
#endif
    for (size_t i = 0; i < count; ++i) {
        auto &v = guests[i].vm;
        v.ops = ops;
        v.table = table;
        v.fn = functions;
        v.size = m.table.size();
        stage(v, m, argv[i * 2 + 2], object, graph, false);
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
    bool failed = false;
    for (size_t i = 0; i < guests.size(); ++i) {
        auto &g = guests[i];
        auto &v = g.vm;
        Files files{};
        // Native requests publish only diagnostics and the final ELF. In
        // particular the private VFS index and its size never cross back.
        if (object) {
            receive(&files.log_size, &v.fs->log_size, 1);
            ensure(files.log_size <= sizeof(files.log), "diagnostic capacity");
            if (files.log_size)
                receive(files.log, v.fs->log, files.log_size);
        } else {
            receive(&files, v.fs, 1);
        }
        fwrite(files.log, 1, files.log_size, stderr);
        fprintf(stderr,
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
        if (object) {
#ifdef __CUDACC__
            buf = final_elf(native[i]);
#endif
        } else
            for (U j = 0; j < files.count; ++j) {
                auto &node = files.nodes[j];
                if (node.capacity && node.kind == 4 && !strcmp(node.path, "/result.rmeta")) {
                    ensure(node.size <= OutputCapacity, "metadata capacity");
                    buf.resize(node.size);
                    receive(buf.data(), v.output + node.offset, node.size);
                }
            }
        ensure(!buf.empty(), "missing compiler output");
        const auto &dest = outputs[i];
        ensure(fs::create_directory(dest), "output directory");
        ofstream result(dest / (object ? "result.o" : "result.rmeta"), ios::binary);
        result.write((char *)buf.data(), buf.size());
        result.close();
        ensure(bool(result), "output write");
    }
    fprintf(stderr, "load_ms=%.2f run_ms=%.2f publish_ms=%.2f\n",
            chrono::duration<double, milli>(loaded - begin).count(),
            chrono::duration<double, milli>(end - loaded).count(),
            chrono::duration<double, milli>(clock::now() - end).count());
    return failed ? 1 : 0;
} catch (const exception &e) {
    fprintf(stderr, "resident compiler: %s\n", e.what());
    return 2;
}
