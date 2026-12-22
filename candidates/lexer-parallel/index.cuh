#pragma once
#include "visit.cuh"

namespace parallel {
struct Uses {
    U highest, invertedLowest, last;
    MIR_HD void record(U site, U pos) {
#ifdef __CUDA_ARCH__
        atomicMax(&highest,site);
        atomicMax(&invertedLowest,~site);
        atomicMax(&last,pos);
#else
        highest=std::max(highest,site);
        invertedLowest=std::max(invertedLowest,~site);
        last=std::max(last,pos);
#endif
    }
};
constexpr U MaxCalls=64, MaxLoans=32;
struct Dependency { U target, site; };
struct Index {
    U calls, loans;
    Dependency local[MaxCalls];
    U loan[MaxLoans];
};
struct Context : Work {
    Index *index;
    Uses *uses;

    // Collection precedes request-time omission of a local definition.
    MIR_HD U lookup(U def) const {
        for (U j=0; j<q.l.bodies; ++j)
            if (q.body(j).def==def) return j;
        return None;
    }

    // Local reads and root-level loans are gathered once, in reachable
    // order. Keep the same conservative rejection policy as lexer-native.
    MIR_HD U moved(const Reach &, const Instruction &x) const {
        auto u=uses[x.a];
        return u.highest!=x.site || ~u.invertedLowest!=x.site ? 382 : 0;
    }
    MIR_HD U overlap(const Reach &r, const Instruction &second) const {
        auto &target=m.code[middle(second.a)];
        if (target.op!=Place) return 95;
        auto pos=q.node(second.site).lo;
        auto &idx=index[&r-reach];
        for (U j=0; j<idx.loans; ++j) {
            auto &prior=m.code[idx.loan[j]];
            if (q.node(prior.site).lo>=pos || m.code[middle(prior.a)].a!=target.a) continue;
            auto init=q.node(prior.site).parent;
            if (!q.kind(init,"LetStmt")) continue;
            U pat=q.child(q.node(init).parent,0);
            if (!q.op(pat,"Binding")) return 95;
            if (uses[pat].last>pos) return 499;
        }
        return 0;
    }
    MIR_HD void selectPC(U pc) const {
        if (seen[pc]) {
            U b=seen[pc]-1;
            if (plan->live[b]) Selector<Context>{*this,b,fragments[pc]}.lower(pc);
        }
    }
};

// Consecutive lanes own consecutive BFS positions. Both compact lists
// retain BFS order, including repeated calls to the same local definition.
MIR_HD inline U append(bool take, U lane, U &tail) {
#ifdef __CUDA_ARCH__
    U mask=__ballot_sync(Full,take);
    U slot=tail+preceding(mask,lane);
    tail+=__popc(mask);
#else
    (void)lane;
    U slot=tail;
    tail+=take;
#endif
    return slot;
}
MIR_HD inline void gather(Context w, U b, U lane, U stride) {
    auto &r=w.reach[b];
    auto &idx=w.index[b];
    U calls=0, loans=0;
    for (U base=0; base<r.count; base+=stride) {
        U pc=base+lane<r.count ? r.pcs[base+lane] : 0;
        auto &x=w.m.code[pc];
        if (w.use(x,x.a)) w.uses[x.a].record(x.site,w.q.node(x.site).lo);
        bool dep=(x.op==Call && !x.crate) || x.op==Closure;
        bool borrow=x.op==Borrow && x.a!=x.dst && x.b==Mutable;
        U i=append(dep,lane,calls), j=append(borrow,lane,loans);
        if (dep && i<MaxCalls) idx.local[i]={w.lookup(x.def),x.site};
        if (borrow && j<MaxLoans) idx.loan[j]=pc;
    }
    if (!lane) {
        idx.calls=calls;
        idx.loans=loans;
        if (calls>MaxCalls || loans>MaxLoans) r.error=90;
    }
}
struct Queue { U items[MaxBodies], live[MaxBodies]; };

// Process each owner's compact dependency list in warp-sized batches.
// The first requesting site wins, including for a missing definition.
MIR_HD inline void discover(Context w, Queue &q, U lane, U stride, bool all, bool omit) {
    U n=w.q.l.bodies, start=w.named("unescape_char");
    U hidden=omit ? w.named("scan_escape") : None;
    if (!w.pinnedCore()) { if (!lane) w.fail(95); return; }
    if (start==None) { if (!lane) w.fail(404); return; }
    auto root=w.q.body(start);
    if (w.q.p[0]==0x344e4951 && w.reach[start].error) {
        if (!lane) w.fail(w.reach[start].error,w.reach[start].site,root.def);
        return;
    }
    if (!Types{w.q}.entry(root)) { if (!lane) w.fail(95,root.item,root.def); return; }
    if (!lane) {
        w.plan->root=start;
        w.plan->missing=hidden;
    }
    U tail=all ? n : 1;
    for (U b=lane; b<n; b+=stride) {
        q.live[b]=all || b==start;
        if (b<tail) q.items[b]=all ? b : start;
    }
#ifdef __CUDA_ARCH__
    __syncwarp();
#endif
    for (U j=0; j<tail; ++j) {
        U b=q.items[j];
        auto &r=w.reach[b];
        if (r.error) { if (!lane) w.fail(r.error,r.site,w.q.body(b).def); return; }
        if (!lane) {
            w.out->bodies[j]=w.q.body(b).def;
            w.out->count=j+1;
        }
        auto &idx=w.index[b];
        for (U k=0; k<idx.calls; k+=stride) {
            bool valid=k+lane<idx.calls;
            U to=valid ? idx.local[k+lane].target : None;
            bool absent=valid && (to==None || to==hidden);
#ifdef __CUDA_ARCH__
            U missing=__ballot_sync(Full,absent);
            if (missing) {
                if (!lane) w.fail(404,idx.local[k+__ffs(missing)-1].site,w.q.body(b).def);
                return;
            }
            U peers=__match_any_sync(Full,to);
            valid=valid && !preceding(peers,lane);
#else
            if (absent) { w.fail(404,idx.local[k].site,w.q.body(b).def); return; }
#endif
            bool push=valid && !q.live[to];
            U slot=append(push,lane,tail);
            if (push) {
                q.live[to]=1;
                q.items[slot]=to;
            }
#ifdef __CUDA_ARCH__
            __syncwarp();
#endif
        }
    }
    if (!lane) {
        w.plan->requested=tail;
        for (U j=0; j<tail; ++j) {
            auto body=w.q.body(q.items[j]);
            if (equal(w.q.text(body.kind),"Const")) { w.fail(95,body.item,body.def); return; }
        }
    }
    for (U j=lane; j<tail; j+=stride) {
        w.plan->index[j]=q.items[j];
        w.plan->live[q.items[j]]=1;
    }
}
} // namespace parallel
