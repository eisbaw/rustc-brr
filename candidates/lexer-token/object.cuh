#pragma once
#include "select.cuh"

namespace token {
// Extend the standard co-located native object with undefined function
// symbols and CALL26 relocations. The section table moves behind the data
// so the text offsets used by the shared publisher stay unchanged.
MIR_HD inline U append(Output &out, U &cursor, const char *name) {
    U start=cursor;
    do { out.object[cursor++]=*name; } while (*name++);
    return start;
}
MIR_HD inline void link(Context w, const char *entry, const char *callback=nullptr,
                        const char *start="gpu_xid_start", const char *cont="gpu_xid_continue") {
    layout(w);
    auto &out=*w.out;
    if (out.error) return;
    // At most two constructor renames, two imports, one section name
    // and up to seven alignment bytes follow the original string table.
    constexpr U extra=2*sizeof(Elf64_Sym)+sizeof("gpu_cursor_new")+sizeof("gpu_token_new")+
        sizeof(".rela.text")+7+
        2*sizeof(Elf64_Rela)+5*sizeof(Elf64_Shdr);
    U names=2;
    for (auto p=start; *p; ++p) ++names;
    for (auto p=cont; *p; ++p) ++names;
    for (auto p=entry; *p; ++p) ++names;
    if (*entry) ++names;
    if (callback) {
        for (auto p=callback; *p; ++p) ++names;
        ++names;
    }
    if (out.size+extra+names>TextBytes) { w.fail(96); return; }
    auto &elf=*reinterpret_cast<Elf*>(out.object);
    auto &h=elf.header;
    auto &sym=elf.sections[2];
    auto &str=elf.sections[3];
    auto *symbols=reinterpret_cast<Elf64_Sym*>(out.object+sym.sh_offset);
    U shift=2*sizeof(Elf64_Sym);
    for (U j=out.size; j>str.sh_offset; --j) out.object[j-1+shift]=out.object[j-1];
    sym.sh_size+=shift;
    str.sh_offset+=shift;
    U cursor=out.size+shift;
    U constructors=0;
    for (U j=0; j<out.count; ++j) {
        auto body=w.q.body(w.plan->index[j]);
        if (*entry && w.plan->index[j]==w.plan->root)
            symbols[j+1].st_name=append(out,cursor,entry)-str.sh_offset;
        if (callback && w.plan->index[j]==w.meta->callback)
            symbols[j+1].st_name=append(out,cursor,callback)-str.sh_offset;
        if (equal(w.q.text(w.q.node(body.item).name),"new")) {
            auto t=w.type(body.value);
            U bit=t.def==w.meta->record.cursor ? 1 : t.def==w.meta->record.token ? 2 : 0;
            if (t.crate || !bit || (constructors&bit)) { w.fail(95,body.item,body.def); return; }
            constructors|=bit;
            symbols[j+1].st_name=append(out,cursor,bit==1 ?
                "gpu_cursor_new" : "gpu_token_new")-str.sh_offset;
        }
    }
    if (constructors!=3) { w.fail(404); return; }
    for (U j=0; j<2; ++j) {
        auto &s=symbols[out.count+1+j];
        s={};
        s.st_name=append(out,cursor,j ? cont : start)-str.sh_offset;
        s.st_info=ELF64_ST_INFO(STB_GLOBAL,STT_FUNC);
    }
    U name=append(out,cursor,".rela.text")-str.sh_offset;
    str.sh_size=cursor-str.sh_offset;
    U reloc=(cursor+7)&~7u;
    auto *entries=reinterpret_cast<Elf64_Rela*>(out.object+reloc);
    for (U j=0; j<2; ++j) {
        auto slot=w.meta->xid[j];
        if (!slot.pc || !w.seen[slot.pc]) { w.fail(404); return; }
        auto &frag=w.fragments[slot.pc];
        U b=w.seen[slot.pc]-1;
        if (slot.instruction>=frag.count || frag.words[slot.instruction]!=0x94000000) {
            w.fail(90); return;
        }
        entries[j]={4*(w.reach[b].base+frag.offset+slot.instruction),
                    ELF64_R_INFO(out.count+1+j,R_AARCH64_CALL26),0};
    }
    h.e_shoff=reloc+2*sizeof(Elf64_Rela);
    h.e_shnum=5;
    auto *sections=reinterpret_cast<Elf64_Shdr*>(out.object+h.e_shoff);
    for (U i=0; i<4; ++i) sections[i]=elf.sections[i];
    sections[4]={name,SHT_RELA,SHF_INFO_LINK,0,reloc,2*sizeof(Elf64_Rela),2,1,8,sizeof(Elf64_Rela)};
    out.size=h.e_shoff+5*sizeof(Elf64_Shdr);
}

MIR_HD inline void encodeBody(Context w, U b, U lane) {
    publish(w,b,lane);
    if (!lane) {
        auto *p=text(w.out)+w.reach[b].base;
        p[3]=b==w.plan->root ? 0xf90007e2 : 0xd503201f; // root output pointer
        p[4]=0xd503201f;
    }
}
} // namespace token
