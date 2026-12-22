#pragma once
#include "solve.cuh"

namespace infer {
// QIN4 and QIN5 share the envelope through imports. Stop at the
// candidate declarations and reserve fresh device-only tables after it.
template<class Profile> static Layout reserve(const Words &data,U &words) {
    auto h=data.data();
    check(data.size()>=11 && h[0]==0x344e4951,"expected untyped QIN4");
    U pos=11;
    auto take=[&](U n,U width) {
        check(n<=(data.size()-pos)/width,"truncated QIN4 table");
        U at=pos;
        pos+=n*width;
        return at;
    };
    Layout l{};
    l.owners=h[2]; l.nodes=h[3]; l.bodies=h[4]; l.edges=h[9];
    check(l.owners && l.bodies && l.nodes && l.bodies<=MaxBodies && l.nodes<=262144,"input capacity");
    take(h[1],5);
    l.owner=take(l.owners,5);
    l.node=take(l.nodes,16);
    l.body=take(l.bodies,7);
    take(h[5],3); take(h[6],3); take(h[8],4);
    l.operand=take(l.nodes,5); l.edge=take(l.edges,1);
    take(h[10],7);
    check(h[7] && h[7]<=4*data.size(),"bad string table length");
    l.strings=take((h[7]+3)/4,1);
    check(!reinterpret_cast<const char*>(h+l.strings)[h[7]-1],"unterminated string pool");
    U candidates=h[take(1,1)];
    take(l.nodes,4); take(candidates,9);
    U trailer=take(Profile::Trailer,1);
    Profile::trailer(h+trailer);
    check(pos==data.size(),"unexpected trailing data after QIN4 declarations");
    l.adjustments=Profile::Adjustments;
    l.captures=2*l.bodies;
    l.types=Profile::types(l.bodies);
    l.typed=pos; pos+=12*l.nodes;
    l.type=pos; pos+=6*l.types;
    l.parameter=pos; pos+=3*(TypeArgs*l.types+4*l.nodes);
    l.binding=pos; pos+=5*l.nodes;
    l.capture=pos; pos+=12*l.captures;
    l.site=pos; pos+=4*l.nodes;
    l.adj=pos; pos+=6*l.adjustments;
    words=pos;
    return l;
}
MIR_HD inline void publish(Syntax q,U b) {
    auto f=q.body(b);
    if (f.root!=f.def) return;
    if (q.s->failure[b]) return;
    U offset=0;
    for (U j=0; j<b; ++j) offset+=q.s->adjustments[j];
    if (offset+q.s->adjustments[b]>q.l.adjustments) {
        q.s->failure[b]=(Tick(f.item)<<32)|90; return;
    }
    auto o=ownerRange(q,b);
    for (U i=o.base; i<o.base+o.size; ++i) {
        U count=q.info[i].firstAdjust;
        if (count==None) continue;
        q.info[i].firstAdjust=offset;
        for (U j=0; j<count; ++j)
            q.table<Adjustment>(q.l.adj)[offset++]=q.pending[SiteAdjustments*i+j];
    }
}
MIR_HD inline void refusal(Syntax q,U b,Tick *refused) {
    auto f=q.body(b);
    U root=q.find(f.root);
    refused[b]=root==None ? (Tick(f.item)<<32)|95 : q.s->failure[root];
}
struct EscapeProfile {
    static constexpr U Trailer=0, Adjustments=MaxAdjust;
    static U types(U bodies) { return FirstDynamic-1+TypeSlots*bodies; }
    static void trailer(const U *) {}
    using Backend=parallel::Schedule;
    MIR_HD static void schema(Syntax q) { q.schema(); }
    MIR_HD static Signature signature(Syntax q,U b) { return q.signature(b); }
    MIR_HD static void infer(Syntax q,U b) { Check{q,b,0,0,None,0}.run(); }
};

#ifdef __CUDACC__
template<class Profile> __global__ void loadSchema(Syntax q) { Profile::schema(q); }
template<class Profile> __global__ void signatures(Syntax q) {
    U b=blockIdx.x;
    q.s->sig[b]=Profile::signature(q,b);
}
#ifdef GPU_WARP_PUBLISH
__global__ void inferOwners(Syntax q);
__global__ void publishAdjustments(Syntax q);
#else
template<class Profile> __global__ void inferOwners(Syntax q) {
    Profile::infer(q,blockIdx.x);
}
__global__ void publishAdjustments(Syntax q) { publish(q,blockIdx.x); }
#endif
__global__ void propagateErrors(Syntax q,Tick *refused) { refusal(q,blockIdx.x,refused); }
#endif

template<class Profile> struct Pipeline {
    Arena<Info> info;
    Arena<Adjustment> pending;
    Arena<State> state;
    Arena<Tick> refused;
    typename Profile::Backend native;
    explicit Pipeline(Work w) : info(w.q.l.nodes), pending(SiteAdjustments*w.q.l.nodes),
        refused(w.q.l.bodies), native(w) {}

    void execute(Work work,Header h,bool all,bool missing) {
        Syntax q{work.q,state.ptr,info.ptr,pending.ptr};
        U n=q.l.bodies;
        state.clear();
#ifdef __CUDACC__
        mirrorSites<<<(q.l.nodes+127)/128,128>>>(q,info.ptr);
        loadSchema<Profile><<<1,1>>>(q);
        signatures<Profile><<<n,1>>>(q);
#ifdef GPU_WARP_PUBLISH
        inferOwners<<<n,32>>>(q);
        publishAdjustments<<<n,32>>>(q);
#else
        inferOwners<Profile><<<n,1>>>(q);
        publishAdjustments<<<n,1>>>(q);
#endif
        propagateErrors<<<n,1>>>(q,refused.ptr);
        lowerBodies<<<n,Lanes>>>(q,info.ptr,work.m,h,refused.ptr);
#else
        (void)h;
        for (U i=0; i<q.l.nodes; ++i) q.info[i]=mirror(q,i);
        Profile::schema(q);
        for (U b=0; b<n; ++b) q.s->sig[b]=Profile::signature(q,b);
        for (U b=0; b<n; ++b) Profile::infer(q,b);
        for (U b=0; b<n; ++b) publish(q,b);
        for (U b=0; b<n; ++b) {
            refusal(q,b,refused.ptr);
            U active=0;
            Tick failure=refused.ptr[b];
            if (!failure) {
                auto owner=ownerRange(q,b);
                failure=~Tick(0);
                for (U lane=0; lane<Lanes; ++lane) {
                    bool used=false;
                    failure=std::min(failure,lowerLane(q,q.info,work.m,b,owner,lane,used));
                    active+=used;
                }
            }
            terminals(q,work.m,b,active,failure);
        }
#endif
        native.execute(work,all,missing);
    }
};
} // namespace infer
