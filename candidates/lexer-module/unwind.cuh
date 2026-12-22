#pragma once
#include "../lexer-native/object.cuh"

namespace module_checks {
using namespace native;

MIR_HD inline U uleb(unsigned char *p,U n) {
    U count=0;
    do {
        U b=n&127;
        n>>=7;
        p[count++]=b|(n ? 128 : 0);
    } while (n);
    return count;
}

// Transparent synchronous unwinding from a caller-owned callback. These
// frames have no destructors and preserve all nonvolatile registers except
// SP and LR. No personality, LSDA or landing pad is needed. Derive methods
// use a different prologue and do not call the user's FnMut.
MIR_HD inline bool frames(Work w) {
    auto &out=*w.out;
    auto &h=reinterpret_cast<Elf*>(out.object)->header;
    if (h.e_shnum!=5 || h.e_shoff+5*sizeof(Elf64_Shdr)!=out.size) return false;
    auto old=reinterpret_cast<Elf64_Shdr*>(out.object+h.e_shoff);
    auto sym=reinterpret_cast<Elf64_Sym*>(out.object+old[2].sh_offset);
    U n=w.plan->requested;
    if (!n || n>=old[2].sh_size/sizeof(Elf64_Sym)) return false;
    constexpr char names[]=".eh_frame\0.rela.eh_frame";
    constexpr U cie=24, stride=32;
    U start=out.size, len=old[3].sh_size, frame=(start+len+sizeof(names)+7)&~7u;
    U reloc=frame+cie+stride*n, table=reloc+n*sizeof(Elf64_Rela);
    if (table+7*sizeof(Elf64_Shdr)>TextBytes) return false;
    auto p=out.object;
    for (U j=0;j<len;++j) p[start+j]=p[old[3].sh_offset+j];
    for (U j=0;j<sizeof(names);++j) p[start+len+j]=names[j];
    auto sections=reinterpret_cast<Elf64_Shdr*>(p+table);
    for (U j=0;j<5;++j) sections[j]=old[j];
    sections[3].sh_offset=start;
    sections[3].sh_size=len+sizeof(names);
    sections[5]={len,SHT_PROGBITS,SHF_ALLOC,0,frame,reloc-frame,0,0,8,0};
    sections[6]={len+10,SHT_RELA,SHF_INFO_LINK,0,reloc,table-reloc,2,5,8,sizeof(Elf64_Rela)};
    // zR, code alignment 1, data alignment -8, return column x30,
    // signed 4-byte PC-relative initial location, CFA starts at SP.
    constexpr unsigned char head[cie]={20,0,0,0,0,0,0,0,1,'z','R',0,1,0x78,30,1,0x1b,12,31,0};
    for (U j=0;j<cie;++j) p[frame+j]=head[j];
    auto entries=reinterpret_cast<Elf64_Rela*>(p+reloc);
    for (U i=0;i<n;++i) {
        auto &r=w.reach[w.plan->index[i]];
        auto &s=sym[1+i];
        auto textWords=text(&out)+r.base;
        if (s.st_shndx!=1 || s.st_value!=4*r.base || s.st_size!=4*r.words ||
            !r.frame || r.frame%16 || r.frame>65535 || r.words<Prefix ||
            textWords[0]!=(0xd2800010|(r.frame<<5)) || textWords[1]!=0xcb3063ff ||
            textWords[2]!=0xf90003fe) return false;
        U offset=cie+stride*i;
        auto fde=reinterpret_cast<U*>(p+frame+offset);
        fde[0]=stride-4;
        fde[1]=offset+4;
        fde[2]=0;
        fde[3]=s.st_size;
        auto c=p+frame+offset+16;
        *c++=0; // no augmentation data
        *c++=0x48; // after sub sp,sp,x16
        *c++=0x0e; // DW_CFA_def_cfa_offset
        c+=uleb(c,r.frame);
        *c++=0x44; // after str x30,[sp]
        *c++=0x9e; // DW_CFA_offset x30
        c+=uleb(c,r.frame/8);
        while (c<p+frame+offset+stride) *c++=0;
        entries[i]={offset+8,ELF64_R_INFO(i+1,R_AARCH64_PREL32),0};
    }
    h.e_shoff=table;
    h.e_shnum=7;
    out.size=table+7*sizeof(Elf64_Shdr);
    return true;
}

MIR_HD inline void unwind(Work w) {
    if (!w.out->error && !frames(w)) {
        w.fail(96);
        w.out->size=w.out->words=w.out->count=0;
    }
}
} // namespace module_checks
