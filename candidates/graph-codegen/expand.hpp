#pragma once
#include "../whole-lexer/image.hpp"

// A compiler-private copy of GPU7. Each caller has its own append-only
// space for fresh locals, basic blocks, operations and immutable descriptors.
// The original packet remains readable by every block, including recursive
// calls and calls between functions being expanded at the same time.
namespace expand {
using namespace wide;
constexpr U Extra = 112, MaxBody = 48, MaxLocals = 128, MaxBlocks = 128;
constexpr U Side = 24;
constexpr U Stride = (MaxLocals + 2) + MaxBlocks + (MaxBody + Extra) * 20 + Extra * Side;
inline U words(Header h) { return h.words + Stride * h.items; }
inline U fragments(Header h) { return h.ops + (MaxBody + Extra) * h.items; }

__device__ Arg shift(Arg a, U base) {
    if (a.tag == 8 || a.tag == 9) {
        a.a += base;
        if (a.c)
            a.c += base;
    }
    return a;
}

__device__ bool full(U abi, U n) {
    if (!abi)
        return !n;
    if (abi == Indirect)
        return n && n <= 128;
    U a = abi & 255, b = abi >> 8 & 15, offset = abi >> 12 & 15;
    return a + b == n && (!b || offset == a);
}

__device__ bool matches(Image src, const Ins &call, const Item &g) {
    if (g.kind != 1 || g.argc != call.width || g.argc > 4 || g.count > MaxBody ||
        call.dst != src.layouts(g)[g.locals] || !full(call.dst, size_of(local_type(src, g, 0))) ||
        bytes(call.args[2]) != size_of(local_type(src, g, 0)) ||
        (call.dst && (call.args[2].tag != 8 || call.args[2].c)))
        return false;
    for (U j = 0; j < call.width; ++j) {
        auto actual = part(src, call.args[1].tag, j);
        auto formal = part(src, src.layouts(g)[g.locals + 1], j);
        if (formal.offset != actual.offset || !full(actual.offset, bytes(actual.value)) ||
            bytes(formal.value) != bytes(actual.value) ||
            (formal.offset &&
             (formal.value.tag != 8 || formal.value.c || !formal.value.a ||
              formal.value.b + bytes(formal.value) > size_of(local_type(src, g, formal.value.a)))))
            return false;
    }
    return true;
}

__device__ Ins jump(U block) {
    Ins s{};
    s.op = Goto;
    s.aux = block;
    return s;
}
__device__ Ins move(Arg to, Arg from) {
    Ins s{};
    if (bytes(to)) {
        s.op = Copy;
        s.args[0] = from;
        s.args[2] = to;
    }
    return s;
}
__device__ bool supported(const Ins &s) {
    if (s.op == Forward || s.op == Entry)
        return false;
    if (s.op == Switch)
        return s.width <= Side / 3;
    if (s.op == Aggregate || s.op == Invoke || s.op == Check || intrinsic(s.op))
        return s.width <= Side / 6;
    return true;
}
__device__ Ins clone(Image src, U *out, Ins s, U local, U block, U side, U epilogue, U cleanup) {
    if (s.op == Return)
        return jump(epilogue);
    // Landing pads have already saved the exception object at sp+40.
    // Continue into the enclosing cleanup instead of unwinding the caller.
    if (s.op == Resume && cleanup)
        return jump(cleanup - 1);
    bool unwind = s.op == Invoke || s.op == Check || s.op == Drop;
    s.args[0] = shift(s.args[0], local);
    s.args[2] = shift(s.args[2], local);
    if (unwind) {
        U &target = s.args[1].d;
        if (!target)
            target = cleanup;
        else if (!(target >> 31))
            target += block;
    } else
        s.args[1] = shift(s.args[1], local);
    if (s.op == Goto || unwind || s.op == Switch || intrinsic(s.op)) {
        if (s.aux != ~0u)
            s.aux += block;
    }
    if (s.op == Switch) {
        for (U j = 0; j < s.width * 3; ++j)
            out[side + j] = src.p[s.other + j] + (j % 3 == 2 ? block : 0);
        s.other = side;
    } else if (s.op == Aggregate || s.op == Invoke || s.op == Check || intrinsic(s.op)) {
        U &at = s.op == Aggregate ? s.aux : intrinsic(s.op) ? s.other : s.args[1].tag;
        auto fields = reinterpret_cast<Field *>(out + side);
        for (U j = 0; j < s.width; ++j) {
            Field field = part(src, at, j);
            field.value = shift(field.value, local);
            fields[j] = field;
        }
        at = side;
    }
    return s;
}

// One block owns the entire caller. Each lane inspects an operation,
// then copies an independent piece of the selected callee and its side tables.
__global__ void inlineGraph(Image src, U *out, ssa::Counts *stats) {
    U id = blockIdx.x, lane = threadIdx.x, stride = blockDim.x;
    const auto &root = src.item(id);
    if (root.kind != 1 || root.count > MaxBody || root.locals > MaxLocals || root.nblocks > MaxBlocks)
        return;
    Item f = root;
    U at = src.h().words + id * Stride;
    f.types = at;
    f.blocks = f.types + MaxLocals + 2;
    f.body = f.blocks + MaxBlocks;
    U side = f.body + (MaxBody + Extra) * 20;
    auto ops = reinterpret_cast<Ins *>(out + f.body);
    for (U j = lane; j < f.count; j += stride)
        ops[j] = src.ins(root, j);
    for (U j = lane; j < f.locals; j += stride)
        out[f.types + j] = src.layouts(root)[j];
    for (U j = lane; j < f.nblocks; j += stride)
        out[f.blocks + j] = src.block_map(root)[j];
    __shared__ U selected;
    if (!lane)
        selected = ~0u;
    __syncthreads();
    U cursor = 0, grew = 0;
    Image current{out};
    while (cursor < f.count && grew < 12) {
        for (U pc = cursor + lane; pc < f.count; pc += stride) {
            const auto &s = ops[pc];
            if (s.op != Invoke || s.other == ~0u || s.aux == ~0u || s.args[1].d >> 31)
                continue;
            U target = wide_symbol(src, s.other);
            const auto &g = src.item(target);
            if (target == id || g.kind != 1 || g.count + g.argc + 3 > root.count + Extra - f.count ||
                g.locals + f.locals > MaxLocals || g.nblocks + 2 + f.nblocks > MaxBlocks ||
                !matches(current, s, g))
                continue;
            atomicMin(&selected, pc);
        }
        __syncthreads();
        U pc = selected;
        if (pc == ~0u)
            break;
        Ins call = ops[pc];
        Item g = src.item(wide_symbol(src, call.other));
        cursor = pc + 1;
        bool bad = false;
        for (U j = lane; j < g.count; j += stride)
            bad |= !supported(src.ins(g, j));
        for (U j = lane; j < g.locals; j += stride)
            bad |= size_of(local_type(src, g, j)) > 128;
        if (__syncthreads_or(bad)) {
            if (!lane)
                selected = ~0u;
            __syncthreads();
            continue;
        }
        U entry = f.count, body = entry + g.argc + 1, exit = body + g.count;
        U base = f.nblocks + 1;
        for (U j = lane; j < g.locals; j += stride)
            out[f.types + f.locals + j] = src.layouts(g)[j];
        for (U j = lane; j < g.argc; j += stride) {
            auto a = part(current, call.args[1].tag, j);
            auto v = part(src, src.layouts(g)[g.locals + 1], j);
            ops[entry + j] = move(shift(v.value, f.locals), a.value);
        }
        for (U j = lane; j < g.nblocks; j += stride)
            out[f.blocks + base + j] = body + src.block_map(g)[j];
        for (U j = lane; j < g.count; j += stride)
            ops[body + j] = clone(src, out, src.ins(g, j), f.locals, base,
                                  side + (body + j - root.count) * Side, base + g.nblocks, call.args[1].d);
        if (!lane) {
            selected = ~0u;
            ops[pc] = jump(f.nblocks);
            out[f.blocks + f.nblocks] = entry;
            ops[body - 1] = jump(base);
            out[f.blocks + base + g.nblocks] = exit;
            ops[exit] = move(call.args[2], {8, f.locals, 0, 0, bytes(call.args[2])});
            ops[exit + 1] = jump(call.aux);
        }
        f.nblocks += g.nblocks + 2;
        f.locals += g.locals;
        f.count = exit + 2;
        ++grew;
        __syncthreads();
    }
    if (!lane && grew) {
        f.first = src.h().ops + id * (MaxBody + Extra);
        out[f.types + f.locals] = src.layouts(root)[root.locals];
        out[f.types + f.locals + 1] = src.layouts(root)[root.locals + 1];
        reinterpret_cast<Item *>(out + 6)[id] = f;
        if (stats)
            atomicAdd(&stats->inlined, grew);
    }
}
} // namespace expand
