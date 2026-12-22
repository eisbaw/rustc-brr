#include "kernels.cuh"

int main(int argc, char **argv) {
    bool parallel = argc > 1 && !strcmp(argv[1], "parallel");
    if ((argc != 5 && argc != 4) || (!parallel && strcmp(argv[1], "gpu") && strcmp(argv[1], "cpu"))) {
        fprintf(stderr, "usage: %s cpu|gpu|parallel input.qin [facts] output.o\n", argv[0]);
        return 2;
    }
    bool diagnostic = argc == 5;
    bool gpu = parallel || !strcmp(argv[1], "gpu");
    std::ifstream in(argv[2], std::ios::binary | std::ios::ate);
    auto len = in.tellg();
    if (len < 44 || len > 16 * 1024 * 1024) {
        fprintf(stderr, "bad query input size\n");
        return 2;
    }
    std::vector<U> bytes((size_t(len) + 3) / 4);
    if (!in.seekg(0).read(reinterpret_cast<char *>(bytes.data()), len))
        return 2;
    Image q{bytes.data(), nullptr};
    if (!valid(q, len)) {
        fprintf(stderr, "bad query input framing\n");
        return 2;
    }
    U n = q.count();
    std::vector<U> types(q.p[3] * 2);
    U *device_types = nullptr;
    std::vector<Point> points(Typed ? q.p[3] : 0);
    size_t graph_bytes = points.size() * sizeof(Point);
    Point *graph = nullptr;
    q.types = types.data();
    size_t rbytes = n * sizeof(Result),
           ob = sizeof(Output) +
                n * (4 * (1 + Words * MaxOps) + sizeof(Elf64_Sym) + MaxOps * sizeof(Elf64_Rela)) +
                2 * q.p[7] + q.p[10] * sizeof(Elf64_Sym) + 256;
    std::vector<Result> r(n);
    std::vector<Binding> locals(n * MaxBindings);
    std::vector<U> conflicts(n * MaxOps);
    std::vector<uint64_t> output((ob + 7) / 8);
    auto *out = reinterpret_cast<Output *>(output.data());
    U *input = nullptr, *errors = nullptr;
    Binding *bindings = nullptr;
    Result *results = nullptr;
    Output *object = nullptr, *mapped = nullptr;
    Interval *device_times = nullptr;
    std::vector<Interval> times(n);
    if (Typed)
        printf("arena_bytes %zu\n", size_t(len) + graph_bytes + types.size() * sizeof(U) + rbytes +
            ob + locals.size() * sizeof(Binding) + conflicts.size() * sizeof(U));
    auto setup = Clock::now();
    if (gpu) {
        CUDA(cudaDeviceSetLimit(cudaLimitStackSize, 64 * 1024));
        CUDA(cudaMalloc(&input, len));
        if (Typed)
            CUDA(cudaMalloc(&graph, graph_bytes));
        CUDA(cudaMalloc(&device_types, types.size() * sizeof(U)));
        CUDA(cudaMalloc(&bindings, locals.size() * sizeof(Binding)));
        CUDA(cudaMalloc(&errors, conflicts.size() * sizeof(U)));
        CUDA(cudaMalloc(&results, rbytes));
        CUDA(cudaMalloc(&object, ob));
        if (diagnostic)
            CUDA(cudaMalloc(&device_times, n * sizeof(Interval)));
        CUDA(cudaHostAlloc(&out, ob, cudaHostAllocMapped));
        CUDA(cudaHostGetDevicePointer(&mapped, out, 0));
    }
    printf("setup_us %.3f\n", elapsed(setup));
    constexpr U samples = 6;
    U runs = diagnostic ? samples + 1 : 1;
    for (U rep = 0; rep < runs; ++rep) {
        auto start = Clock::now();
        if (gpu) {
            Image device{input, device_types};
            CUDA(cudaMemcpyAsync(input, q.p, len, cudaMemcpyHostToDevice));
            CUDA(cudaMemsetAsync(bindings, 0, locals.size() * sizeof(Binding)));
            CUDA(cudaMemsetAsync(results, 0, rbytes));
            CUDA(cudaMemsetAsync(object, 0, sizeof(Output)));
            CUDA(cudaMemsetAsync(device_types, 0, q.p[3] * sizeof(U)));
            infer<<<q.p[2], 128>>>(device, device_types, graph);
            lower<<<n, 32>>>(device, results, bindings, rep == samples ? device_times : nullptr);
            check<<<n, 128>>>(results, errors);
            if (parallel)
                parallel_layout<<<1, LayoutThreads>>>(device, results, errors, object);
            else
                layout<<<1, 1>>>(device, results, errors, object);
            encode<<<n, 128>>>(device, results, object);
            publish<<<n, 128>>>(object, mapped);
            CUDA(cudaGetLastError());
            CUDA(cudaDeviceSynchronize());
        } else {
            memset(locals.data(), 0, locals.size() * sizeof(Binding));
            memset(r.data(), 0, rbytes);
            memset(out, 0, sizeof(Output));
            memset(types.data(), 0, q.p[3] * sizeof(U));
            for (U j = 0; j < q.p[2]; ++j)
                if (Typed)
                    flow(q, points.data(), types.data(), j, 0, 1);
                else
                    infer_owner(q, j, types.data(), 0, 1);
            for (U j = 0; j < n; ++j)
                analyze(q, j, r[j], locals.data() + j * MaxBindings);
            for (U j = 0; j < n; ++j)
                for (U k = 1; k <= r[j].count; ++k)
                    conflicts[j * MaxOps + k] = check_loan(r[j], k);
            plan(q, r.data(), conflicts.data(), *out);
            for (U j = 0; j < n; ++j)
                for (U k = 0; k <= r[j].count; ++k)
                    select_op(q, j, r[j], k, *out);
        }
        if (rep < samples)
            printf("region_us %.3f\n", elapsed(start));
    }
    if (!diagnostic) {
        if (!out->size) {
            fprintf(stderr, "reject %u bodies, no object\n", out->bad);
            return 3;
        }
        save_file(argv[3], &out->elf, out->size);
        return 0;
    }
    if (gpu) {
        if (Typed)
            CUDA(cudaMemcpy(points.data(), graph, graph_bytes, cudaMemcpyDeviceToHost));
        CUDA(cudaMemcpy(types.data(), device_types, q.p[3] * sizeof(U), cudaMemcpyDeviceToHost));
        CUDA(cudaMemcpy(r.data(), results, rbytes, cudaMemcpyDeviceToHost));
        CUDA(cudaMemcpy(times.data(), device_times, n * sizeof(Interval), cudaMemcpyDeviceToHost));
    }
    for (U j = 0; j < n; ++j) {
        auto &f = r[j];
        auto b = q.body(j);
        auto &bad = q.node(f.at);
        printf(
            "body %u %u %s '%s' checked=%u mir=%u closures=%u calls=%u error=%u node=%u %s/%s lo=%u hi=%u\n",
            b.def, b.root, q.text(b.kind), q.text(q.node(b.decl).name), f.checks, f.count, f.closures,
            f.calls, f.error, f.at, q.text(bad.kind), q.text(bad.op), bad.lo, bad.hi);
        for (U k = 1; k <= f.count; ++k) {
            auto x = f.mir[k];
            const char *op = x.op == Drop        ? "Drop"
                             : x.op == Borrow    ? "Borrow"
                             : x.op == JumpFalse ? "JumpFalse"
                             : x.op == Jump      ? "Jump"
                                                 : nullptr;
            if (op)
                printf("control %u %u %s %u %u %u\n", b.def, k, op, x.node, x.a, x.b);
        }
        if (gpu && b.root == b.def)
            printf("root_ns %u %llu %llu\n", b.def, times[j].start, times[j].stop);
        for (U k = 0; k < f.instances; ++k) {
            auto sub = f.substitutions[k];
            printf("substitution %u %u %u\n", sub.site, sub.def, sub.type);
        }
    }
    for (U i = 0; i < q.p[3]; ++i)
        if (types[i] && q.eq(q.node(i).kind, "Expr"))
            printf("type %u %u %u\n", q.node(i).owner, q.node(i).local, types[i]);
    for (U j = 0; j < q.p[10]; ++j) {
        auto d = q.imports()[j];
        printf("external %u %u %u %u %u %u %u %s\n", j, d.trait_crate, d.method, d.receiver, d.result,
               d.impl_crate, d.definition, q.text(d.symbol));
    }
    if (Typed) {
        save_file((std::string(argv[3]) + ".cfg").c_str(), points.data(), graph_bytes);
        U scopes = 0, built = 0, adjustments = 0, methods = 0, args = 0, forks = 0, live = 0;
        for (U i = 0; i < q.p[3]; ++i) {
            auto t = q.typed()[i];
            auto p = points[i];
            if (t.before && q.eq(q.node(i).kind, "Expr")) {
                ++scopes;
                built += bool(p.body);
                adjustments += bool(t.adjustments);
                methods += bool(t.method);
                args += bool(t.args);
            }
            forks += bool(p.other);
            live += bool(p.live);
        }
        printf("flow scopes=%u built=%u adjustments=%u methods=%u args=%u forks=%u live=%u\n",
               scopes, built, adjustments, methods, args, forks, live);
    }
    save_file(argv[3], r.data(), rbytes);
    if (!out->size) {
        fprintf(stderr, "reject %u bodies, no object\n", out->bad);
        return 3;
    }
    save_file(argv[4], &out->elf, out->size);
}
