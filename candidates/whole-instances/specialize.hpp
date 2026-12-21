#pragma once
#include "../whole-backend/image.hpp"

// A row binds one declaration and its ABI to an immutable shared template.
// The fact dictionary is indexed from 1. Zero is reserved for absent offsets.
namespace instances {
constexpr U Magic = 0x36555047;
struct Row {
    U family, substs, root, scratch, count;
};
struct Key {
    U family, substs;
};
__host__ __device__ inline Row row(Image x, const Item &f) {
    return *reinterpret_cast<const Row *>(x.p + f.types);
}

// Structural envelope only. Concrete operations do not exist on the host.
// Bound duplicate data and name references as well as the template workspace.
inline size_t validate(Image x, U &scratch) {
    auto h = x.h();
    U first = 6 + 12 * h.items;
    if (!h.items || h.items > 8192 || h.globals > h.items || !h.cgus || !h.ops || h.words < first)
        fail("bad instance header");
    Wide ops = 0, total = 0, copied = 0;
    for (U i = 0; i < h.items; i++) {
        const auto &f = x.item(i);
        if (f.name < first || f.length < 2 || f.visibility > 3 ||
            Wide(f.name) * 4 + f.length > Wide(h.words) * 4 ||
            reinterpret_cast<const char *>(x.p + f.name)[f.length - 1])
            fail("instance symbol");
        copied += f.length;
        if (f.kind == 2) {
            if (i >= h.globals || f.body < first || !f.count ||
                Wide(f.body) * 4 + f.count > Wide(h.words) * 4 || !f.first || f.first > 4096 ||
                (f.first & (f.first - 1)) ||
                (f.locals && (f.locals > h.items || x.item(f.locals - 1).kind != 2 ||
                              Wide(f.argc) + 8 > f.count)))
                fail("instance constant");
            copied += f.count;
            continue;
        }
        if (f.kind != 1 || f.types < first || Wide(f.types) + 5 > h.words || f.first != ops ||
            f.locals <= f.argc || f.argc > 3 || f.locals > 1024 || !f.nblocks ||
            f.nblocks > f.count || Wide(f.blocks) + f.nblocks != f.body ||
            f.body + 20ull * f.count > h.words || x.p[f.blocks])
            fail("instance shape");
        const auto r = row(x, f);
        if (r.family < first || Wide(r.family) + f.locals > f.blocks ||
            (f.blocks - r.family - f.locals) % 6 || r.scratch != total ||
            Wide(f.types) + 6 + f.argc + 5ull * r.count > h.words || !r.substs || r.root > 1 ||
            (r.root && i < h.globals))
            fail("instance binding");
        total += f.body - r.family + 20ull * f.count;
        ops += f.count;
    }
    if (ops != h.ops || total > 16 * 1024 * 1024 || copied > Wide(h.words) * 4)
        fail("instance image bounds");
    scratch = U(total);
    return 8192 + ((copied + 7) & ~Wide(7)) + h.items * size_t(4096 + 128 + 256) +
           ops * (768 + 16 * 24 + 128);
}
using Status = unsigned long long;
__device__ inline void reject(Status *error, U symbol, U code) {
    atomicMin(error, (Status(symbol) << 32) | code);
}
struct Binding {
    const Arg *facts;
    Row r;
    U id;
    Status *error;
    __device__ Arg at(U k, U tag = 0) const {
        if (!k || k > r.count || (tag && facts[k - 1].tag != tag)) {
            reject(error, id, 2);
            return {};
        }
        return facts[k - 1];
    }
    __device__ U offset(U k) const { return k ? at(k, 17).a : 0; }
    __device__ void substitute(Arg &a) const {
        if (a.tag == 13) {
            a = at(a.a);
            if (a.tag != 1 && a.tag != 10 && a.tag != 11 && a.tag != 12)
                reject(error, id, 3);
        } else if (a.tag == 8 || a.tag == 9) {
            a.b = offset(a.b);
            U n = size_of(at(a.d, 16).a);
            a.d = n | ((a.c ? n : 0) << 16);
        }
    }
};
__device__ U lookup(const Key *keys, U n, Arg edge) {
    for (U i = 0; i < n; ++i)
        if (keys[i].family == edge.a && keys[i].substs == edge.b && edge.a)
            return i;
    return n;
}
// A block-wide fixed point discovers all reachable call and shim edges.
// Reject a missing key or disagreement with the compiler's independent
// codegen manifest before any native object can be published.
__global__ void discover(Image x, Key *keys, Status *error) {
    __shared__ U state[8192];
    U n = x.h().items;
    for (U i = threadIdx.x; i < n; i += blockDim.x) {
        auto f = x.item(i);
        Row r = f.kind == 1 ? row(x, f) : Row{};
        keys[i] = {r.family, r.substs};
        state[i] = r.root;
    }
    __syncthreads();
    for (U i = threadIdx.x; i < n; i += blockDim.x) {
        if (keys[i].family)
            for (U j = 0; j < i; ++j)
                if (keys[j].family == keys[i].family && keys[j].substs == keys[i].substs)
                    reject(error, i, 8);
    }
    for (;;) {
        bool progress = false;
        for (U i = threadIdx.x; i < n; i += blockDim.x) {
            if (atomicCAS(&state[i], 1, 2) != 1)
                continue;
            progress = true;
            const auto &f = x.item(i);
            Row r = row(x, f);
            auto facts = reinterpret_cast<const Arg *>(x.p + f.types + 6 + f.argc);
            for (U k = 0; k < r.count; k++) {
                if (facts[k].tag != 15)
                    continue;
                U j = lookup(keys, n, facts[k]);
                if (j == n)
                    reject(error, i, 1);
                else
                    atomicCAS(&state[j], 0, 1);
            }
        }
        if (!__syncthreads_or(progress))
            break;
    }
    for (U i = threadIdx.x; i < n; i += blockDim.x)
        if (x.item(i).kind == 1 && state[i] != 2)
            reject(error, i, 4);
}

// One block per concrete instance. Template words are read-only and the
// output ranges are disjoint, including for different uses of the same T.
__global__ void specialize(U *p, U base, U items, const Key *keys, Status *error) {
    U id = blockIdx.x;
    Image x{p};
    Item f = x.item(id);
    if (f.kind != 1)
        return;
    const auto r = row(x, f);
    const U *abi = p + f.types + 5;
    Binding b{reinterpret_cast<const Arg *>(abi + f.argc + 1), r, id, error};
    U start = base + r.scratch;
    U lane = threadIdx.x;
    U *out = p + start;
    for (U i = lane; i < f.locals; i += blockDim.x)
        out[i] = b.at(p[r.family + i], 16).a | (i <= f.argc ? abi[i] << 16 : 0);
    for (U i = lane; i < (f.blocks - r.family - f.locals) / 6; i += blockDim.x) {
        Field value = reinterpret_cast<const Field *>(p + r.family + f.locals)[i];
        Arg &v = value.value;
        if (v.tag == 14) {
            auto t = b.at(v.a, 18);
            value.offset = t.a;
            v = {1, t.c, t.d, 0, t.b};
        } else {
            value.offset = b.offset(value.offset);
            b.substitute(v);
        }
        reinterpret_cast<Field *>(out + f.locals)[i] = value;
    }
    U blocks = start + f.blocks - r.family;
    for (U i = lane; i < f.nblocks; i += blockDim.x)
        p[blocks + i] = p[f.blocks + i];
    U body = blocks + f.nblocks;
    for (U pc = lane; pc < f.count; pc += blockDim.x) {
        Ins s = x.ins(f, pc);
        Arg &a = s.args[0];
        U type = a.d;
        for (auto &arg : s.args)
            b.substitute(arg);
        if (s.op == Call) {
            auto edge = b.at(s.other);
            if (edge.tag == 0) {
                s.op = Goto;
            } else if (edge.tag == 15) {
                s.other = lookup(keys, items, edge);
                if (s.other == items)
                    reject(error, id, 1);
            } else
                reject(error, id, 5);
        } else if (s.op == 29) {
            auto t = b.at(type, 16);
            if (!t.c || t.c > 8 || (t.d && t.c < bytes(s.args[2])) || Wide(a.b) + t.b > ~0u)
                reject(error, id, 6);
            a.b += t.b;
            a.d = (a.d & 0xffff0000) | t.c;
            s.op = Copy;
        } else if (s.op >= Add && s.op <= Ge) {
            s.aux = bytes(a) * 8;
        }
        reinterpret_cast<Ins *>(p + body)[pc] = s;
    }
    __syncthreads();
    if (!lane) {
        auto &d = reinterpret_cast<Item *>(p + 6)[id];
        d.types = start;
        d.blocks = blocks;
        d.body = body;
    }
}

__global__ void check_typed(U *p, Status *error) {
    U id = blockIdx.x * blockDim.x + threadIdx.x;
    Image x{p};
    // Keep the original header unchanged while other lanes read it.
    if (id >= x.h().items || x.item(id).kind != 1)
        return;
    if (memory_error(x, x.item(id))) {
        reject(error, id, 7);
    }
}
} // namespace instances
