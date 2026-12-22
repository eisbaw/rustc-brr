#pragma once
#include "../whole-backend/object.hpp"
#include "../whole-memory/select.hpp"
#include "../source-queries/index.hpp"

// SRC6 shares SRC1's frame and body compiler. The only runtime interface
// admitted here is println!("{}", f(std::env::args_os().count() as u64)).
namespace program_native {
constexpr U Magic = 0x36435253;
struct Entry {
    U main_name, target_name, id;
};

// Consume the scoped Rust main as tokens, leaving every original source
// position intact for body diagnostics and crate-wide name resolution.
__global__ void parse_entry(const char *text, source::Token *tokens, U n, Entry *entry,
                            hir::Status *error) {
    source::Cursor c{text, tokens, 0, n};
    c.skip();
    U start = c.pos;
    bool ok = c.eat(source::Fn);
    entry->main_name = c.pos;
    if (!ok || !c.take("main") || !c.eat('(') || !c.eat(')') || !c.eat('{') ||
        !c.take("println") || !c.eat('!') || !c.eat('(') || c.pos + 4 > n ||
        text[c.pos] != '"' || text[c.pos + 1] != '{' || text[c.pos + 2] != '}' ||
        text[c.pos + 3] != '"')
        return source::reject(error, 0, c.pos, source::Syntax);
    c.pos += 4;
    c.skip();
    if (!c.eat(',') || !c.ident())
        return source::reject(error, 0, c.pos, source::Syntax);
    entry->target_name = c.pos;
    c.advance();
    if (!c.eat('(') || !c.take("std") || !c.eat(source::PathSep) || !c.take("env") ||
        !c.eat(source::PathSep) || !c.take("args_os") || !c.eat('(') || !c.eat(')') ||
        !c.eat('.') || !c.take("count") || !c.eat('(') || !c.eat(')') || !c.take("as") ||
        !c.take("u64") || !c.eat(')') || !c.eat(')') || !c.eat(';') || !c.eat('}'))
        return source::reject(error, 0, c.pos, source::Syntax);
    tokens[start] = {source::Blank, c.pos - start};
}

__global__ void resolve_entry(const char *text, const source::Token *tokens, U n,
                              const source::Symbols *symbols, U *tree, Entry *entry,
                              hir::Status *error) {
    if (*error != ~0ull) return;
    source::Cursor c{text, tokens, 0, n};
    U id = symbols->lookup(c, entry->target_name);
    if (symbols->lookup(c, entry->main_name) != source::Missing) {
        source::reject(error, 0, entry->main_name, source::Duplicate);
    } else if (id >= tree[2]) {
        source::reject(error, 0, entry->target_name, source::Unknown);
    } else {
        const auto &f = hir::Tree{tree}.func(id);
        if (f.argc == 1 && f.args[0] == hir::U64 && f.result == hir::U64) {
            entry->id = id;
            return;
        }
        source::reject(error, 0, entry->target_name, hir::Mismatch);
    }
    tree[2] = 0;
}

// Fixed-address, statically linked Linux AArch64. Only the header and code
// are mapped. Symbol values are virtual addresses for independent inspection.
enum : U { Code = 1, Symbols, Strings, Labels, SectionCount };
constexpr U Base = 0x400000, Start = 544, StartupBytes = 128, Bodies = Start + StartupBytes;
constexpr U Sections = sizeof(Elf64_Ehdr) + 2 * sizeof(Elf64_Phdr);
constexpr U LabelOffset = Sections + SectionCount * sizeof(Elf64_Shdr);
static_assert(Bodies + 8 <= sizeof(Object)); // included in the zeroed output prefix

// Linux supplies argc at [sp]. Encode a u64 in reverse into stack scratch,
// then retry interrupted and short writes. Other write errors exit with 1.
__device__ void startup(U *p, U target) {
    p[0] = 0xf94003e0; // ldr x0,[sp]
    p[1] = 0x94000000 | ((target - Start - 4) / 4); // bl selected function
    p[2] = 0xd10083ff; // sub sp,sp,#32
    p[3] = 0x910083e1; // add x1,sp,#32
    p[4] = 0x52800142; // mov w2,#10
    p[5] = 0x381ffc22; // strb w2,[x1,#-1]!
    p[6] = 0x9ac20803; // digits: udiv x3,x0,x2
    p[7] = 0x9b028064; // msub x4,x3,x2,x0
    p[8] = 0x1100c084; // add w4,w4,#48
    p[9] = 0x381ffc24; // strb w4,[x1,#-1]!
    p[10] = 0xaa0303e0; // mov x0,x3
    p[11] = 0xb5ffff60; // cbnz x0,digits
    p[12] = 0x910083e2; // add x2,sp,#32
    p[13] = 0xcb010042; // sub x2,x2,x1
    p[14] = 0xd2800020; // write: mov x0,#1
    p[15] = 0xd2800808; // mov x8,#64
    p[16] = 0xd4000001; // svc #0
    p[17] = 0xb100101f; // cmn x0,#4
    p[18] = 0x54ffff80; // b.eq write
    p[19] = 0xf100001f; // cmp x0,#0
    p[20] = 0x540000cd; // b.le error
    p[21] = 0x8b000021; // add x1,x1,x0
    p[22] = 0xeb000042; // subs x2,x2,x0
    p[23] = 0x54fffee1; // b.ne write
    p[24] = 0xd2800000; // mov x0,#0
    p[25] = 0x14000002; // b exit
    p[26] = 0xd2800020; // error: mov x0,#1
    p[27] = 0xd2800ba8; // exit: mov x8,#93
    p[28] = 0xd4000001; // svc #0
    p[29] = 0xd4200000; // brk #0
}

__global__ void plan_executable(Image x, SectionPiece *pieces, Object *out, size_t capacity,
                                const Entry *entry) {
    if (x.rejected() || out->fragment_overflow) return;
    U count = x.h().items, text = 0, names = 1;
    if (blockDim.x > 1) {
        Span total = parallel_layout(x, pieces);
        text = total.text;
        names += total.names;
    } else {
        for (U id = 0; id < count; ++id) {
            pieces[id].offset = text;
            pieces[id].name = names;
            text += pieces[id].size;
            names += x.item(id).length;
        }
    }
    if (threadIdx.x) return;
    // Keep every possible B/BL displacement representable (signed imm26).
    // The source limits bound the unaligned text sum to 337920 * 192 words.
    if (entry->id >= count || text >= (1u << 27) - Bodies || (text & 3)) return;
    U end = Bodies + text, sym = align_up(end, 8), strings = sym + (count + 1) * sizeof(Elf64_Sym);
    if (strings + names + 8 > capacity) return;
    out->size = strings + names;
    auto &e = out->header;
    auto *base = reinterpret_cast<unsigned char *>(&e);
    e.e_ident[0] = ELFMAG0;
    e.e_ident[1] = ELFMAG1;
    e.e_ident[2] = ELFMAG2;
    e.e_ident[3] = ELFMAG3;
    e.e_ident[EI_CLASS] = ELFCLASS64;
    e.e_ident[EI_DATA] = ELFDATA2LSB;
    e.e_ident[EI_VERSION] = e.e_version = EV_CURRENT;
    e.e_type = ET_EXEC;
    e.e_machine = EM_AARCH64;
    e.e_entry = Base + Start;
    e.e_ehsize = e.e_phoff = sizeof(e);
    e.e_phentsize = sizeof(Elf64_Phdr);
    e.e_phnum = 2;
    e.e_shoff = Sections;
    e.e_shentsize = sizeof(Elf64_Shdr);
    e.e_shnum = SectionCount;
    e.e_shstrndx = Labels;
    auto *ph = reinterpret_cast<Elf64_Phdr *>(base + sizeof(e));
    ph[0] = {PT_LOAD, PF_R | PF_X, 0, Base, Base, end, end, 65536};
    ph[1] = {PT_GNU_STACK, PF_R | PF_W, 0, 0, 0, 0, 0, 16};
    const char labels[] = "\0.text\0.symtab\0.strtab\0.shstrtab";
    static_assert(LabelOffset + sizeof(labels) <= Start);
    for (U i = 0; i < sizeof(labels); ++i) base[LabelOffset + i] = labels[i];
    auto *sh = reinterpret_cast<Elf64_Shdr *>(base + Sections);
    sh[Code] = {1, SHT_PROGBITS, SHF_ALLOC | SHF_EXECINSTR, Base + Start, Start,
                StartupBytes + text, 0, 0, 4, 0};
    sh[Symbols] = {7, SHT_SYMTAB, 0, 0, sym, strings - sym, Strings, 1, 8, sizeof(Elf64_Sym)};
    sh[Strings] = {15, SHT_STRTAB, 0, 0, strings, names, 0, 0, 1, 0};
    sh[Labels] = {23, SHT_STRTAB, 0, 0, LabelOffset, sizeof(labels), 0, 0, 1, 0};
    startup(reinterpret_cast<U *>(base + Start), Bodies + pieces[entry->id].offset);
    // Initialize only the alignment gap and null records. Each function
    // writes all of its own code, symbol and string bytes in the next grid.
    for (U i = end; i < sym + sizeof(Elf64_Sym); ++i) base[i] = 0;
    base[strings] = 0;
}

// One block per function. Each lane owns whole instruction fragments, so
// patching both local branches and inter-function calls needs no barriers.
__global__ void link_executable(Image x, const SectionPiece *pieces, const MemoryFragment *code,
                                Object *out, hir::Status *error) {
    U id = blockIdx.x;
    if (!out->size || id >= x.h().items) return;
    const auto &d = x.item(id);
    const auto &s = pieces[id];
    auto *base = reinterpret_cast<unsigned char *>(&out->header);
    auto *sh = reinterpret_cast<const Elf64_Shdr *>(base + Sections);
    if (d.kind != 1 || !s.size || (s.size & 3))
        return source::reject(error, id, 0, hir::Unsupported);
    U begin = Bodies + s.offset;
    if (!threadIdx.x) {
        auto &sym = reinterpret_cast<Elf64_Sym *>(base + sh[Symbols].sh_offset)[id + 1];
        sym.st_name = s.name;
        sym.st_info = ELF64_ST_INFO(STB_GLOBAL, STT_FUNC);
        sym.st_other = d.visibility;
        sym.st_shndx = Code;
        sym.st_value = Base + begin;
        sym.st_size = s.size;
    }
    for (U j = threadIdx.x; j < d.length; j += blockDim.x)
        base[sh[Strings].sh_offset + s.name + j] =
            reinterpret_cast<const unsigned char *>(x.p + d.name)[j];
    auto *dest = reinterpret_cast<U *>(base + begin);
    const auto *map = x.block_map(d);
    for (U pc = threadIdx.x; pc < d.count; pc += blockDim.x) {
        const auto &f = code[d.first + pc];
        const auto &ins = x.ins(d, pc);
        U branches = ins.op == Branch ? 2 : U(ins.op == Goto || ins.op == Call);
        if ((x.policy & ssa::Loops) && ins.op == Branch &&
            (map[ins.aux] == pc + 1 || map[ins.other] == pc + 1))
            branches = 1;
        if (branches > f.n || f.nr != U(ins.op == Call) || f.offset + f.n > s.size / 4)
            return source::reject(error, id, pc, hir::Unsupported);
        for (U j = 0; j < f.n; ++j) {
            U word = f.words[j];
            if (j >= f.n - branches) {
                if (word >= d.nblocks || map[word] >= d.count)
                    return source::reject(error, id, pc, hir::Unsupported);
                const auto &target = code[d.first + map[word]];
                U at = target.offset + target.entry;
                if (at >= s.size / 4)
                    return source::reject(error, id, pc, hir::Unsupported);
                word = 0x14000000 | ((at - f.offset - j) & 0x03ffffff);
            }
            dest[f.offset + j] = word;
        }
        if (f.nr) {
            const Fix &fix = f.relocs[0];
            if (fix.kind != R_AARCH64_CALL26 || !fix.symbol || fix.symbol > x.h().items ||
                fix.symbol - 1 != ins.other || fix.at >= f.n - branches ||
                f.words[fix.at] != 0x94000000)
                return source::reject(error, id, pc, hir::Unsupported);
            U target = pieces[fix.symbol - 1].offset / 4;
            U at = f.offset + fix.at;
            dest[at] = 0x94000000 | ((target - s.offset / 4 - at) & 0x03ffffff);
        }
    }
}
} // namespace program_native
