#pragma once
#include "../lexer-mir/compile.cuh"
#include <elf.h>

namespace native {
using namespace lir;
// This research ABI accepts the trusted QIN5 compiler pair only.
constexpr U MaxBodies=128, MaxPCs=4096, TextBytes=128*1024;
struct Reach {
    U count, error, site, base, words, frame;
    U pcs[MaxPCs];
};
struct Edge { U offset, target; };
struct Fragment {
    U count, offset, failure, links;
    U words[48];
    Edge edge[3]; // optional call and up to two control successors
};
struct Output {
    U error, at, owner, words, size, count;
    U bodies[MaxBodies];
    alignas(8) unsigned char object[TextBytes];
};
struct Plan {
    U requested, live[MaxBodies], index[MaxBodies];
    U root, missing;
};
// Resolve structural arguments through QIN5's type table. The same Core
// DefId can be called at many different monomorphizations.
struct Types {
    Image q;
    MIR_HD Type get(U id) const { return id ? q.type(id) : Type{}; }
    MIR_HD Type arg(Type ty, U j) const {
        if (j>=ty.count) return {};
        auto p=q.param(ty.first+j);
        return p[0]==1 ? get(p[1]) : Type{};
    }
    MIR_HD bool core(Type ty, U def) const {
        return ty.tag==11 && ty.crate==2 && ty.def==def;
    }
    MIR_HD bool error(Type ty) const {
        if (ty.tag!=11 || ty.crate || ty.count) return false;
        for (U j=0; j<q.l.owners; ++j) {
            auto o=q.owner(j);
            if (o.def==ty.def) return equal(q.text(q.node(o.base).name),"EscapeError");
        }
        return false;
    }
    MIR_HD bool tuple(Type ty) const {
        auto offset=arg(ty,0);
        return ty.tag==8 && ty.count==2 && offset.tag==4 && !offset.aux && error(arg(ty,1));
    }
    MIR_HD bool result(Type ty) const {
        return core(ty,45239) && arg(ty,0).tag==2 && tuple(arg(ty,1));
    }
    MIR_HD bool string(Type ty) const {
        return ty.tag==9 && !ty.aux && arg(ty,1).tag==6;
    }
    MIR_HD bool optionChar(Type ty) const {
        return core(ty,44817) && arg(ty,0).tag==2;
    }
    MIR_HD bool entry(Body f) const {
        return f.params==1 && string(get(q.site(paramSite(q,f,0)).type)) &&
            result(get(q.site(f.value).result));
    }
};
struct Work {
    Image q;
    Module m;
    Reach *reach;
    U *seen;
    Fragment *fragments;
    Plan *plan;
    Output *out;

    // QIN5 stores crate records immediately after its 11-word header.
    // The intrinsic DefIds below are meaningful only in this exact core.
    MIR_HD bool pinnedCore() const {
        for (U j=0; j<q.p[1]; ++j) {
            auto c=q.p+11+j*5;
            if (c[0]==2) return c[1]==3997129787u && c[2]==825709058u &&
                equal(q.text(c[3]),"core") &&
                equal(q.text(c[4]),"Svh { hash: Fingerprint(1130196784395166057, 1466171213824116318) }");
        }
        return false;
    }
    MIR_HD U find(U id) const {
        for (U j=0; j<q.l.bodies; ++j)
            if (q.body(j).def==id && j!=plan->missing) return j;
        return None;
    }
    MIR_HD U named(const char *name) const {
        for (U j=0; j<q.l.bodies; ++j) {
            auto f=q.body(j);
            if (f.def==f.root && equal(q.text(q.node(f.item).name),name)) return j;
        }
        return None;
    }
    MIR_HD void fail(U error, U at=0, U owner=0) const {
        out->error=error; out->at=at; out->owner=owner;
    }
    MIR_HD void enqueue(U b, Reach &r, U pc) const {
        if (!pc || r.error) return;
        if (pc>=m.slots || m.code[pc].body!=q.body(b).def || !m.code[pc].op || r.count==MaxPCs) {
            r.error=90; return;
        }
        if (!seen[pc]) { seen[pc]=1; r.pcs[r.count++]=pc; }
    }
    // One writer per body. The MIR pass assigns disjoint PC ranges even
    // when nested owners share their parent's node table.
    MIR_HD void visit(U b) const {
        Reach &r=reach[b];
        r.count=0; r.error=m.fn[b].error; r.site=m.fn[b].at;
        auto owner=ownerRange(q,b);
        r.frame=32+16*owner.size;
        if (r.frame>32752) r.error=91;
        enqueue(b,r,m.fn[b].entry);
        for (U k=0; k<r.count && !r.error; ++k) {
            auto &x=m.code[r.pcs[k]];
            enqueue(b,r,x.next);
            enqueue(b,r,x.other);
            enqueue(b,r,x.unwind);
        }
    }

    MIR_HD void request(U b) const {
        if (plan->live[b]) return;
        plan->live[b]=1;
        plan->index[plan->requested++]=b;
    }
    // Keep a finite queue of local instances. Closures are code dependencies
    // even when a foreign combinator is responsible for invoking them.
    MIR_HD void discover(bool all, bool omit) const {
        plan->missing=omit ? named("scan_escape") : None;
        U start=named("unescape_char");
        if (start==None) { fail(404); return; }
        if (!Types{q}.entry(q.body(start))) { fail(95,q.body(start).item,q.body(start).def); return; }
        plan->root=start;
        if (all) {
            for (U b=0; b<q.l.bodies; ++b) request(b);
        } else request(start);
        for (U j=0; j<plan->requested; ++j) {
            U b=plan->index[j];
            auto &r=reach[b];
            if (r.error) { fail(r.error,r.site,q.body(b).def); return; }
            out->bodies[out->count++]=q.body(b).def;
            for (U k=0; k<r.count; ++k) {
                auto &x=m.code[r.pcs[k]];
                if ((x.op==Call && !x.crate) || x.op==Closure) {
                    U callee=find(x.def);
                    if (callee==None) { fail(404,x.site,x.body); return; }
                    request(callee);
                }
            }
        }
    }
    MIR_HD U local(U site) const { return 32+16*q.node(site).local; }
    MIR_HD U skip(U pc) const {
        for (U n=0; n<MaxPCs; ++n) {
            auto &x=m.code[pc];
            if (x.op!=Jump && x.op!=ScopeEnd && !(x.op==Deref && x.a==x.dst) &&
                !(x.op==Borrow && x.a==x.dst) && !(x.op==Bind && x.a==x.dst && !x.b) &&
                !(x.op==Constant && x.extra==None && q.type(x.type).tag==12)) return pc;
            pc=x.next;
        }
        return 0;
    }
    MIR_HD bool use(const Instruction &x, U place) const {
        return (x.op==Place || x.op==Copy || x.op==Move) && x.a==place;
    }
    // The observed non-Copy locals are bound once and have no destructor.
    // Reject a second use even on alternative paths. This conservative
    // check does not solve general move paths or loop-carried lifetimes.
    MIR_HD U moved(const Reach &r, const Instruction &x) const {
        for (U k=0; k<r.count; ++k) {
            auto &other=m.code[r.pcs[k]];
            if (other.site!=x.site && use(other,x.a)) return 382;
        }
        return 0;
    }
    // Root-level explicit &mut borrows. An initializer bound to a local
    // lives through its last use. Argument-only borrows expire at the call.
    MIR_HD U overlap(const Reach &r, const Instruction &second) const {
        auto &target=m.code[middle(second.a)];
        if (target.op!=Place) return 95;
        auto pos=q.node(second.site).lo;
        for (U k=0; k<r.count; ++k) {
            auto &prior=m.code[r.pcs[k]];
            if (prior.op!=Borrow || prior.a==prior.dst || prior.b!=Mutable ||
                q.node(prior.site).lo>=pos || m.code[middle(prior.a)].a!=target.a) continue;
            auto init=q.node(prior.site).parent;
            if (!q.kind(init,"LetStmt")) continue;
            U stmt=q.node(init).parent, pat=q.child(stmt,0);
            if (!q.op(pat,"Binding")) return 95;
            for (U j=0; j<r.count; ++j) {
                auto &u=m.code[r.pcs[j]];
                if (use(u,pat) && q.node(u.site).lo>pos) return 499;
            }
        }
        return 0;
    }
};
} // namespace native
