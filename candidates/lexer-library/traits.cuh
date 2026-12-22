#pragma once
#include "abi.cuh"

namespace lexer_library {
namespace abi {
enum Shape : U { UnitEnum, LiteralEnum, TokenEnum };

// Rust values cross the public boundary in their pinned layouts. Keep
// private derives on their existing six-word canonical rows, including
// zeroed inactive slots. Only load active fields from the caller.
template<class Export> struct Traits : Rust<Export> {
    using Rust<Export>::out;
    using Rust<Export>::enter;
    using Rust<Export>::leave;

    MIR_HD void emit(U word) { out.emit(word); }
    MIR_HD U hole() { U pc=out.here(); emit(0); return pc; }
    MIR_HD void bind(U at,U cond=14) {
        U delta=out.here()-at;
        out.patch(at,cond==14 ? 0x14000000|delta : 0x54000000|(delta<<5)|cond);
    }
    MIR_HD void adr(U pc,U rd,U target) {
        out.patch(pc,0x10000000|(((target-pc)&0x7ffff)<<5)|rd);
    }
    MIR_HD void address(U reg,U offset) { emit(0x910003e0|(offset<<10)|reg); }
    MIR_HD void save(U reg,U offset) { emit(0xf90003e0|((offset/8)<<10)|reg); }
    MIR_HD void load(U reg,U offset) { emit(0xf94003e0|((offset/8)<<10)|reg); }
    MIR_HD void putByte(U src,U at,U offset) {
        emit(0x3940000a|(at<<10)|(src<<5)); // ldrb w10,[src,#at]
        save(10,offset);
    }
    MIR_HD void literal(U src,U offset) {
        save(9,offset);
        emit(0xf100153f); // cmp x9,#5
        U raw=hole();
        putByte(src,1,offset+8);
        emit(0xf100053f); // cmp x9,#1
        U shortForm=hole();
        putByte(src,2,offset+16);
        U done=hole();
        bind(raw,Higher);
        emit(0xf940040a|(src<<5)); // ldr x10,[src,#8]
        save(10,offset+8);
        putByte(src,1,offset+16);
        putByte(src,2,offset+24);
        bind(shortForm,Higher);
        bind(done);
    }
    MIR_HD void decode(Shape shape,U src,U offset) {
        for (U j=0; j<48; j+=16)
            emit(0xa9007fff|(((offset+j)/8)<<15)); // stp xzr,xzr,[sp,#offset+j]
        emit(0x39400009|(src<<5)); // ldrb w9,[src]
        if (shape==UnitEnum) { save(9,offset); return; }
        if (shape==LiteralEnum) { literal(src,offset); return; }
        emit(0xf1001d3f); // cmp x9,#7
        U nested=hole();
        emit(0xd1002129); // sub x9,x9,#8
        save(9,offset);
        emit(0xf100053f); // cmp x9,#1 (BlockComment)
        U flag=hole();
        emit(0xf100193f); // cmp x9,#6 (Lifetime)
        U plain=hole();
        bind(flag,Equal);
        putByte(src,1,offset+8);
        U done=hole();
        bind(nested,AtMost);
        emit(0xd28000aa); // mov x10,#5 (Literal)
        save(10,offset);
        emit(0xf940080a|(src<<5)); // ldr x10,[src,#16]
        save(10,offset+40);
        literal(src,offset+8);
        bind(plain,Different);
        bind(done);
    }
    MIR_HD void compare(U def,Shape shape) {
        U start=enter(112);
        decode(shape,0,16);
        decode(shape,1,64);
        address(0,16); address(1,64);
        // Ord and Some(Ord) both use the same signed i8 for these enums.
        out.call(def);
        leave(start,112);
    }
    MIR_HD void clone(U def,Shape shape) {
        U start=enter(128);
        if (shape!=UnitEnum) save(8,112);
        decode(shape,0,16);
        address(0,16); address(1,64);
        out.call(def);
        if (shape==UnitEnum) load(0,64);
        else {
            load(8,112);
            U payload=shape==LiteralEnum ? 64 : 72;
            load(9,payload); load(10,payload+8);
            load(11,payload+16); load(12,payload+24);
            emit(0xf100153f); // cmp x9,#5
            emit(0x9a8a816d); // csel x13,x11,x10,hi
            emit(0x9a8b818e); // csel x14,x12,x11,hi
            emit(0xf900050a); // str x10,[x8,#8]
            if (shape==TokenEnum) {
                load(15,64); load(16,104);
                emit(0xf9000910); // str x16,[x8,#16]
                emit(0x910021f0); // add x16,x15,#8
                emit(0xf10015ff); // cmp x15,#5
                emit(0x9a900129); // csel x9,x9,x16,eq
                load(10,72);
                emit(0x9a8a01ad); // csel x13,x13,x10,eq
            }
            emit(0x39000109); // strb w9,[x8]
            emit(0x3900050d); // strb w13,[x8,#1]
            emit(0x3900090e); // strb w14,[x8,#2]
        }
        leave(start,128);
    }

    // Private fmt emits a bounded, nested event stream. Capture it before
    // invoking any user formatter so all potentially unwinding calls occur
    // in the public frames. Each record is (event, name, length or value).
    // The largest shape is Literal(RawStr{...}, suffix_start), 13 events.
    MIR_HD void collect() {
        emit(0xa9401805); // ldp x5,x6,[x0] (cursor,limit)
        emit(0xeb0600bf); // cmp x5,x6
        emit(0x54000043); // b.lo +8
        emit(0xd4200000); // violated event bound
        emit(0xf100083f); // cmp x1,#2 (FieldName)
        emit(0x9a849063); // csel x3,x3,x4,ls
        emit(0xa90008a1); // stp x1,x2,[x5]
        emit(0xf90008a3); // str x3,[x5,#16]
        emit(0x910060a5); // add x5,x5,#24
        emit(0xf9000005); // str x5,[x0]
        emit(0xd65f03c0);
    }

    // A borrowed cursor acts as a Debug value for a single field. The
    // builder supplies the nested Formatter, including pretty indentation.
    // The cursor is advanced by the reentrant call through this stack vtable.
    MIR_HD void render() {
        U start=enter(96);
        save(0,16); save(1,24);
        emit(0xa9402809); // ldp x9,x10,[x0]
        emit(0xeb0a013f); // cmp x9,x10
        U empty=hole();
        emit(0x9100612c); // add x12,x9,#24
        emit(0xf900000c); // str x12,[x0]
        emit(0xf940012b); // ldr x11,[x9]
        emit(0xf1000d7f); // cmp x11,#3 (Boolean)
        U primitive=hole();
        emit(0xa9408921); // ldp x1,x2,[x9,#8]
        load(0,24);
        emit(0xf100017f); // cmp x11,#0 (UnitName)
        U begin=hole();
        out.external("_RNvMsb_NtCs4dYwcDe891n_4core3fmtNtB5_9Formatter9write_str");
        U unitDone=hole();

        bind(begin,Different);
        address(8,32); // indirect return of DebugStruct
        out.external("_RNvMsb_NtCs4dYwcDe891n_4core3fmtNtB5_9Formatter12debug_struct");
        save(31,48); // no destructor
        emit(0xd2800209); save(9,56); // size 16
        emit(0xd2800109); save(9,64); // alignment 8
        U code=hole(); adr(code,9,start); save(9,72);
        U loop=out.here();
        load(3,16);
        emit(0xa9402869); // ldp x9,x10,[x3]
        emit(0xeb0a013f); // cmp x9,x10
        U truncated=hole();
        emit(0x9100612c); // add x12,x9,#24
        emit(0xf900006c); // str x12,[x3]
        emit(0xf940012b); // ldr x11,[x9]
        emit(0xf100157f); // cmp x11,#5 (EndStruct)
        U end=hole();
        emit(0xf100097f); // cmp x11,#2 (FieldName)
        U malformed=hole();
        save(12,80);
        address(0,32);
        emit(0xa9408921); // ldp x1,x2,[x9,#8]
        address(4,48);
        out.external("_RNvMs2_NtNtCs4dYwcDe891n_4core3fmt8buildersNtB5_11DebugStruct5field");
        // On an earlier error the builder can skip calling Debug::fmt.
        // Never advance to the next name unless a value was consumed.
        load(9,16); load(10,80);
        emit(0xf9400129); // ldr x9,[x9]
        emit(0xeb0a013f); // cmp x9,x10
        emit(0x54000001|(((loop-out.here())&0x7ffff)<<5)); // b.ne loop
        bind(end,Equal);
        address(0,32);
        out.external("_RNvMs2_NtNtCs4dYwcDe891n_4core3fmt8buildersNtB5_11DebugStruct6finish");
        U structDone=hole();

        bind(primitive,2); // b.hs (flags from event comparison)
        load(1,24);
        emit(0x91004120); // add x0,x9,#16
        U number=hole();
        out.external("_RNvXsh_NtCs4dYwcDe891n_4core3fmtbNtB5_7Display3fmt");
        U boolDone=hole();
        bind(number,Different);
        // usize Debug dispatches to Display, LowerHex or UpperHex using
        // the pinned FormattingOptions debug flags at Formatter + 16.
        emit(0xb940102a); // ldr w10,[x1,#16]
        U lower=hole(), upper=hole();
        out.external("_RNvXsi_NtNtNtCs4dYwcDe891n_4core3fmt3num3impjNtB9_7Display3fmt");
        U decimalDone=hole();
        out.patch(lower,0x37c8000a|((out.here()-lower)<<5)); // tbnz w10,#25
        out.external("_RNvXs6_NtNtCs4dYwcDe891n_4core3fmt3numjNtB7_8LowerHex3fmt");
        U lowerDone=hole();
        out.patch(upper,0x37d0000a|((out.here()-upper)<<5)); // tbnz w10,#26
        out.external("_RNvXs8_NtNtCs4dYwcDe891n_4core3fmt3numjNtB7_8UpperHex3fmt");
        U upperDone=hole();
        bind(empty,2); bind(truncated,2); bind(malformed,Different);
        emit(0x52800020); // mov w0,#1 (fmt::Error)
        bind(unitDone); bind(structDone); bind(boolDone);
        bind(decimalDone); bind(lowerDone); bind(upperDone);
        leave(start,96);
    }

    MIR_HD void debug(U def,Shape shape) {
        U bytes=shape==UnitEnum ? 128 : 480;
        U start=enter(bytes);
        save(1,32);
        decode(shape,0,48);
        address(9,96); save(9,16);
        address(9,bytes); save(9,24);
        address(0,48); address(1,16);
        U sink=hole();
        out.call(def);
        load(0,32); // borrowed formatter
        U draw=0;
        if (shape==UnitEnum) {
            load(1,104); load(2,112);
            out.external("_RNvMsb_NtCs4dYwcDe891n_4core3fmtNtB5_9Formatter9write_str");
        } else {
            emit(0xaa0003e1); // mov x1,x0
            load(9,16); save(9,24); // end of initialized records
            address(9,96); save(9,16);
            address(0,16);
            draw=hole();
        }
        leave(start,bytes);
        adr(sink,2,out.here());
        collect();
        if (shape!=UnitEnum) {
            out.patch(draw,0x94000000|(out.here()-draw));
            render();
        }
    }

    MIR_HD bool method(U def) {
        switch (def) {
        case 129: case 144: case 288: debug(def,UnitEnum); break;
        case 226: debug(def,TokenEnum); break;
        case 264: debug(def,LiteralEnum); break;
        case 147: case 285: clone(def,UnitEnum); break;
        case 223: clone(def,TokenEnum); break;
        case 261: clone(def,LiteralEnum); break;
        case 132: case 291: case 294: case 296: compare(def,UnitEnum); break;
        case 229: case 233: case 235: compare(def,TokenEnum); break;
        case 267: case 271: case 273: compare(def,LiteralEnum); break;
        case 231: case 269: emit(0xd65f03c0); break; // Eq evidence only
        default: return false;
        }
        return true;
    }
};
} // namespace abi

template<class Export> MIR_HD bool derived(Export &out,U def) {
    return abi::Traits<Export>{{out}}.method(def);
}
} // namespace lexer_library
