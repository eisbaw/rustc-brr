#pragma once
#include "requests.cuh"

namespace batch {
constexpr U Width=8;
struct Block { Tick start, end; U lanes; };
struct Job {
    Context w;
    Info *info;
    Header header;
    U extent;
};

#ifdef __CUDACC__
constexpr U Tile=128;
enum Stage : U { Mirror, Resolve, Lowering, Visit, Collect, SerialRequest,
                 ParallelRequest, SelectPC, Size, Link, Encode, Stages };
constexpr const char *names[]={"mirrorSites","resolvePlaces","lowerBodies","visit",
    "collect","requests","requests","select","sizeBodies","linkObject","encode"};
constexpr U widths[]={Tile,Tile,Lanes,parallel::Threads,parallel::Warp,1,
                      parallel::Threads,Tile,parallel::Threads,1,Lanes};
static_assert(sizeof(names)/sizeof(*names)==Stages && sizeof(widths)/sizeof(*widths)==Stages);
static_assert(widths[ParallelRequest]>160, "declaration signature check needs lane 160");

MIR_HD inline U tiles(U items) { return (items+Tile-1)/Tile; }
MIR_HD inline U blocks(Stage s,const Job &job) {
    switch (s) {
    case Mirror: return tiles(job.header.nodes);
    case Resolve: return tiles(job.extent);
    case SelectPC: return tiles(job.header.slots);
    case SerialRequest: case ParallelRequest: case Link: return 1;
    default: return job.header.bodies;
    }
}

// Job descriptors are launch parameters. There is no device-side dispatch
// table upload and each job's arenas are private even for a grouped grid.
struct Grid {
    Job jobs[Width];
    Delivery pin;
};
static_assert(sizeof(Grid)<4000);

template<Stage S>
__global__ void stage(const __grid_constant__ Grid grid, Block *trace) {
    auto &j=grid.jobs[blockIdx.x];
    U b=blockIdx.y, lane=threadIdx.x;
    if (b>=blocks(S,j)) return;
    auto w=j.w;
    U i=b*blockDim.x+lane;
    Tick start=0;
    if (trace) {
        if (!lane) start=now();
        __syncthreads();
    }
    bool active=false;
    U lanes=0;
    if constexpr (S==Mirror) {
        active=i<j.header.nodes;
        if (active) j.info[i]=mirror(w.q,i);
    } else if constexpr (S==Resolve) {
        active=i<j.extent;
        if (active) decorate(w.q,j.info,i);
    } else if constexpr (S==Lowering) {
        lanes=lowerBody(b,w.q,j.info,w.m,j.header,nullptr);
    } else if constexpr (S==Visit) {
        parallel::visitBody(w,b);
        if (trace) {
            __syncthreads();
            active=lane<w.reach[b].count;
        }
    } else if constexpr (S==Collect) {
        parallel::gather(w,b,lane,parallel::Warp);
        if (trace) active=lane<w.reach[b].count;
    } else if constexpr (S==SerialRequest) {
        Backend::discover(w,false,false,grid.pin);
        active=true;
    } else if constexpr (S==ParallelRequest) {
        __shared__ Requests scratch;
        validate(w,scratch,grid.pin,lane,blockDim.x);
        active=lane<w.q.l.owners || lane<w.q.l.bodies;
    } else if constexpr (S==SelectPC) {
        if (i<j.header.slots && !w.out->error && w.seen[i]) {
            U owner=w.seen[i]-1;
            active=w.plan->live[owner];
            if (active) Backend::lower(w,owner,i);
        }
    } else if constexpr (S==Size) {
        parallel::sizeBody(w,b);
        if (trace) active=!w.out->error && w.plan->live[b] && lane<w.reach[b].count;
    } else if constexpr (S==Link) {
        Backend::link(w,grid.pin);
        active=true;
    } else if constexpr (S==Encode) {
        if (!w.out->error && w.plan->live[b]) {
            Backend::encode(w,b,lane);
            active=lane<w.reach[b].count;
        }
    }
    // Diagnostic replay only. For lowering, count lanes actually visiting
    // sites. For other stages count lanes assigned valid rows in that block.
    if (trace) {
        if constexpr (S==Lowering) __syncthreads();
        else lanes=__syncthreads_count(active);
        if (!lane) trace[b*gridDim.x+blockIdx.x]={start,now(),lanes};
    }
}

struct Launch {
    Grid grid{};
    U width, first;
    cudaStream_t stream;
    U rows[Stages]{};
    Block *trace=nullptr;
    U count=0;

    template<Stage S> void issue() {
        U n=rows[S];
        if (!n) return;
        stage<S><<<dim3(width,n),widths[S],0,stream>>>(grid,trace ? trace+count : nullptr);
        count+=width*n;
    }
    void submit(bool fast) {
        for (U j=0; j<width; ++j)
            for (U k=0; k<Stages; ++k)
                rows[k]=std::max(rows[k],blocks(Stage(k),grid.jobs[j]));
        issue<Mirror>();
        issue<Resolve>();
        issue<Lowering>();
        issue<Visit>();
        issue<Collect>();
        rows[fast ? SerialRequest : ParallelRequest]=0;
        if (fast) issue<ParallelRequest>();
        else issue<SerialRequest>();
        issue<SelectPC>();
        issue<Size>();
        issue<Link>();
        issue<Encode>();
        CUDA(cudaGetLastError());
    }
};
#else
inline void compile(Job job, Delivery pin, bool fast) {
    auto w=job.w;
    auto q=w.q;
    for (U i=0; i<q.l.nodes; ++i) job.info[i]=mirror(q,i);
    for (U i=0; i<job.extent; ++i) decorate(q,job.info,i);
    for (U b=0; b<q.l.bodies; ++b) {
        auto owner=ownerRange(q,b);
        U active=0;
        Tick failure=~Tick(0);
        for (U lane=0; lane<Lanes; ++lane) {
            bool used=false;
            failure=std::min(failure,lowerLane(q,job.info,w.m,b,owner,lane,used));
            active+=used;
        }
        terminals(q,w.m,b,active,failure);
    }
    for (U b=0; b<q.l.bodies; ++b) parallel::visit(w,b);
    for (U b=0; b<q.l.bodies; ++b) parallel::gather(w,b,0,1);
    if (fast) {
        Requests scratch;
        validate(w,scratch,pin,0,1);
    } else Backend::discover(w,false,false,pin);
    if (w.out->error) return;
    for (U pc=1; pc<w.m.slots; ++pc) selectInstruction<Backend>(w,pc);
    for (U b=0; b<q.l.bodies; ++b) if (w.plan->live[b]) parallel::sizeBodies(w,b);
    Backend::link(w,pin);
    if (!w.out->error)
        for (U b=0; b<q.l.bodies; ++b) if (w.plan->live[b])
            for (U lane=0; lane<Lanes; ++lane) Backend::encode(w,b,lane);
}
#endif
} // namespace batch
