#pragma once
#include "lower.cuh"

namespace aggregate {

// x0..x1 scalar/pair arguments and results, x8 indirect aggregate result.
// Every SSA value gets 16 bytes at sp + 16*k. Save LR at sp across local
// calls. The aggregate itself is a logical tuple until its final store.
constexpr U AdvanceWords = 26;
HD U width(Operation op) {
    switch (op) {
    case EndLoan:
    case ExitScope:
    case Aggregate:
        return 0;
    case Advance:
        return AdvanceWords;
    case Local:
        return 6;
    case OrElse:
        return 6;
    case Return:
        return 8;
    default:
        return 5;
    }
}
HD void size_body(Function &f, const U *errors) {
    U words = 1;
    for (U k = 1; k <= f.count; ++k) {
        if (errors[k]) {
            f.error = errors[k];
            f.at = f.ops[k].node;
            return;
        }
        f.offsets[k] = words;
        words += width(f.ops[k].code);
    }
    f.words = words;
}
HD void link(Query q, Function *functions, Output &out) {
    U cursor = sizeof(Elf);
    for (U i = 0; i < q.count(); ++i) {
        auto &f = functions[i];
        if (f.error)
            ++out.bad;
        out.pieces[i].text = cursor;
        cursor += 4 * f.words;
    }
    if (out.bad)
        return;
    auto &elf = out.elf;
    U sym = (cursor + 7) & ~7u;
    U str = sym + (1 + q.count()) * sizeof(Elf64_Sym);
    for (U j = cursor; j < str; ++j)
        elf.bytes()[j] = 0;
    cursor = str + section_names(elf, str);
    for (U i = 0; i < q.count(); ++i) {
        auto name = q.node(q.body(i).decl).name;
        for (U j = 0; j < i; ++j) {
            if (name == q.node(q.body(j).decl).name) {
                functions[i].at = q.body(i).decl;
                functions[i].error = 592;
                ++out.bad;
                return;
            }
        }
        auto &s = reinterpret_cast<Elf64_Sym *>(elf.bytes() + sym)[1 + i];
        s.st_name = cursor - str;
        s.st_info = ELF64_ST_INFO(STB_GLOBAL, STT_FUNC);
        s.st_shndx = Text;
        s.st_value = out.pieces[i].text - sizeof(Elf);
        s.st_size = 4 * functions[i].words;
        const char prefix[] = "agg_";
        for (U k = 0; k < sizeof(prefix) - 1; ++k)
            elf.bytes()[cursor++] = prefix[k];
        const char *p = q.text(name);
        do {
            elf.bytes()[cursor++] = *p;
        } while (*p++);
    }
    finish_elf(out, sym, sym, str, cursor);
}

// UTF-8 scalar iteration on a valid Rust str. Consume at most n+1 scalars,
// leaving ptr at end on exhaustion. Never form n+1 (n can be usize::MAX).
HD void advance(U *p, U from, U skip, U result) {
    p[0] = load(9, from);
    p[1] = skip ? load(10, skip) : 0xd280000a; // mov x10, #0
    constexpr U loop[] = {
        0xa940312b, // ldp x11, x12, [x9]
        0x52a0022d, // next: mov w13, #0x110000  (None)
        0xeb0c017f, // cmp x11, x12
        0x54000260, // b.eq done
        0x3840156d, // ldrb w13, [x11], #1
        0x363801cd, // tbz w13, #7, check
        0x5280002e, // mov w14, #1
        0x3628008d, // tbz w13, #5, init
        0x5280004e, // mov w14, #2
        0x3620004d, // tbz w13, #4, init
        0x5280006e, // mov w14, #3
        0x528007ef, // init: mov w15, #63
        0x1ace25ef, // lsrv w15, w15, w14
        0x0a0f01ad, // and w13, w13, w15
        0x3840156f, // loop: ldrb w15, [x11], #1
        0x120015ef, // and w15, w15, #63
        0x2a0d19ed, // orr w13, w15, w13, lsl #6
        0x710005ce, // subs w14, w14, #1
        0x54ffff81, // b.ne loop
        0xb400006a, // check: cbz x10, done
        0xd100054a, // sub x10, x10, #1
        0x17ffffec, // b next
        0xf900012b, // done: str x11, [x9]
    };
    static_assert(sizeof(loop) / sizeof(U) + 3 == AdvanceWords);
    for (U i = 0; i < AdvanceWords - 3; ++i)
        p[i + 2] = loop[i];
    p[AdvanceWords - 1] = save(13, result);
}

HD void select(const Function &f, U j, U k, Output &out) {
    if (!out.size || k > f.count)
        return;
    U start = out.pieces[j].text;
    U *p = reinterpret_cast<U *>(out.elf.bytes() + start);
    U frame = (1 + f.count) * 16;
    if (!k) {
        *p = 0xd10003ff | (frame << 10);
        return;
    }
    auto v = f.ops[k];
    U a = v.a * 2, b = v.b * 2, dst = k * 2;
    U pc = f.offsets[k];
    p += pc;
    for (U m = 0; m < width(v.code); ++m)
        p[m] = 0xd503201f;
    switch (v.code) {
    case Input:
        if (v.type == Bool)
            p[0] = 0x12000000 | (v.a << 5) | v.a; // and wa,wa,#1
        p[1] = save(v.a, dst);
        if (v.type == Str)
            p[2] = save(1, dst + 1);
        break;
    case Project:
        p[0] = load(9, a);
        p[1] = v.b ? 0x91002129 : 0xf9400129; // add x9,x9,#8 or ldr x9,[x9]
        p[2] = save(9, dst);
        break;
    case Borrow:
    case BorrowMut:
        if (f.ops[v.a].type == Chars && f.ops[v.a].code != Project)
            p[0] = 0x910003e9 | (a << 13); // temporary iterator at sp + 8*a
        else
            p[0] = load(9, a);
        p[1] = save(9, dst);
        if (v.type == Str) {
            p[2] = load(10, a + 1);
            p[3] = save(10, dst + 1);
        }
        break;
    case Local: {
        U delta = (out.pieces[v.b].text - start) / 4 - (pc + 2);
        p[0] = save(30, 0);
        p[1] = load(0, a);
        p[2] = 0x94000000 | (delta & 0x03ffffff); // bl .text relative
        p[3] = load(30, 0);
        p[4] = save(0, dst);
        if (v.type == Chars)
            p[5] = save(1, dst + 1);
        break;
    }
    case Literal:
        p[0] = 0xd2800009 | ((v.a & 65535) << 5);
        p[1] = 0xf2a00009 | ((v.a >> 16) << 5);
        p[2] = save(9, dst);
        break;
    case Subtract:
        p[0] = load(9, a);
        p[1] = load(10, b);
        p[2] = 0xcb0a0129;
        p[3] = save(9, dst);
        break;
    case Length:
    case EmptyStr:
        p[0] = load(9, a + 1);
        if (v.code == EmptyStr) {
            p[1] = 0xf100013f;
            p[2] = 0x1a9f17e9;
        }
        p[3] = save(9, dst);
        break;
    case IterFromStr:
        p[0] = load(10, a);
        p[1] = load(11, a + 1);
        p[2] = 0x8b0a016b; // end = ptr + bytes
        p[3] = save(10, dst);
        p[4] = save(11, dst + 1);
        break;
    case View:
    case DuplicateIter:
        p[0] = load(9, a);
        p[1] = 0xa9402d2a; // ldp x10, x11, [x9]
        if (v.code == View)
            p[2] = 0xcb0a016b;
        p[3] = save(10, dst);
        p[4] = save(11, dst + 1);
        break;
    case Advance:
        advance(p, a, b, dst);
        break;
    case OrElse:
        p[0] = load(9, a);
        p[1] = load(10, b);
        p[2] = 0x52a0022b;
        p[3] = 0x6b0b013f;
        p[4] = 0x1a890149;
        p[5] = save(9, dst);
        break;
    case Payload:
        p[0] = load(9, a);
        p[1] = save(9, dst);
        break;
    case BranchFalse:
        p[0] = load(9, a);
        p[1] = 0x34000009 | ((f.offsets[v.b] - pc - 1) << 5);
        break;
    case BranchNone:
        p[0] = load(9, a);
        p[1] = 0x52a0022b;
        p[2] = 0x6b0b013f;
        p[3] = 0x54000001 | ((f.offsets[v.b] - pc - 3) << 5);
        break;
    case Return:
        if (f.ops[v.a].type == Record) {
            auto record = f.ops[v.a];
            p[0] = load(9, 2 * record.a);
            p[1] = load(10, 2 * record.b);
            p[2] = load(11, 2 * record.b + 1);
            p[3] = 0xf9000109; // str x9, [x8]
            p[4] = 0xa900ad0a; // stp x10, x11, [x8, #8]
        } else {
            p[0] = load(0, a);
            if (f.ops[v.a].type == Chars || f.ops[v.a].type == Str)
                p[1] = load(1, a + 1);
        }
        p[6] = 0x910003ff | (frame << 10);
        p[7] = 0xd65f03c0;
        break;
    default:
        break;
    }
}
} // namespace aggregate
