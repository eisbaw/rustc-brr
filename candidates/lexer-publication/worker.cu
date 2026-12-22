#include "../iterator-fused/compiler.cuh"

namespace publication {
using namespace token;
constexpr U Chains=32, ReceiptBytes=Chains*sizeof(U);
static_assert(Lanes>=Chains);

// The intermediate selector uses seven scalar slots for Option<Token>.
// Materialize the pinned Rust layout only at the two escaping returns.
struct RustReturn : iterator_backend::Selector {
    MIR_HD void choose(U dst, U yes, U no, U cond=Equal) {
        emit(0x9a800000|(no<<16)|(cond<<12)|(yes<<5)|dst);
    }
    MIR_HD void byte(U reg, U at) { emit(0x39000220|(at<<10)|reg); }
    MIR_HD void result(U pc) {
        f.count=f.links=f.failure=0;
        if (w.skip(pc)!=pc) return;
        U site=w.m.code[pc].a;
        if (body==w.plan->root) {
            if (!Types{w.q}.core(w.type(site),iterator_backend::FromFnType)) {
                f.failure=95; return;
            }
            read(0,site,2);
        } else {
            if (!iterator_backend::Schema{w}.option(w.type(site))) { f.failure=95; return; }
            read(9,site,7);
            load(17,16); // incoming x8 saved before the first call
            // x9 kind, x10 literal discriminant or boolean, x11..13 fields,
            // x14 suffix, x15 length. The largest variant's discriminant
            // doubles as the outer tag, with 8..42 reserved for other kinds.
            emit(0x91002120); // add x0,x9,#8
            cmp(9,5);
            choose(0,10,0);
            choose(1,11,10);
            imm(2,255);
            cmp(9,iterator_backend::NoToken);
            choose(0,2,0);
            byte(0,0);
            // Raw literals put the two flags before the aligned usize.
            cmp(0,5);
            choose(1,12,1,Higher);
            choose(2,13,12,Higher);
            // For BlockComment and Lifetime byte 1 is the outer flag.
            cmp(0,7);
            choose(1,10,1,Higher);
            byte(1,1);
            byte(2,2);
            emit(0xf900062b); // str x11,[x17,#8]
            emit(0xf9000a2e); // str x14,[x17,#16]
            emit(0xf9000e2f); // str x15,[x17,#24]
        }
        epilogueFrame();
    }
};

struct RustAbi : fused::Iterator {
    MIR_HD static void lower(Context w,U b,U pc) {
        if ((b==w.plan->root || b==w.meta->callback) && w.m.code[pc].op==Return)
            RustReturn{{{{w,b,w.fragments[pc]}}}}.result(pc);
        else {
            fused::Iterator::lower(w,b,pc);
            auto &x=w.m.code[pc];
            auto &f=w.fragments[pc];
            if (x.op==Call && x.crate==Xid && !f.failure && f.count) {
                U i=w.meta->xid[x.def-Start].instruction+1;
                if (i>=f.count || f.words[i]!=0xaa0003e9) { f.failure=95; return; }
                f.words[i]=0x92400009; // and x9,x0,#1, Rust bool result
            }
        }
    }
    MIR_HD static void encode(Context w,U b,U lane) {
        encodeBody(w,b,lane);
        // The first warp binds this ELF to the unmodified QIN4 and ICD1
        // prefix. All inference scratch starts at l.typed. This detects
        // a crossed packet even if the request reused a source nonce.
        if (b==w.plan->root && lane<Chains) {
            U hash=2166136261u;
            for (U i=lane;i<w.q.l.typed;i+=Chains) hash=(hash^w.q.p[i])*16777619u;
            auto obj=w.out->object;
            auto offset=reinterpret_cast<Elf*>(obj)->header.e_shoff;
            reinterpret_cast<U*>(obj+offset-ReceiptBytes)[lane]=hash;
        }
        if (!lane) {
            auto *p=text(w.out)+w.reach[b].base;
            if (b==w.plan->root) p[3]=0xd503201f;
            if (b==w.meta->callback) {
                p[3]=0xf90007e0; // mutable environment
                p[4]=0xf9000be8; // indirect result
            }
        }
    }
    MIR_HD static void link(Context w,const Delivery &pin) {
        // The two pinned callers handle all ASCII before consulting the
        // Unicode tables. These names are checked in the dependency rlib.
        linkImports(w,pin,
            "_RNvNtNtCslALMaJf43wW_11unicode_xid6tables16derived_property9XID_Start",
            "_RNvNtNtCslALMaJf43wW_11unicode_xid6tables16derived_property12XID_Continue");
        auto &out=*w.out;
        if (out.error) return;
        auto root=w.q.body(w.plan->root), cb=w.q.body(w.meta->callback);
        auto r=w.meta->record;
        auto t=Types{w.q};
        auto closure=w.type(cb.item);
        auto capture=w.q.capture(w.m.code[middle(cb.item)].first);
        auto range=ownerRange(w.q,w.plan->root);
        U result=w.q.child(root.item,2), opaque=None;
        for (U i=range.base;i<range.base+range.size;++i)
            if (w.q.node(i).parent==result && w.q.kind(i,"OpaqueTy"))
                opaque=infer::Syntax{w.q}.decl(i).def;
        if (opaque==None) { w.fail(95); return; }
        // IPB1 is scoped to the checked signature, one moved slice and
        // this exact core. The opaque declaration survives HIR renumbering.
        U row[]={0x31425049,root.def,opaque,closure.def,
                 r.token,r.kind,r.literal,r.base,iterator_backend::FromFn,
                 w.type(root.value).def,iterator_backend::Iterator,w.type(cb.value).def,
                 t.arg(closure,0).aux-1,U(capture.use==4),16,32,pin.low,pin.high};
        if (!*pin.entry || out.size+ReceiptBytes+sizeof(row)+32>TextBytes) { w.fail(96); return; }
        auto &offset=reinterpret_cast<Elf*>(out.object)->header.e_shoff;
        for (U j=out.size;j>offset;--j) out.object[j-1+ReceiptBytes]=out.object[j-1];
        offset+=ReceiptBytes;
        out.size+=ReceiptBytes;
        for (auto v:row) for (U j=0;j<4;++j) out.object[out.size++]=v>>(8*j);
        auto suffix=pin.entry+sizeof("gpu_first_token_")-1;
        for (U i=0;i<32;++i) out.object[out.size++]=suffix[i];
    }
};
struct Profile : iterator_infer::Profile {
    using Backend=Pipeline<RustAbi,quality::RegisterPass,parallel::Threads>;
};
}
int main(int argc,char **argv) { return infer::run<publication::Profile>(argc,argv); }
