#pragma once
#define LEXER_LIBRARY
#include "../lexer-iterator/worker.cu"

namespace batch {
using namespace token;
using Backend=iterator_backend::IteratorBackend;
using Schema=iterator_backend::Schema;

// One CTA per unit. Resolve record names and function roles independently
// of their declaration order. Minima preserve the serial check's diagnostics.
enum Role : U {
    Cursor, Token, Kind, LiteralKind, Base, First, Sentinel, ConstructCursor,
    ConstructToken, Chars, Advance, Tokenize, Roles
};
struct Requests {
    U first[Roles], duplicate, badMethod;
    U valid[First], core, xid, signature;
    U frame[MaxBodies], receiver[MaxBodies], absent[MaxBodies];
    U queue[MaxBodies], rank[MaxBodies], live[MaxBodies], error, end;
};

MIR_HD inline void sync() {
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
}
MIR_HD inline void minimum(U &slot, U value) {
#ifdef __CUDA_ARCH__
    atomicMin(&slot,value);
#else
    slot=std::min(slot,value);
#endif
}
MIR_HD inline U recordRole(Image q, U i) {
    if (!q.kind(i,"Item")) return Roles;
    auto name=q.text(q.node(i).name);
    return equal(name,"Cursor") ? Cursor : equal(name,"Token") ? Token :
        equal(name,"TokenKind") ? Kind : equal(name,"LiteralKind") ? LiteralKind :
        equal(name,"Base") ? Base : Roles;
}
MIR_HD inline U bodyRole(Image q, U b) {
    auto f=q.body(b);
    if (f.root!=f.def) return Roles;
    auto name=q.text(q.node(f.item).name);
    return equal(name,"first_token") ? First : equal(name,"EOF_CHAR") ? Sentinel :
        equal(name,"new") ? (f.params==1 ? ConstructCursor : ConstructToken) :
        equal(name,"chars") ? Chars : equal(name,"advance_token") ? Advance :
        equal(name,"tokenize") ? Tokenize : Roles;
}
MIR_HD inline void lookup(Context w, Requests &s, Delivery pin, U lane, U stride) {
    auto q=w.q;
    for (U j=lane; j<Roles; j+=stride) s.first[j]=None;
    if (!lane) {
        s.duplicate=s.badMethod=s.error=None;
        s.core=w.pinnedCore();
    }
    if (lane==1 || stride==1) s.xid=w.pinnedXid(pin);
    sync();
    for (U j=lane; j<q.l.owners; j+=stride) {
        U role=recordRole(q,q.owner(j).base);
        if (role!=Roles) minimum(s.first[role],j);
    }
    for (U b=lane; b<q.l.bodies; b+=stride) {
        U role=bodyRole(q,b);
        if (role!=Roles) minimum(s.first[role],b);
        s.frame[b]=Context::frameBytes(ownerRange(q,b).size);
        s.live[b]=0;
        s.rank[b]=None;
        auto &idx=w.index[b];
        s.absent[b]=0;
        if (!w.reach[b].error) for (U k=0; k<idx.calls; ++k)
            if (idx.local[k].target==None) { s.absent[b]=k+1; break; }
    }
    sync();
    for (U j=lane; j<q.l.owners; j+=stride) {
        U role=recordRole(q,q.owner(j).base);
        if (role!=Roles && s.first[role]!=j) minimum(s.duplicate,j);
    }
    sync();
    if (!lane) {
        if (!s.core || !s.xid) w.fail(95);
        else if (s.first[First]==None) w.fail(404);
        else if (s.duplicate!=None) {
            U i=q.owner(s.duplicate).base;
            w.fail(95,i,q.node(i).owner);
        } else {
            for (U j=0; j<First; ++j) {
                if (s.first[j]==None) { w.fail(95); return; }
                s.first[j]=q.owner(s.first[j]).base;
            }
            w.meta->record={q.node(s.first[Cursor]).owner,q.node(s.first[Token]).owner,
                q.node(s.first[Kind]).owner,q.node(s.first[LiteralKind]).owner,
                q.node(s.first[Base]).owner};
        }
    }
}

MIR_HD inline void declarations(Context w, Requests &s, U lane, U stride) {
    auto q=w.q;
    Declarations check{q};
    auto &r=w.meta->record;
    // Separate warps check differently sized enum and struct shapes.
    for (U i=lane; i<32*First; i+=stride) {
        if (i%32) continue;
        U j=i/32, id=s.first[j];
        s.valid[j]=j==Cursor ? check.cursorShape(id) : j==Token ? check.tokenShape(id,r.kind) :
            j==Kind ? check.kinds(id,r.literal) : j==LiteralKind ? check.literals(id,r.base) :
            check.baseShape(id);
    }
    if (lane==160 || stride==1)
        s.signature=s.first[Tokenize]!=None && Schema{w}.signature(s.first[Tokenize]);
    for (U b=lane; b<q.l.bodies; b+=stride) {
        auto body=q.body(b);
        U role=bodyRole(q,b);
        if (role>=First && role<Tokenize) {
            bool valid=s.first[role]==b;
            if (role==First) valid=valid && check.entry(body,r);
            else if (role!=Sentinel) {
                auto method=role==ConstructCursor ? Declarations::CursorNew :
                    role==ConstructToken ? Declarations::TokenNew :
                    role==Chars ? Declarations::CharsMethod : Declarations::Advance;
                valid=valid && check.method(body,r,method);
            }
            if (!valid) minimum(s.badMethod,b);
        }
        bool ok=body.params<=2;
        if (ok && q.kind(body.item,"ImplItem") && !equal(q.text(q.node(body.item).name),"new")) {
            U impl=q.node(body.item).parent;
            ok=check.path(q.node(impl).aux,r.cursor) && check.receiver(body);
        }
        s.receiver[b]=ok;
    }
    sync();
    if (lane) return;
    for (U j=0; j<First; ++j) if (!s.valid[j]) {
        U site=s.first[j];
        w.fail(95,site,q.node(site).owner);
        return;
    }
    if (s.badMethod!=None) {
        auto f=q.body(s.badMethod);
        w.fail(95,f.item,f.def);
        return;
    }
    for (U j=Sentinel; j<Tokenize; ++j) if (s.first[j]==None) { w.fail(95); return; }
    auto sentinel=q.body(s.first[Sentinel]);
    auto &init=w.m.code[middle(sentinel.value)];
    if (!equal(q.text(sentinel.kind),"Const") || w.type(sentinel.value).tag!=2 ||
        init.op!=Literal || init.extra!=2 || init.b) { w.fail(95,sentinel.item,sentinel.def); return; }
    w.meta->constant=sentinel.def;
    w.meta->scalar=init.a;
    auto entry=q.body(s.first[First]);
    if (entry.params!=1 || !Types{q}.string(w.type(paramSite(q,entry,0))) || w.words(entry.value)!=7) {
        w.fail(95,entry.item,entry.def);
        return;
    }
    U b=s.first[Tokenize];
    if (b==None) { w.fail(404); return; }
    auto f=q.body(b);
    auto &deps=w.index[b];
    if (!s.signature || deps.calls!=1) { w.fail(95,f.item,f.def); return; }
    U cb=deps.local[0].target;
    if (cb==None) { w.fail(404,f.item,f.def); return; }
    if (!Schema{w}.closure(f,q.body(cb))) { w.fail(95,f.item,f.def); return; }
    w.meta->callback=cb;
    w.plan->root=b;
    w.plan->missing=None;
    s.queue[0]=b;
    s.live[b]=1;
    s.end=1;
}

// Every owner in a frontier offers its outgoing edges concurrently. The
// earliest (parent,edge) wins. Rank only the newly reached owners by that
// key to reproduce the reference's exact FIFO order, including cycles.
MIR_HD inline void expand(Context w, Requests &s, U lane, U stride) {
    U n=w.q.l.bodies;
    for (U head=0; head<s.end;) {
        U tail=s.end;
        for (U j=head+lane; j<tail; j+=stride) {
            U b=s.queue[j];
            if (w.reach[b].error || s.frame[b]>=65536 || s.absent[b]) {
                minimum(s.error,j);
                continue;
            }
            auto &idx=w.index[b];
            for (U k=0; k<idx.calls; ++k) {
                U t=idx.local[k].target;
                if (!s.live[t]) minimum(s.rank[t],j*parallel::MaxCalls+k);
            }
        }
        sync();
        if (s.error!=None) {
            if (!lane) s.end=s.error+!w.reach[s.queue[s.error]].error;
            break;
        }
        for (U b=lane; b<n; b+=stride) {
            if (s.live[b] || s.rank[b]==None) continue;
            U slot=tail;
            for (U k=0; k<n; ++k) slot+=!s.live[k] && s.rank[k]<s.rank[b];
            s.queue[slot]=b;
#ifdef __CUDA_ARCH__
            atomicMax(&s.end,slot+1);
#else
            s.end=std::max(s.end,slot+1);
#endif
        }
        sync();
        for (U j=tail+lane; j<s.end; j+=stride) s.live[s.queue[j]]=1;
        head=tail;
        sync();
    }
    sync();
    for (U j=lane; j<s.end; j+=stride) {
        U b=s.queue[j];
        w.plan->index[j]=b;
        w.plan->live[b]=1;
        w.out->bodies[j]=w.q.body(b).def;
        w.reach[b].frame=s.frame[b];
    }
    sync();
    if (lane) return;
    w.out->count=w.plan->requested=s.end;
    if (s.error!=None) {
        U b=s.queue[s.error];
        auto &r=w.reach[b];
        auto f=w.q.body(b);
        if (r.error) w.fail(r.error,r.site,f.def);
        else if (s.frame[b]>=65536) w.fail(91,f.item,f.def);
        else w.fail(404,w.index[b].local[s.absent[b]-1].site,f.def);
        return;
    }
    for (U j=0; j<s.end; ++j) {
        U b=s.queue[j];
        auto f=w.q.body(b);
        if (!s.receiver[b] || (f.def!=f.root && b!=w.meta->callback)) {
            w.fail(95,f.item,f.def);
            return;
        }
    }
    if (!s.live[w.meta->callback] || !s.live[s.first[First]]) {
        auto f=w.q.body(s.first[Tokenize]);
        w.fail(404,f.item,f.def);
    }
}

MIR_HD inline void validate(Context w, Requests &s, Delivery pin, U lane, U stride) {
    lookup(w,s,pin,lane,stride);
    sync();
    if (w.out->error) return;
    declarations(w,s,lane,stride);
    sync();
    if (w.out->error) return;
    expand(w,s,lane,stride);
}
} // namespace batch
