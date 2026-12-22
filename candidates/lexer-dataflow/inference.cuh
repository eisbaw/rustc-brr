#pragma once
#include "work.cuh"

// The compiler's HIR IDs are global, but edges of a root and its closures
// form one contiguous interval. Use that interval as a bounded work queue.
// At most one producer per (parent, ordinal). No block waits on another.
namespace dataflow {
using namespace infer;
constexpr U Capacity=1024;
struct Inference {
    Solution rows[Capacity];
    U children[Capacity];
    Ready ready;
};

__device__ inline bool dependencies(Syntax q,Owner o,Inference &s,U fault) {
    U lane=threadIdx.x;
    if (!o.size || o.size>Capacity || o.base>=q.l.nodes || o.size>q.l.nodes-o.base) return false;
    U first=q.args(o.base).first;
    auto last=q.args(o.base+o.size-1);
    if (last.first<first || last.first>q.l.edges || last.count>q.l.edges-last.first) return false;
    U count=last.first-first+last.count;
    U capacity=fault==Overflow && count ? count-1 : Capacity;
    if (count>capacity) return false;

    for (U j=lane;j<count;j+=Warp) s.children[j]=q.p[q.l.edge+first+j];
    __syncwarp();
    if (!lane && count>=2) {
        if (fault==Swap) {
            U tmp=s.children[0];
            s.children[0]=s.children[1];
            s.children[1]=tmp;
        } else if (fault==Missing) s.children[1]=None;
        else if (fault==Duplicate) s.children[1]=s.children[0];
        else if (fault==Cycle) s.children[0]=o.base;
    }
    __syncwarp();
    bool bad=false;
    for (U k=lane;k<o.size;k+=Warp) {
        U i=o.base+k;
        auto a=q.args(i);
        U limit=k+1<o.size ? q.args(i+1).first : first+count;
        if (a.first<first || limit<a.first || limit>first+count || a.count!=limit-a.first) {
            bad=true;
            continue;
        }
        // Verify edges against the immutable source *and* the HIR parent
        // hierarchy. Param aliases and elided LetStmt/ExprField are legal.
        for (U j=0;j<a.count;++j) {
            U child=s.children[a.first-first+j];
            if (child==i || child<o.base || child-o.base>=o.size || child!=q.child(i,j)) {
                bad=true;
                continue;
            }
            U p=q.node(child).parent;
            if (p!=i && (p<o.base || p-o.base>=o.size || q.node(p).parent!=i ||
                !(q.kind(p,"LetStmt") || q.kind(p,"ExprField") || q.kind(p,"Param")))) bad=true;
            auto info=q.info[child];
            if (info.form!=Skip && info.parent==i && info.rank!=j) bad=true;
        }
        if (q.info[i].form==Bad) bad=true;
    }
    return !__any_sync(Full,bad);
}

// Only solve a leaf here if no surrounding expression can change its
// result. In particular, leave unsuffixed integers, captures, secondary
// bindings and Option constructors for the contextual solver.
__device__ inline U known(Syntax q,U b,U i,bool derived,bool escape) {
    auto kind=q.info[i].form;
    auto a=q.args(i);
    auto n=q.node(i);
    if (kind==Lit) {
        auto name=q.text(n.name);
        if (derived) {
            if (starts(name,"Str(")) return RStr;
            if (starts(name,"Int(")) return Usize;
            return a.a==1 ? TBool : Unknown;
        }
        if (escape && starts(name,"Byte(")) return U8;
        if ((escape || !a.a) && starts(name,"Str(")) return RStr;
        if (!escape && !a.a && contains(name,"Unsigned(usize)")) return Usize;
        return a.a==1 ? TBool : a.a==2 ? TChar : a.a==3 ? U32 : Unknown;
    }
    if (kind!=Path) return Unknown;
    if (n.resolution==2 && n.def<q.l.nodes && q.info[i].body==q.body(b).def) {
        auto f=q.body(b);
        for (U j=0;j<f.params && j<3;++j)
            if (n.def==q.child(f.item,2*j)) return q.s->sig[b].param[j];
    }
    if (n.resolution==1 && !n.crate) {
        if (escape || derived) return q.variant(n.def);
        U body=q.find(n.def);
        if (body!=None && equal(q.text(q.body(body).kind),"Const")) return q.s->sig[body].result;
        U ty=0;
        U item=iterator_infer::Environment{q}.recordItem(n.def,ty);
        if (item && !q.args(item).count) return ty;
    }
    return Unknown;
}

__device__ inline bool solve(Syntax q,U b,Inference &s,U fault,Workload &work,bool trace) {
    U lane=threadIdx.x;
    auto f=q.body(b);
    if (f.root!=f.def) return false;
    // Do not attempt speculative candidate or variant resolution if the
    // declaration packet failed the same schema check as Profile::infer.
    if (!q.type(iterator_infer::Cursor).def) {
        if (!lane) q.s->failure[b]=(Tick(f.item)<<32)|95;
        return false;
    }
    Owner o=ownerRange(q,b);
    if (!dependencies(q,o,s,b==1 ? fault : Clean)) {
        if (!lane) q.s->failure[b]=(Tick(f.item)<<32)|476;
        return false;
    }

    bool derived=lexer_resolved::generated(q,b);
    bool escape=!derived && lexer_resolved::escape(q,b);
    bool active=false;
    for (U k=lane;k<o.size;k+=Warp) {
        U i=o.base+k;
        s.rows[k]={};
        if (derived) s.rows[k].path={0,0};
        U ty=known(q,b,i,derived,escape);
        s.rows[k].type=ty;
        active|=ty!=0;
    }
    __syncwarp();
    for (U k=lane;k<o.size;k+=Warp) {
        U i=o.base+k;
        if (derived) {
            // Self::Variant and Formatter::member lookups previously
            // rescanned every node for each qualified path. Reproduce
            // last-child selection independent of lane order.
            U p=q.node(i).parent;
            if (p<o.base || p-o.base>=o.size) continue;
            auto &path=s.rows[p-o.base].path;
            if (q.kind(i,"Ty")) atomicMax(&path.qualifier,i);
            if (q.kind(i,"PathSegment")) atomicMax(&path.segment,i);
        } else if (q.info[i].form==Method && q.args(i).count>=2) {
            U j=q.args(i).first-q.args(o.base).first;
            U receiver=s.children[j+1];
            U ty=s.rows[receiver-o.base].type;
            if (!ty) continue;
            auto &row=s.rows[k];
            row.receiver=ty;
            row.selected=escape ? resolve(q,i,ty) : iterator_infer::lookup(q,i,ty);
            active=true;
        }
    }
    __syncwarp();
    if (!lane) {
        s.ready={o.base,s.rows,0,0,0};
        q.ready=&s.ready;
        Tick start=trace ? lir::now() : 0;
        lexer_resolved::Profile::infer(q,b);
        if (trace) work.serial_ns=lir::now()-start;
        work.parallel=s.ready.leaves+s.ready.methods;
        work.serial=s.ready.progress-work.parallel;
    }
    return active;
}
} // namespace dataflow
