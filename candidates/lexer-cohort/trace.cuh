#pragma once

namespace cohort {
// A zero-filled record must remain untouched for every padded row. Actual
// records carry the nonce and logical row from inside the executing block.
struct Trace {
    Block *device=nullptr;
    std::vector<Block> host;
    explicit Trace(const Launch &launch) {
        size_t count=0;
        for (U s=0; s<Stages; ++s) {
            U rows=0;
            for (U x=0;x<launch.width;++x)
                rows=std::max(rows,blocks(Stage(s),launch.grid.jobs[x]));
            count+=size_t(rows)*launch.width;
        }
        host.resize(count);
        CUDA(cudaMalloc(&device,count*sizeof(Block)));
        CUDA(cudaMemsetAsync(device,0,count*sizeof(Block),launch.stream));
    }
    ~Trace() { CUDA(cudaFree(device)); }

    void verify(const Launch &launch, Request *const *items) {
        check(launch.count==host.size(),"lexer trace size mismatch");
        CUDA(cudaMemcpy(host.data(),device,host.size()*sizeof(Block),cudaMemcpyDeviceToHost));
        U offset=0;
        for (U s=0;s<Stages;++s) {
            U rows=launch.rows[s];
            if (!rows) continue;
            for (U x=0;x<launch.width;++x) {
                auto &r=*items[x];
                U n=blocks(Stage(s),r.job);
                check(n && n<=rows,"lexer trace invalid range");
                U seen=0;
                Tick first=~Tick(0), last=0;
                for (U b=0;b<rows;++b) {
                    auto &v=host[offset+x+b*launch.width];
                    if (b>=n) {
                        check(!v.nonce && !v.start && !v.end,"lexer trace padded block executed");
                        continue;
                    }
                    check(v.nonce==r.job.nonce && v.ordinal==b && v.start && v.start<=v.end,
                          "lexer trace wrong block owner");
#ifdef GPU_LEXER_DATAFLOW
                    if (s==Infer || s==Adjust || s==Locals)
                        fprintf(stderr,"lexer_work nonce=%llu stage=%s owner=%u lanes=%u parallel=%u serial=%u "
                                "serial_ns=%llu elapsed_ns=%llu\n",
                                v.nonce,names[s],b,v.lanes,v.work.parallel,v.work.serial,
                                v.work.serial_ns,v.end-v.start);
#endif
                    ++seen;
                    first=std::min(first,v.start);
                    last=std::max(last,v.end);
                }
                auto &b0=host[offset+x];
                fprintf(stderr,"lexer_range leader=%llu nonce=%llu slot=%d index=%u width=%u "
                        "stage=%s rows=%u count=%u lanes=%u first=%llu last=%llu seen=%u "
                        "b0_first=%llu b0_last=%llu\n",
                        r.leader,r.job.nonce,r.slot,x,launch.width,names[s],rows,n,widths[s],
                        first,last,seen,b0.start,b0.end);
            }
            offset+=rows*launch.width;
        }
    }
};
} // namespace cohort
