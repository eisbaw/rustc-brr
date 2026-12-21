// Runtime linked into the JIT module. All calls to generated regions are
// uniform because a single lane owns one rustc invocation.
#include "abi.hpp"
#include <regions.hpp>
static_assert(FrameLimit <= Capacity);

extern "C" __device__ U bulk(State *s,L *args,U fill) {
    U n=args[2], from=args[1], to=args[0];
    B *p=s->io.ptr(to,n);
    if(!p) return 0;
    if(fill) memset(p,from,n);
    else {
        auto q=s->io.ptr(from,n);
        if (!q) return 0;
        if(from<to && to-from<n)for(U i=n;i>0;i--)p[i-1]=q[i-1];
        else if(from>to && from-to<n)for(U i=0;i<n;i++)p[i]=q[i];
        else if(from!=to)memcpy(p,q,n);
    }
    return 1;
}

// Every backward edge returns to this bounded trampoline. Straight-line
// guest instructions, conditionals and forward branches are native code.
extern "C" __global__ void compile(State *jobs,L fuel,cudaGraphExec_t *banks) {
    State &s=jobs[blockIdx.x];
    auto &v=s.io;
    if(v.trap)return;
    U depth=s.depth,base=s.base;
    v.exitcode=Invalid;
    while(true){
        U i=s.token/Stride-1;
        if(i>=RegionCount){v.trap=7;return;}
        if(i/BankWidth!=Bank){
            s.depth=depth;
            s.base=base;
            ++s.transfers;
            if(cudaGraphLaunch(banks[i/BankWidth],cudaStreamGraphTailLaunch)!=cudaSuccess)
                v.trap=8;
            return;
        }
        if(++v.steps>fuel){v.trap=6;return;}
        i%=BankWidth;
        if(!regions[i]){v.trap=7;return;}
        L action=regions[i](&s,s.stack+base,s.token%Stride);
        U caller=action>>32,target=action;
        if(caller){
            ++s.calls;
            Entry e=s.entries[target];
            U args=base+s.offset;
            if(e.host){
                L value=v.io(e.host,s.stack+args);
                if(v.trap || v.exitcode!=Invalid)return;
                s.stack[args]=value;
                s.token=caller;
            }else{
                if(depth==Depth||args+FrameLimit>Capacity){v.trap=5;return;}
                s.frames[depth++]={caller,base};
                s.high=max(depth,s.high);
                base=args;
                s.token=e.token;
            }
        }else if(target>=Stride)s.token=target;
        else if(target){if (!v.trap)v.trap=target;return;}
        else if(depth){
            auto r=s.frames[--depth];
            base=r.base;
            s.token=r.token;
        }else{v.exitcode=0;return;}
    }
}
