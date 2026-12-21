// Lower the validated, pinned compiler into device functions. Static stack
// heights and branch targets exist only while generating PTX.
#include "abi.hpp"
#include <iostream>
#include <map>
#include <sstream>
using Lines = ostringstream;
string num(L n) {return to_string(n);}
string slot(U i) {return "[frame+"+num(i*8)+"]";}
string field(U i) {return "[state+"+num(i)+"]";}
constexpr U Shards = 16; // Regions per ptxas input.
constexpr U Trap=1;
struct Edge {U pc, base, results;};
struct Point {U sp=Invalid, token=0, home=0;};
struct Generator {
    Module &m;
    vector<Point> points;
    vector<vector<U>> entries;
    vector<Edge> edges;
    U max_slots=0;
    Generator(Module &mod):m(mod),points(m.code.size()),entries((m.code.size()+Region-1)/Region),edges(m.code.size()){}
    static U bank(U pc){return pc/Region;}
    U mark(U pc) {
        auto &p=points.at(pc);
        if (!p.token) {
            auto &list=entries.at(bank(pc));
            ensure(list.size()<Stride,"continuation capacity");
            p.token=(1+bank(pc))*Stride+list.size();
            list.push_back(pc);
        }
        return p.token;
    }
    void analyze(U index){
        Fn f=m.functions.at(index);
        U bottom=f.locals+f.params, sp=bottom;
        max_slots=max(max_slots,bottom);
        vector<Edge> scope{{Invalid,0,f.results}};
        mark(f.begin);
        for(U i=f.begin;i<f.end;i++){
            auto &p=points[i];
            p.home=index;
            auto [op,a,b,c]=m.code[i];
            if (i%Region==0 && sp!=Invalid) mark(i);
            p.sp=sp;
            if(op==11){
                auto e=scope.back(); scope.pop_back();
                if (scope.empty()) {
                    edges[i]=e;
                    continue;
                }
                if (e.base!=Invalid) sp=e.base+e.results+(m.code[e.pc-1].code==3?m.code[e.pc-1].a:0);
                continue;
            }
            if(op==2 || op==3) {
                scope.push_back({op==3?i+1:b,sp,op==3?0:a});
                continue;
            }
            if(sp==Invalid){
                if(op==14)i+=a+1;
                continue;
            }
            ensure(sp>=bottom && sp<Region,"bad stack");
            max_slots=max(max_slots,sp);
            auto jump=[&](U pos,U depth) {
                Edge e=scope.at(scope.size()-1-depth);
                ensure(e.base!=Invalid&&sp>=e.base+e.results,"branch stack");
                edges[pos]=e;
                if(e.pc!=Invalid && (bank(e.pc)!=bank(i)||e.pc<=i))mark(e.pc);
            };
            switch(op){
            case 0:sp=Invalid;break;
            case 12:case 13:case 15:
                if(op==13)--sp;
                jump(i,op==15?scope.size()-1:a);
                if(op!=13)sp=Invalid;
                break;
            case 14:
                --sp;
                for(U k=i+1;k<=i+a+1;k++)jump(k,m.code[k].a);
                i+=a+1;
                sp=Invalid;
                break;
            case 16:case 17:{
                auto t=op==16?m.functions.at(a):m.types.at(a);
                sp=sp-(op==17)-t.params+t.results;
                mark(i+1);
                break;
            }
            case 26:case 33:case 36:--sp;break;
            case 27:sp-=2;break;
            case 32:case 35:case 63:case 65:case 66:case 67:case 68:++sp;break;
            case 266:case 267:sp-=3;break;
            default:
                if(op>=54&&op<=62)sp-=2;
                if((op>=70&&op<=102&&op!=80)||(op>=106&&op<=120)||(op>=124&&op<=138)
                   ||(op>=146&&op<=152)||(op>=160&&op<=166))--sp;
            }
        }
        ensure(scope.empty(),"unbalanced scopes");
    }
    // Fallthrough past unreachable code can become reachable at an enclosing
    // block end. Every transfer out of a region must have a checked entry.
    void analyze(){
        for(U i=m.host;i<m.functions.size();i++)analyze(i);
        for(auto &list:entries)for(auto i:list)ensure(points.at(i).sp!=Invalid,"entry to dead code "+num(i));
    }

    void branch(Lines &o,U i,U pos,U sp){
        auto e=edges[pos];
        if(e.results && sp!=e.base+1)o<<"ld.global.u64 x,"<<slot(sp-1)<<"; st.global.u64 "<<slot(e.base)<<",x;\n";
        if(e.pc==Invalid)o<<"bra done;\n";
        else if(bank(e.pc)==bank(i)&&e.pc>i)o<<"bra L"<<e.pc<<";\n";
        else o<<"mov.u64 result,"<<points[e.pc].token<<"; bra finish;\n";
    }
    void memory(Lines &o,U op,U a,U sp){
        constexpr U widths[]={4,8,4,8,1,1,2,2,1,1,2,2,4,4,4,8,4,8,1,2,1,2,4};
        bool store=op>=54;
        U width=widths[op-40];
        auto addr=slot(sp-1-store);
        o<<"ld.global.u32 u,"<<addr<<"; cvt.u64.u32 x,u; add.u64 x,x,"<<a<<";\n"
           "add.u64 y,x,"<<width<<"; setp.gt.u64 bad,y,bytes; @bad bra error; add.u64 x,x,ram;\n";
        if(store){
            o<<"ld.global.u64 y,"<<slot(sp-1)<<";\n";
            for(U k=0;k<width;k++){
                if(k)o<<"shr.u64 y,y,8; ";
                o<<"st.global.u8 [x+"<<k<<"],y;\n";
            }
        }else{
            o<<"ld.global.u8 y,[x];\n";
            for(U k=1;k<width;k++)
                o<<"ld.global.u8 z,[x+"<<k<<"]; shl.b64 z,z,"<<k*8<<"; or.b64 y,y,z;\n";
            if(op>=44&&!(op&1)){
                o<<"cvt.s64.s"<<width*8<<" y,y;\n";
                if(op<48)o<<"and.b64 y,y,4294967295;\n";
            }
            o<<"st.global.u64 "<<addr<<",y;\n";
        }
    }
    void numeric(Lines &o,U op,U sp){
        ensure(op<91||op>96,"f32 comparison outside pinned module");
        bool binary=(op>=70&&op<=102&&op!=80)||(op>=106&&op<=120)||(op>=124&&op<=138)||(op>=146&&op<=152)||(op>=160&&op<=166);
        auto dst=slot(sp-1-binary);
        o<<"ld.global.u64 x,"<<dst<<"; ";
        if(binary)o<<"ld.global.u64 y,"<<slot(sp-1)<<"; ";
        bool narrow=(op<80)||(op>=103&&op<=120);
        const char *w=narrow?"32":"64";
        if(narrow){
            o<<"cvt.u32.u64 u,x; ";
            if(binary)o<<"cvt.u32.u64 v,y; ";
        }
        if(op>=69&&op<=102){
            U k=op<80?op-69:op<91?op-80:op-90;
            const char *rel[]={"eq","eq","ne","lt","lt","gt","gt","le","le","ge","ge"};
            if(op>=97) {
                const char *fp[]={"eq","neu","lt","gt","le","ge"};
                o<<"setp."<<fp[op-97]<<".f64 p,x,y; ";
            }else{
                o<<"setp."<<rel[k]<<"."<<((k>=3&&k%2)?"s":"u")<<w<<" p,"<<(narrow?"u":"x")<<","<<(k==0?"0":narrow?"v":"y")<<"; ";
            }
            o<<"selp.u64 x,1,0,p;\n";
        }else if(op>=103&&op<=138){
            U k=op>=121?op-121:op-103;
            auto x=narrow?"u":"x",y=narrow?"v":"y";
            if(k<3){
                if(k==1)o<<"brev.b"<<w<<" "<<x<<","<<x<<"; ";
                o<<(k==2?"popc.b":"clz.b")<<w<<" u,"<<x<<"; cvt.u64.u32 x,u;\n";
            }else {
                const char *ops[]={"","","","add.u","sub.u","mul.lo.u","div.s","div.u","rem.s","rem.u","and.b","or.b","xor.b","shl.b","shr.s","shr.u"};
                if(k>=6&&k<=9){
                    o<<"setp.eq.u"<<w<<" bad,"<<y<<",0; @bad bra error;\n";
                    if(k==6)o<<"setp.eq.u"<<w<<" p,"<<x<<","<<(narrow?"2147483648":"9223372036854775808U")<<"; setp.eq.and.s"<<w<<" bad,"<<y<<",-1,p; @bad bra error;\n";
                }
                if(k>=13)o<<"cvt.u32.u64 v,y; and.b32 v,v,"<<(narrow?31:63)<<"; ";
                if(k>=16){
                    o<<"sub.u32 t,"<<w<<",v; "<<(k==16?"shl.b":"shr.u")<<w<<" "<<y<<","<<x<<",v; "
                     <<(k==16?"shr.u":"shl.b")<<w<<" "<<x<<","<<x<<",t; or.b"<<w<<" "<<x<<","<<x<<","<<y<<";\n";
                }else o<<ops[k]<<w<<" "<<x<<","<<x<<","<<(k>=13?"v":y)<<";\n";
                if(narrow)o<<"cvt.u64.u32 x,u;\n";
            }
        }else switch(op){
        case 140:o<<"xor.b64 x,x,2147483648;";break;
        case 148:case 149:o<<"cvt.u32.u64 u,x; cvt.u32.u64 v,y; "<<(op==148?"mul":"div")<<".rn.f32 u,u,v; cvt.u64.u32 x,u;";break;
        case 153:o<<"abs.f64 x,x;";break;
        case 154:o<<"neg.f64 x,x;";break;
        case 160:case 161:case 162:case 163:
            o<<(op==160?"add":op==161?"sub":op==162?"mul":"div")<<".rn.f64 x,x,y;";break;
        case 167:o<<"and.b64 x,x,4294967295;";break;
        case 172:o<<"cvt.s64.s32 x,x;";break;
        case 173:o<<"and.b64 x,x,4294967295;";break;
        case 181:o<<"cvt.rn.f32.u64 u,x; cvt.u64.u32 x,u;";break;
        case 183:case 184:o<<"cvt.u32.u64 u,x; cvt.rn.f64."<<(op==183?"s":"u")<<"32 x,u;";break;
        case 186:o<<"cvt.rn.f64.u64 x,x;";break;
        case 187:o<<"cvt.u32.u64 u,x; cvt.f64.f32 x,u;";break;
        case 188:case 189:case 190:case 191:break;
        case 192:case 193:o<<"cvt.s64.s"<<(op==192?8:16)<<" x,x; and.b64 x,x,4294967295;";break;
        case 194:case 195:o<<"cvt.s64.s"<<(op==194?8:16)<<" x,x;";break;
        case 259:case 263:
            o<<"setp.nan.f64 p,x,x; ";
            if(op==259)o<<"cvt.rzi.u32.f64 u,x; cvt.u64.u32 x,u;";
            else o<<"cvt.rzi.u64.f64 x,x;";
            o<<"selp.u64 x,0,x,p;";break;
        default:throw runtime_error("unhandled numeric "+num(op));
        }
        o<<"st.global.u64 "<<dst<<",x;\n";
    }

    void lower(Lines &o,U i){
        auto [op,a,b,c]=m.code[i];
        auto [sp,token,index]=points[i];
        if(sp==Invalid)return;
        auto f=m.functions.at(index);
        o<<"L"<<i<<":\n";
        if(i==f.begin)for(U k=0;k<f.locals;k++)o<<"st.global.u64 "<<slot(f.params+k)<<",zero;\n";
        switch(op){
        case 0:o<<"bra error;\n";break;
        case 2:case 3:case 26:break;
        case 11:if(i==f.end-1)branch(o,i,i,sp);break;
        case 12:case 15:branch(o,i,i,sp);break;
        case 13:
            o<<"ld.global.u32 u,"<<slot(sp-1)<<"; setp.eq.u32 p,u,0; @p bra skip"<<i<<";\n";
            branch(o,i,i,sp-1);
            o<<"skip"<<i<<":\n";
            break;
        case 14:{
            o<<"ld.global.u32 u,"<<slot(sp-1)<<"; min.u32 u,u,"<<a<<";\n"
              <<"targets"<<i<<": .branchtargets ";
            for(U k=0;k<=a;k++)o<<(k?",":"")<<"B"<<i+k+1;
            o<<"; brx.idx.uni u,targets"<<i<<";\n";
            for(U k=0;k<=a;k++){
                o<<"B"<<i+k+1<<":\n";
                branch(o,i,i+k+1,sp-1);
            }
            break;
        }
        case 16:case 17:{
            auto ty=op==16?m.functions.at(a):m.types.at(a);
            U delta=sp-ty.params-(op==17);
            U cont=points.at(i+1).token;
            ensure(cont,"missing call continuation");
            o<<"mov.u32 u,"<<delta<<"; st.global.u32 "<<field(offsetof(State,offset))<<",u;\n";
            if(op==16)o<<"mov.u64 result,"<<((L(cont)<<32)|a)<<"U; bra finish;\n";
            else{
                o<<"ld.global.u32 u,"<<slot(sp-1)<<"; setp.ge.u32 bad,u,"<<m.table.size()<<"; @bad bra error;\n"
                   "ld.global.u64 x,"<<field(offsetof(State,table))<<"; mad.wide.u32 x,u,8,x; ld.global.v2.u32 {u,v},[x];\n"
                   "setp.ne.u32 bad,v,"<<a<<"; @bad bra error; mov.u32 t,"<<cont<<"; mov.b64 result,{u,t}; bra finish;\n";
            }
            break;
        }
        case 27:o<<"ld.global.u32 u,"<<slot(sp-1)<<"; ld.global.u64 x,"<<slot(sp-3)<<"; ld.global.u64 y,"<<slot(sp-2)<<"; setp.ne.u32 p,u,0; selp.u64 x,x,y,p; st.global.u64 "<<slot(sp-3)<<",x;\n";break;
        case 32:o<<"ld.global.u64 x,"<<slot(a)<<"; st.global.u64 "<<slot(sp)<<",x;\n";break;
        case 33:case 34:o<<"ld.global.u64 x,"<<slot(sp-1)<<"; st.global.u64 "<<slot(a)<<",x;\n";break;
        case 35:o<<"ld.global.u64 x,[globals+"<<8*a<<"]; st.global.u64 "<<slot(sp)<<",x;\n";break;
        case 36:o<<"ld.global.u64 x,"<<slot(sp-1)<<"; st.global.u64 [globals+"<<8*a<<"],x;\n";break;
        case 63:o<<"shr.u64 x,bytes,16; st.global.u64 "<<slot(sp)<<",x;\n";break;
        case 64:
            o<<"ld.global.u32 u,"<<slot(sp-1)<<"; shr.u64 x,bytes,16; cvt.u64.u32 y,u; add.u64 y,y,x; "
                "setp.le.u64 p,y,"<<m.limit<<"; selp.u64 x,x,4294967295,p; st.global.u64 "<<slot(sp-1)<<",x;"
                "@p st.global.u32 "<<field(offsetof(Vfs,pages))<<",y; @p shl.b64 bytes,y,16;\n";
            break;
        case 65:case 66:case 67:case 68:o<<"mov.u64 x,"<<(((op==65?0:L(b))<<32)|a)<<"U; st.global.u64 "<<slot(sp)<<",x;\n";break;
        case 266:case 267:
            o<<"add.u64 x,frame,"<<(sp-3)*8<<"; { .param .b64 cp; .param .b64 dest; .param .b32 kind; .param .b32 ok;"
                " st.param.b64 [cp],state; st.param.b64 [dest],x; mov.u32 u,"<<(op==267)<<"; st.param.b32 [kind],u;"
                " call.uni (ok),bulk,(cp,dest,kind); ld.param.b32 u,[ok]; } setp.eq.u32 bad,u,0; @bad bra error;\n";
            break;
        default:if(op>=40&&op<=62)memory(o,op,a,sp);else numeric(o,op,sp);
        }
    }
    void emit(ostream &file,U bank_id){
        Lines o;
        U begin=bank_id*Region, end=min<U>(begin+Region,m.code.size());
        auto &list=entries[bank_id];
        if(list.empty())return;
        o<<".visible .func (.param .b64 retv) region"<<bank_id<<"(.param .b64 context, .param .b64 stack, .param .b32 entry){\n"
            ".reg .b64 x,y,z,result,state,frame,bytes,ram,globals,zero;\n"
            ".reg .b32 u,v,t; .reg .pred p,bad;\n"
            "ld.param.u64 state,[context]; ld.param.u64 frame,[stack]; ld.param.u32 u,[entry];\n"
            "ld.global.u64 ram,"<<field(offsetof(Vfs,memory))<<"; ld.global.u64 globals,"<<field(offsetof(State,globals))<<";\n"
            "ld.global.u32 v,"<<field(offsetof(Vfs,pages))<<"; cvt.u64.u32 bytes,v; shl.b64 bytes,bytes,16; mov.u64 zero,0;\n"
            "setp.ge.u32 bad,u,"<<list.size()<<"; @bad bra error;\n"
            "start: .branchtargets ";
        for(U j=0;j<list.size();j++)o<<(j?",":"")<<"L"<<list[j];
        o<<"; brx.idx.uni u,start;\n";
        for(U i=begin;i<end;i++)lower(o,i);
        if(end<m.code.size()&&points[end].sp!=Invalid){
            ensure(points[end].token,"fallthrough target missing");
            o<<"mov.u64 result,"<<points[end].token<<"; bra finish;\n";
        }
        o<<"error: mov.u64 result,"<<Trap<<"; bra finish;\n"
            "done: mov.u64 result,0;\n"
            "finish: st.param.u64 [retv],result; ret;\n}\n";
        file<<o.str();
    }
    void write(fs::path dir){
        fs::create_directories(dir);
        ofstream header(dir/"regions.hpp");
        ofstream image(dir/"layout.bin",ios::binary);
        auto write=[&](auto x){image.write((char*)&x,sizeof(x));};
        write(Layout{m.start,U(m.functions.size()),U(m.table.size()),U(m.globals.size()),U(m.memory.size()/65536),m.limit});
        for(auto f:m.functions)write(Entry{f.host?0:points[f.begin].token,f.index,f.host});
        for(auto i:m.table)write(Element{i,i==Invalid?Invalid:m.functions.at(i).index});
        for(auto g:m.globals)write(g);
        image.write((char*)m.memory.data(),m.memory.size());
        image.close();
        ensure(bool(image),"write layout");
        header<<"constexpr U FrameLimit="<<max_slots+16<<";\n";
        for(U i=0;i<entries.size();i++)if(!entries[i].empty())header<<"extern \"C\" __device__ L region"<<i<<"(State*,L*,U);\n";
        header<<"__device__ L (*regions[])(State*,L*,U)={\n";
        for(U i=0;i<entries.size();i++)header<<(entries[i].empty()?"nullptr":"region"+num(i))<<",\n";
        header<<"};\n";
        header.close();
        ensure(bool(header),"write header");
        for(U start=0;start<entries.size();start+=Shards){
            ofstream file(dir/("part"+num(start/Shards)+".ptx"));
            file<<".version 9.0\n.target sm_121\n.address_size 64\n"
                  ".extern .func (.param .b32 rv) bulk(.param .b64 a,.param .b64 b,.param .b32 c);\n";
            for(U k=start;k<min<U>(start+Shards,entries.size());k++) emit(file,k);
            file.close();
            ensure(bool(file),"write PTX");
        }
        cout<<"definitions="<<m.functions.size()-m.host<<" imports="<<m.host<<" slots="<<m.table.size()
            <<" regions="<<entries.size()<<" shards="<<(entries.size()+Shards-1)/Shards<<" peak_stack="<<max_slots<<endl;
    }
};
int main(int argc,char **argv)try{
    ensure(argc==3,"emit wasm destination");
    Module m{Reader(argv[1])};
    Generator g(m);g.analyze();g.write(argv[2]);
}catch(const exception &e){cerr<<e.what()<<endl;return 1;}
