#pragma once

// A service thread owns one slot. Only its current cohort may access its
// resources. A larger QIN4 replaces the slab between requests.
namespace cohort {
using namespace batch;

struct Slab {
    unsigned char *base;
    size_t bytes = 0;
    template<class T> T *take(size_t count=1) {
        bytes=(bytes+alignof(T)-1)&~(alignof(T)-1);
        auto p=base ? reinterpret_cast<T*>(base+bytes) : nullptr;
        bytes+=count*sizeof(T);
        return p;
    }

    Job bind(Layout l, U words, Tick nonce) {
        Header h{Magic,l.bodies,l.nodes,begin(l.nodes+l.bodies)+l.adjustments};
        size_t lirBytes=sizeof(Header)+sizeof(Function)*l.bodies+
            sizeof(Instruction)*h.slots+sizeof(Interval)*l.bodies;
        Image q{take<U>(words),l};
        auto lir=take<uint64_t>(lirBytes/8);
        Work w{q,lir ? module(lir,h) : Module{},take<Reach>(l.bodies),take<U>(h.slots),
               take<Fragment>(h.slots),take<Plan>(),take<Output>()};
        Context context{{w,take<parallel::Index>(l.bodies),take<parallel::Uses>(l.nodes)},
                        take<Metadata>()};
        return {context,take<Info>(l.nodes),h,0,take<derives::Code>(l.bodies),
                take<lexer_library::Tables>(),take<infer::State>(),
                take<Adjustment>(infer::SiteAdjustments*l.nodes),take<Tick>(l.bodies),
                take<instances::Row>(l.bodies),take<runtime_mir::BodyMap>(l.bodies),
                take<runtime_mir::Slot>(h.slots),nonce};
    }
};

struct Storage {
    cudaStream_t stream{};
    unsigned char *base=nullptr;
    U *source=nullptr;
    Output *answer=nullptr;
    size_t bytes=0, pinned=0;

    Storage() {
        CUDA(cudaStreamCreateWithFlags(&stream,cudaStreamNonBlocking));
        CUDA(cudaMallocHost(&answer,sizeof(Output)));
    }
    Storage(const Storage&)=delete;
    ~Storage() {
        CUDA(cudaStreamDestroy(stream));
        if (base) CUDA(cudaFree(base));
        if (source) CUDA(cudaFreeHost(source));
        CUDA(cudaFreeHost(answer));
    }
    bool reserve(size_t arena, size_t upload) {
        bool reused=bytes>=arena && pinned>=upload;
        if (bytes<arena) {
            if (base) CUDA(cudaFree(base));
            bytes=arena;
            CUDA(cudaMalloc(&base,bytes));
        }
        if (pinned<upload) {
            if (source) CUDA(cudaFreeHost(source));
            pinned=upload;
            CUDA(cudaMallocHost(&source,pinned));
        }
        return reused;
    }
};

struct Request {
    Storage &storage;
    int slot;
    size_t upload, arena;
    Job job;
    bool reused;
    Tick leader=0;
    U index=0, width=0;
    long tid=0;
    Clock::time_point arrived;
    double wait=0;

    Request(Storage &pool, int slot, Tick nonce, const Words &data) :
        storage(pool),slot(slot),upload(data.size()*sizeof(U)) {
        U words;
        auto l=infer::reserve<Profile>(data,words);
        Slab sizing{nullptr};
        sizing.bind(l,words,nonce);
        arena=sizing.bytes;
        reused=storage.reserve(arena,upload);
        job=Slab{storage.base}.bind(l,words,nonce);
        std::memcpy(storage.source,data.data(),upload);
    }
    // Same leader stream orders all uploads, stage grids and terminal
    // downloads. A slot never observes a partially written product.
    void send(cudaStream_t stream) const {
        CUDA(cudaMemcpyAsync(storage.base,storage.source,upload,cudaMemcpyHostToDevice,stream));
        CUDA(cudaMemsetAsync(storage.base+upload,0,arena-upload,stream));
    }
    void receive(cudaStream_t stream) const {
        CUDA(cudaMemcpyAsync(storage.answer,job.w.out,sizeof(Output),cudaMemcpyDeviceToHost,stream));
    }
};
} // namespace cohort
