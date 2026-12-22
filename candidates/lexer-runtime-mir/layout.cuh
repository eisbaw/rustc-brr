#pragma once
#include "lower.cuh"

namespace runtime_mir {
// One block owns the index. Partition in QIN order so changing the
// number of lanes never changes the bytes or the first-use string order.
constexpr U LayoutLanes=256;
struct Scratch { U prefix[LayoutLanes/32], keys[BodyMap::Literals]; };
struct Slice { U first,stop; };
struct LayoutPass {
    const Builder &e;
    Scratch &scratch;
    U lane,lanes;

    MIR_HD Slice slice(U count) const {
        U width=(count+lanes-1)/lanes;
        U end=(lane+1)*width;
        return {lane*width,end<count ? end : count};
    }
    MIR_HD U reserve(U &cursor,U bytes) const {
        U at=cursor;
#ifdef __CUDA_ARCH__
        U warp=lane/32, id=lane%32;
        U sum=bytes;
        for (U i=1;i<32;i*=2) {
            U v=__shfl_up_sync(~0u,sum,i);
            if (id>=i) sum+=v;
        }
        auto p=scratch.prefix;
        if (id==31) p[warp]=sum;
        __syncthreads();
        if (!warp) {
            U n=id<LayoutLanes/32 ? p[id] : 0;
            for (U i=1;i<LayoutLanes/32;i*=2) {
                U v=__shfl_up_sync(~0u,n,i);
                if (id>=i) n+=v;
            }
            if (id<LayoutLanes/32) p[id]=n;
        }
        __syncthreads();
        at+=sum-bytes+(warp ? p[warp-1] : 0);
        cursor+=p[LayoutLanes/32-1];
        __syncthreads();
#else
        cursor+=bytes;
#endif
        return at;
    }
    MIR_HD void types(Buffer &out) const {
        Image q=e.w.q;
        Slice part=slice(q.l.types);
        for (U i=part.first;i<part.stop;++i) {
            auto t=q.type(i+1);
            if (!t.tag) continue;
            out.put(i+1); out.put(t.tag); out.put(t.aux); out.put(t.crate); out.put(t.def);
            out.param(q,t.first,t.count);
        }
    }
    MIR_HD bool strings(Buffer &out,U count) const {
        Slice part=slice(count);
        for (U i=part.first;i<part.stop;++i) {
            U key=scratch.keys[i],j=0;
            while (j<i && scratch.keys[j]!=key) ++j;
            if (j<i) continue;
            const char *p=e.w.q.text(key);
            if (!starts(p,"Str(\"")) return false;
            out.put(key);
            for (p+=5;*p && *p!='"';++p) {
                if (*p=='\\') return false;
                out.byte(*p);
            }
            if (!equal(p,"\", Cooked)")) return false;
            out.byte(0);
        }
        return true;
    }
    MIR_HD void rows(Buffer &out,Slice part) const {
        for (U i=part.first;i<part.stop;++i) {
            auto r=e.rows[i];
            out.put(r.def); out.put(r.parent); out.put(r.root); out.put(r.kind);
            out.put(r.entry); out.put(r.arguments); out.put(r.bytes);
        }
    }
    MIR_HD void run() const {
        auto &result=*e.w.out;
        if (result.error) return;
        U n=e.w.q.l.bodies, total=0, bytes=0, count=0;
        Slice part=slice(n);
        bool failed=false;
        for (U i=part.first;i<part.stop;++i) {
            failed|=e.bodies[i].error!=0;
            count+=e.bodies[i].strings;
            bytes+=e.rows[i].bytes;
        }
#ifdef __CUDA_ARCH__
        failed=__syncthreads_or(failed);
#endif
        if (failed) {
            if (!lane) for (U i=0;i<n;++i) {
                auto &g=e.bodies[i];
                if (g.error) { e.w.fail(g.error,g.site,e.rows[i].def); return; }
            }
            return;
        }

        U offset=reserve(total,count);
        if (total>BodyMap::Literals) { if (!lane) e.w.fail(90); return; }
        for (U i=part.first;i<part.stop;++i) {
            auto &g=e.bodies[i];
            for (U j=0;j<g.strings;++j) scratch.keys[offset++]=g.keys[j];
        }
        auto data=result.object;
        U cursor=result.size;
        Buffer length{nullptr,0,0};
        types(length);
        Buffer out{data,reserve(cursor,length.size),TextBytes};
        types(out);
        if (!lane && cursor<TextBytes) data[cursor]=0;
        ++cursor;

        // The type scan also synchronizes the writes to scratch.keys.
        length.size=0;
        failed=!strings(length,total);
#ifdef __CUDA_ARCH__
        failed=__syncthreads_or(failed);
#endif
        if (failed) { if (!lane) e.w.fail(95); return; }
        out.size=reserve(cursor,length.size);
        strings(out,total);

        Buffer head{data,cursor,lane ? 0u : TextBytes};
        head.put(None); head.put(n); cursor=head.size;
        length.size=0;
        rows(length,part);
        out.size=reserve(cursor,length.size);
        rows(out,part);

        offset=reserve(cursor,bytes);
#ifdef GPU_PARAM_ATTRS
        // Fixed-width owner records sit inside the existing terminal seal.
        // The metadata table covers native-only owners as well as exports.
        if (cursor>TextBytes-136-4-8*n) { if (!lane) e.w.fail(90); return; }
        if (!lane) {
            data[cursor]='L'; data[cursor+1]='R'; data[cursor+2]='A'; data[cursor+3]='1';
        }
        cursor+=4;
        for (U i=part.first;i<part.stop;++i) {
            U pos=cursor+8*i;
            for (U value:{e.rows[i].def,e.bodies[i].attributes})
                for (U j=0;j<4;++j) data[pos++]=value>>(8*j);
        }
        cursor+=8*n;
#endif
        if (cursor>TextBytes-136) { if (!lane) e.w.fail(90); return; }
        for (U i=part.first;i<part.stop;++i) {
            e.rows[i].offset=offset;
            offset+=e.rows[i].bytes;
        }
        if (!lane) {
            out.size=cursor+128;
            for (U v:{result.size,Format}) for (U j=0;j<4;++j) out.byte(v>>(8*j));
            result.size=out.size;
        }
    }
};
} // namespace runtime_mir
