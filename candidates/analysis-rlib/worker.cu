// HIR4 exchange, one scope and one QIN4. Use the same analysis and object
// construction as the direct object worker. Only complete libraries leave.
#include "../resident-analysis/kernels.cuh"
#include <iostream>

constexpr U ScopeBytes = 32, HeaderBytes = 24, Prefix = HeaderBytes + ScopeBytes;
constexpr U MaxName = 63, SymbolBytes = ScopeBytes + 3 + MaxName + 1;
struct Api {
    U declaration, name, count, result, args[8];
};
static_assert(sizeof(Api) == 48);

HD const U *decls(Image q) {
    auto pool_end = reinterpret_cast<const U *>(q.text(0)) + (q.p[7] + 3) / 4;
    return pool_end + 1;
}

// The original string offsets remain in the interface. Only the layout
// planner needs the generated link names. Each lane owns its item node.
HD void declare(Image q, U j, const char *scope, char *scratch, Api *api, Result *r) {
    auto b = q.body(j);
    auto info = decls(q) + 4 * b.decl;
    auto s = q.syntax(b.decl);
    auto &node = const_cast<Node &>(q.node(b.decl));
    U length = 0;
    const char *name = q.text(node.name);
    while (name[length])
        ++length;
    if (!length || length > MaxName || b.parent || b.def != info[0] || info[1] || info[2] != ~0u ||
        node.local || node.ctxt || !q.eq(b.kind, "Fn") || s.tag != 1 || s.low || s.high || b.params > 8 ||
        s.count != 2 * b.params + 1) {
        r[j].error = Signature;
        return;
    }
    auto e = q.edges(b.decl);
    // The tags of references and primitive paths overlap.
    for (U i = 0; i <= b.params; ++i) {
        U k = e[i == b.params ? 2 * i : 2 * i + 1];
        U tag = q.syntax(k).tag;
        if (!q.eq(q.node(k).kind, "Ty") || !q.op(k, "Path") || q.node(k).target != 6 ||
            tag < Bool || tag > U64) {
            r[j].error = Signature;
            return;
        }
    }
    Api a{b.decl, node.name, b.params, q.syntax(e[2 * b.params]).tag, {}};
    for (U i = 0; i < b.params; ++i)
        a.args[i] = q.syntax(e[2 * i + 1]).tag;
    api[j] = a;
    auto symbol = scratch + j * SymbolBytes;
    symbol[0] = 'g';
    symbol[1] = 'q';
    for (U k = 0; k < ScopeBytes; ++k)
        symbol[k + 2] = scope[k];
    symbol[ScopeBytes + 2] = '_';
    for (U k = 0; k <= length; ++k)
        symbol[k + ScopeBytes + 3] = name[k];
    node.name = U(symbol - q.text(0));
}

__global__ void declarations(Image q, const char *scope, char *scratch, Api *api, Result *r) {
    if (threadIdx.x < q.count())
        declare(q, threadIdx.x, scope, scratch, api, r);
}

__global__ void publish_library(U count, const char *scope, Api *api, Output *obj, char *reply) {
    U k = threadIdx.x + blockIdx.x * blockDim.x;
    if (!k)
        *reinterpret_cast<U *>(reply) = obj->size;
    if (!obj->size)
        return;
    reply += 4;
    if (k < ScopeBytes)
        reply[k] = scope[k];
    if (!k)
        *reinterpret_cast<U *>(reply + ScopeBytes) = count;
    reply += ScopeBytes + 4;
    if (k < count)
        reinterpret_cast<Api *>(reply)[k] = api[k];
    reply += sizeof(Api) * count;
    for (; k < obj->size; k += blockDim.x * gridDim.x)
        reply[k] = obj->elf.bytes()[k];
}

[[noreturn]] void reject(const char *msg) {
    fprintf(stderr, "%s\n", msg);
    exit(3);
}
uint64_t checksum(const char *bytes, size_t n) {
    uint64_t value = 0xcbf29ce484222325ULL;
    for (size_t i = 0; i < n; ++i)
        value = (value ^ uint8_t(bytes[i])) * 0x100000001b3ULL;
    return value;
}

// Separate fault injection for the declaration rows and ELF. Simulate a
// stale segment inside a correctly framed response to the new request.
void replace_segment(std::vector<char> &reply, size_t split) {
    for (const char *name : {"GPU_ANALYSIS_STALE_DECL", "GPU_ANALYSIS_STALE_OBJECT"}) {
        const char *path = getenv(name);
        if (!path)
            continue;
        std::ifstream in(path, std::ios::binary | std::ios::ate);
        auto n = in.tellg();
        if (n < 36 || n > 16 * 1024 * 1024)
            reject("bad replay length");
        std::vector<char> old(size_t(n), 0);
        if (!in.seekg(0).read(old.data(), n))
            reject("bad replay read");
        U count;
        memcpy(&count, old.data() + 32, sizeof(count));
        if (split != 36 + sizeof(Api) * count || split >= old.size())
            reject("incompatible replay");
        if (!strcmp(name, "GPU_ANALYSIS_STALE_DECL"))
            memcpy(reply.data(), old.data(), split);
        else {
            reply.resize(old.size());
            memcpy(reply.data() + split, old.data() + split, old.size() - split);
        }
    }
}

int main() {
    const char *mode = getenv("RUSTC_GPU_ANALYSIS_RLIB");
    if (!mode || (strcmp(mode, "cpu") && strcmp(mode, "gpu")))
        reject("expected cpu or gpu");
    bool gpu = !strcmp(mode, "gpu");
    U header[6];
    if (!std::cin.read(reinterpret_cast<char *>(header), sizeof(header)) || memcmp(header, "HIR4", 4) ||
        header[2] < 44 || header[2] > (16U << 20) || header[2] % 4 ||
        header[1] * 4ULL != Prefix + header[2] || header[3] != ScopeBytes || header[4] || header[5])
        reject("bad analysis request");
    size_t bytes = header[1] * 4;
    std::vector<U> raw(header[1] + (ObjectCapacity * SymbolBytes + 3) / 4);
    char *buf = reinterpret_cast<char *>(raw.data());
    memcpy(buf, header, sizeof(header));
    if (!std::cin.read(buf + HeaderBytes, bytes - HeaderBytes) || std::cin.peek() != EOF)
        reject("bad analysis framing");
    const auto request = checksum(buf, bytes);
    if (auto path = getenv("GPU_ANALYSIS_INPUT"))
        save_file(path, buf, bytes);
    auto h = raw.data() + Prefix / 4;
    Image q{h, nullptr};
    uint64_t base = 44 + 20ull * (uint64_t(h[1]) + h[2]) + 84ull * h[3] + 28ull * h[4] +
                    12ull * (uint64_t(h[5]) + h[6]) + 16ull * h[8] + 4ull * h[9] + h[7];
    if (h[10] || base > header[2] || !valid(q, base, 0x344e4951) ||
        ((base + 3) & ~3ull) + 4 + 16ull * h[3] > header[2] || decls(q)[-1] != 0 ||
        ((base + 3) & ~3ull) + 4 + 16ull * h[3] != header[2] || h[8] != 1 || h[2] != h[4] + 3)
        reject("analysis requires public root functions");
    U n = q.count();
    for (U j = 0; j < n; ++j) {
        auto body = q.body(j);
        if (q.node(body.decl).owner != body.def || (j && q.body(j - 1).decl >= body.decl))
            reject("analysis requires distinct ordered body owners");
    }
    size_t split = 36 + n * sizeof(Api);
    size_t ob = sizeof(Output) + n * (4 * (1 + Words * MaxOps) + sizeof(Elf64_Sym) + SymbolBytes) + 256;
    size_t rbytes = n * sizeof(Result), bb = n * MaxBindings * sizeof(Binding), cb = n * MaxOps * sizeof(U),
           tb = 2 * h[3] * sizeof(U);
    auto setup = Clock::now();
    std::vector<char> reply;
    double setup_us, region_us;
    if (gpu) {
        U *input, *types, *errors;
        Binding *bindings;
        Result *results;
        Api *api;
        Output *object;
        char *mapped, *out;
        CUDA(cudaDeviceSetLimit(cudaLimitStackSize, 64 * 1024));
        CUDA(cudaMalloc(&input, bytes + n * SymbolBytes));
        CUDA(cudaMalloc(&types, tb));
        CUDA(cudaMalloc(&bindings, bb));
        CUDA(cudaMalloc(&results, rbytes));
        CUDA(cudaMalloc(&errors, cb));
        CUDA(cudaMalloc(&api, n * sizeof(Api)));
        CUDA(cudaMalloc(&object, ob));
        CUDA(cudaHostAlloc(&out, 4 + ob + split, cudaHostAllocMapped));
        CUDA(cudaHostGetDevicePointer(&mapped, out, 0));
        setup_us = elapsed(setup);
        auto start = Clock::now();
        Image device{input + Prefix / 4, types};
        char *packet = reinterpret_cast<char *>(input);
        CUDA(cudaMemcpyAsync(input, buf, bytes, cudaMemcpyHostToDevice));
        CUDA(cudaMemsetAsync(bindings, 0, bb));
        CUDA(cudaMemsetAsync(results, 0, rbytes));
        CUDA(cudaMemsetAsync(object, 0, sizeof(Output)));
        CUDA(cudaMemsetAsync(types, 0, tb));
        infer<<<h[2], 128>>>(device, types, nullptr);
        lower<<<n, 32>>>(device, results, bindings, nullptr);
        check<<<n, 128>>>(results, errors);
        declarations<<<1, LayoutThreads>>>(device, packet + HeaderBytes, packet + bytes, api, results);
        parallel_layout<<<1, LayoutThreads>>>(device, results, errors, object);
        encode<<<n, 128>>>(device, results, object);
        publish_library<<<n, 128>>>(n, packet + HeaderBytes, api, object, mapped);
        CUDA(cudaGetLastError());
        CUDA(cudaDeviceSynchronize());
        region_us = elapsed(start);
        U size;
        memcpy(&size, out, sizeof(size));
        if (!size || size > ob)
            reject("analysis requires public root functions with supported bodies");
        reply.assign(out + 4, out + 4 + split + size);
    } else {
        std::vector<U> types(2 * h[3]), errors(n * MaxOps);
        std::vector<Binding> bindings(n * MaxBindings);
        std::vector<Result> r(n);
        std::vector<Api> api(n);
        std::vector<uint64_t> output((ob + 7) / 8);
        auto &out = *reinterpret_cast<Output *>(output.data());
        q.types = types.data();
        setup_us = elapsed(setup);
        auto start = Clock::now();
        for (U j = 0; j < h[2]; ++j)
            infer_owner(q, j, types.data(), 0, 1);
        for (U j = 0; j < n; ++j)
            analyze(q, j, r[j], bindings.data() + j * MaxBindings);
        for (U j = 0; j < n; ++j) {
            for (U k = 1; k <= r[j].count; ++k)
                errors[j * MaxOps + k] = check_loan(r[j], k);
            declare(q, j, buf + HeaderBytes, buf + bytes, api.data(), r.data());
        }
        plan(q, r.data(), errors.data(), out);
        if (!out.size || out.size > ob)
            reject("analysis requires public root functions with supported bodies");
        for (U j = 0; j < n; ++j)
            for (U k = 0; k <= r[j].count; ++k)
                select_op(q, j, r[j], k, out);
        reply.resize(split + out.size);
        memcpy(reply.data(), buf + HeaderBytes, ScopeBytes);
        memcpy(reply.data() + ScopeBytes, &n, 4);
        memcpy(reply.data() + 36, api.data(), n * sizeof(Api));
        memcpy(reply.data() + split, out.elf.bytes(), out.size);
        region_us = elapsed(start);
    }
    fprintf(stderr, "analysis backend=%s bodies=%u setup_us=%.3f region_us=%.3f\n", mode, n, setup_us,
            region_us);
    replace_segment(reply, split);
    if (auto path = getenv("GPU_ANALYSIS_DUMP"))
        save_file(path, reply.data(), reply.size());
    uint64_t receipt[] = {request, checksum(reply.data(), reply.size())};
    std::cout.write(reply.data(), reply.size());
    std::cout.write(reinterpret_cast<char *>(receipt), sizeof(receipt));
    return std::cout.flush() ? 0 : 1;
}
