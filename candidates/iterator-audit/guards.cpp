// Negative selector probes. Exercise the exact fragment check used by CUDA.
#include "../iterator-quality/optimize.cuh"

int main() {
    using namespace quality;
    U accepted=0, rejected=0;
    auto probe=[&](const char *name,bool expect,U frame,std::initializer_list<U> words) {
        Fragment f{};
        for (auto op:words) f.words[f.count++]=op;
        SlotsUsed escaped{};
        check(safeFragment(f,frame,escaped)==expect,name);
        if (expect) ++accepted;
        else ++rejected;
        return escaped;
    };

    constexpr U store=Store|(9<<10)|9, load=Load|(9<<10)|9;
    constexpr U offset=0xd2800009|(72<<5); // mov x9,#72 (site 1)
    constexpr U address=0x8b2963e9; // add x9,sp,x9
    constexpr U upper=0x914023f1, viaUpper=0xf9400229;
    constexpr U trap=0xd4200000, forward=0x54000040, back=0x17fffffe;
    auto pins=probe("escaped site",true,128,{offset,address,load,store});
    for (U j=0; j<Slots; ++j) check(pins.has(j)==(j>=9 && j<16),"escape mask");
    probe("upper half",true,32784,{upper,viaUpper});
    probe("fixed branch lands on transfer",true,128,{forward,trap,store});
    probe("fixed loop",true,128,{trap,trap,back});

    probe("32-bit store",false,128,{0xb90003e9});
    probe("SP pair",false,128,{0xa9402be9});
    probe("out-of-frame transfer",false,128,{Load|(16<<10)|9});
    probe("unknown SP immediate",false,128,{0x910123e9});
    probe("missing offset",false,128,{address});
    probe("wrong offset register",false,128,{offset^1,address});
    probe("escape starts inside site",false,160,{offset+(8<<5),address});
    probe("escape exceeds frame",false,112,{offset,address});
    probe("invalid upper access",false,32768,{upper,viaUpper});
    probe("skip offset",false,128,{forward,offset,address});
    probe("branch spans store",false,128,{forward,store,trap});
    probe("loop spans load",false,128,{trap,load,back});
    probe("branch past end",false,128,{forward,trap});
    printf("{\"accepted\":%u,\"rejected\":%u,\"escaped_words\":7}\n",accepted,rejected);
}
