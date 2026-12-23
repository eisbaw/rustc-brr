// Compiles the straight-line functions of a set of Rust files to one AArch64 object.
//
//   worker OUT_FD READY_FD TAG LEAST STRICT FILE...
//
// OUT_FD is a shared memory file that receives a Result, READY_FD one status byte.
// Built by nvcc this runs on the GPU. Built by g++ it is the flat CPU control.
#include "back.cuh"
#include "result.h"
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <elf.h>
#include <fcntl.h>
#include <string>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>

using Clock = std::chrono::steady_clock;
static Clock::time_point born = Clock::now();
static float since() { return std::chrono::duration<float, std::milli>(Clock::now() - born).count(); }
[[noreturn]] static void die(const char *what) {
    std::fprintf(stderr, "body worker: %s\n", what);
    _exit(3);
}

#define PHASE(Name, body)                                                    \
    struct Name {                                                            \
        HD void operator()(const View &v, const Back &k, u32 i) const {      \
            (void)k;                                                         \
            body;                                                            \
        }                                                                    \
    }
PHASE(LexMap, lex_map(v, i));
PHASE(LexCount, lex_tokens<false>(v, i));
PHASE(LexEmit, lex_tokens<true>(v, i));
PHASE(Delta, depth_delta(v, i));
PHASE(Classify, classify(v, i));
PHASE(Compact, compact(v, i));
PHASE(CheckFile, check_file(v, i));
PHASE(Declare, declare(v, i));
PHASE(DeclareImpl, declare_impl(v, i));
PHASE(MarkFn, v.icount[i] = v.item[i].kind == ItemFn);
PHASE(NumberFn, if (v.item[i].kind == ItemFn) v.item[i].fn = v.icount[i]);
PHASE(ParseSignature, signature(v, i));
PHASE(Helpers, helpers(v, i));
PHASE(Own, own(v, i));
PHASE(BindParams, bind_params(v, i));
PHASE(BindLet, bind_let(v, i));
PHASE(CountOps, count_ops(v, i));
PHASE(EmitOps, emit_ops(v, i));
PHASE(Ranges, ranges(v, i));
PHASE(Compile, compile(v, k, i));
PHASE(CodeSize, code_size(v, k, i));
PHASE(Publish, publish(v, k, i));

struct AddU32 {
    HDI u32 operator()(u32 a, u32 b) const { return a + b; }
};

#ifdef __CUDACC__
#include <cub/device/device_scan.cuh>
#include <cuda.h>
#define CUDA(x)                                                              \
    do {                                                                     \
        if (auto r = (x)) {                                                  \
            std::fprintf(stderr, "body worker: %s: error %d\n", #x, (int)r); \
            _exit(3);                                                        \
        }                                                                    \
    } while (0)

template <class F> __global__ void lanes(View v, Back k, u32 n) {
    u32 i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n)
        F{}(v, k, i);
}
// Long divergent work gets a warp to itself.
template <class F> __global__ void warps(View v, Back k, u32 n) {
    if (threadIdx.x & 31)
        return;
    u32 i = (blockIdx.x * blockDim.x + threadIdx.x) / 32;
    if (i < n)
        F{}(v, k, i);
}

struct Exec {
    const char *name = "cuda";
    void *scratch = nullptr;
    size_t scratch_size = 0;
    Exec() { CUDA(cudaSetDevice(0)); }
    void *alloc(size_t n) {
        void *p;
        CUDA(cudaMalloc(&p, n));
        return p;
    }
    void zero(void *p, size_t n) { CUDA(cudaMemsetAsync(p, 0, n)); }
    template <class F> void run(const View &v, const Back &k, u32 n) {
        if (n)
            lanes<F><<<(n + 255) / 256, 256>>>(v, k, n);
        CUDA(cudaGetLastError());
    }
    template <class F> void heavy(const View &v, const Back &k, u32 n) {
        if (n)
            warps<F><<<(n + 3) / 4, 128>>>(v, k, n);
        CUDA(cudaGetLastError());
    }
    template <class T, class Op> void scan(T *p, u32 n, Op op, T init) {
        size_t need = 0;
        CUDA(cub::DeviceScan::ExclusiveScan(nullptr, need, p, p, op, init, n));
        if (need > scratch_size) {
            scratch_size = need * 2 + (1 << 20);
            scratch = alloc(scratch_size);
        }
        CUDA(cub::DeviceScan::ExclusiveScan(scratch, need, p, p, op, init, n));
    }
    template <class T> T get(const T *p) {
        T x;
        CUDA(cudaMemcpy(&x, p, sizeof x, cudaMemcpyDeviceToHost));
        return x;
    }
    void copy(void *to, const void *from, size_t n) { CUDA(cudaMemcpy(to, from, n, cudaMemcpyDeviceToHost)); }
    void sync() { CUDA(cudaDeviceSynchronize()); }
};
#else
#include <atomic>
#include <condition_variable>
#include <mutex>
#include <thread>
struct Exec {
    const char *name = "flat-cpu";
    unsigned count;
    std::vector<std::thread> pool;
    std::mutex m;
    std::condition_variable wake, idle;
    void (*job)(void *, u32) = nullptr;
    void *arg = nullptr;
    std::atomic<u32> next{0};
    u32 total = 0, round = 0, busy = 0;
    void work() {
        for (u32 i; (i = next.fetch_add(1)) < total;)
            job(arg, i);
    }
    Exec() {
        const char *t = getenv("BODY_THREADS");
        count = t ? atoi(t) : std::thread::hardware_concurrency();
        for (unsigned i = 1; i < count; ++i)
            pool.emplace_back([this] {
                for (u32 seen = 0;;) {
                    std::unique_lock<std::mutex> l(m);
                    wake.wait(l, [&] { return round != seen; });
                    seen = round;
                    l.unlock();
                    work();
                    l.lock();
                    if (!--busy)
                        idle.notify_one();
                }
            });
    }
    template <class G> void split(u32 n, G g) {  // g(part) for each part
        if (n < 2 || pool.empty()) {
            for (u32 i = 0; i < n; ++i)
                g(i);
            return;
        }
        {
            std::lock_guard<std::mutex> l(m);
            job = [](void *a, u32 i) { (*(G *)a)(i); };
            arg = &g;
            total = n;
            next = 0;
            busy = pool.size();
            ++round;
        }
        wake.notify_all();
        work();
        std::unique_lock<std::mutex> l(m);
        idle.wait(l, [&] { return !busy; });
    }
    void *alloc(size_t n) {
        void *p = mmap(nullptr, n, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
        if (p == MAP_FAILED)
            die("mmap");
        return p;
    }
    void zero(void *, size_t) {}  // anonymous memory starts at zero and is used once
    template <class F> void run(const View &v, const Back &k, u32 n) {
        u32 grain = n / (count * 8) + 1;
        split((n + grain - 1) / grain, [&](u32 p) {
            for (u32 i = p * grain; i < n && i < (p + 1) * grain; ++i)
                F{}(v, k, i);
        });
    }
    template <class F> void heavy(const View &v, const Back &k, u32 n) {
        split(n, [&](u32 i) { F{}(v, k, i); });
    }
    template <class T, class Op> void scan(T *p, u32 n, Op op, T init) {
        u32 parts = n < 8192 ? 1 : count, grain = (n + parts - 1) / parts;
        std::vector<T> sum(parts);
        auto range = [&](u32 q, auto f) {
            for (u32 i = q * grain; i < n && i < (q + 1) * grain; ++i)
                f(i);
        };
        split(parts, [&](u32 q) {
            bool first = true;
            range(q, [&](u32 i) { sum[q] = first ? p[i] : op(sum[q], p[i]); first = false; });
        });
        for (u32 q = 0; q < parts; ++q) {
            T s = sum[q];
            sum[q] = init;
            if (q * grain < n)
                init = op(init, s);
        }
        split(parts, [&](u32 q) {
            T a = sum[q];
            range(q, [&](u32 i) { T x = p[i]; p[i] = a; a = op(a, x); });
        });
    }
    template <class T> T get(const T *p) { return *p; }
    void copy(void *to, const void *from, size_t n) { memcpy(to, from, n); }
    void sync() {}
};
#endif

static u32 power(u32 n) {
    u32 p = 1024;
    while (p < n)
        p *= 2;
    return p;
}

int main(int argc, char **argv) {
    if (argc < 7)
        die("usage: worker OUT_FD READY_FD TAG LEAST STRICT FILE...");
    int out = atoi(argv[1]), ready = atoi(argv[2]);
    std::string tag = argv[3];
    u32 files = argc - 6;
    char **names = argv + 6;
    auto *res = (Result *)mmap(nullptr, ResultBytes, PROT_READ | PROT_WRITE, MAP_SHARED, out, 0);
    if (res == MAP_FAILED)
        die("result mapping");

    // One buffer with a newline after every file.
    std::vector<u32> starts;
    std::vector<int> fds;
    size_t bytes = 0;
    for (u32 i = 0; i < files; ++i) {
        int fd = open(names[i], O_RDONLY | O_CLOEXEC);
        struct stat st;
        if (fd < 0 || fstat(fd, &st))
            die("cannot open source");
        starts.push_back((u32)bytes);
        fds.push_back(fd);
        bytes += st.st_size + 1;
    }
    starts.push_back((u32)bytes);
    if (bytes > 1u << 30)
        die("source too large");
    auto *src = (u8 *)mmap(nullptr, bytes + 64, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_POPULATE, -1, 0);
    for (u32 i = 0; i < files; ++i) {
        u32 want = starts[i + 1] - starts[i] - 1;
        for (u32 got = 0; got < want;) {
            ssize_t r = read(fds[i], src + starts[i] + got, want - got);
            if (r <= 0)
                die("cannot read source");
            got += (u32)r;
        }
        src[starts[i + 1] - 1] = '\n';
        close(fds[i]);
    }
    res->read_ms = since();

    Exec x;
    res->init_ms = since();
    View v{};
    Back k{};
    auto make = [&](auto *&p, size_t n, bool clear = false) {
        using T = std::remove_reference_t<decltype(*p)>;
        p = (T *)x.alloc((n + 1) * sizeof(T));
        if (clear)
            x.zero((void *)p, (n + 1) * sizeof(T));
    };
    v.src = src;
    v.bytes = (u32)bytes;
    v.file = starts.data();
    v.files = files;
    v.least = atoi(argv[4]);
    v.strict = atoi(argv[5]);
    v.chunks = (v.bytes + Chunk - 1) / Chunk;
    make(v.file_bad, files, true);
    make(v.file_has, files, true);
    make(v.map, v.chunks, true);
    make(v.count, v.chunks, true);
    x.run<LexMap>(v, k, v.chunks);
    x.scan(v.map, v.chunks, Compose{}, Identity);
    v.start = v.map;  // state 0 mapped through everything before the chunk
    x.run<LexCount>(v, k, v.chunks);
    x.scan(v.count, v.chunks + 1, AddU32{}, 0u);
    v.offset = v.count;
    v.tokens = x.get(v.count + v.chunks);
    make(v.tpos, v.tokens);
    make(v.thash, v.tokens);
    make(v.tlen, v.tokens);
    make(v.tkind, v.tokens);
    make(v.depth, v.tokens);
    make(v.bcount, v.tokens, true);
    make(v.icount, v.tokens, true);
    make(v.ccount, v.tokens, true);
    x.run<LexEmit>(v, k, v.chunks);
    x.run<Delta>(v, k, v.tokens);
    x.scan(v.depth, v.tokens, AddI2{}, I2{0, 0});
    x.run<CheckFile>(v, k, files);
    x.run<Classify>(v, k, v.tokens);
    x.scan(v.bcount, v.tokens + 1, AddU32{}, 0u);
    x.scan(v.icount, v.tokens + 1, AddU32{}, 0u);
    x.scan(v.ccount, v.tokens + 1, AddU32{}, 0u);
    v.bounds = x.get(v.bcount + v.tokens);
    v.items = x.get(v.icount + v.tokens);
    u32 closes = x.get(v.ccount + v.tokens);
    x.sync();
    res->lex_ms = since();
    make(v.bound, v.bounds);
    make(v.closes, closes);
    make(v.item, v.items);
    v.symbol_mask = power(v.items * 4) - 1;
    make(v.symbols, v.symbol_mask + 1, true);
    x.run<Compact>(v, k, v.tokens);
    x.run<Declare>(v, k, v.items);
    x.run<DeclareImpl>(v, k, v.items);
    // Number the functions.
    u32 *token_items = v.icount;
    make(v.icount, v.items, true);
    x.run<MarkFn>(v, k, v.items);
    x.scan(v.icount, v.items + 1, AddU32{}, 0u);
    v.fns = x.get(v.icount + v.items);
    x.run<NumberFn>(v, k, v.items);
    v.icount = token_items;
    v.vars = v.bounds + v.fns * MaxParams;
    v.name_mask = power(v.vars * 2) - 1;
    make(v.fn, v.fns);
    make(v.var, v.vars);
    make(v.names, v.name_mask + 1, true);
    make(v.owner, v.bounds);
    make(v.op_count, v.bounds, true);
    x.run<ParseSignature>(v, k, v.items);
    x.run<Helpers>(v, k, v.fns);
    x.run<Own>(v, k, v.bounds);
    x.run<BindParams>(v, k, v.fns);
    x.run<BindLet>(v, k, v.bounds);
    x.run<CountOps>(v, k, v.bounds);
    u32 *offsets;
    make(offsets, v.bounds);
#ifdef __CUDACC__
    CUDA(cudaMemcpyAsync(offsets, v.op_count, (v.bounds + 1) * sizeof(u32), cudaMemcpyDeviceToDevice));
#else
    memcpy(offsets, v.op_count, (v.bounds + 1) * sizeof(u32));
#endif
    x.scan(offsets, v.bounds + 1, AddU32{}, 0u);
    v.op_offset = offsets;
    v.ops = x.get(offsets + v.bounds);
    make(v.op, v.ops);
    x.run<EmitOps>(v, k, v.bounds);
    x.run<Ranges>(v, k, v.fns);
    x.sync();
    res->front_ms = since();
    make(k.repl, 2 * (size_t)v.ops);
    make(k.bits, 2 * (size_t)v.ops);
    make(k.run, v.ops);
    make(k.rest, v.ops);
    make(k.next, 2 * (size_t)v.ops);
    make(k.reg, 2 * (size_t)v.ops);
    make(k.link, v.ops);
    make(k.code, (size_t)v.ops * CodePerOp + (size_t)v.fns * CodeSlack);
    make(k.loads, (size_t)v.fns * MaxParams * MaxElems);
    make(k.final_offset, v.fns, true);
    x.heavy<Compile>(v, k, v.fns);
    x.run<CodeSize>(v, k, v.fns);
    x.scan(k.final_offset, v.fns + 1, AddU32{}, 0u);
    u32 words = x.get(k.final_offset + v.fns);
    make(k.text, words);
    x.run<Publish>(v, k, v.fns);

    std::vector<Fn> fn(v.fns);
    std::vector<u32> offset(v.fns + 1), bound(v.bounds), tpos;
    x.copy(fn.data(), v.fn, v.fns * sizeof(Fn));
    x.copy(offset.data(), k.final_offset, (v.fns + 1) * sizeof(u32));
    res->back_ms = since();

    // Assemble the object: null, .text, .symtab, .strtab, .shstrtab, .note.GNU-stack.
    if (v.fns > MaxEntries)
        die("too many functions");
    tpos.resize(v.tokens);
    bound.resize(v.bounds);
    x.copy(tpos.data(), v.tpos, v.tokens * sizeof(u32));
    x.copy(bound.data(), v.bound, v.bounds * sizeof(u32));
    std::vector<std::string> stem;
    for (u32 i = 0; i < files; ++i) {
        std::string s = names[i];
        s = s.substr(s.rfind('/') + 1);
        stem.push_back(s.substr(0, s.rfind('.')));
    }
    std::string strings(1, '\0');
    std::vector<Elf64_Sym> syms(1);
    for (u32 i = 0; i < v.fns; ++i) {
        const Fn &f = fn[i];
        Entry &e = res->entry[i];
        u32 base = starts[f.file];
        u32 at = tpos[f.name], len = 0;
        while (word(src[at + len]))
            ++len;
        e.file = f.file;
        e.bad = f.bad;
        e.name = at - base;
        e.name_len = len;
        e.open = f.usable ? tpos[bound[f.open]] - base : 0;
        e.close = f.usable ? tpos[bound[f.close]] - base : 0;
        e.code = offset[i] * 4;
        e.size = (offset[i + 1] - offset[i]) * 4;
        if (f.bad)
            continue;
        Elf64_Sym s{};
        s.st_name = (u32)strings.size();
        s.st_info = ELF64_ST_INFO(STB_GLOBAL, STT_FUNC);
        s.st_other = STV_HIDDEN;
        s.st_shndx = 1;
        s.st_value = e.code;
        s.st_size = e.size;
        syms.push_back(s);
        strings += "gpu_" + tag + "_" + stem[f.file] + "_" + std::string((char *)src + at, len);
        strings += '\0';
    }
    static const char sections[] = "\0.text\0.symtab\0.strtab\0.shstrtab\0.note.GNU-stack";
    u8 *obj = (u8 *)res + ObjectAt;
    u64 at = sizeof(Elf64_Ehdr);
    Elf64_Shdr h[6]{};
    auto place = [&](u32 i, u32 name, u32 type, u64 size, u64 align) {
        at = (at + align - 1) & ~(align - 1);
        h[i].sh_name = name;
        h[i].sh_type = type;
        h[i].sh_offset = at;
        h[i].sh_size = size;
        h[i].sh_addralign = align;
        at += size;
    };
    place(1, 1, SHT_PROGBITS, (u64)words * 4, 16);
    h[1].sh_flags = SHF_ALLOC | SHF_EXECINSTR;
    place(2, 7, SHT_SYMTAB, syms.size() * sizeof(Elf64_Sym), 8);
    h[2].sh_link = 3;
    h[2].sh_info = 1;
    h[2].sh_entsize = sizeof(Elf64_Sym);
    place(3, 15, SHT_STRTAB, strings.size(), 1);
    place(4, 23, SHT_STRTAB, sizeof sections, 1);
    place(5, 33, SHT_PROGBITS, 0, 1);
    u64 headers = (at + 7) & ~7ull, total = headers + sizeof h;
    if (ObjectAt + total > ResultBytes)
        die("object too large");
    Elf64_Ehdr eh{};
    memcpy(eh.e_ident, ELFMAG, 4);
    eh.e_ident[EI_CLASS] = ELFCLASS64;
    eh.e_ident[EI_DATA] = ELFDATA2LSB;
    eh.e_ident[EI_VERSION] = EV_CURRENT;
    eh.e_type = ET_REL;
    eh.e_machine = EM_AARCH64;
    eh.e_version = EV_CURRENT;
    eh.e_shoff = headers;
    eh.e_ehsize = sizeof eh;
    eh.e_shentsize = sizeof(Elf64_Shdr);
    eh.e_shnum = 6;
    eh.e_shstrndx = 4;
    memcpy(obj, &eh, sizeof eh);
    x.copy(obj + h[1].sh_offset, k.text, (u64)words * 4);
    memcpy(obj + h[2].sh_offset, syms.data(), h[2].sh_size);
    memcpy(obj + h[3].sh_offset, strings.data(), strings.size());
    memcpy(obj + h[4].sh_offset, sections, sizeof sections);
    memcpy(obj + headers, h, sizeof h);
    res->fns = v.fns;
    res->tokens = v.tokens;
    res->statements = v.bounds;
    res->ops = v.ops;
    res->object = total;
    snprintf(res->backend, sizeof res->backend, "%s", x.name);
    res->total_ms = since();
    __atomic_store_n(&res->magic, ResultMagic, __ATOMIC_RELEASE);
    char ok = 1;
    if (write(ready, &ok, 1) != 1)
        die("cannot signal");
    _exit(0);
}
