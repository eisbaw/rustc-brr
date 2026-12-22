#pragma once
#include "declarations.cuh"

namespace token {
using namespace native;

#ifdef GPU_GRAPH_XID
constexpr U Xid=20, Start=4, Continue=5;

// SRC4 publishes two public trait methods under one per-crate namespace.
// rustc checks the complete scope, SVH and both DefIds at publication.
MIR_HD inline const char *graphMethod(const Image &q, U j) {
    if (q.p[10]!=2 || j>=2) return nullptr;
    auto r=q.p+q.l.edge+q.l.edges+7*j;
    U bytes=q.p[7];
    if (r[0]!=Xid || r[1]!=Start+j || r[2]!=2 || r[3]!=1 || r[4]!=Xid ||
        r[5]!=8+j || r[6]>=bytes || bytes-r[6]<35+(j ? sizeof("_char_bool_is_xid_continue")
                                                   : sizeof("_char_bool_is_xid_start")))
        return nullptr;
    auto s=q.text(r[6]);
    if (!starts(s,"g32") ||
        !equal(s+35,j ? "_char_bool_is_xid_continue" : "_char_bool_is_xid_start"))
        return nullptr;
    return s;
}
#else
constexpr U Xid=20, Start=19, Continue=20;
#endif
// Kernel parameters from the independently pinned dependency. An empty
// entry keeps the standalone symbol emitted by the common layout pass.
struct Delivery {
    U low, high;
    char svh[96], entry[sizeof("gpu_first_token_")+32];
};
struct Import { U pc, instruction; };
struct Metadata {
    Record record;
    Import xid[2];
    U constant, scalar;
    U callback, capture; // Optional iterator closure body and input binding.
};
struct Context : parallel::Context {
    Metadata *meta;
    // The iterator optimizer protects one complete site at an escaped address.
    static constexpr U LocalWords=7, LocalBase=16, LocalBytes=8*LocalWords;
    MIR_HD U local(U site) const { return LocalBase+LocalBytes*q.node(site).local; }
    MIR_HD static U frameBytes(U sites) { return (LocalBase+LocalBytes*sites+15)&~15u; }
    MIR_HD bool pinnedXid(const Delivery &pin) const {
        for (U j=0; j<q.p[1]; ++j) {
            auto c=q.p+11+j*5;
#ifdef GPU_GRAPH_XID
            if (c[0]!=Xid) continue;
            auto a=graphMethod(q,0), b=graphMethod(q,1);
            if (!a || !b || c[3]>=q.p[7] || c[4]>=q.p[7] ||
                !equal(q.text(c[3]),"unicode_xid") || !*q.text(c[4])) return false;
            uint64_t id=0;
            for (U i=3;i<35;++i) {
                char ch=a[i];
                if (b[i]!=ch || !((ch>='0' && ch<='9') || (ch>='a' && ch<='f'))) return false;
                if (i<19) id=(id<<4)|(ch<='9'?ch-'0':ch-'a'+10);
            }
            return U(id)==c[1] && U(id>>32)==c[2];
#else
            if (c[0]==Xid)
                return c[1]==pin.low && c[2]==pin.high &&
                    equal(q.text(c[3]),"unicode_xid") &&
                    equal(q.text(c[4]),pin.svh);
#endif
        }
        return false;
    }
    // The private caller also uses this seven-word Token representation.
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
    MIR_HD void declarations(U start) const {
        auto &r=meta->record;
        using D=Declarations;
        D check{q};
        U bad=check.records(r);
        if (bad==None) { fail(95); return; }
        if (bad) { fail(95,bad,q.node(bad).owner); return; }
        U sentinel=None, methods=0;
        for (U j=0; j<q.l.bodies; ++j) {
            auto f=q.body(j);
            if (f.root!=f.def) continue;
            auto name=q.text(q.node(f.item).name);
            if (equal(name,"EOF_CHAR")) {
                if (sentinel!=None) { fail(95,f.item,f.def); return; }
                sentinel=j;
            } else if (equal(name,"first_token")) {
                if (j!=start || !check.entry(f,r)) { fail(95,f.item,f.def); return; }
            } else {
                D::Method role;
                if (equal(name,"new")) role=f.params==1 ? D::CursorNew : D::TokenNew;
                else if (equal(name,"chars")) role=D::CharsMethod;
                else if (equal(name,"advance_token")) role=D::Advance;
                else continue;
                if ((methods&role) || !check.method(f,r,role)) { fail(95,f.item,f.def); return; }
                methods|=role;
            }
        }
        if (sentinel==None || methods!=(D::CursorNew|D::TokenNew|D::CharsMethod|D::Advance)) {
            fail(95); return;
        }
        auto f=q.body(sentinel);
        auto init=m.code[middle(f.value)];
        if (!equal(q.text(f.kind),"Const") || type(f.value).tag!=2 ||
            init.op!=Literal || init.extra!=2 || init.b) { fail(95,f.item,f.def); return; }
        meta->constant=f.def;
        meta->scalar=init.a;
    }
    // A compact work queue per whole compilation. Collection has already
    // identified each call site, so no rescanning the local CFG here.
    MIR_HD void validate(const Delivery &pin) const {
        if (!pinnedCore() || !pinnedXid(pin)) { fail(95); return; }
        U start=named("first_token");
        if (start==None) { fail(404); return; }
        declarations(start);
        if (out->error) return;
        auto f=q.body(start);
        if (f.params!=1 || !Types{q}.string(type(paramSite(q,f,0))) || words(f.value)!=7) {
            fail(95,f.item,f.def); return;
        }
    }
    MIR_HD void discover(U start, bool all, bool omit, U callback=None) const {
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
            U frame=frameBytes(ownerRange(q,b).size);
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
        // Only a validated closure with a known environment may be reached.
        for (U j=0; j<plan->requested; ++j) {
            auto body=q.body(plan->index[j]);
            if ((body.def!=body.root && plan->index[j]!=callback) || body.params>2) {
                fail(95,body.item,body.def); return;
            }
            if (q.kind(body.item,"ImplItem") && !equal(q.text(q.node(body.item).name),"new")) {
                Declarations check{q};
                U impl=q.node(body.item).parent;
                if (!check.path(q.node(impl).aux,meta->record.cursor) || !check.receiver(body)) {
                    fail(95,body.item,body.def); return;
                }
            }
        }
    }
};
} // namespace token
