#ifndef LEXER_DERIVES_LIBRARY
#include "../iterator-fused/compiler.cuh"
#endif
#include "debug.cuh"
#include "order.cuh"

namespace derives {

// Before layout, only B, BL and B.cond carry zero branch immediates.
// Require all placeholders to have matching fixups, including external BLs.
MIR_HD inline bool edges(Context w,U pc,Fragment &f,U adapterTarget=0) {
    if (f.links>3 || f.count>48) return false;
    U k=0;
    for (U j=0;j<f.count;++j) {
        U ins=f.words[j];
        // CBZ/CBNZ and TBZ/TBNZ are local selector branches. They
        // never have fixups and a zero displacement loops forever.
        if (((ins&0x7e000000)==0x34000000 && !(ins&0xffffe0)) ||
            ((ins&0x7e000000)==0x36000000 && !(ins&0x7ffe0))) return false;
        bool cond=(ins&0xff000010)==0x54000000;
        bool branch=(ins&0x7c000000)==0x14000000;
        bool placeholder=(cond && !(ins&0xffffe0)) || (branch && !(ins&0x3ffffff));
        if (k<f.links && f.edge[k].offset==j) {
            U target=f.edge[k++].target;
            if (adapterTarget && k==1) {
                if (ins!=0x1000000a || target!=adapterTarget) return false; // adr x10,closure
                continue;
            }
            if (!placeholder || !target || ((ins==0x94000000)!=(target>=w.m.slots))) return false;
            if (target>=w.m.slots && target-w.m.slots>=w.q.l.bodies) return false;
        } else if (placeholder) {
            bool external=false;
            for (auto call:w.meta->xid) external|=call.pc==pc && call.instruction==j;
            if (ins!=0x94000000 || !external) return false;
        }
    }
    return k==f.links && (!adapterTarget || k);
}

MIR_HD inline void validate(Context w,U pc) {
    if (pc>=w.m.slots || w.out->error || !w.seen[pc] || !w.plan->live[w.seen[pc]-1]) return;
    auto &f=w.fragments[pc];
    if (!f.failure && !edges(w,pc,f)) f.failure=90;
}

MIR_HD inline void compile(Work w,Code *code,U b,bool missing) {
    auto &c=code[b];
    c.method=c.error=c.n=c.calls=c.pending=0;
    if (w.out->error) return;
    MethodCompiler builder{w.q,w.m,w.q.body(b),c};
    if (!builder.compile(b)) { c.error=95; return; }
    if (!c.method) return;
    if (missing && c.method==Debug && family(builder.name(builder.item))==ErrorKind)
        c.method=Other;
    // Cross-check each recognized call against the reachability walk.
    auto &r=w.reach[b];
    U calls=0;
    for (U i=0;i<r.count;++i) calls+=w.m.code[r.pcs[i]].op==Call;
    if (r.error || calls!=builder.calls) c.error=95;
}

// Append generated text to the iterator .text section. Preserve the two
// existing relocation indices by appending symbols after both imports.
MIR_HD inline bool extend(Work w,Code *code,U functions,U extra) {
    auto &out=*w.out;
    auto &h=reinterpret_cast<Elf*>(out.object)->header;
    if (h.e_shnum!=5 || h.e_shoff+5*sizeof(Elf64_Shdr)!=out.size ||
        out.count+functions>MaxBodies) return false;
    auto sections=reinterpret_cast<Elf64_Shdr*>(out.object+h.e_shoff);
    U textBytes=4*((extra+1)&~1u);
    U symbolBytes=functions*sizeof(Elf64_Sym);
    U nameBytes=functions*24;
    U added=textBytes+symbolBytes+nameBytes;
    if (out.size+added>TextBytes) return false;
    U oldStr=sections[3].sh_offset, oldSym=sections[2].sh_offset, oldRel=sections[4].sh_offset;
    U cursor=oldStr+sections[3].sh_size+textBytes+symbolBytes;
    for (U i=out.size;i>oldRel;--i) out.object[i-1+added]=out.object[i-1];
    for (U i=oldRel;i>oldStr;--i) out.object[i-1+textBytes+symbolBytes]=out.object[i-1];
    for (U i=oldStr;i>oldSym;--i) out.object[i-1+textBytes]=out.object[i-1];
    h.e_shoff+=added;
    sections=reinterpret_cast<Elf64_Shdr*>(out.object+h.e_shoff);
    sections[1].sh_size+=4*extra;
    sections[2].sh_offset+=textBytes;
    sections[2].sh_size+=symbolBytes;
    sections[3].sh_offset+=textBytes+symbolBytes;
    sections[4].sh_offset+=added;
    auto syms=reinterpret_cast<Elf64_Sym*>(out.object+oldStr+textBytes);
    for (U i=0;i<w.q.l.bodies;++i) {
        auto &c=code[i];
        if (!c.method || !c.n) continue;
        *syms={};
        syms->st_name=cursor-sections[3].sh_offset;
        syms->st_value=4*c.base;
        syms->st_size=4*c.n;
        syms->st_info=ELF64_ST_INFO(STB_GLOBAL,STT_FUNC);
        syms->st_shndx=1;
        ++syms;
        const char prefix[]="gpu_derive_";
        for (U j=0;j<sizeof(prefix)-1;++j) out.object[cursor++]=prefix[j];
        U digits=1;
        for (U v=c.def;v>=10;v/=10) ++digits;
        U v=c.def;
        for (U j=digits;j;--j) { out.object[cursor+j-1]='0'+v%10; v/=10; }
        cursor+=digits;
        out.object[cursor++]=0;
        out.bodies[out.count++]=c.def;
        for (U k=0;k<c.n;++k) text(&out)[c.base+k]=c.words[k];
    }
    while (cursor<sections[4].sh_offset) out.object[cursor++]=0;
    sections[3].sh_size=cursor-sections[3].sh_offset;
    out.size+=added;
    out.words+=extra;
    return true;
}

MIR_HD inline void linkMethods(Work w,Code *code) {
    if (w.out->error) return;
    U masks[Families]{}, ids[Families]{}, functions=0, words=0;
    for (U i=0;i<w.q.l.owners;++i) {
        auto owner=w.q.owner(i);
        if (!w.q.kind(owner.base,"Item") || w.q.args(owner.base).a!=2) continue;
        U kind=family(w.q.text(w.q.node(owner.base).name));
        if (kind==Families) continue;
        if (ids[kind]) { w.fail(95,owner.base,owner.def); return; }
        ids[kind]=owner.def;
    }
    for (U i=0;i<w.q.l.bodies;++i) {
        auto &c=code[i];
        if (c.error) { w.fail(c.error,c.site,c.def); return; }
        if (c.pending) { w.fail(90,c.site,c.def); return; }
        if (!c.method) continue;
        U k=0;
        while (k<Families && ids[k]!=c.adt) ++k;
        U flag=1u<<c.method;
        if (k==Families || (masks[k]&flag) || (c.method==AssertEq)!=(c.n==0)) {
            w.fail(95,c.site,c.def); return;
        }
        masks[k]|=flag;
        c.base=w.out->words+words;
        words+=c.n;
        functions+=c.n!=0;
    }
    for (U k=0;k<Families;++k)
        if (masks[k]!=required(k)) { w.fail(404,0,ids[k]); return; }
    for (U i=0;i<w.q.l.bodies;++i) {
        auto &c=code[i];
        for (U j=0;j<c.calls;++j) {
            auto t=c.targets[j];
            U target=None;
            for (U k=0;k<w.q.l.bodies;++k)
                if (code[k].method==t.method && code[k].adt==t.adt) target=code[k].base;
            U pc=c.base+t.pc;
            U expected=c.method==PartialCmp ? 0x14000000 : 0x94000000;
            if (t.pc>=c.n || c.words[t.pc]!=expected || target==None || target==pc) {
                w.fail(90,c.site,c.def); return;
            }
            c.words[t.pc]|=(target-pc)&0x03ffffff;
        }
    }
    if (!extend(w,code,functions,words)) w.fail(96);
}

MIR_HD inline void assemble(Work w,Code *code) {
    linkMethods(w,code);
    if (w.out->error) w.out->size=w.out->count=w.out->words=0;
}

#ifdef __CUDACC__
__global__ void verifyFixups(Context w) { validate(w,blockIdx.x*blockDim.x+threadIdx.x); }
__global__ void deriveBodies(Work w,Code *code,bool missing) { compile(w,code,blockIdx.x,missing); }
__global__ void assembleDerives(Work w,Code *code) { assemble(w,code); }
#endif

#ifndef LEXER_DERIVES_LIBRARY
struct Checked {
    static void run(Context w) {
#ifdef __CUDACC__
        verifyFixups<<<(w.m.slots+127)/128,128>>>(w);
#else
        for (U pc=1;pc<w.m.slots;++pc) validate(w,pc);
#endif
    }
};
using Base=Pipeline<fused::Iterator,Checked,parallel::Threads>;
struct Schedule : Base {
    Arena<Code> code;
    explicit Schedule(Work w) : Base(w),code(w.q.l.bodies) {}
    static size_t extraBytes(Layout l) { return Base::extraBytes(l)+l.bodies*sizeof(Code); }
    void execute(Work w,bool all,bool missing) {
        Base::execute(w,all,false);
#ifdef __CUDACC__
        deriveBodies<<<w.q.l.bodies,1>>>(w,code.ptr,missing);
        assembleDerives<<<1,1>>>(w,code.ptr);
#else
        for (U b=0;b<w.q.l.bodies;++b) compile(w,code.ptr,b,missing);
        assemble(w,code.ptr);
#endif
    }
};
#endif
} // namespace derives

#ifndef LEXER_DERIVES_LIBRARY
int main(int argc,char **argv) { return native::run<derives::Schedule,true>(argc,argv); }
#endif
