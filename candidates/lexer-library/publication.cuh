#pragma once
#include "../lexer-resolved/profile.cuh"
#include "abi.cuh"
#include "traits.cuh"
#ifdef GPU_ORIGINAL_LEXER_EXPORTS
#include "../lexer-exports/helpers.cuh"
#endif

namespace lexer_library {
// Keep private calls direct. Only symbols from the pinned sysroot and
// Unicode dependency need ELF relocations. Metadata uses the new entries.
constexpr U RecordWords=32+16+3*74;

struct Tables {
    Elf64_Shdr section[7];
    Elf64_Sym symbol[144];
    Elf64_Rela reloc[96], unwind[112];
    unsigned char names[6144], frames[6144];
    U record[RecordWords];
};

struct Export {
    token::Context w;
    Tables &t;
    U pos, symbols, relocs, names, frames, fdes, current;
    bool failed;

    MIR_HD U here() const { return pos; }
    MIR_HD void emit(U word) {
        if (pos>=(TextBytes-sizeof(Elf))/4) failed=true;
        else text(w.out)[pos++]=word;
    }
    MIR_HD void patch(U index,U word) {
        if (index>=pos || index<w.out->words) failed=true;
        else text(w.out)[index]=word;
    }
    MIR_HD void branch(U def,U opcode) {
        U b=w.find(def);
        if (b==None || !w.reach[b].words) { failed=true; return; }
        emit(opcode|((w.reach[b].base-pos)&0x03ffffff));
    }
    MIR_HD void call(U def) { branch(def,0x94000000); }
    MIR_HD void tail(U def) { branch(def,0x14000000); }
    MIR_HD U name(const char *s) {
        U n=names;
        do {
            if (names>=sizeof(t.names)) { failed=true; return 0; }
            t.names[names++]=*s;
        } while (*s++);
        return n;
    }
    MIR_HD void external(const char *s) {
        U j=74;
        for (;j<symbols;++j) if (!t.symbol[j].st_shndx &&
            equal(reinterpret_cast<const char*>(t.names+t.symbol[j].st_name),s)) break;
        if (j>=144 || relocs>=96) { failed=true; return; }
        if (j==symbols) { t.symbol[symbols++]={name(s),0x12,0,0,0,0}; }
        t.reloc[relocs++]={4*pos,ELF64_R_INFO(j,R_AARCH64_CALL26),0};
        emit(0x94000000);
    }

    // The exported frames save x29 and x30 in the first two stack slots.
    // FDEs use the same zR CIE as the private frames. Leaf tail adapters
    // have no unwind state and are outside the registered ranges.
    MIR_HD void frame(U start,U end,U bytes) {
        auto &sym=t.symbol[current];
        if (!bytes || bytes%16 || bytes>512 || fdes>=112 || frames+32>sizeof(t.frames) ||
            end<=start || end>pos || start*4<sym.st_value ||
            text(w.out)[start]!=(0xa9807bfd|(((-bytes/8)&127)<<15))) { failed=true; return; }
        auto p=t.frames+frames;
        auto words=reinterpret_cast<U*>(p);
        words[0]=28; words[1]=frames+4; words[2]=0; words[3]=4*(end-start);
        auto c=p+16;
        *c++=0; *c++=0x44;
        *c++=0x0e; c+=module_checks::uleb(c,bytes);
        *c++=0x9d; *c++=bytes/8;
        *c++=0x9e; *c++=bytes/8-1;
        while (c<p+32) *c++=0;
        t.unwind[fdes++]={frames+8,ELF64_R_INFO(current,R_AARCH64_PREL32),
                          int64_t(start*4-sym.st_value)};
        frames+=32;
    }

    MIR_HD bool readSections() {
        auto &out=*w.out;
        auto h=reinterpret_cast<Elf*>(out.object)->header;
        if (h.e_shnum!=7 || out.count!=71 || w.q.l.bodies!=74 ||
            h.e_shoff+7*sizeof(Elf64_Shdr)!=out.size) return false;
        auto old=reinterpret_cast<Elf64_Shdr*>(out.object+h.e_shoff);
        for (U j=0;j<7;++j) {
            if (old[j].sh_offset>out.size || old[j].sh_size>out.size-old[j].sh_offset)
                return false;
            t.section[j]=old[j];
        }
        if (old[1].sh_size!=4*out.words || old[2].sh_size!=74*sizeof(Elf64_Sym) ||
            old[3].sh_size>sizeof(t.names) || old[4].sh_size!=2*sizeof(Elf64_Rela) ||
            old[5].sh_size!=24+52*32 || old[6].sh_size!=52*sizeof(Elf64_Rela)) return false;
        pos=out.words; symbols=74; names=old[3].sh_size; relocs=2;
        frames=old[5].sh_size; fdes=52;
        return true;
    }

    // The Rust ABI adapters overwrite the old section tables. Snapshot all
    // five first, then write the extended tables only after layout is final.
    template<bool store> MIR_HD void transfer(U lane,U stride) {
        void *arrays[]={t.symbol,t.names,t.reloc,t.frames,t.unwind};
        for (U j=2;j<=6;++j) {
            auto &s=t.section[j];
            auto image=w.out->object+s.sh_offset;
            if constexpr (store) copy(image,arrays[j-2],s.sh_size,lane,stride);
            else copy(arrays[j-2],image,s.sh_size,lane,stride);
        }
        if constexpr (store) {
            auto at=w.out->object+reinterpret_cast<Elf*>(w.out->object)->header.e_shoff;
            copy(at-sizeof(t.record),t.record,sizeof(t.record),lane,stride);
            copy(at,t.section,sizeof(t.section),lane,stride);
        }
    }
    MIR_HD bool begin() {
        auto &out=*w.out;
        for (U j=0;j<2;++j) {
            U i=ELF64_R_SYM(t.reloc[j].r_info), at=t.reloc[j].r_offset/4+1;
            if (i!=53+j || at>=pos || text(&out)[at]!=0xaa0003e9) return false;
            text(&out)[at]=0x92400009; // Rust boolean from XID
#ifdef GPU_GRAPH_XID
            auto method=token::graphMethod(w.q,j);
            if (!method) return false;
            t.symbol[i].st_name=name(method);
#else
            bool locked=false;
            for (U k=0;k<w.q.p[1];++k) {
                auto p=w.q.p+11+k*5;
                if (p[0]==token::Xid) locked=p[1]==1446412729u && p[2]==696427209u;
            }
            if (locked) t.symbol[i].st_name=name(j ?
                "_RNvNtNtCs3yXpPMDIIbd_11unicode_xid6tables16derived_property12XID_Continue" :
                "_RNvNtNtCs3yXpPMDIIbd_11unicode_xid6tables16derived_property9XID_Start");
            else t.symbol[i].st_name=name(j ?
                "_RNvNtNtCslALMaJf43wW_11unicode_xid6tables16derived_property12XID_Continue" :
                "_RNvNtNtCslALMaJf43wW_11unicode_xid6tables16derived_property9XID_Start");
#endif
        }
        return true;
    }

    MIR_HD static void copy(void *to,const void *from,U size,U lane,U stride) {
        auto dst=reinterpret_cast<unsigned char*>(to);
        auto src=reinterpret_cast<const unsigned char*>(from);
        for (U i=lane;i<size;i+=stride) dst[i]=src[i];
    }
    MIR_HD bool reserve(U section,U &cursor,U size) {
        if (cursor+size>TextBytes) return false;
        t.section[section].sh_offset=cursor;
        t.section[section].sh_size=size;
        cursor=(cursor+size+7)&~7u;
        return true;
    }
    MIR_HD bool finish() {
        auto &out=*w.out;
        t.section[1].sh_size=4*pos;
        U cursor=(sizeof(Elf)+4*pos+7)&~7u;
        if (failed || !reserve(2,cursor,symbols*sizeof(Elf64_Sym)) ||
            !reserve(3,cursor,names) || !reserve(4,cursor,relocs*sizeof(Elf64_Rela)) ||
            !reserve(5,cursor,frames) || !reserve(6,cursor,fdes*sizeof(Elf64_Rela)) ||
            cursor+sizeof(t.record)+sizeof(t.section)>TextBytes) return false;
        cursor+=sizeof(t.record);
        reinterpret_cast<Elf*>(out.object)->header.e_shoff=cursor;
        out.size=cursor+sizeof(t.section);
        out.words=pos;
        return true;
    }

    MIR_HD bool publish() {
        if (!begin()) return false;
        auto r=w.meta->record;
        auto root=w.q.body(w.plan->root), cb=w.q.body(w.meta->callback);
        auto capture=w.q.capture(w.m.code[middle(cb.item)].first);
        auto kind=Types{w.q}.arg(w.type(cb.item),0);
        U head[]={0x3142504c,w.q.p[0],w.q.l.bodies,root.def,root.def+1,cb.def,
                  r.token,r.kind,r.literal,r.base,w.type(root.value).def,w.type(cb.value).def,
                  callbacks::CallMut,w.meta->scalar,kind.aux-1,U(capture.use==4)};
        for (U j=0;j<16;++j) t.record[32+j]=head[j];
        U entries=0;
        for (U b=0;b<w.q.l.bodies;++b) {
            auto body=w.q.body(b);
            U def=body.def;
            auto p=t.record+48+3*b;
            p[0]=def; p[1]=body.root; p[2]=0;
            if (symbols>=144 || def>=1000) return false;
            U start=pos;
            current=symbols++;
            t.symbol[current]={0,0x12,0,1,4*pos,0};
            bool exported=handwritten(*this,def) || derived(*this,def);
#ifdef GPU_ORIGINAL_LEXER_EXPORTS
            exported=exported || helper(abi::Rust<Export>{*this},def);
#endif
            if (!exported) {
                if (pos!=start || symbols!=current+1) return false;
                --symbols;
                continue;
            }
            if (failed || start==pos) return false;
            char label[16]="gpu_rust_";
            U end=def<100 ? 11 : 12;
            for (U k=end,v=def;k>9;v/=10) label[--k]='0'+v%10;
            t.symbol[current].st_name=name(label);
            t.symbol[current].st_size=4*(pos-start);
            p[2]=def==24 || def==31 ? 2 : def==28 || def==33 ? 3 : 1;
            ++entries;
        }
#ifdef GPU_ORIGINAL_LEXER_EXPORTS
        return entries==40 && finish();
#else
        return entries==37 && finish();
#endif
    }
};

MIR_HD inline void receipt(Work w,Tables &tables,U lane) {
    U count=w.q.p[0]==0x344e4951 ? w.q.l.typed : w.q.l.field+2*w.q.l.fields;
    U hash=2166136261u;
    for (U i=lane;i<count;i+=32) hash=(hash^w.q.p[i])*16777619u;
    tables.record[lane]=hash;
}
MIR_HD inline void publish(token::Context w,Tables &tables) {
    if (w.out->error) return;
    Export e{w,tables,0,0,0,0,0,0,0,false};
    if (e.readSections()) {
        e.transfer<false>(0,1);
        if (e.publish()) {
            e.transfer<true>(0,1);
            return;
        }
    }
    w.fail(96);
    w.out->size=w.out->words=w.out->count=0;
}
#ifdef GPU_WARP_PUBLISH
__device__ inline void publishWarp(token::Context w,Tables &tables) {
    U lane=threadIdx.x;
    Export e{w,tables,0,0,0,0,0,0,0,false};
    if (!lane && !w.out->error && !e.readSections()) {
        w.fail(96);
        w.out->size=w.out->words=w.out->count=0;
    }
    __syncwarp();
    if (w.out->error) return;
    e.transfer<false>(lane,32);
    __syncwarp();
    if (!lane && !e.publish()) {
        w.fail(96);
        w.out->size=w.out->words=w.out->count=0;
    }
    __syncwarp();
    if (!w.out->error) e.transfer<true>(lane,32);
}
#endif
// The abandoned inline section headers at 64..192 are outside the
// relocated section table. Use them for a second receipt over the
// complete response, including LPB1, relocations and unwind tables.
MIR_HD inline void seal(Work w,U lane) {
    auto &out=*w.out;
    if (out.error) return;
    auto p=reinterpret_cast<U*>(out.object);
    U hash=2166136261u;
    for (U i=lane;i<out.size/4;i+=32)
        if (i<16 || i>=48) hash=(hash^p[i])*16777619u;
    p[16+lane]=hash;
}
#ifdef __CUDACC__
__global__ void exportLibrary(token::Context w,Tables *tables) {
    receipt(w,*tables,threadIdx.x);
    __syncthreads();
#ifdef GPU_WARP_PUBLISH
    publishWarp(w,*tables);
#else
    if (!threadIdx.x) publish(w,*tables);
#endif
    __syncthreads();
    seal(w,threadIdx.x);
}
#endif
template<class Post> struct Scheduled : lexer_module::Schedule {
    Arena<Tables> scratch;
    explicit Scheduled(Work w): lexer_module::Schedule(w) {
        check(!*delivery.entry,"LPB1 requires an independently pinned dependency");
#ifndef GPU_GRAPH_XID
        if (std::getenv("LEXER_LOCKED")) {
            delivery.low=1446412729u;
            delivery.high=696427209u;
            std::strcpy(delivery.svh,"Svh { hash: Fingerprint(11953953993916062301, 7046688648581841191) }");
        }
#endif
    }
    static size_t extraBytes(Layout l) { return lexer_module::Schedule::extraBytes(l)+sizeof(Tables); }
    void execute(Work work,bool all,bool missing) {
        lexer_module::Schedule::executeWith<Post>(work,all,missing);
        token::Context w{{work,index.ptr,uses.ptr},meta.ptr};
#ifdef __CUDACC__
        exportLibrary<<<1,32>>>(w,scratch.ptr);
#else
        for (U lane=0;lane<32;++lane) receipt(w,*scratch.ptr,lane);
        publish(w,*scratch.ptr);
        for (U lane=0;lane<32;++lane) seal(w,lane);
#endif
    }
};
using Schedule=Scheduled<token::KeepFragments>;
struct Profile : lexer_resolved::Profile { using Backend=Schedule; };
} // namespace lexer_library
