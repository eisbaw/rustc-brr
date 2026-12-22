#pragma once
#include "../lexer-parallel/index.cuh"

namespace token {
using namespace native;

constexpr U Xid=20, Start=19, Continue=20;
// Kernel parameters from the independently pinned dependency. An empty
// entry keeps the standalone symbol emitted by the common layout pass.
struct Delivery {
    U low, high;
    char svh[96], entry[sizeof("gpu_first_token_")+32];
};
// Within this compiler profile, values are arrays of up to seven words.
// Rust ABI does not prescribe this representation. It is also the wire
// layout used by the private caller for the top-level Token result.
struct Record { U cursor, token, kind, literal, base; };
struct Import { U pc, instruction; };
struct Metadata {
    Record record;
    Import xid[2];
    U constant, scalar;
};
struct Context : parallel::Context {
    Metadata *meta;
    MIR_HD U local(U site) const { return 16+56*q.node(site).local; }
    MIR_HD bool pinnedXid(const Delivery &pin) const {
        for (U j=0; j<q.p[1]; ++j) {
            auto c=q.p+11+j*5;
            if (c[0]==Xid)
                return c[1]==pin.low && c[2]==pin.high &&
                    equal(q.text(c[3]),"unicode_xid") &&
                    equal(q.text(c[4]),pin.svh);
        }
        return false;
    }
    MIR_HD U width(Type t) const {
        Types types{q};
        if (t.tag==9) return types.string(t) ? 2 : 1;
        if (t.tag==8) return t.count<=3 ? (t.count ? t.count : 1) : 0;
        if (t.tag==11) {
            if (t.crate) return t.crate==2 && (t.def==47451 || t.def==40887 ||
                t.def==44817 || t.def==45239) ? 2 : 0;
            auto &r=meta->record;
            return t.def==r.cursor ? 3 : t.def==r.token ? 7 : t.def==r.kind ? 6 :
                t.def==r.literal ? 4 : t.def==r.base ? 1 : 0;
        }
        return t.tag==1 || t.tag==2 || t.tag==4 || t.tag==7 ? 1 : 0;
    }
    MIR_HD Type type(U site) const { return Types{q}.get(q.site(site).type); }
    MIR_HD U words(U site) const { return width(type(site)); }

    // Resolve local declaration identities in the input, including a
    // literal char constant used by both value and pattern lowering.
    MIR_HD bool declarations() const {
        auto &r=meta->record;
        for (U j=0; j<q.l.owners; ++j) {
            auto owner=q.owner(j);
            if (!q.kind(owner.base,"Item")) continue;
            auto name=q.text(q.node(owner.base).name);
            if (equal(name,"Cursor")) r.cursor=owner.def;
            if (equal(name,"Token")) r.token=owner.def;
            if (equal(name,"TokenKind")) r.kind=owner.def;
            if (equal(name,"LiteralKind")) r.literal=owner.def;
            if (equal(name,"Base")) r.base=owner.def;
        }
        if (!(r.cursor && r.token && r.kind && r.literal && r.base)) return false;
        U b=named("EOF_CHAR");
        if (b==None) return false;
        auto f=q.body(b);
        if (!equal(q.text(f.kind),"Const") || type(f.value).tag!=2) return false;
        auto init=m.code[middle(f.value)];
        if (init.op!=Literal || init.extra!=2 || init.b) return false;
        meta->constant=f.def;
        meta->scalar=init.a;
        return true;
    }
    // A compact work queue per whole compilation. Collection has already
    // identified each call site, so no rescanning the local CFG here.
    MIR_HD void discover(bool all, bool omit, const Delivery &pin) const {
        if (!pinnedCore() || !pinnedXid(pin) || !declarations()) { fail(95); return; }
        U start=named("first_token");
        if (start==None) { fail(404); return; }
        auto f=q.body(start);
        if (f.params!=1 || !Types{q}.string(type(paramSite(q,f,0))) || words(f.value)!=7) {
            fail(95,f.item,f.def); return;
        }
        plan->root=start;
        plan->missing=omit ? named("advance_token") : None;
        if (all) {
            for (U b=0; b<q.l.bodies; ++b)
                if (q.body(b).def!=meta->constant) request(b);
        } else request(start);
        for (U j=0; j<plan->requested; ++j) {
            U b=plan->index[j];
            auto body=q.body(b);
            auto &r=reach[b];
            if (r.error) { fail(r.error,r.site,body.def); return; }
            out->bodies[out->count++]=body.def;
            U frame=(16+56*ownerRange(q,b).size+15)&~15u;
            if (frame>=65536) { fail(91,body.item,body.def); return; }
            r.frame=frame;
            auto &idx=index[b];
            for (U k=0; k<idx.calls; ++k) {
                auto c=idx.local[k];
                if (c.target==None || c.target==plan->missing) {
                    fail(404,c.site,body.def); return;
                }
                request(c.target);
            }
        }
        // This backend requires concrete functions, with no callbacks or
        // generic environments. Refuse derived and generic roots together.
        for (U j=0; j<plan->requested; ++j) {
            auto body=q.body(plan->index[j]);
            if (body.def!=body.root || body.params>2) {
                fail(95,body.item,body.def); return;
            }
        }
    }
};
} // namespace token
