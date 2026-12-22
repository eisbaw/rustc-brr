#pragma once
#define LEXER_LIBRARY
#include "../lexer-iterator/worker.cu"

namespace quality {
using namespace token;

// Scope is the iterator selector's private code stream. Only unsigned
// offset 64-bit loads/stores based directly on SP are candidates. The
// indirect upper 32 KiB of large frames and the ABI header stay in memory.
constexpr U Slots=4096, HeaderSlots=3, ForwardLimit=12;
constexpr U Load=0xf94003e0, Store=0xf90003e0, JumpWord=0x14000000;
MIR_HD inline U stackOp(U word) { return word & 0xffc003e0; }
MIR_HD inline U slot(U word) { return (word>>10)&4095; }

MIR_HD inline void barrier() {
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
}

struct SlotsUsed {
    U bits[Slots/32];
    MIR_HD void mark(U i) {
#ifdef __CUDA_ARCH__
        atomicOr(bits+i/32,1u<<(i%32));
#else
        bits[i/32]|=1u<<(i%32);
#endif
    }
    MIR_HD bool has(U i) const { return (bits[i/32]>>(i%32))&1; }
};

struct Traces {
    U pcs[MaxPCs];
    uint16_t preferred[MaxPCs], order[MaxPCs];
    // Single writer follows the chosen successor until a join already
    // laid out or a terminal, restarting in the original BFS order.
    MIR_HD void arrange(U n) {
        U count=0;
        for (U start=0; start<n; ++start) {
            U i=start;
            while (i<n && preferred[i]!=MaxPCs+1) {
                order[count++]=i;
                U next=preferred[i];
                preferred[i]=MaxPCs+1;
                i=next;
            }
        }
    }
};

struct Scratch {
    union {
        Tick moves[MaxPCs];
        Traces traces;
    };
    SlotsUsed escaped, live;
    U invalid;
};

// The pre-layout offset field temporarily holds the sole predecessor.
// None represents an entry or a join. Multiple incoming edges from the
// same fragment also conservatively count as a join.
MIR_HD inline void incoming(U &pred, U pc) {
#ifdef __CUDA_ARCH__
    if (atomicCAS(&pred,0u,pc)) atomicExch(&pred,None);
#else
    pred=pred ? None : pc;
#endif
}

MIR_HD inline void inspectEdges(Context w, U pc) {
    auto &f=w.fragments[pc];
    for (U j=0; j<f.links; ++j) {
        U t=f.edge[j].target;
        if (t<w.m.slots) incoming(w.fragments[t].offset,pc);
    }
}

// Reject changes to the selector's private frame contract before forwarding
// or deleting a single word. The upper half is reached through x17. Escapes
// to either half must start at a site boundary and fit the whole site.
MIR_HD inline bool stackAddress(const Fragment &f, U j, U frame, SlotsUsed &escaped) {
    U word=f.words[j], rd=word&31;
    if (word==0x914023f1) { // add x17,sp,#8,lsl #12
        if (j+1>=f.count) return false;
        U next=f.words[j+1];
        return (next&0xff8003e0)==0xf9000220 && (Slots+slot(next))*8<frame;
    }
    if (!j) return false;
    U prev=f.words[j-1];
    if (word==0x8b3063ff) // epilogue add sp,sp,x16
        return prev==(0xd2800010|(frame<<5)) && j+2==f.count && f.words[j+1]==0xd65f03c0;
    if (rd==31 || word!=(0x8b2063e0|(rd<<16)|rd) ||
        (prev&0xffe0001f)!=(0xd2800000|rd)) return false;
    U offset=(prev>>5)&65535;
    if (offset<HeaderSlots*8 || (offset-Context::LocalBase)%Context::LocalBytes ||
        offset+Context::LocalBytes>frame) return false;
    for (U k=offset/8; k<offset/8+Context::LocalWords && k<Slots; ++k) escaped.mark(k);
    return true;
}

// Fixed branches in the UTF-8 decoder, bounds and trap sequences are
// relative to their own instruction, unlike the relocatable CFG edges.
// Conservatively forbid any optimizable stack transfer inside such a span.
MIR_HD inline bool safeFragment(const Fragment &f, U frame, SlotsUsed &escaped) {
    static_assert(sizeof(f.words)/sizeof(U)<64 && Context::LocalWords==7);
    Tick removable=0, spans=0;
    for (U j=0; j<f.count; ++j) {
        U word=f.words[j];
        bool baseSP=(word&0x3e0)==0x3e0;
        if (baseSP && (word&0x0a000000)==0x08000000) {
            if ((stackOp(word)!=Load && stackOp(word)!=Store) || slot(word)*8>=frame)
                return false;
            if (slot(word)>=HeaderSlots) removable|=Tick(1)<<j;
        }
        bool addSub=(word&0x1f000000)==0x11000000 || (word&0x1fe00000)==0x0b200000;
        bool destSP=(word&0x2000001f)==31;
        if (addSub && (baseSP || destSP) && !stackAddress(f,j,frame,escaped)) return false;
#ifdef GPU_GRAPH_CODEGEN
        // The packed frame pass can shorten address pairs and returns.
        // Do not change any instruction covered by a selector-local jump.
        if (addSub && (baseSP || destSP)) removable|=Tick(1)<<j;
#endif
        if ((word&31)==31 && (word&0x1f800000)==0x12000000 &&
            (word&0x60000000)!=0x60000000) return false; // logical immediate writing SP
        U delta=0;
        if ((word&0x7c000000)==JumpWord) // B or BL
            delta=((word&0x03ffffff)^0x02000000)-0x02000000;
        else if ((word>>24)==0x54 || (word&0x7e000000)==0x34000000) // B.cond or CBZ/CBNZ
            delta=(((word>>5)&0x7ffff)^0x40000)-0x40000;
        else if ((word&0x7e000000)==0x36000000) // TBZ/TBNZ
            delta=(((word>>5)&0x3fff)^0x2000)-0x2000;
        if (delta) {
            U target=j+delta;
            if (target>=f.count) return false;
            // A jump into the second half of an address pair bypasses
            // the offset initializer. The first word is a valid target.
            if ((f.words[target]&0xffe003e0)==0x8b2003e0 ||
                (target && f.words[target-1]==0x914023f1)) return false;
            spans|=((Tick(1)<<target)-1)^((Tick(1)<<j)-1);
        }
    }
    return !(removable&spans);
}

// Scan backward through linear incoming paths. Only stores, comparisons
// and edge branches are transparent. Unknown instructions, calls, pairs
// and local decoder control flow kill all register facts. Loads and the
// selector's integer immediates kill just their destination.
MIR_HD inline U source(Context w, U pc, U j, U target) {
    U changed=0;
    for (U depth=0; depth<ForwardLimit; ++depth) {
        auto &f=w.fragments[pc];
        while (j) {
            U word=f.words[--j], rd=word&31, op=stackOp(word);
            if (op==Store) {
                if (slot(word)==target) return (changed>>rd)&1 ? None : rd;
            } else if (op==Load || (word&0xff800000)==0xd2800000) {
                changed|=1u<<rd;
            } else if (word!=JumpWord && (word&0xfffffff0)!=0x54000000 &&
                       (word&0xffc0001f)!=0xf100001f) return None;
        }
        pc=f.offset;
        if (!pc || pc==None) break;
        j=w.fragments[pc].count;
    }
    return None;
}

// Seven argument/result words plus scratch fit ten 6-bit decisions.
// Keep any further loads in memory. All source searches observe the
// original instructions, including writes eliminated during compaction.
MIR_HD inline Tick planMoves(Context w, U pc, Scratch &s) {
    auto &f=w.fragments[pc];
    Tick moves=0;
    U shift=0;
    for (U j=0; j<f.count; ++j) {
        U word=f.words[j], i=slot(word);
        if (stackOp(word)!=Load || i<HeaderSlots) continue;
        U reg=shift<60 && !s.escaped.has(i) ? source(w,pc,j,i) : None;
        if (reg==None) s.live.mark(i);
        else moves|=Tick(reg+1)<<shift;
        shift+=6;
    }
    return moves;
}

MIR_HD inline void compact(Context w, U pc, Scratch &s, U k) {
    auto &f=w.fragments[pc];
    Tick moves=s.moves[k];
    U n=0, edge=0;
    for (U j=0; j<f.count; ++j) {
        U word=f.words[j], i=slot(word);
        if (i>=HeaderSlots && stackOp(word)==Store && !s.escaped.has(i) && !s.live.has(i)) continue;
        if (i>=HeaderSlots && stackOp(word)==Load) {
            U reg=moves&63;
            moves>>=6;
            if (reg) {
                U dst=word&31;
                if (reg-1==dst) continue;
                word=0xaa0003e0|((reg-1)<<16)|dst;
            }
        }
        // Selector-local branches span fixed decoder/trap sequences
        // without direct SP transfers. Only inter-fragment edges and
        // external XID calls require relocation after removing transfers.
        if (edge<f.links && f.edge[edge].offset==j) f.edge[edge++].offset=n;
        if (word==0x94000000) {
            for (auto &x:w.meta->xid) if (x.pc==pc) x.instruction=n;
        }
        f.words[n++]=word;
    }
    f.count=n;
    f.offset=k;
}

// Lay out test chains along the mismatch edge, keeping each next
// comparison contiguous. Ordinary branches prefer the true edge.
MIR_HD inline U preferred(Context w, U pc) {
    auto &f=w.fragments[pc];
    if (!f.links || f.words[f.edge[f.links-1].offset]!=JumpWord) return MaxPCs;
    U op=w.m.code[pc].op;
    bool test=op==TestLiteral || op==TestVariant || op==TestRange;
    return w.fragments[f.edge[test ? 0 : f.links-1].target].offset;
}

MIR_HD inline void fallthrough(Fragment &f, U next, U k) {
    f.offset=k;
    if (!f.links || f.words[f.edge[f.links-1].offset]!=JumpWord) return;
    auto &jump=f.edge[f.links-1];
    if (jump.target!=next) {
        if (f.links!=2 || f.edge[0].target!=next) return;
        auto &cond=f.words[f.edge[0].offset];
        if ((cond&0xfffffff0)!=0x54000000) return;
        cond^=1;
        f.edge[0].target=jump.target;
    }
    --f.links;
    --f.count;
}

#ifdef GPU_GRAPH_CODEGEN
#include "../graph-codegen/iterator.cuh"
#endif

MIR_HD inline void transform(Context w, U b, Scratch &s, U lane, U stride) {
    auto &r=w.reach[b];
#ifdef GPU_GRAPH_CODEGEN
    if (!lane) r.words=0;
#endif
    U entry=w.skip(w.m.fn[b].entry);
    if (!lane) s.invalid=!entry || !w.fragments[entry].count;
    for (U i=lane; i<Slots/32; i+=stride) s.escaped.bits[i]=s.live.bits[i]=0;
    barrier();
    for (U k=lane; k<r.count; k+=stride) {
        U pc=r.pcs[k];
        auto &f=w.fragments[pc];
        f.offset=pc==entry ? None : 0;
        if (!f.failure && !safeFragment(f,r.frame,s.escaped)) f.failure=90;
        if (parallel::validate(w,b,pc,k)!=None) {
#ifdef __CUDA_ARCH__
            atomicExch(&s.invalid,1u);
#else
            s.invalid=1;
#endif
        }
    }
    barrier();
    if (s.invalid) return; // Normal size pass reports original errors in order.
    for (U k=lane; k<r.count; k+=stride) inspectEdges(w,r.pcs[k]);
    barrier();
    for (U k=lane; k<r.count; k+=stride) s.moves[k]=planMoves(w,r.pcs[k],s);
    barrier();
    for (U k=lane; k<r.count; k+=stride) compact(w,r.pcs[k],s,k);
    barrier();
#ifdef GPU_GRAPH_CODEGEN
    graph_codegen::pack(w,b,s,lane,stride);
#endif
    auto &t=s.traces;
    for (U k=lane; k<r.count; k+=stride) {
        t.pcs[k]=r.pcs[k];
        t.preferred[k]=preferred(w,r.pcs[k]);
    }
    barrier();
    if (!lane) t.arrange(r.count);
    barrier();
    for (U k=lane; k<r.count; k+=stride) {
        U pc=r.pcs[k]=t.pcs[t.order[k]];
        U next=k+1<r.count ? t.pcs[t.order[k+1]] : 0;
        auto &f=w.fragments[pc];
        fallthrough(f,next,k);
        if (pc==entry && !f.count) f.words[f.count++]=0xd503201f;
    }
    barrier();
    // A chain of fully coalesced fragments aliases the next nonempty
    // fragment. Retarget before normal sizing validates landing sites.
    for (U k=lane; k<r.count; k+=stride) {
        auto &f=w.fragments[r.pcs[k]];
        for (U i=0; i<f.links; ++i) {
            U &target=f.edge[i].target;
            if (target>=w.m.slots) continue;
            U j=w.fragments[target].offset;
            while (j+1<r.count && !w.fragments[target].count) target=r.pcs[++j];
        }
    }
}

#ifdef __CUDACC__
__global__ void optimize(Context w) {
    __shared__ Scratch scratch;
    if (!w.out->error && w.plan->live[blockIdx.x])
        transform(w,blockIdx.x,scratch,threadIdx.x,blockDim.x);
}
#endif

struct RegisterPass {
    static void run(Context w) {
#ifdef __CUDACC__
        optimize<<<w.q.l.bodies,parallel::Threads>>>(w);
#else
        Scratch scratch;
        for (U b=0; b<w.q.l.bodies; ++b)
            if (w.plan->live[b]) transform(w,b,scratch,0,1);
#endif
    }
};
using Schedule=Pipeline<iterator_backend::IteratorBackend,RegisterPass>;
} // namespace quality
