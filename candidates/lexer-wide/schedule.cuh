#pragma once
#include "../lexer-library/publication.cuh"
#include "../iterator-quality/optimize.cuh"

#ifdef GPU_LEXER_DATAFLOW
#include "../lexer-dataflow/inference.cuh"
#include "../lexer-dataflow/locals.cuh"
#endif

namespace batch {
using Profile=lexer_resolved::Profile;
using Compiler=lexer_module::Backend;
#ifdef GPU_LEXER_COHORT
constexpr U Width=4;
struct Block {
    Tick start, end;
    U lanes, ordinal;
    Tick nonce;
#ifdef GPU_LEXER_DATAFLOW
    dataflow::Workload work;
#endif
};
#else
constexpr U Width=8;
struct Block { Tick start, end; U lanes; };
#endif
struct Job {
    Context w;
    Info *info;
    Header header;
    U extent;
    derives::Code *code;
    lexer_library::Tables *tables;
    infer::State *state;
    Adjustment *pending;
    Tick *refused;
#ifdef GPU_LEXER_COHORT
    instances::Row *rows;
    runtime_mir::BodyMap *bodies;
    runtime_mir::Slot *slots;
    Tick nonce;
    MIR_HD runtime_mir::Runtime runtime() const {
        return {{{w,rows,code,tables},bodies,slots}};
    }
#endif

    MIR_HD infer::Syntax syntax() const { return {w.q,state,info,pending}; }
};

#ifdef __CUDACC__
constexpr U Tile=128;
enum Stage : U {
    Mirror, Resolve, Load, Signatures, Infer, Adjust, Propagate, Lowering,
    Visit, Collect, Obligations, Request, SelectPC, Fixups, Optimize,
    Size, Link, Encode, Derive, Assemble, Export,
#ifdef GPU_LEXER_COHORT
    Locals, Blocks, LayoutIndex, RuntimeBytes, Seal,
#endif
    Stages
};
constexpr const char *names[]={
    "mirrorSites","resolvePlaces","loadSchema","signatures","inferOwners",
    "publishAdjustments","propagateErrors","lowerBodies","visit","collect",
    "obligations","requests","select","verifyFixups","optimizeIterator",
    "sizeBodies","linkObject","encode","deriveBodies","assembleDerives","exportLibrary",
#ifdef GPU_LEXER_COHORT
    "runtimeLocals","runtimeBlocks","runtimeLayout","runtimeEncode","runtimeSeal",
#endif
};
#ifdef GPU_LEXER_DATAFLOW
constexpr U OwnerLanes=dataflow::Warp;
#else
constexpr U OwnerLanes=1;
#endif
constexpr U widths[]={
    Tile,Tile,1,1,OwnerLanes,OwnerLanes,1,Lanes,parallel::Threads,parallel::Warp,64,parallel::Threads,
    Tile,Tile,parallel::Threads,parallel::Threads,1,Lanes,1,1,32,
#ifdef GPU_LEXER_COHORT
    OwnerLanes,128,runtime_mir::LayoutLanes,128,32,
#endif
};
static_assert(sizeof(names)/sizeof(*names)==Stages && sizeof(widths)/sizeof(*widths)==Stages);
static_assert(widths[Request]>160);

MIR_HD inline U tiles(U items) { return (items+Tile-1)/Tile; }
MIR_HD inline U blocks(Stage s,const Job &job) {
    switch (s) {
    case Mirror: return tiles(job.header.nodes);
    case Resolve: return job.state ? 0 : tiles(job.extent);
    case Load: return job.state ? 1 : 0;
    case Signatures: case Infer: case Adjust: case Propagate: return job.state ? job.header.bodies : 0;
    case SelectPC: case Fixups: return tiles(job.header.slots);
    case Request: case Link: case Assemble: case Export: return 1;
#ifdef GPU_LEXER_COHORT
    case LayoutIndex: case Seal: return 1;
#endif
    default: return job.header.bodies;
    }
}

struct Grid {
    Job jobs[Width];
    Delivery pin;
};
static_assert(sizeof(Grid)<4000);

// The launch-parameter descriptors are per-unit. grid.x interleaves units
// across grid.y rows, so no additional upload or device indirection is needed.
template<Stage S>
__global__ void stage(const __grid_constant__ Grid grid,Block *trace) {
    const auto &j=grid.jobs[blockIdx.x];
    U b=blockIdx.y,lane=threadIdx.x,i=b*blockDim.x+lane;
    if (b>=blocks(S,j)) return;
    auto w=j.w;
    Tick start=0;
    if (trace) {
        if (!lane) start=now();
        __syncthreads();
    }
    bool active=false;
#ifdef GPU_LEXER_DATAFLOW
    dataflow::Workload work{};
#endif
    U lanes=0;
    if constexpr (S==Mirror) {
        active=i<j.header.nodes;
        if (active) j.info[i]=mirror(w.q,i);
    } else if constexpr (S==Resolve) {
        active=i<j.extent;
        if (active) decorate(w.q,j.info,i);
    } else if constexpr (S==Load) {
        Profile::schema(j.syntax());
        active=true;
    } else if constexpr (S==Signatures) {
        j.state->sig[b]=Profile::signature(j.syntax(),b);
        active=true;
    } else if constexpr (S==Infer) {
#ifdef GPU_LEXER_DATAFLOW
        __shared__ dataflow::Inference scratch;
        active=dataflow::solve(j.syntax(),b,scratch,j.extent,work,trace!=nullptr);
#else
        Profile::infer(j.syntax(),b);
        active=w.q.body(b).root==w.q.body(b).def;
#endif
    } else if constexpr (S==Adjust) {
#ifdef GPU_LEXER_DATAFLOW
        active=dataflow::publish(j.syntax(),b,work);
#else
        infer::publish(j.syntax(),b);
        active=w.q.body(b).root==w.q.body(b).def;
#endif
    } else if constexpr (S==Propagate) {
        infer::refusal(j.syntax(),b,j.refused);
        active=true;
    } else if constexpr (S==Lowering) {
        lanes=lowerBody(b,w.q,j.info,w.m,j.header,j.refused);
    } else if constexpr (S==Visit) {
        parallel::visitBody(w,b);
        if (trace) {
            __syncthreads();
            active=lane<w.reach[b].count;
        }
    } else if constexpr (S==Collect) {
        callbacks::inventory(w,b,lane,parallel::Warp);
        if (trace) active=lane<w.reach[b].count;
    } else if constexpr (S==Obligations) {
        __shared__ module_checks::Loans scratch;
        module_checks::checkBody(w,b,scratch,lane,blockDim.x);
        if (trace) active=lane<w.reach[b].count;
    } else if constexpr (S==Request) {
        Compiler::discover(w,false,false,grid.pin);
        active=lane<w.q.l.owners || lane<w.q.l.bodies;
    } else if constexpr (S==SelectPC || S==Fixups) {
        if (i<j.header.slots && !w.out->error && w.seen[i]) {
            U owner=w.seen[i]-1;
            active=w.plan->live[owner];
            if (active) {
                if constexpr (S==SelectPC) Compiler::lower(w,owner,i);
                else lexer_module::validate(w,i);
            }
        }
    } else if constexpr (S==Optimize) {
        __shared__ quality::Scratch scratch;
        if (!w.out->error && w.plan->live[b]==lexer_module::Iterator) {
            quality::transform(w,b,scratch,lane,blockDim.x);
            if (trace) active=lane<w.reach[b].count;
        }
    } else if constexpr (S==Size) {
        parallel::sizeBody(w,b);
        if (trace) active=!w.out->error && w.plan->live[b] && lane<w.reach[b].count;
    } else if constexpr (S==Link) {
        Compiler::link(w,grid.pin);
        active=true;
    } else if constexpr (S==Encode) {
        if (!w.out->error && w.plan->live[b]) {
            Compiler::encode(w,b,lane);
            active=lane<w.reach[b].count;
        }
    } else if constexpr (S==Derive) {
        derives::compile(w,j.code,b,false);
        active=!w.out->error;
    } else if constexpr (S==Assemble) {
        lexer_module::assemble(w,j.code);
        active=true;
    } else if constexpr (S==Export) {
        lexer_library::receipt(w,*j.tables,lane);
        __syncthreads();
        if (!lane) lexer_library::publish(w,*j.tables);
        __syncthreads();
        lexer_library::seal(w,lane);
        active=true;
#ifdef GPU_LEXER_COHORT
    } else if constexpr (S==Locals) {
#ifdef GPU_LEXER_DATAFLOW
        __shared__ U predecessors[native::MaxPCs+1];
        active=dataflow::declare(j.runtime(),b,predecessors,j.extent,work,trace!=nullptr);
#else
        j.runtime().declare(b);
        active=true;
#endif
    } else if constexpr (S==Blocks) {
        j.runtime().blocks(b,lane,blockDim.x);
        active=true;
    } else if constexpr (S==LayoutIndex) {
        __shared__ runtime_mir::Scratch temp;
        runtime_mir::LayoutPass{j.runtime(),temp,lane,blockDim.x}.run();
        active=true;
    } else if constexpr (S==RuntimeBytes) {
        j.runtime().encode(b,lane,blockDim.x);
        active=true;
    } else if constexpr (S==Seal) {
        j.runtime().receipt(lane);
        active=true;
#endif
    }
    if (trace) {
        if constexpr (S==Lowering) __syncthreads();
        else lanes=__syncthreads_count(active);
#ifdef GPU_LEXER_COHORT
#ifdef GPU_LEXER_DATAFLOW
        if (!lane) trace[b*gridDim.x+blockIdx.x]={start,now(),lanes,b,j.nonce,work};
#else
        if (!lane) trace[b*gridDim.x+blockIdx.x]={start,now(),lanes,b,j.nonce};
#endif
#else
        if (!lane) trace[b*gridDim.x+blockIdx.x]={start,now(),lanes};
#endif
    }
}

struct Launch {
    Grid grid{};
    U width,first;
    cudaStream_t stream;
    U rows[Stages]{};
    Block *trace=nullptr;
    U count=0;

    template<Stage S> void issue() {
        U n=0;
        for (U j=0;j<width;++j) n=std::max(n,blocks(S,grid.jobs[j]));
        if (n) {
            rows[S]=n;
            stage<S><<<dim3(width,n),widths[S],0,stream>>>(grid,trace ? trace+count : nullptr);
            count+=width*n;
        }
        if constexpr (S+1<Stages) issue<Stage(S+1)>();
    }
    void submit(bool) {
        issue<Mirror>();
        CUDA(cudaGetLastError());
    }
};
#else
inline void compile(Job job,Delivery pin,bool) {
    auto w=job.w;
    auto q=job.syntax();
    U n=q.l.bodies;
    for (U i=0;i<q.l.nodes;++i) q.info[i]=mirror(q,i);
    if (job.state) {
        Profile::schema(q);
        for (U b=0;b<n;++b) q.s->sig[b]=Profile::signature(q,b);
        for (U b=0;b<n;++b) Profile::infer(q,b);
        for (U b=0;b<n;++b) infer::publish(q,b);
        for (U b=0;b<n;++b) infer::refusal(q,b,job.refused);
    } else {
        for (U i=0;i<job.extent;++i) decorate(q,q.info,i);
    }
    for (U b=0;b<n;++b) {
        U active=0;
        Tick failure=job.refused ? job.refused[b] : 0;
        if (!failure) {
            auto owner=ownerRange(q,b);
            failure=~Tick(0);
            for (U lane=0;lane<Lanes;++lane) {
                bool used=false;
                failure=std::min(failure,lowerLane(q,q.info,w.m,b,owner,lane,used));
                active+=used;
            }
        }
        terminals(q,w.m,b,active,failure);
    }
    for (U b=0;b<n;++b) parallel::visit(w,b);
    for (U b=0;b<n;++b) callbacks::inventory(w,b,0,1);
    module_checks::Analysis{}.run(w);
    Compiler::discover(w,false,false,pin);
    if (!w.out->error) {
        for (U pc=1;pc<w.m.slots;++pc) token::selectInstruction<Compiler>(w,pc);
        for (U pc=1;pc<w.m.slots;++pc) lexer_module::validate(w,pc);
        quality::Scratch scratch;
        for (U b=0;b<n;++b) if (w.plan->live[b]==lexer_module::Iterator)
            quality::transform(w,b,scratch,0,1);
        for (U b=0;b<n;++b) if (w.plan->live[b]) parallel::sizeBodies(w,b);
        Compiler::link(w,pin);
        if (!w.out->error)
            for (U b=0;b<n;++b) if (w.plan->live[b])
                for (U lane=0;lane<Lanes;++lane) Compiler::encode(w,b,lane);
    }
    for (U b=0;b<n;++b) derives::compile(w,job.code,b,false);
    lexer_module::assemble(w,job.code);
    for (U lane=0;lane<32;++lane) lexer_library::receipt(w,*job.tables,lane);
    lexer_library::publish(w,*job.tables);
    for (U lane=0;lane<32;++lane) lexer_library::seal(w,lane);
}
#endif
} // namespace batch
