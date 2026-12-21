// Fixed, trusted fixtures only. Compare one CTA per interpreter with packed tiny modules.
#include "../resident-rustc/vm.hpp"
#include <chrono>
#include <type_traits>

void check(cudaError_t status) { ensure(status == cudaSuccess, cudaGetErrorString(status)); }

struct Compiler {
    static constexpr U Values = 32768, Frames = 2048, Labels = 8192;
    static constexpr U Pages = 1792, FileBytes = 65536;
    static constexpr L Period = 1 << 19;
};
struct Tiny {
    static constexpr U Values = 32, Frames = 2, Labels = 4;
    static constexpr L Period = 1024;
};
struct Stamp {
    L ns;
    U sm;
};
__device__ Stamp stamp() {
    Stamp s;
    asm volatile("mov.u64 %0, %%globaltimer;" : "=l"(s.ns));
    asm volatile("mov.u32 %0, %%smid;" : "=r"(s.sm));
    return s;
}
struct Trace {
    Stamp begin, samples[128], end;
};
template <class Profile> struct Sample {
    Trace *trace;
    __device__ void operator()(L steps) const {
        if (steps % Profile::Period == 0) {
            L i = steps / Profile::Period - 1;
            if (i < 128)
                trace->samples[i] = stamp();
        }
    }
};
template <class Profile> struct Guest {
    Machine<Profile::Values, Profile::Frames, Profile::Labels> vm;
    U start;
    Trace trace;
};
template <class Profile> __global__ void execute(Guest<Profile> *jobs, U n, bool serial, L fuel) {
    U id = blockIdx.x * blockDim.x + threadIdx.x;
    for (; id < n; id += serial ? 1 : n) {
        auto &g = jobs[id];
        g.trace.begin = stamp();
        g.vm.run(g.start, fuel, Sample<Profile>{&g.trace});
        g.trace.end = stamp();
    }
}

constexpr L GiB = 1ull << 30;
L allocated = 0;
template <class T> T *allocate(size_t n, const T *src = nullptr) {
    T *dst;
    size_t bytes = n * sizeof(T);
    check(cudaMalloc(&dst, bytes));
    allocated += bytes;
    if (src)
        check(cudaMemcpy(dst, src, bytes, cudaMemcpyHostToDevice));
    else
        check(cudaMemset(dst, 0, bytes));
    return dst;
}
template <class T> T *upload(const vector<T> &items) {
    return allocate(items.size(), items.data());
}
template <class T> void receive(T *dst, const T *src, size_t count) {
    check(cudaMemcpy(dst, src, sizeof(T) * count, cudaMemcpyDeviceToHost));
}
L system_bytes(const string &key) {
    ifstream info("/proc/meminfo");
    string field;
    L kb;
    while (info >> field >> kb) {
        if (field == key)
            return kb * 1024;
        info.ignore(256, '\n');
    }
    throw runtime_error(key);
}
void budget(L planned) {
    size_t free, total;
    check(cudaMemGetInfo(&free, &total));
    auto available = system_bytes("MemAvailable:");
    auto unused = system_bytes("MemFree:");
    fprintf(stderr, "available=%llu unused=%llu cuda_free=%zu total=%zu planned=%llu\n", available,
            unused, free, total, planned);
    // GX10 has unified physical memory. Preserve room for other users and driver overhead.
    if (planned + 6 * GiB > available || planned + 2 * GiB > unused || planned + 2 * GiB > free) {
        fprintf(stderr, "insufficient memory headroom\n");
        exit(77);
    }
}
template <class Profile> void scratch(vector<Guest<Profile>> &jobs, U globals) {
    size_t n = jobs.size();
    auto *values = allocate<L>(n * Profile::Values);
    auto *frames = allocate<Frame>(n * Profile::Frames);
    auto *labels = allocate<Label>(n * Profile::Labels);
    auto *state = allocate<L>(n * globals);
    for (size_t i = 0; i < n; ++i) {
        auto &v = jobs[i].vm;
        v.values = values + i * Profile::Values;
        v.frames = frames + i * Profile::Frames;
        v.labels = labels + i * Profile::Labels;
        v.globals = state + i * globals;
    }
}

void input(Files &files, vector<B> &blob, const string &path, const fs::path &file) {
    ensure(files.count < MaxNodes && path.size() < PathSize && !fs::is_symlink(file),
           "invalid input " + file.string());
    Node &node = files.nodes[files.count++];
    strcpy(node.path, path.c_str());
    node.kind = fs::is_directory(file) ? 3 : 4;
    if (node.kind == 4) {
        ensure(fs::is_regular_file(file) && blob.size() + fs::file_size(file) < GiB, "input bytes");
        Reader r(file);
        node.offset = blob.size();
        node.size = r.bytes.size();
        blob.insert(blob.end(), r.bytes.begin(), r.bytes.end());
    }
}

void prepare(vector<Guest<Compiler>> &jobs, const fs::path &root) {
    Module m;
    ensure(m.memory.size() <= Compiler::Pages * 65536ull && Compiler::Pages <= m.limit,
           "guest memory profile");
    vector<B> blob;
    Files base{};
    for (auto arg : {"rustc", "--sysroot", "/sys", "--target", "aarch64-unknown-linux-gnu",
                     "--edition=2021", "--crate-name", "sample", "--crate-type", "rlib",
                     "--emit=metadata", "-o", "/result.rmeta", "/test.rs"})
        strcpy(base.argv[base.argc++], arg);
    base.fd[3].file = 1;
    input(base, blob, "/", root);
    input(base, blob, "/sys", root / "sys");
    for (auto &file : fs::recursive_directory_iterator(root / "sys"))
        input(base, blob, "/" + file.path().lexically_relative(root).string(), file.path());
    size_t n = jobs.size();
    vector<Files> files(n, base);
    for (size_t i = 0; i < n; ++i)
        input(files[i], blob, "/test.rs", root / (to_string(i) + ".rs"));
    constexpr size_t memory = Compiler::Pages * 65536ull;
    constexpr size_t output = OutputSlots * Compiler::FileBytes;
    budget(n * (memory + output + 2 * 1024 * 1024) + blob.size() + m.code.size() * sizeof(Op) +
           m.functions.size() * sizeof(Fn) + m.table.size() * sizeof(U));
    scratch(jobs, m.globals.size());
    auto *ops = upload(m.code);
    auto *table = upload(m.table);
    auto *functions = upload(m.functions);
    auto *inputs = upload(blob);
    auto *volumes = upload(files);
    auto *ram = allocate<B>(n * memory);
    auto *products = allocate<B>(n * output);
    for (size_t i = 0; i < n; ++i) {
        auto &v = jobs[i].vm;
        v.ops = ops;
        v.fn = functions;
        v.table = table;
        v.size = m.table.size();
        v.blob = inputs;
        v.fs = volumes + i;
        v.file_capacity = Compiler::FileBytes;
        v.output = products + i * output;
        v.memory = ram + i * memory;
        v.pages = m.memory.size() / 65536;
        v.limit = Compiler::Pages;
        jobs[i].start = m.start;
        check(cudaMemcpy(v.globals, m.globals.data(), m.globals.size() * sizeof(L),
                         cudaMemcpyHostToDevice));
        if (i)
            check(cudaMemcpy(v.memory, ram, m.memory.size(), cudaMemcpyDeviceToDevice));
        else
            check(cudaMemcpy(v.memory, m.memory.data(), m.memory.size(), cudaMemcpyHostToDevice));
    }
}

// Probe modules are generated and validated by check.py. They have one zero global,
// one function, no imports, no indirect calls and no linear memory.
void prepare(vector<Guest<Tiny>> &jobs, const fs::path &root) {
    budget(512 * 1024 * 1024);
    vector<Op> ops;
    vector<Fn> functions;
    vector<size_t> offsets;
    for (size_t i = 0; i < jobs.size(); ++i) {
        auto file = root / (to_string(i) + ".wasm");
        ensure(fs::file_size(file) < 256, "tiny module size");
        Module m{Reader(file)};
        ensure(!m.host && m.functions.size() == 1 && m.start == 0 && m.globals == vector<L>{0} &&
                   m.table.empty() && m.memory.empty(),
               "tiny module contract");
        offsets.push_back(ops.size());
        functions.push_back(m.functions[0]);
        ops.insert(ops.end(), m.code.begin(), m.code.end());
    }
    auto *code = upload(ops);
    auto *fn = upload(functions);
    scratch(jobs, 1);
    for (size_t i = 0; i < jobs.size(); ++i) {
        auto &v = jobs[i].vm;
        v.ops = code + offsets[i];
        v.fn = fn + i;
    }
}

void publish(const vector<Guest<Tiny>> &jobs, const fs::path &out) {
    vector<L> results(jobs.size());
    receive(results.data(), jobs[0].vm.globals, results.size());
    ofstream f(out / "results");
    for (L result : results)
        f << U(result) << '\n';
    f.close();
    ensure(bool(f), "tiny results");
}

void publish(const vector<Guest<Compiler>> &jobs, const fs::path &out) {
    for (size_t i = 0; i < jobs.size(); ++i) {
        auto &v = jobs[i].vm;
        Files files{};
        receive(&files, v.fs, 1);
        ensure(files.log_size <= sizeof(files.log) && files.count <= MaxNodes, "VFS capacity");
        fwrite(files.log, 1, files.log_size, stderr);
        if (v.exitcode || v.trap)
            continue;
        auto file = out / (to_string(i) + ".rmeta");
        for (U j = 0; j < files.count; ++j) {
            auto &node = files.nodes[j];
            if (node.kind != 4 || strcmp(node.path, "/result.rmeta"))
                continue;
            ensure(node.capacity == v.file_capacity && node.size && node.size <= node.capacity &&
                       node.offset % node.capacity == 0 &&
                       node.offset / node.capacity < OutputSlots,
                   "metadata bounds");
            vector<B> data(node.size);
            receive(data.data(), v.output + node.offset, data.size());
            ofstream f(file, ios::binary);
            f.write((char *)data.data(), data.size());
            f.close();
            ensure(bool(f), "metadata output");
        }
        ensure(fs::is_regular_file(file), "missing metadata");
    }
}
template <class Profile>
int launch(U n, U width, bool serial, L fuel, const fs::path &root, const fs::path &out) {
    using Clock = chrono::steady_clock;
    auto before = Clock::now();
    cudaDeviceProp props{};
    check(cudaGetDeviceProperties(&props, 0));
    int blocks;
    cudaFuncAttributes attr;
    check(cudaFuncGetAttributes(&attr, execute<Profile>));
    check(cudaOccupancyMaxActiveBlocksPerMultiprocessor(&blocks, execute<Profile>, width, 0));
    U grid = serial ? 1 : (n + width - 1) / width;
    fprintf(stderr,
            "sms=%d regs=%d local=%zu width=%u grid=%u blocks_per_sm=%d warp=%d "
            "max_threads_per_sm=%d period=%llu\n",
            props.multiProcessorCount, attr.numRegs, attr.localSizeBytes, width, grid, blocks,
            props.warpSize, props.maxThreadsPerMultiProcessor, Profile::Period);
    budget(GiB);
    vector<Guest<Profile>> jobs(n);
    prepare(jobs, root);
    auto *device = upload(jobs);
    fprintf(stderr, "allocated=%llu\n", allocated);
    cudaEvent_t start, stop;
    check(cudaEventCreate(&start));
    check(cudaEventCreate(&stop));
    check(cudaDeviceSynchronize());
    auto loaded = Clock::now();
    check(cudaEventRecord(start));
    execute<Profile><<<grid, width>>>(device, n, serial, fuel);
    check(cudaGetLastError());
    check(cudaEventRecord(stop));
    check(cudaEventSynchronize(stop));
    float ms;
    check(cudaEventElapsedTime(&ms, start, stop));
    receive(jobs.data(), device, n);
    bool failed = false;
    for (U i = 0; i < n; ++i) {
        auto &g = jobs[i];
        auto &v = g.vm;
        failed |= v.trap || v.exitcode;
        printf("%u %u %u %llu %u", i, v.trap, v.exitcode, v.steps, v.pages);
        auto print = [](Stamp s) { printf(" %llu:%u", s.ns, s.sm); };
        print(g.trace.begin);
        for (auto s : g.trace.samples)
            if (s.ns)
                print(s);
        print(g.trace.end);
        printf("\n");
    }
    if (!failed || is_same_v<Profile, Compiler>)
        publish(jobs, out);
    fprintf(stderr, "load_ms=%.3f device_ms=%.3f publish_ms=%.3f\n",
            chrono::duration<double, milli>(loaded - before).count(), ms,
            chrono::duration<double, milli>(Clock::now() - loaded).count() - ms);
    return failed;
}
int main(int argc, char **argv) try {
    ensure(argc == 7, "usage: probe tiny|rustc N width|serial fuel inputs outputs");
    string mode = argv[1];
    size_t n = stoull(argv[2]);
    bool serial = !strcmp(argv[3], "serial");
    size_t width = serial ? 1 : stoull(argv[3]);
    L fuel = stoull(argv[4]);
    ensure(n && (width == 1 || width == 32 || width == 128) && fuel && fuel <= 10000000000ull,
           "launch shape");
    ensure(fs::create_directory(argv[6]), "fresh output required");
    if (mode == "rustc") {
        ensure(n <= 160 && width == 1, "rustc shape");
        return launch<Compiler>(n, width, serial, fuel, argv[5], argv[6]);
    }
    ensure(mode == "tiny" && n <= 65536, "tiny shape");
    return launch<Tiny>(n, width, serial, fuel, argv[5], argv[6]);
} catch (const exception &e) {
    fprintf(stderr, "probe: %s\n", e.what());
    return 2;
}
