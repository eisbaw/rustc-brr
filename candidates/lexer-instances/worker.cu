#include "../lexer-quality/registers.cuh"

namespace instances {
using namespace native;
using Byte=unsigned char;

// A sidecar follows the sealed LPB1 object in the same terminal transfer.
// It is experimental compiler IR, not an upstream metadata section.
constexpr U Magic=0x3158494c; // LIX1
struct Row {
    U def,parent,root,kind,entry,arguments,bytes,offset;
};
enum ExportKind : U { Skip, Generic, ClosureBody, Inline, Derived, Scalar };

MIR_HD U threaded(Work w,U pc) {
    for (U j=0;pc && j<MaxPCs;++j) {
        auto &x=w.m.code[pc];
        if (x.op!=Jump && x.op!=ScopeEnd) return pc;
        pc=x.next;
    }
    return pc ? None : 0;
}

struct Buffer {
    Byte *data;
    U size,limit;
    MIR_HD void byte(U v) {
        if (size<limit) data[size]=v;
        ++size;
    }
    MIR_HD void put(U v) {
        while (v>=128) { byte(v|128); v>>=7; }
        byte(v);
    }
    MIR_HD void param(Image q,U first,U count) {
        put(count);
        for (U j=0;j<count;++j) for (U v:q.param(first+j).x) put(v);
    }
    MIR_HD void instruction(Work w,U pc,const Instruction &x) {
        auto q=w.q;
        put(pc);
        put(x.op);
        U values[]={x.site,x.dst,x.type,x.a,x.b,x.extra,x.crate,x.def,
                    threaded(w,x.next),threaded(w,x.other),threaded(w,x.unwind),
                    x.flags,x.first,x.count};
        U mask=0;
        for (U j=0;j<14;++j) if (values[j]) mask|=1u<<j;
        byte(mask); byte(mask>>8);
        for (U j=0;j<14;++j) if (values[j]) put(values[j]+1);
        if (x.op==Call || x.op==Aggregate) {
            for (U j=0;j<x.count;++j) put(q.p[q.l.edge+x.first+j]);
            auto site=q.site(x.site);
            param(q,site.first,site.count);
            // Direct calls store substitutions on the function operand.
            U callee=x.first==q.args(x.site).first+1 ? q.child(x.site,0) : 0;
            put(callee ? q.site(callee).type : 0);
        }
        if (x.op==Closure) {
            for (U j=0;j<x.count;++j) {
                auto c=q.capture(x.first+j);
                put(c.closure); put(c.slot); put(c.base); put(c.use);
                put(c.root); put(c.place); put(c.stored); put(c.mut);
            }
        }
    }
};

// The pinned compiler exports derives, generic definitions, their nested
// closures and small reachable leaf functions. Follow local forwarding
// calls once and recognize the iterator constructor intrinsic.
MIR_HD bool leaf(Work w,U b) {
    auto &r=w.reach[b];
    for (U j=0;j<r.count;++j) {
        auto &x=w.m.code[r.pcs[j]];
        if (x.op!=Call) continue;
        if (x.crate==2 && x.def==iterator_backend::FromFn) continue;
        if (x.crate) return false;
        U target=w.find(x.def);
        if (target==None || target==b) return false;
        auto &to=w.reach[target];
        for (U i=0;i<to.count;++i) if (w.m.code[to.pcs[i]].op==Call) return false;
    }
    return true;
}
struct Export {
    Work w;
    Row *rows;
    const derives::Code *code;
    const lexer_library::Tables *tables;

    MIR_HD U kind(U b) const {
        auto f=w.q.body(b);
        if (equal(w.q.text(f.kind),"Const")) return Scalar;
        if (code[b].method) return Derived;
        U root=w.find(f.root);
        if (root==None) return Skip;
        auto base=w.q.body(root);
        bool generic=w.q.args(base.item).c;
        bool exported=tables->record[48+3*root+2];
        if (f.root!=f.def) return generic || (exported && leaf(w,root)) ? ClosureBody : Skip;
        if (generic) return Generic;
        return exported && leaf(w,b) ? Inline : Skip;
    }
    MIR_HD void project(U b,U lane,U stride) const {
        if (w.out->error) return;
        auto &r=w.reach[b];
        auto &row=rows[b];
        if (!lane) {
            auto f=w.q.body(b);
            row={f.def,f.parent,f.root,kind(b),threaded(w,w.m.fn[b].entry),f.params,0,0};
        }
#ifdef __CUDA_ARCH__
        __syncthreads();
#endif
        if (!row.kind) return;
        for (U j=lane;j<r.count;j+=stride) {
            U pc=r.pcs[j];
            auto &x=w.m.code[pc];
            auto &f=w.fragments[pc];
            Buffer buf{reinterpret_cast<Byte*>(f.words),0,sizeof(f.words)};
            if (x.op!=Jump && x.op!=ScopeEnd) buf.instruction(w,pc,x);
            f.count=buf.size;
        }
#ifdef __CUDA_ARCH__
        __syncthreads();
#endif
        if (!lane) for (U j=0;j<r.count;++j) {
            auto &f=w.fragments[r.pcs[j]];
            f.offset=row.bytes;
            if (f.count>sizeof(f.words)) { row.bytes=None; return; }
            row.bytes+=f.count;
        }
    }
    MIR_HD void layout() const {
        auto &out=*w.out;
        if (out.error) return;
        auto q=w.q;
        Buffer buf{out.object,out.size,TextBytes};

        for (U i=1;i<=q.l.types;++i) {
            auto t=q.type(i);
            if (!t.tag) continue;
            buf.put(i); buf.put(t.tag); buf.put(t.aux); buf.put(t.crate); buf.put(t.def);
            buf.param(q,t.first,t.count);
        }
        buf.put(0);
        // QIN interns literal spellings. Only unescaped UTF-8 byte strings
        // occur in these exported bodies. Reject any other representation.
        U keys[128], strings=0;
        for (U b=0;b<q.l.bodies;++b) if (rows[b].kind) {
            auto &r=w.reach[b];
            for (U j=0;j<r.count;++j) {
                auto &x=w.m.code[r.pcs[j]];
                if (x.op!=String) continue;
                U k=0;
                while (k<strings && keys[k]!=x.a) ++k;
                if (k<strings) continue;
                if (strings==128) { w.fail(90); return; }
                keys[strings++]=x.a;
                auto p=q.text(x.a);
                if (!starts(p,"Str(\"")) { w.fail(95); return; }
                buf.put(x.a);
                for (p+=5;*p && *p!='"';++p) {
                    if (*p=='\\') { w.fail(95); return; }
                    buf.byte(*p);
                }
                if (!equal(p,"\", Cooked)")) { w.fail(95); return; }
                buf.byte(0);
            }
        }
        buf.put(None);
        buf.put(q.l.bodies);
        for (U b=0;b<q.l.bodies;++b) {
            auto r=rows[b];
            buf.put(r.def); buf.put(r.parent); buf.put(r.root); buf.put(r.kind);
            buf.put(r.entry); buf.put(r.arguments); buf.put(r.bytes);
        }
        U at=buf.size;
        for (U b=0;b<q.l.bodies;++b) {
            auto &r=rows[b];
            if (at>TextBytes-136 || r.bytes>TextBytes-136-at) { w.fail(90,r.def); return; }
            r.offset=at;
            at+=r.bytes;
        }
        buf.size=at+128;
        for (U v:{out.size,Magic}) for (U j=0;j<4;++j) buf.byte(v>>(8*j));
        out.size=buf.size;
    }
    MIR_HD void receipt(U lane) const {
        auto &out=*w.out;
        if (out.error) return;
        U stop=out.size-136;
        U hash=2166136261u;
        for (U j=lane;j<stop;j+=32) hash=(hash^out.object[j])*16777619u;
        for (U j=0;j<4;++j) out.object[stop+4*lane+j]=hash>>(8*j);
    }
    MIR_HD void deliver(U b,U lane,U stride) const {
        if (w.out->error || !rows[b].kind) return;
        auto &r=w.reach[b];
        for (U j=lane;j<r.count;j+=stride) {
            auto &f=w.fragments[r.pcs[j]];
            auto src=reinterpret_cast<Byte*>(f.words);
            auto dst=w.out->object+rows[b].offset+f.offset;
            for (U i=0;i<f.count;++i) dst[i]=src[i];
        }
    }
};
#ifdef __CUDACC__
__global__ void exportBodies(Export e) { e.project(blockIdx.x,threadIdx.x,blockDim.x); }
__global__ void exportIndex(Export e) { e.layout(); }
__global__ void bindExport(Export e) { e.receipt(threadIdx.x); }
__global__ void exportBytes(Export e) { e.deliver(blockIdx.x,threadIdx.x,blockDim.x); }
#endif
using Base=lexer_library::Scheduled<lexer_quality::RegisterPass>;
struct Schedule : Base {
    Arena<Row> rows;
    explicit Schedule(Work w): Base(w),rows(w.q.l.bodies) {}
    static size_t extraBytes(Layout l) { return Base::extraBytes(l)+sizeof(Row)*l.bodies; }
    void execute(Work w,bool all,bool missing) {
        Base::execute(w,all,missing);
        Export e{w,rows.ptr,code.ptr,scratch.ptr};
#ifdef __CUDACC__
        exportBodies<<<w.q.l.bodies,128>>>(e);
        exportIndex<<<1,1>>>(e);
        exportBytes<<<w.q.l.bodies,128>>>(e);
        bindExport<<<1,32>>>(e);
#else
        for (U b=0;b<w.q.l.bodies;++b) e.project(b,0,1);
        e.layout();
        for (U b=0;b<w.q.l.bodies;++b) e.deliver(b,0,1);
        for (U j=0;j<32;++j) e.receipt(j);
#endif
    }
};
}
#ifndef LEXER_INSTANCES_LIBRARY
struct Entry : lexer_resolved::Profile { using Backend=instances::Schedule; };
#include "../lexer-library/main.cuh"
#endif
