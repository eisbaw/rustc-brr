#pragma once
#include "analysis.cuh"
#include <elf.h>

// A frame has one 8-byte stack location per typed instruction.
// Six words cover the longest operation (external call with LR save/restore).
// This makes each branch offset and output range independently computable.
constexpr U Words = 6, Text = 1, Symbols = 2, Strings = 3, Relocs = 4;
// One layout lane can own one body and one import. All consumers of the
// bounded tables share this limit, including the host reader and planner.
constexpr U ObjectCapacity = 256;
struct Piece {
    U text;
};
struct Elf {
    Elf64_Ehdr header;
    Elf64_Shdr sections[5];
    HD char *bytes() { return reinterpret_cast<char *>(this); }
};
struct Output {
    U size, bad;
    Piece pieces[ObjectCapacity];
    Elf elf;
};

HD bool native(Image q, U j) {
    auto b = q.body(j);
    if (!q.eq(b.kind, "Fn") && !q.eq(b.kind, "AssocFn"))
        return false;
    auto s = q.syntax(b.decl);
    if (!Typed || !s.low)
        return !s.low;
    if (s.low > s.count)
        return false;
    // Lifetime parameters do not require a separate machine instantiation.
    for (U i = s.count - s.low; i < s.count; ++i) {
        U param = q.edges(b.decl)[i];
        if (!q.op(param, "Elided") && !q.op(param, "Lifetime"))
            return false;
    }
    return true;
}

HD void apply_conflict(Result &f, const U *conflicts) {
    U conflict = 0;
    for (U k = 1; k <= f.count; ++k) {
        U code = conflicts[k];
        if (code && (!conflict || code < conflict))
            conflict = code;
    }
    if (conflict) {
        f.error = conflict % 256;
        f.at = f.mir[conflict / 256].node;
    }
}

HD U section_names(Elf &elf, U str) {
    const char names[] = "\0.text\0.symtab\0.strtab\0.rela.text";
    for (U i = 0; i < sizeof(names); ++i)
        elf.bytes()[str + i] = names[i];
    return sizeof(names);
}

HD void finish_elf(Output &out, U rela, U sym, U str, U cursor) {
    auto &elf = out.elf;
    auto &h = elf.header;
    h.e_ident[0] = 127;
    h.e_ident[1] = 'E';
    h.e_ident[2] = 'L';
    h.e_ident[3] = 'F';
    h.e_ident[EI_CLASS] = ELFCLASS64;
    h.e_ident[EI_DATA] = ELFDATA2LSB;
    h.e_ident[EI_VERSION] = h.e_version = EV_CURRENT;
    h.e_type = ET_REL;
    h.e_machine = EM_AARCH64;
    h.e_ehsize = h.e_shoff = sizeof(h);
    h.e_shentsize = sizeof(Elf64_Shdr);
    h.e_shnum = 5;
    h.e_shstrndx = Strings;
    elf.sections[Text] = {
        1, SHT_PROGBITS, SHF_ALLOC | SHF_EXECINSTR, 0, sizeof(Elf), rela - sizeof(Elf), 0, 0, 4, 0};
    elf.sections[Symbols] = {7, SHT_SYMTAB, 0, 0, sym, str - sym, Strings, 1, 8, sizeof(Elf64_Sym)};
    elf.sections[Strings] = {15, SHT_STRTAB, 0, 0, str, cursor - str, 0, 0, 1, 0};
    elf.sections[Relocs] = {23,         SHT_RELA, SHF_INFO_LINK, 0, rela,
                            sym - rela, Symbols,  Text,          8, sizeof(Elf64_Rela)};
    out.size = cursor;
}

HD void plan(Image q, Result *r, const U *conflicts, Output &out) {
    U cursor = sizeof(Elf), count = 0;
    U linked[ObjectCapacity]{}, imported = 0, relocs = 0;
    for (U j = 0; j < q.count(); ++j) {
        auto &f = r[j];
        apply_conflict(f, conflicts + j * MaxOps);
        if (f.error)
            ++out.bad;
        if (!native(q, j))
            continue;
        for (U k = 1; k <= f.count; ++k) {
            auto op = f.mir[k];
            if (op.op == Invoke) {
                if (!linked[op.b])
                    linked[op.b] = ++imported;
                ++relocs;
            }
            if (op.op == Drop || op.type == Param) {
                f.error = Type;
                f.at = op.node;
                ++out.bad;
                break;
            }
        }
        out.pieces[j].text = cursor;
        cursor += 4 * (1 + Words * f.count);
        ++count;
    }
    if (out.bad || !count)
        return;
    auto &elf = out.elf;
    U rela = (cursor + 7) & ~7u;
    U sym = rela + relocs * sizeof(Elf64_Rela);
    U str = sym + (count + imported + 1) * sizeof(Elf64_Sym);
    for (U i = cursor; i < str; ++i)
        elf.bytes()[i] = 0;
    cursor = str + section_names(elf, str);
    for (U j = 0; j < q.p[10]; ++j) {
        if (!linked[j])
            continue;
        linked[j] += count;
        auto &s = reinterpret_cast<Elf64_Sym *>(elf.bytes() + sym)[linked[j]];
        s.st_name = cursor - str;
        s.st_info = ELF64_ST_INFO(STB_GLOBAL, STT_FUNC);
        const char *name = q.text(q.imports()[j].symbol);
        do {
            elf.bytes()[cursor++] = *name;
        } while (*name++);
    }
    count = 0;
    U rel = 0;
    for (U j = 0; j < q.count(); ++j) {
        if (!native(q, j))
            continue;
        auto name = q.node(q.body(j).decl).name;
        for (U k = 0; k < j; ++k)
            if (native(q, k) && q.node(q.body(k).decl).name == name) {
                r[j].error = Duplicate;
                r[j].at = q.body(j).decl;
                ++out.bad;
                return;
            }
        auto &s = reinterpret_cast<Elf64_Sym *>(elf.bytes() + sym)[++count];
        s.st_name = cursor - str;
        s.st_info = ELF64_ST_INFO(STB_GLOBAL, STT_FUNC);
        s.st_shndx = Text;
        s.st_value = out.pieces[j].text - sizeof(Elf);
        s.st_size = 4 * (1 + Words * r[j].count);
        for (U k = 1; k <= r[j].count; ++k) {
            auto x = r[j].mir[k];
            if (x.op != Invoke)
                continue;
            auto &fixup = reinterpret_cast<Elf64_Rela *>(elf.bytes() + rela)[rel++];
            fixup.r_offset = s.st_value + 4 * (1 + (k - 1) * Words + 2);
            fixup.r_info = ELF64_R_INFO(uint64_t(linked[x.b]), R_AARCH64_CALL26);
        }
        const char *p = q.text(name);
        do {
            elf.bytes()[cursor++] = *p;
        } while (*p++);
    }
    finish_elf(out, rela, sym, str, cursor);
}

HD U load(U reg, U slot) {
    return 0xf94003e0 | (slot << 10) | reg;
}
HD U save(U reg, U slot) {
    return 0xf90003e0 | (slot << 10) | reg;
}
HD void select_op(Image q, U j, const Result &f, U k, Output &out) {
    if (!out.size || !native(q, j) || k > f.count)
        return;
    U *p = reinterpret_cast<U *>(out.elf.bytes() + out.pieces[j].text);
    U frame = ((f.count + 2) & ~1u) * 8;
    if (k == 0) {
        *p = 0xd10003ff | (frame << 10);
        return;
    } // sub sp,sp,frame
    p += 1 + (k - 1) * Words;
    for (U z = 0; z < Words; ++z)
        p[z] = 0xd503201f;
    auto x = f.mir[k];
    U a = x.a, b = x.b;
    switch (x.op) {
    case None:
        break; // inlined closure declaration
    case Arg:
        if (x.type == Bool)
            p[0] = 0x12000000 | (a << 5) | a; // and wa,wa,1
        else if (x.type >= EnumBase)
            p[0] = 0x12001c00 | (a << 5) | a; // and wa,wa,255
        else if (x.type != U64)
            p[0] = 0x2a0003e0 | (a << 16) | a; // mov wa,wa
        p[1] = save(a, k);
        break;
    case Lit:
        p[0] = 0xd2800009 | ((a & 65535) << 5);
        p[1] = 0xf2a00009 | ((a >> 16) << 5);
        p[2] = 0xf2c00009 | ((b & 65535) << 5);
        p[3] = 0xf2e00009 | ((b >> 16) << 5);
        p[4] = save(9, k);
        break;
    case Read:
    case Join:
        p[0] = load(9, a);
        p[1] = save(9, b ? b : k);
        break;
    case Borrow:
        p[0] = 0x910003e9 | (a << 13);
        p[1] = save(9, k);
        break;
    case FieldLoad:
        p[0] = load(9, a);
        p[1] = 0xf9400129 | (b << 10);
        p[2] = save(9, k);
        break;
    case FieldStore:
        p[0] = load(9, a);
        p[1] = load(10, b & 65535);
        p[2] = 0xf900012a | ((b >> 16) << 10);
        break;
    case Load:
        p[0] = load(9, a);
        p[1] = 0xf9400129;
        p[2] = save(9, k);
        break;
    case Store:
        p[0] = load(9, a);
        p[1] = load(10, b);
        p[2] = 0xf900012a;
        break;
    case JumpFalse:
        p[0] = load(9, a);
        p[1] = 0x34000009 | (((b - k) * Words - 1) << 5);
        break;
    case Jump:
        p[0] = 0x14000000 | ((b - k) * Words);
        break;
    case Invoke:
        p[0] = save(30, 0);
        p[1] = load(0, a);
        p[2] = 0x94000000;
        p[3] = load(30, 0);
        if (x.type == Bool)
            p[4] = 0x12000000;
        else if (x.type != U64)
            p[4] = 0x2a0003e0;
        p[5] = save(0, k);
        break;
    case Return:
        p[0] = load(0, a);
        p[1] = 0x910003ff | (frame << 10);
        p[2] = 0xd65f03c0;
        break;
    default:
        p[0] = load(9, a);
        p[1] = load(10, b);
        if (x.op >= Eq) {
            constexpr U inverse[] = {1, 0, 2, 8, 9, 3};
            p[2] = 0xeb0a013f;                              // cmp x9,x10
            p[3] = 0x1a9f07e9 | (inverse[x.op - Eq] << 12); // cset w9
        } else {
            constexpr U ops[] = {0x0b0a0129, 0x4b0a0129, 0x1b0a7d29, 0x4a0a0129, 0x2a0a0129, 0x0a0a0129};
            p[2] = ops[x.op - Add] | (x.type == U64 ? 0x80000000 : 0);
        }
        p[4] = save(9, k);
    }
}
