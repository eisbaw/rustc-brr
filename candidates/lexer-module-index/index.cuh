// One warp per enum. Every round reads the preceding complete set of widths.
// Zero means unresolved. A cycle cannot resolve within the number of types.
__global__ void indexModule(const Source *src, Arena *a, Module *g) {
    constexpr U limit = Lookup::Limit;
    __shared__ U widths[limit];
    Resolve q{{{*src, *a}}};
    auto &index = g->lookup;
    U t = threadIdx.x, k = t / 32, lane = t % 32, n = g->scope.count;
    if (!t)
        index.layout = false;
    if (t < Lookup::Buckets)
        index.bodies[t] = index.variants[t] = 0;
    if (t < limit)
        widths[t] = 0;
    __syncthreads();
    if (a->out.error != ~Wide(0) || a->out.bodies > MaxBodies)
        return;
    if (t < a->out.bodies) {
        U b = t + 1, h = Lookup::bucket(q, a->out.body[b].symbol);
        index.bodyNext[b] = atomicExch(index.bodies + h, b);
    }
    if (!n || n > limit) {
        if (!t)
            index.layout = !n;
        return;
    }
    const auto &shape = g->types[k];
    if (k < n && !shape.error) {
        for (U v = lane; v < shape.variants; v += 32) {
            U id = 1 + k * MaxVariants + v;
            U h = Lookup::bucket(q, shape.arm[v].name);
            index.variantNext[id] = atomicExch(index.variants + h, id);
        }
    }
    for (U round = 0; round < n; ++round) {
        U largest = 1;
        bool pending = false;
        if (k < n && !widths[k]) {
            if (shape.error)
                pending = true;
            else
                for (U v = lane; v < shape.variants; v += 32) {
                    auto arm = shape.arm[v];
                    U width = 1;
                    for (U h = arm.begin; h < arm.end; ++h) {
                        U ty = shape.field[h].type;
                        U w = ty < EnumBase ? 1 : 0;
                        if (!w) {
                            for (U l = 0; l < n; ++l)
                                if (g->types[l].name + EnumBase == ty)
                                    w = widths[l];
                        }
                        pending |= !w;
                        width += w;
                    }
                    largest = max(largest, width);
                }
        }
        largest = __reduce_max_sync(0xffffffff, largest);
        pending = __any_sync(0xffffffff, pending || largest > 6);
        __syncthreads();
        if (!lane && !widths[k] && !pending)
            widths[k] = largest;
        if (!__syncthreads_count(k < n && pending)) {
            if (!t)
                index.layout = true;
            return;
        }
    }
}
