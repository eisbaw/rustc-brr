#pragma once
#include "../iterator-batch/requests.cuh"

namespace derives {
using namespace token;

// One arena per HIR body. Calls name an ADT and method until assembly,
// so references to nested derives do not impose compilation order.
enum Method : U { Other, Debug, CloneValue, PartialEq, AssertEq, PartialCmp, Ord };
enum Event : U { UnitName, BeginStruct, FieldName, Boolean, Size, EndStruct };
constexpr U MaxWords=2048, MaxCalls=8, MaxPending=2;
struct Target { U pc, adt, method; };
struct Code {
    U method, adt, def, error, site, base, n, calls;
    U pending, unresolved[MaxPending]; // outer tag test and inner field comparison
    Target targets[MaxCalls];
    U words[MaxWords];

    MIR_HD void emit(U word) {
        if (n>=MaxWords) error=96;
        else words[n++]=word;
    }
    MIR_HD void mov(U dst,U src) { emit(0xaa0003e0|(src<<16)|dst); }
    MIR_HD void imm(U dst,U v) { emit(0xd2800000|(v<<5)|dst); }
    MIR_HD void load(U dst,U baseReg,U slot) { emit(0xf9400000|(slot<<10)|(baseReg<<5)|dst); }
    MIR_HD void address(U dst,U baseReg,U slot) { emit(0x91000000|(slot<<13)|(baseReg<<5)|dst); }
    MIR_HD void prologue() {
        emit(0xa9be53f3); // stp x19,x20,[sp,#-32]!
        emit(0xa9017bf5); // stp x21,x30,[sp,#16]
        mov(19,0); mov(20,1); mov(21,2);
    }
    MIR_HD void finish() {
        emit(0xa9417bf5); // ldp x21,x30,[sp,#16]
        emit(0xa8c253f3); // ldp x19,x20,[sp],#32
        emit(0xd65f03c0);
    }
    MIR_HD void invoke(U type, U op, bool tail=false) {
        if (calls>=MaxCalls) { error=96; return; }
        targets[calls++]={n,type,op};
        emit(tail ? 0x14000000 : 0x94000000);
    }

    // Track forward branches at emission. Scanning the resulting words
    // would misclassify inline string data as potential instructions.
    MIR_HD U branch(U cond) {
        if (pending==MaxPending || n>=MaxWords) { error=96; return None; }
        unresolved[pending++]=n;
        emit(0x54000000|cond);
        return n-1;
    }
    MIR_HD void bind(U at) {
        if (!pending || unresolved[pending-1]!=at || at>=n ||
            (words[at]&0xfffffff0)!=0x54000000) { error=90; return; }
        words[at]|=(n-at)<<5;
        --pending;
    }
    MIR_HD U unlessTag(U tag) {
        load(9,19,0);
        emit(0xf100013f|(tag<<10)); // cmp x9,#tag
        return branch(Different);
    }
    MIR_HD void clone() {
        // Private input rows are canonicalized, including inactive slots.
        for (U j=0;j<6;++j) {
            load(9,0,j);
            emit(0xf9000029|(j<<10));
        }
        emit(0xd65f03c0);
    }
    MIR_HD void compare(U slot,U nested=0) {
        bool eq=method==PartialEq;
        if (nested) {
            address(0,19,slot); address(1,20,slot);
            invoke(nested,method);
            emit(0xf100001f|(U(eq)<<10)); // cmp x0,#success
        } else {
            load(9,19,slot); load(10,20,slot);
            emit(0xeb0a013f); // cmp x9,x10
        }
        U skip=branch(Equal);
        if (!nested) {
            if (eq) imm(0,0);
            else {
                emit(0x9a9f97e0); // cset x0,hi
                emit(0x9a9f27e1); // cset x1,lo
                emit(0xcb010000); // sub x0,x0,x1
            }
        }
        finish();
        bind(skip);
    }

    // The formatting sink only builds generic debug structures. Every
    // variant, field name, address and value is selected by native code.
    MIR_HD void event(U kind,const char *name=nullptr,U slot=0) {
        mov(0,20);
        imm(1,kind);
        U len=0;
        if (name) {
            while (name[len]) ++len;
            if (!len || len>255) { error=95; return; }
            emit(0x10000042); // adr x2,.+8
            emit(0x14000000|(1+(len+3)/4));
            for (U j=0;j<len;j+=4) {
                U word=0;
                for (U k=0;k<4 && j+k<len;++k) word|=U((unsigned char)name[j+k])<<(8*k);
                emit(word);
            }
        } else imm(2,0);
        imm(3,len);
        if (slot) load(4,19,slot);
        else imm(4,0);
        emit(0xd63f02a0); // blr x21
    }
    MIR_HD void nestedDebug(U slot,U type) {
        address(0,19,slot); mov(1,20); mov(2,21);
        invoke(type,Debug);
    }
};
} // namespace derives
