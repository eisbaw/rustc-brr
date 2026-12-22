#pragma once
#include "../lexer-quality/registers.cuh"

namespace places {
using namespace native;
namespace checks=module_checks;

// LPL1 records use global QIN site IDs and LIR PCs. A loan bit is local
// to one owner and one of the stored / temporary analyses.
constexpr U Capacity=12288, StoredLimit=32, PerBody=StoredLimit+checks::Temporaries::Limit;
struct Index {
    U magic, bodies, events, loans, ownerWords, eventWords, loanWords, absent;
};
struct OwnerRow {
    U def,parent,root,item,value,params,constant,entry,ret,cleanup;
    U error,site,eventFirst,eventCount,loanFirst,loanCount;
};
struct Loan {
    U def,stored,bit,origin,span,start,last,cause,base,mode;
    U binding,root,ancestors,capture,guard,flags;
};
enum BaseKind : U { Empty, LocalBase, TemporaryBase, ArgumentBase, CaptureBase };
enum Step : U { MemberStep=1, DerefStep, VariantStep, CaptureStep, IndexStep };
struct Projection { U kind,site,index,extra; };
enum Flag : U {
    Implicit=1, Reborrow=2, Captured=4, Write=8, Moved=16, Copied=32, Binding=64,
    Guard=128, EndScope=256, StartScope=512, Variant=1024, Tracked=2048
};

struct Event {
    U pc;
    Instruction x;
    U stored,low,high;
    U kind,base,guard,test,count;
    Projection chain[8];
    U parent,block,binding,source,flags,arm,pattern;

    MIR_HD void append(Step step,U site,U id,U extra=0) {
        if (count<8) chain[count]={step,site,id,extra};
        ++count;
    }

    MIR_HD void context(Image q) {
        parent=q.node(x.site).parent;
        guard=test=block=binding=source=arm=pattern=base=None;
        U child=None;
        for (U site=x.site; q.node(site).local; site=q.node(site).parent) {
            if (block==None && q.kind(site,"Block")) block=site;
            if (q.kind(site,"Arm")) {
                if (arm==None) { arm=site; pattern=q.child(site,0); }
                if (guard==None && q.args(site).count==3 &&
                    (child==q.child(site,1) || (site==x.site && x.op==Branch))) {
                    guard=site;
                    test=q.child(site,1);
                    flags|=Guard;
                }
            }
            if (site!=x.site && q.op(site,"Closure")) break;
            child=site;
        }
    }

    // Follow the place inward, recording projections in reverse. For each
    // use, consume only adjustments that precede that use. In particular
    // an autoref borrowing its own site must never follow itself.
    MIR_HD static U operand(Work w,U site) {
        U entry=begin(site);
        auto &first=w.m.code[entry];
        if (first.op==Input || first.op==PatternPlace || first.op==Declare) return entry;
        U pos=middle(site), adjustments=begin(w.m.nodes+w.q.l.bodies);
        for (U i=0;i<infer::SiteAdjustments;++i) {
            U next=w.m.code[pos].next;
            if (next<adjustments || w.m.code[next].site!=site) break;
            pos=next;
        }
        return pos;
    }
    MIR_HD static U previous(Work w,U pos,const Instruction &y) {
        if (y.a!=y.site) return operand(w,y.a);
        return pos>begin(w.m.nodes+w.q.l.bodies) && w.m.code[pos-1].site==y.site
            ? pos-1 : middle(y.site);
    }

    MIR_HD bool trace(Work w,U at) {
        for (U depth=0;depth<32;++depth) {
            auto &y=w.m.code[at];
            if (y.body!=x.body) return false;
            switch (y.op) {
            case Place: case Copy: case Move: case Declare:
                kind=LocalBase;
                base=y.op==Declare ? y.site : y.a;
                break;
            case Input:
                kind=ArgumentBase; base=y.site;
                break;
            case Upvar:
                kind=CaptureBase; base=y.a; flags|=Captured;
                if (y.extra==Shared || y.extra==Mutable) append(DerefStep,y.site,1);
                append(CaptureStep,y.site,y.b,y.body);
                break;
            case PatternPlace: {
                auto &testOp=w.m.code[middle(y.site)];
                if (testOp.op==TestVariant) append(VariantStep,y.site,testOp.def,testOp.crate);
                if (y.extra>8) return false;
                for (U i=0;i<y.extra;++i) append(DerefStep,y.site,1);
                if (y.b!=None) append(MemberStep,y.site,y.b);
                at=operand(w,y.a);
                continue;
            }
            case Field:
                append(MemberStep,y.site,y.b);
                at=operand(w,y.a);
                continue;
            case Deref:
                append(DerefStep,y.site,y.a==y.site);
                at=previous(w,at,y);
                continue;
            case Borrow:
                // Index receiver autoderef/autoref targets the indexed base.
                // A reference value used directly is a temporary in its own right.
                if (count && count<=8 && chain[count-1].kind==IndexStep && y.a==y.site) {
                    at=previous(w,at,y);
                    continue;
                }
                kind=TemporaryBase; base=y.site;
                break;
            case Call:
                if (y.flags==IndexResult) {
                    append(IndexStep,y.site,y.b);
                    at=operand(w,y.a);
                    continue;
                }
                [[fallthrough]];
            default:
                kind=TemporaryBase; base=y.site;
                break;
            }
            if (count>8) return false;
            for (U i=0;i<count/2;++i) {
                auto value=chain[i];
                chain[i]=chain[count-1-i];
                chain[count-1-i]=value;
            }
            return true;
        }
        return false;
    }

    MIR_HD bool build(Work w,U pos) {
        pc=pos;
        x=w.m.code[pos];
        context(w.q);
        U mode=x.op==Field || x.op==Upvar || x.op==Deref ? x.flags : x.op;
        if (mode==Copy) flags|=Copied;
        if (mode==Move) flags|=Moved;
        U at=pos;
        switch (x.op) {
        case ScopeEnd: flags|=EndScope; return true;
        case Input: case Declare: flags|=StartScope; break;
        case Bind: binding=x.dst; flags|=Binding|Write|StartScope; at=begin(x.site); break;
        case Assign: case AssignOp: flags|=Write; at=operand(w,x.a); break;
        case TestVariant: flags|=Variant; [[fallthrough]];
        case TestLiteral: case TestRange: at=begin(x.site); break;
        case Borrow:
            if (x.a==x.site) flags|=Implicit;
            at=previous(w,pc,x);
            break;
        case Branch:
            if (!w.q.kind(x.site,"Arm")) return true;
            at=operand(w,w.q.child(parent,0));
            break;
        case Place: case Copy: case Move: case Field: case Upvar:
        case Deref: case PatternPlace: break;
        case Jump: case Resume: case Unreachable: return true;
        case Return: case Join: case Cast: case Unary: case Coerce:
            if (!x.a) return true;
            at=previous(w,pc,x);
            break;
        default: break;
        }
        source=w.m.code[at].site;
        if (!trace(w,at)) return false;
        if (binding==None && (kind==LocalBase || kind==CaptureBase)) binding=base;
        if (x.op==Borrow)
            for (U i=0;i<count;++i) if (chain[i].kind==DerefStep) flags|=Reborrow;
        return true;
    }
};
static_assert(sizeof(Event)==64*4 && sizeof(OwnerRow)==16*4 && sizeof(Loan)==16*4);

struct Trace {
    Index index;
    OwnerRow owners[MaxBodies];
    Event events[Capacity];
    Loan loans[MaxBodies*PerBody];
};
struct Reply { Output output; Trace trace; };
} // namespace places
