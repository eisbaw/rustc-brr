#pragma once
#include "select.cuh"

namespace native {
constexpr U Prefix=7; // frame setup, LR, two environment slots, branch
struct Elf {
    Elf64_Ehdr header;
    Elf64_Shdr sections[4];
};
MIR_HD inline U *text(Output *out) { return reinterpret_cast<U*>(out->object+sizeof(Elf)); }

MIR_HD inline void layoutBody(Work w, U b) {
    auto &r=w.reach[b];
    U size=Prefix;
    for (U k=0; k<r.count; ++k) {
        U pc=r.pcs[k];
        auto &frag=w.fragments[pc];
        if (frag.failure) { r.error=frag.failure; r.site=w.m.code[pc].site; return; }
        frag.offset=size;
        size+=frag.count;
    }
    // Report the originating failure before diagnosing its empty edges.
    auto entry=w.skip(w.m.fn[b].entry);
    if (!entry || !w.fragments[entry].count) { r.error=90; return; }
    for (U k=0; k<r.count; ++k) {
        U pc=r.pcs[k];
        auto &frag=w.fragments[pc];
        // All fragments are complete before this pass. Branches must land
        // on nonempty fragments of this body. Calls name live body entries.
        for (U j=0; j<frag.links; ++j) {
            auto edge=frag.edge[j];
            U t=edge.target;
            bool local=t<w.m.slots;
            if (edge.offset>=frag.count ||
                (local ? !w.seen[t] || !w.fragments[t].count || w.m.code[t].body!=w.q.body(b).def
                       : t-w.m.slots>=w.q.l.bodies || !w.plan->live[t-w.m.slots])) {
                r.error=90; r.site=w.m.code[pc].site; return;
            }
        }
    }
    r.words=size;
}

MIR_HD inline void layout(Work w) {
    Output &out=*w.out;
    if (out.error) return;
    for (U j=0; j<w.plan->requested; ++j) {
        U b=w.plan->index[j];
        Reach &r=w.reach[b];
        if (r.error) { w.fail(r.error,r.site,w.q.body(b).def); return; }
        r.base=out.words;
        out.words+=r.words;
    }
    if (4*out.words>TextBytes-sizeof(Elf)) { w.fail(96); return; }
    U sym=(sizeof(Elf)+4*out.words+7)&~7u;
    U str=sym+sizeof(Elf64_Sym)*(1+out.count);
    if (str+32>=TextBytes) { w.fail(96); return; }
    const char sections[]="\0.text\0.symtab\0.strtab";
    U cursor=str;
    for (char c:sections) out.object[cursor++]=c;
    auto symbols=reinterpret_cast<Elf64_Sym*>(out.object+sym);
    for (U j=0; j<out.count; ++j) {
        U b=w.plan->index[j];
        auto body=w.q.body(b);
        auto &s=symbols[1+j];
        s.st_name=cursor-str;
        s.st_info=ELF64_ST_INFO(STB_GLOBAL,STT_FUNC);
        s.st_shndx=1;
        s.st_value=4*w.reach[b].base;
        s.st_size=4*w.reach[b].words;
        const char prefix[]="gpu_";
        if (cursor+28>=TextBytes) { w.fail(96); return; }
        for (U k=0; k<4; ++k) out.object[cursor++]=prefix[k];
        if (body.def!=body.root) {
            const char nested[]="closure_";
            for (U k=0; k<8; ++k) out.object[cursor++]=nested[k];
            U n=body.def, digits=1;
            for (U k=n; k>=10; k/=10) ++digits;
            cursor+=digits;
            for (U k=1; k<=digits; ++k) { out.object[cursor-k]='0'+n%10; n/=10; }
            out.object[cursor++]=0;
        } else {
            auto name=w.q.text(w.q.node(body.item).name);
            do {
                if (cursor>=TextBytes) { w.fail(96); return; }
                out.object[cursor++]=*name;
            } while (*name++);
        }
    }
    auto &elf=*reinterpret_cast<Elf*>(out.object);
    auto &h=elf.header;
    h.e_ident[0]=127; h.e_ident[1]='E'; h.e_ident[2]='L'; h.e_ident[3]='F';
    h.e_ident[EI_CLASS]=ELFCLASS64; h.e_ident[EI_DATA]=ELFDATA2LSB;
    h.e_ident[EI_VERSION]=h.e_version=EV_CURRENT;
    h.e_type=ET_REL; h.e_machine=EM_AARCH64;
    h.e_ehsize=h.e_shoff=sizeof(h); h.e_shentsize=sizeof(Elf64_Shdr);
    h.e_shnum=4; h.e_shstrndx=3;
    elf.sections[1]={1,SHT_PROGBITS,SHF_ALLOC|SHF_EXECINSTR,0,sizeof(Elf),4*out.words,0,0,4,0};
    elf.sections[2]={7,SHT_SYMTAB,0,0,sym,str-sym,3,1,8,sizeof(Elf64_Sym)};
    elf.sections[3]={15,SHT_STRTAB,0,0,str,cursor-str,0,0,1,0};
    out.size=cursor;
}

MIR_HD inline void publish(Work w, U b, U lane) {
    Reach &r=w.reach[b];
    U *p=text(w.out)+r.base;
    if (!lane) {
        p[0]=0xd2800010|(r.frame<<5); // mov x16,#frame
        p[1]=0xcb3063ff; // sub sp,sp,x16
        p[2]=0xf90003fe; // str x30,[sp]
        p[3]=0xf90007e6; // str x6,[sp,#8]
        p[4]=0xf9000be7; // str x7,[sp,#16]
        p[5]=0xd503201f;
        p[6]=0x14000000|(w.fragments[w.skip(w.m.fn[b].entry)].offset-6);
    }
    for (U k=lane; k<r.count; k+=Lanes) {
        auto &frag=w.fragments[r.pcs[k]];
        for (U j=0; j<frag.links; ++j) {
            Edge edge=frag.edge[j];
            U target=edge.target>=w.m.slots ?
                w.reach[edge.target-w.m.slots].base : r.base+w.fragments[edge.target].offset;
            U delta=target-(r.base+frag.offset+edge.offset);
            U &word=frag.words[edge.offset];
            word|=(word>>24)==0x54 ? (delta&0x7ffff)<<5 : delta&0x03ffffff;
        }
        for (U j=0; j<frag.count; ++j) p[frag.offset+j]=frag.words[j];
    }
}
} // namespace native
