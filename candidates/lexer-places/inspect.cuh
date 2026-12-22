#pragma once
#include "places.cuh"

namespace places {
// Published LPB1 bytes and diagnostics are final before this pass. Reuse
// the reachable order from that compilation, including rejected owners.
// Replaying the same dataflow here exposes the masks before the block
// scratch is reused. Keep production and instrumentation costs separable.
struct Capture {
    Work w;
    Trace *trace;
    Loan *pending;

    MIR_HD void index() const {
        auto q=w.q;
        Index result{0x314c504c,q.l.bodies,0,0,16,64,16,None};
        for (U b=0;b<q.l.bodies;++b) {
            auto f=q.body(b);
            auto &r=w.reach[b];
            auto &m=w.m.fn[b];
            trace->owners[b]={f.def,f.parent,f.root,f.item,f.value,f.params,equal(q.text(f.kind),"Const"),
                m.entry,m.ret,m.cleanup,r.error,r.site,result.events,r.count,0,0};
            result.events+=r.count;
            if (m.error || !r.count || result.events>Capacity) result.magic=0;
        }
        trace->index=result;
    }

    MIR_HD static bool less(const checks::Region &x,const checks::Region &y) {
        if (x.origin!=y.origin) return x.origin<y.origin;
        if (x.span!=y.span) return x.span<y.span;
        if (x.cause!=y.cause) return x.cause<y.cause;
        if (x.base!=y.base) return x.base<y.base;
        return x.mode<y.mode;
    }

    MIR_HD static void reject(OwnerRow &row) {
#ifdef __CUDA_ARCH__
        atomicExch(&row.loanCount,None);
#else
        row.loanCount=None;
#endif
    }

    // Bits 16..31 hold a guard's one-based tuple field. Zero denotes the
    // entire scrutinee. A fake borrow protects the place actually tested
    // by a pattern branch, whereas the guard's binding borrows its input.
    MIR_HD bool guardField(U b,const Event &e,Loan &loan) const {
        if (e.x.op!=Branch || e.guard!=e.x.site || e.pattern==None ||
            e.test==None || begin(e.test)!=loan.start || !e.x.next || !e.x.other) return false;
        if (!w.q.op(e.pattern,"Tuple")) return true;
        U field=None;
        for (U j=0;j<w.q.args(e.pattern).count;++j) {
            U item=w.q.child(e.pattern,j);
            auto &place=w.m.code[begin(item)];
            if (place.op!=PatternPlace || place.a!=e.pattern || place.b!=j ||
                w.seen[begin(item)]!=b+1 || place.extra) return false;
            auto &test=w.m.code[middle(item)];
            auto &bind=w.m.code[end(item)];
            if (loan.cause==checks::GuardBinding) {
                if (item!=loan.binding) continue;
                if (bind.op!=Bind || bind.a!=item || bind.dst!=loan.binding ||
                    w.seen[end(item)]!=b+1) return false;
            } else {
                if (test.op!=TestLiteral && test.op!=TestRange && test.op!=TestVariant) continue;
                if (test.a!=item || !test.next || !test.other || test.next==test.other ||
                    w.seen[middle(item)]!=b+1) return false;
            }
            // This representation carries one selected field per loan.
            if (field!=None) return false;
            field=place.b;
        }
        if (field>=0xffff) return false;
        loan.flags|=(field+1)<<16;
        return true;
    }

    MIR_HD void generate(U b,checks::Loans &state,U *rank,U lane,U stride) const {
        if (!trace->index.magic) return;
        auto &row=trace->owners[b];
        auto &r=w.reach[b];
        auto events=trace->events+row.eventFirst;
        auto loans=pending+PerBody*b;
        auto &s=state.stored;
        if (!lane) {
            r.error=0;
            s.count=0;
        }
        for (U j=lane;j<r.count;j+=stride) {
            auto &e=events[j];
            e={};
            if (!e.build(w,r.pcs[j])) reject(row);
        }
#ifdef __CUDA_ARCH__
        __syncthreads();
#endif
        checks::checkStored(w,b,s,lane,stride);
#ifdef __CUDA_ARCH__
        __syncthreads();
#endif
        if (row.loanCount==None) return;
        U stored=s.count;
        if (stored) {
            for (U j=lane;j<r.count;j+=stride) {
                auto &e=events[j];
                U pos=s.range.local(e.pc);
                e.stored=s.live[pos]&s.issued[pos];
                for (U k=0;k<stored;++k) if (s.origin[k]==e.pc) e.flags|=Tracked;
            }
#ifdef __CUDA_ARCH__
            __syncthreads();
#endif
            for (U k=lane;k<stored;k+=stride) {
                U pc=s.origin[k], start=None;
                auto &x=w.m.code[pc];
                bool indirect;
                U var=s.place(w,x,indirect);
                for (U j=0;j<r.count;++j) {
                    auto &e=events[j];
                    if (e.x.op==Bind && e.x.dst==s.binding[k]) start=e.x.next;
                }
                if (start==None) { reject(row); continue; }
                loans[k]={row.def,1,k,pc,x.site,start,None,checks::Operand,var,x.b,
                    s.binding[k],s.root[k],s.ancestors[k],None,None,Tracked|(indirect ? Reborrow : 0u)};
            }
        }
#ifdef __CUDA_ARCH__
        __syncthreads();
#endif
        // The temporary pass is also observed on stored-loan diagnostics.
        auto &t=state.temps;
        checks::checkTemps(w,b,t,lane,stride);
#ifdef __CUDA_ARCH__
        __syncthreads();
#endif
        if (row.loanCount==None) return;
#ifdef __CUDA_ARCH__
        // All lanes must observe the sentinel before the leader publishes
        // the count (or a failed temporary analysis replaces it).
        __syncthreads();
#endif
        if (t.count>t.Limit || (r.error && r.error!=499 && r.error!=502 && r.error!=596)) {
            if (!lane) reject(row);
            return;
        }
        if (!lane) row.loanCount=stored+t.count;
        // Atomic append order in Temporaries is a scheduling detail. Rank
        // the complete origin identities and permute the live bits with them.
        for (U k=lane;k<t.count;k+=stride) {
            U id=0;
            for (U j=0;j<t.count;++j) id+=less(t.loan[j],t.loan[k]);
            rank[k]=id;
        }
#ifdef __CUDA_ARCH__
        __syncthreads();
#endif
        for (U j=lane;t.count && j<r.count;j+=stride) {
            auto &e=events[j];
            U pos=t.range.local(e.pc);
            for (U k=0;k<t.count;++k) {
                if (e.pc==t.loan[k].origin) e.flags|=Tracked;
                if ((t.active[pos][k/32]>>(k%32))&1) {
                    U bit=rank[k];
                    (bit<32 ? e.low : e.high)|=1u<<(bit%32);
                }
            }
        }
#ifdef __CUDA_ARCH__
        __syncthreads();
#endif
        for (U k=lane;k<t.count;k+=stride) {
            auto v=t.loan[k];
            U id=rank[k];
            bool duplicate=false;
            for (U j=0;j<t.count;++j) if (j!=k && rank[j]==id) duplicate=true;
            if (duplicate) { reject(row); continue; }
            U j=0;
            while (j<r.count && events[j].pc!=v.origin) ++j;
            if (j==r.count) { reject(row); continue; }
            auto &e=events[j];
            Loan loan{row.def,0,id,v.origin,v.span,v.start,v.last,v.cause,v.base,v.mode,
                None,v.base,0,None,e.guard,e.flags};
            if (v.cause==checks::CaptureRef) {
                for (U a=0;a<e.x.count;++a) {
                    auto c=w.q.capture(e.x.first+a);
                    if (c.base!=v.base || c.use!=v.mode) continue;
                    if (c.closure!=e.x.def || c.slot!=a || c.count || loan.capture!=None)
                        reject(row);
                    loan.capture=c.slot;
                }
                if (loan.capture==None) reject(row);
                loan.flags|=Captured;
            } else if (v.cause==checks::GuardBinding) {
                loan.binding=v.base;
            } else {
                if (e.kind==LocalBase || e.kind==CaptureBase) loan.root=e.base;
                if (e.flags&Reborrow) for (U a=0;a<stored;++a) {
                    if (e.base!=loans[a].binding) continue;
                    loan.root=loans[a].root;
                    loan.ancestors=loans[a].ancestors|(1u<<a);
                }
            }
            if ((v.cause==checks::GuardPlace || v.cause==checks::GuardBinding) &&
                !guardField(b,e,loan)) reject(row);
            loans[stored+id]=loan;
        }
    }

    MIR_HD void compact(U b,U lane,U stride) const {
        auto &meta=trace->index;
        if (!meta.magic) return;
        U first=0;
        for (U j=0;j<=b;++j) {
            auto n=trace->owners[j].loanCount;
            if (n>PerBody) return;
            if (j<b) first+=n;
        }
        auto &row=trace->owners[b];
        if (!lane) {
            row.loanFirst=first;
            if (b+1==meta.bodies) meta.loans=first+row.loanCount;
        }
        for (U j=lane;j<row.loanCount;j+=stride)
            trace->loans[first+j]=pending[b*PerBody+j];
    }
};

#ifdef __CUDACC__
__global__ void placesIndex(Capture c) { c.index(); }
__global__ void placeEvents(Capture c) {
    __shared__ checks::Loans scratch;
    __shared__ U rank[checks::Temporaries::Limit];
    c.generate(blockIdx.x,scratch,rank,threadIdx.x,blockDim.x);
}
__global__ void placeLoans(Capture c) { c.compact(blockIdx.x,threadIdx.x,blockDim.x); }
#endif
using Base=lexer_library::Scheduled<lexer_quality::RegisterPass>;
struct Schedule : Base {
    Trace *trace=nullptr;
    Loan *pending=nullptr;
    explicit Schedule(Work w): Base(w) {}
    void execute(Work work,bool all,bool missing) {
        Base::execute(work,all,missing);
        if (!trace) return;
        Capture c{work,trace,pending};
        U bodies=work.q.l.bodies;
#ifdef __CUDACC__
        placesIndex<<<1,1>>>(c);
        placeEvents<<<bodies,64>>>(c);
        placeLoans<<<bodies,64>>>(c);
#else
        checks::Loans scratch;
        U rank[checks::Temporaries::Limit];
        c.index();
        for (U b=0;b<bodies;++b) c.generate(b,scratch,rank,0,1);
        for (U b=0;b<bodies;++b) c.compact(b,0,1);
#endif
    }
};
struct Profile : lexer_resolved::Profile { using Backend=Schedule; };
} // namespace places
