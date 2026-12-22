#include "../resident-analysis/kernels.cuh"
#include "machine.cuh"

namespace aggregate {

struct Arena {
    Signature *s;
    Evidence *facts;
    Function *func;
    U *conflicts;
    Interval *times;
    Output *object;
};
__global__ void signatures(Query q, Signature *s) {
    U j = blockIdx.x * blockDim.x + threadIdx.x;
    if (j < q.count())
        s[j] = q.signature(j);
}
__global__ void lower_bodies(Query q, Arena a) {
    U j = blockIdx.x;
    if (threadIdx.x)
        return;
    if (a.times)
        a.times[j].start = stamp();
    analyze_body(q, a.s, j, a.func, a.facts);
    if (a.times)
        a.times[j].stop = stamp();
}
__global__ void check_places(Arena a) {
    U j = blockIdx.x, k = threadIdx.x;
    a.conflicts[j * Limit + k] = conflict(a.func[j], k);
}
__global__ void sizes(Arena a) {
    U j = blockIdx.x * blockDim.x + threadIdx.x;
    size_body(a.func[j], a.conflicts + j * Limit);
}
__global__ void layout_module(Query q, Arena a) { link(q, a.func, *a.object); }
__global__ void encode_module(Arena a) { select(a.func[blockIdx.x], blockIdx.x, threadIdx.x, *a.object); }

using Bytes = std::vector<U>;
size_t read_image(const char *path, Bytes &data) {
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    auto len = in.tellg();
    if (len < 44 || len > 16 * 1024 * 1024) {
        fprintf(stderr, "%s: unexpected input size\n", path);
        exit(2);
    }
    auto pos = data.size();
    data.resize(pos + (size_t(len) + 3) / 4);
    if (!in.seekg(0).read(reinterpret_cast<char *>(data.data() + pos), len)) {
        fprintf(stderr, "%s: short read\n", path);
        exit(2);
    }
    return len;
}

// Local fork products only. A matching sequence of dense HIR ids and spans
// alone is insufficient to identify a source revision or a sysroot.
const U *files(Image q) { return q.arguments() + 3 * q.p[5] + 3 * q.p[6]; }
bool same_inputs(Query q, Image t) {
    auto h = q.p;
    if (t.p[1] != h[1] || t.p[8] != h[8] || !t.p[7])
        return false;
    auto pool = reinterpret_cast<const char *>(t.typed() + t.p[3]);
    if (pool[t.p[7] - 1])
        return false;
    auto same = [&](U a, U b) { return a < h[7] && b < t.p[7] && !strcmp(q.text(a), pool + b); };
    for (U i = 0; i < h[1]; ++i) {
        auto a = h + 11 + i * 5;
        auto b = t.p + 11 + i * 5;
        if (memcmp(a, b, 3 * sizeof(U)) || !same(a[3], b[3]) || !same(a[4], b[4]))
            return false;
    }
    for (U i = 0; i < h[8]; ++i) {
        auto a = files(q) + i * 4;
        auto b = files(t) + i * 4;
        if (memcmp(a, b, 2 * sizeof(U)) || !same(a[2], b[2]) || !same(a[3], b[3]))
            return false;
    }
    return true;
}
bool framing(Query &q, size_t decl_len, size_t typed_len) {
    auto h = q.p;
    size_t base = 44 + 28ull * h[10] + 20ull * (uint64_t(h[1]) + h[2]) + 84ull * h[3] + 28ull * h[4] +
                  12ull * (uint64_t(h[5]) + h[6]) + 16ull * h[8] + 4ull * h[9] + h[7];
    size_t tail = (base + 3) & ~size_t(3);
    if (tail + 4 + 16ull * h[3] > decl_len || !valid(q, base, 0x344e4951) ||
        tail + 4 + 16ull * h[3] + 36ull * (*q.suffix()) != decl_len)
        return false;
    for (U j = 0; j < h[1]; ++j) {
        auto c = h + 11 + 5 * j;
        if (c[3] >= h[7] || c[4] >= h[7])
            return false;
    }
    auto owners = h + 11 + 5 * h[1];
    for (U j = 0; j < h[2]; ++j) {
        auto row = owners + 5 * j;
        if (!row[3] || row[2] >= h[3])
            return false;
        for (U k = 0; k < row[3]; ++k)
            if (q.node(row[2] + k).owner != row[0])
                return false;
    }
    for (U i = 0; i < h[3]; ++i) {
        auto n = q.node(i);
        if (n.first_trait > h[6] || n.traits > h[6] - n.first_trait || (n.target == 6 && n.index >= h[7]) ||
            q.decl(i).description >= h[7])
            return false;
    }
    if (typed_len) {
        Image t{h + decl_len / 4};
        if (t.p[0] != 0x334e4951 || t.p[3] != h[3] || t.p[4] != h[4] ||
            typed_len != 44 + 28ull * t.p[10] + 20ull * (uint64_t(t.p[1]) + t.p[2]) + 132ull * t.p[3] +
                             28ull * t.p[4] + 12ull * (uint64_t(t.p[5]) + t.p[6]) + 16ull * t.p[8] +
                             4ull * t.p[9] + t.p[7] ||
            !same_inputs(q, t))
            return false;
        for (U i = 0; i < h[3]; ++i)
            if (memcmp(&t.node(i), &q.node(i), 6 * sizeof(U)))
                return false;
        q.control = t.typed();
    }
    return true;
}
void diagnostics(Query q, Arena a, bool gpu) {
    const char *names[] = {"Invalid", "Bool",     "Char",       "Usize",    "Str",    "Record", "Shared",
                           "Mut",     "Chars",    "RefChars",   "MutChars", "Option", "Branch", "Residual",
                           "Never",   "FnBranch", "FnResidual", "FnSome",   "Unit"};
    const char *adjust[] = {"none", "deref", "reborrow", "borrow", "borrow_mut", "never"};
    const char *args[] = {"none", "char", "chars", "erased"};
    const char *ops[] = {"Nop",         "Input",       "Literal",       "Address",   "Project", "Aggregate",
                         "Borrow",      "BorrowMut",   "EndLoan",       "Local",     "Length",  "EmptyStr",
                         "IterFromStr", "View",        "DuplicateIter", "Advance",   "OrElse",  "Subtract",
                         "BranchNone",  "BranchFalse", "Payload",       "ExitScope", "Return"};
    for (U j = 0; j < q.count(); ++j) {
        auto b = q.body(j);
        auto &f = a.func[j];
        auto n = q.node(f.at);
        printf("body %u %u %s error=E%04u node=%u lo=%u hi=%u mir=%u\n", b.def, b.root,
               q.text(q.node(b.decl).name), f.error, f.at, n.lo, n.hi, f.count);
        if (gpu && b.root == b.def)
            printf("root_ns %u %llu %llu\n", b.def, a.times[j].start, a.times[j].stop);
        for (U k = 1; k <= f.count; ++k) {
            auto x = f.ops[k];
            printf("mir %u %u %u %s %u %u\n", b.def, k, x.node, ops[x.code], x.a, x.b);
        }
    }
    for (U i = 0; i < q.p[3]; ++i) {
        auto v = a.facts[i];
        if (v.before)
            printf("fact %u %s %s %s %u %u %s %u\n", i, names[v.before], names[v.after], adjust[v.adjustment],
                   v.crate, v.method, args[v.substitution], v.field);
    }
}

int run(int argc, char **argv) {
    if ((argc != 5 && argc != 6) || (strcmp(argv[1], "cpu") && strcmp(argv[1], "gpu")) ||
        (argc == 6 && strcmp(argv[5], "diagnostic"))) {
        fprintf(stderr, "usage: %s cpu|gpu decls.qin typed.qin|- out.o [diagnostic]\n", argv[0]);
        return 2;
    }
    bool gpu = !strcmp(argv[1], "gpu"), diagnostic = argc == 6;
    Bytes data;
    size_t decl_len = read_image(argv[2], data);
    size_t typed_len = strcmp(argv[3], "-") ? read_image(argv[3], data) : 0;
    Query q{{data.data()}};
    if (!framing(q, decl_len, typed_len)) {
        fprintf(stderr, "invalid QIN projection or unmatched source, dependencies or HIR ids\n");
        return 2;
    }
    U n = q.count(), nodes = q.p[3];
    size_t fb = n * sizeof(Function), eb = nodes * sizeof(Evidence), tb = n * sizeof(Interval);
    size_t cap = sizeof(Output) + q.p[7] + n * (4 * (1 + Limit * AdvanceWords) + 4 + sizeof(Elf64_Sym)) + 128;
    std::vector<uint64_t> output((cap + 7) / 8);
    std::vector<Signature> s(n);
    std::vector<Function> bodies(n);
    std::vector<Evidence> facts(nodes);
    std::vector<Interval> times(n);
    std::vector<U> conflicts(n * Limit);
    Arena cpu{s.data(),         facts.data(), bodies.data(),
              conflicts.data(), times.data(), reinterpret_cast<Output *>(output.data())};
    Arena a{};
    Output *mapped = nullptr;
    Interval *stamps = nullptr;
    U *input = nullptr;
    size_t len = decl_len + typed_len;
    auto setup = Clock::now();
    if (gpu) {
        CUDA(cudaDeviceSetLimit(cudaLimitStackSize, 64 * 1024));
        CUDA(cudaMalloc(&input, len));
        CUDA(cudaMalloc(&a.s, n * sizeof(Signature)));
        CUDA(cudaMalloc(&a.func, fb));
        CUDA(cudaMalloc(&a.facts, eb));
        CUDA(cudaMalloc(&a.conflicts, n * Limit * sizeof(U)));
        CUDA(cudaMalloc(&a.object, cap));
        if (diagnostic)
            CUDA(cudaMalloc(&stamps, tb));
        CUDA(cudaHostAlloc(&cpu.object, cap, cudaHostAllocMapped));
        CUDA(cudaHostGetDevicePointer(&mapped, cpu.object, 0));
    }
    printf("setup_us %.3f\n", elapsed(setup));
    constexpr U samples = 6;
    U rounds = diagnostic ? samples + 1 : 1;
    for (U rep = 0; rep < rounds; ++rep) {
        auto start = Clock::now();
        if (gpu) {
            Query device{{input}};
            if (q.control)
                device.control = reinterpret_cast<const HostType *>(
                    input + (reinterpret_cast<const U *>(q.control) - q.p));
            a.times = rep == samples ? stamps : nullptr;
            CUDA(cudaMemcpyAsync(input, q.p, len, cudaMemcpyHostToDevice));
            CUDA(cudaMemsetAsync(a.func, 0, fb));
            CUDA(cudaMemsetAsync(a.facts, 0, eb));
            CUDA(cudaMemsetAsync(a.object, 0, sizeof(Output)));
            signatures<<<(n + 63) / 64, 64>>>(device, a.s);
            lower_bodies<<<n, 32>>>(device, a);
            check_places<<<n, Limit>>>(a);
            sizes<<<n, 1>>>(a);
            layout_module<<<1, 1>>>(device, a);
            encode_module<<<n, Limit>>>(a);
            publish<<<n, 128>>>(a.object, mapped);
            CUDA(cudaGetLastError());
            CUDA(cudaDeviceSynchronize());
        } else {
            memset(cpu.func, 0, fb);
            memset(cpu.facts, 0, eb);
            memset(cpu.object, 0, sizeof(Output));
            for (U j = 0; j < n; ++j)
                s[j] = q.signature(j);
            for (U j = 0; j < n; ++j)
                analyze_body(q, cpu.s, j, cpu.func, cpu.facts);
            for (U j = 0; j < n; ++j) {
                for (U k = 1; k <= bodies[j].count; ++k)
                    conflicts[j * Limit + k] = conflict(bodies[j], k);
                size_body(bodies[j], cpu.conflicts + j * Limit);
            }
            link(q, cpu.func, *cpu.object);
            for (U j = 0; j < n; ++j)
                for (U k = 0; k <= bodies[j].count; ++k)
                    select(bodies[j], j, k, *cpu.object);
        }
        if (rep < samples)
            printf("region_us %.3f\n", elapsed(start));
    }
    if (diagnostic) {
        if (gpu) {
            CUDA(cudaMemcpy(cpu.facts, a.facts, eb, cudaMemcpyDeviceToHost));
            CUDA(cudaMemcpy(cpu.func, a.func, fb, cudaMemcpyDeviceToHost));
            CUDA(cudaMemcpy(cpu.times, stamps, tb, cudaMemcpyDeviceToHost));
        }
        diagnostics(q, cpu, gpu);
    }
    if (!cpu.object->size) {
        fprintf(stderr, "rejected %u of %u bodies, no object\n", cpu.object->bad, n);
        return 3;
    }
    save_file(argv[4], &cpu.object->elf, cpu.object->size);
    return 0;
}
} // namespace aggregate

int main(int argc, char **argv) { return aggregate::run(argc, argv); }
