#pragma once
#include "../lexer-runtime-mir/lower.cuh"

namespace runtime_mir {
// One warp reduces reachable MIR uses per owner. The pinned QIN opcodes
// have no Drop, tail call, inline assembly, yield or raw borrow. Reject
// unknown instructions instead of inferring absence of mutation.
struct Usage {
    const Builder &e;
    U b;
    Body f;
    static constexpr U Mutate = 4, Capture = 8, SharedBorrow = 2;
    static constexpr U Escapes = Mutate | Capture;
    static constexpr U Invalid = 1u << 31;

    MIR_HD bool benefits(U type) const {
        auto ty = e.w.q.type(type);
        return ty.tag > 5 && ty.tag != 9 && !(ty.tag == 8 && ty.count == 0);
    }
    MIR_HD U binding(U site, U flags) const {
        // A parameter's simple binding is its original local. Destructuring
        // and later let-bindings introduce distinct locals.
        auto &pat = e.w.m.code[begin(site)];
        if (pat.op != PatternPlace || pat.b != None || pat.extra)
            return 0;
        auto &input = e.w.m.code[begin(pat.a)];
        if (input.op != Input)
            return 0;
        if (input.body != f.def || input.a >= f.params)
            return Invalid;
        return flags << (4 * (input.a + 1));
    }
    MIR_HD U place(U pc, U flags) const {
        places::Event p{};
        p.x = e.w.m.code[pc];
        if (!p.trace(e.w, pc))
            return Invalid;
        if (p.count && p.chain[0].kind == places::DerefStep)
            return 0;
        if (p.kind == places::LocalBase)
            return binding(p.base, flags);
        if (p.kind == places::ArgumentBase) {
            U arg = e.w.m.code[begin(p.base)].a;
            return arg < f.params ? flags << (4 * (arg + 1)) : Invalid;
        }
        return 0;
    }
    MIR_HD bool returns(U pc) const {
        // Forward a call result through transparent expression joins only.
        auto &m = e.w.m;
        U site = m.code[pc].site;
        for (U j = 0; j < MaxPCs; ++j) {
            pc = m.code[pc].next;
            if (!pc)
                break;
            auto &x = m.code[pc];
            if (x.op == Jump || x.op == ScopeEnd)
                continue;
            if (x.op == Return)
                return x.a == site;
            if (x.op != Join || x.a != site)
                break;
            site = x.dst;
        }
        return false;
    }
    // At a call, a redundant mutable reborrow can forward the original pointer
    // when it is dead on the continuation. A moved argument must lose both
    // readonly and captures(none). Only follow a single straight-line path.
    MIR_HD U forwarded(U call, U arg) const {
        auto &m = e.w.m;
        auto &borrow = m.code[arg];
        if (borrow.op != Borrow || borrow.b == Shared)
            return 0;
        auto deref = places::Event::previous(e.w, arg, borrow);
        auto &load = m.code[deref];
        if (load.op != Deref)
            return 0;
        auto &base = m.code[places::Event::previous(e.w, deref, load)];
        if (base.op != Place || base.type != borrow.type)
            return 0;
        U usage = binding(base.a, Escapes);
        if (!usage)
            return 0;
        U at = m.code[call].next;
        for (U j = 0; at && j < MaxPCs; ++j) {
            auto &x = m.code[at];
            if (x.op == Return)
                return usage;
            if (x.other || x.op == Closure || (x.op == Jump && x.next == at))
                return 0;
            if ((x.op == Place || x.op == Copy || x.op == Move) && x.a == base.a)
                return 0;
            at = x.next;
        }
        return 0;
    }
#ifdef GPU_FINAL_USAGE
#include "../lexer-publish/final.cuh"
#endif
    MIR_HD U visit(U pc) const {
        const auto &x = e.w.m.code[pc];
        using places::Event;
        if (x.body != f.def)
            return Invalid;
        if (x.op == Assign || x.op == AssignOp)
            return place(Event::operand(e.w, x.a), Mutate);
        if (x.op == Borrow || (x.op == Bind && x.b)) {
            U source = x.op == Bind ? begin(x.site) : Event::previous(e.w, pc, x);
            if (!x.b || x.b > TwoPhase)
                return Invalid;
            return place(source, x.b == Shared ? SharedBorrow | Capture : Escapes);
        }
        U flags = 0;
        if (x.op == Call) {
#ifdef GPU_FINAL_USAGE
            flags |= callUsage(pc);
#else
            if (returns(pc))
                flags |= Escapes;
#endif
            for (U i = 0; i < x.count; ++i) {
                U arg = Event::operand(e.w, e.w.q.p[e.w.q.l.edge + x.first + i]);
                auto &y = e.w.m.code[arg];
                if (y.op == Move || ((y.op == Field || y.op == Deref) && y.flags == Move))
                    flags |= place(arg, Escapes);
                else if (y.op == Borrow)
                    flags |= forwarded(pc, arg);
            }
        } else if (x.op == Closure) {
            for (U i = 0; i < x.count; ++i) {
                auto c = e.w.q.capture(x.first + i);
                if (c.use == 4)
                    continue;
                if (c.count || (c.use != Shared && c.use != Mutable))
                    return Invalid;
                flags |= binding(c.base, c.use == Shared ? SharedBorrow | Capture : Escapes);
            }
        } else if (x.op != TestRange && x.op != Never && action(e.w.q, x) == None)
            return Invalid;
        return flags;
    }
    MIR_HD void run(U lane, U stride) const {
        auto &g = e.bodies[b];
        if (e.w.out->error || g.error)
            return;
        auto q = e.w.q;
        auto kind = q.text(f.kind);
        if (equal(kind, "Closure") || equal(kind, "Const")) {
            if (!lane)
                g.attributes = None;
            return;
        }
        if (!(equal(kind, "Fn") || equal(kind, "AssocFn")) || f.params > 6 || f.def != f.root ||
            e.w.reach[b].error) {
            if (!lane)
                g.fail(434, f.item);
            return;
        }
        U ret = q.site(f.value).result;
        U flags = ret && ret <= q.l.types ? (benefits(ret) ? Mutate : 0) : Invalid;
        for (U j = 0; j < f.params; ++j) {
            auto &in = e.w.m.code[begin(paramSite(q, f, j))];
            if (in.op != Input || in.a != j || !in.type || in.type > q.l.types)
                flags |= Invalid;
            else if (benefits(in.type))
                flags |= Mutate;
        }
        auto &r = e.w.reach[b];
        if (flags == Mutate)
            for (U j = lane; j < r.count; j += stride)
                flags |= visit(r.pcs[j]);
#ifdef __CUDA_ARCH__
        for (U d = 16; d; d /= 2)
            flags |= __shfl_down_sync(~0u, flags, d);
#ifdef GPU_WARP_PUBLISH
        // All early exits above are uniform for one owner.
        __shared__ U partial[4];
        if (!(lane % 32))
            partial[lane / 32] = flags;
        __syncthreads();
        if (!lane)
            flags = partial[0] | partial[1] | partial[2] | partial[3];
#endif
#endif
        if (!lane) {
#ifdef GPU_FINAL_USAGE
            if ((flags & HasInvoke) && (flags & FoldedReturn))
                flags |= Escapes;
            flags &= ~(HasInvoke | FoldedReturn);
#endif
            if (flags & Invalid) {
                g.fail(435, f.item);
                return;
            }
            U n = flags ? f.params + 1 : 0;
            while (n && ((flags >> (4 * (n - 1))) & Escapes) == Escapes)
                --n;
            g.attributes = (n << 28) | (flags & ((1u << (4 * n)) - 1));
        }
    }
};
#ifdef __CUDACC__
__global__ void runtimeAttributes(Builder e) {
    U b = blockIdx.x;
    Usage{e, b, e.w.q.body(b)}.run(threadIdx.x, blockDim.x);
}
#endif
} // namespace runtime_mir
