#pragma once
#define ITERATOR_INFER_LIBRARY
#include "../iterator-infer/worker.cu"
#include "../lexer-module/schedule.cuh"
#include "derive.cuh"
#include "escapes.cuh"

namespace lexer_resolved {
MIR_HD inline bool escape(Syntax q,U b) {
    auto item=q.body(b).item;
    return q.decl(item).module==q.decl(q.s->mode).module ||
           equal(q.text(q.node(item).name),"strip_shebang");
}
struct Profile : iterator_infer::Profile {
    using Backend=lexer_module::Schedule;
    static constexpr U Extra=28, Trailer=Extra+iterator_infer::Profile::Trailer;
    static constexpr U Adjustments=1536;
    static U types(U) { return LastType-1; }
    static void trailer(const U *p) {
        check(p[0]==0x3158454c,"invalid lexer declarations");
        iterator_infer::Profile::trailer(p+Extra);
    }
    MIR_HD static void schema(Syntax q) {
        // Empty-crate reader checks and pins the signatures and bounds.
        // Require the Bytes iterator association and all additional
        // method identities on the device before admitting this vocabulary.
        constexpr U required[]={16724,7303,2408,2537,3937,4861,7116,7122,7149,7212,
            11475,12107,12142,12144,13215,13228,14250,14265,14267,14269,14277,
            17445,17453,17458,28531,30978,30979};
        static_assert(sizeof(required)/sizeof(U)==Extra-1);
        auto p=q.p+q.l.typed-Trailer;
        for (U j=1;j<Extra;++j) if (required[j-1]!=p[j]) return;
        iterator_infer::Profile::schema(q);
        if (!q.s->mode || !q.s->error || !q.type(Cursor).def) return;
        loadEscapes(q);
        loadDerives(q);
    }
    MIR_HD static Signature signature(Syntax q,U b) {
        if (!q.type(Cursor).def || generated(q,b)) return {};
        return escape(q,b) ? EscEnv{{q}}.readEscape(b) : Environment{q}.read(b);
    }
    MIR_HD static void infer(Syntax q,U b) {
        auto f=q.body(b);
        if (f.root!=f.def) return;
        if (!q.type(Cursor).def) { q.s->failure[b]=(Tick(f.item)<<32)|95; return; }
        if (generated(q,b)) inferDerived(q,b);
        else if (!escape(q,b)) iterator_infer::Profile::infer(q,b);
        else EscapeCheck{{q,b,0,0,None,0}}.analyze();
    }
};
} // namespace lexer_resolved
