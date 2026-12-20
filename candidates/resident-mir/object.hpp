#pragma once
#include <elf.h>
#include <cstddef>
#include "optimize.hpp"

constexpr U ObjectLimit = 4 * 1024 * 1024;
struct Result {
    U size, error, instances, instructions, folded, eliminated, iterations, spills;
    alignas(8) unsigned char bytes[ObjectLimit];
};
constexpr U HeaderBytes = offsetof(Result, bytes);
struct Totals {
    U bytes, calls, names, folded, eliminated, iterations, spills, error;

    DEVICE void add(const Totals &b) {
        bytes += b.bytes;
        calls += b.calls;
        names += b.names;
        folded += b.folded;
        eliminated += b.eliminated;
        iterations += b.iterations;
        spills += b.spills;
        if (b.error) error = b.error;
    }
};
struct Slice {
    Totals size;
    U offset, first_call, name;
};
struct Arena {
    Graph graph;
    Slice pieces[MaxInstances];
    U rela, sym, str;
    Result out;
};
static_assert(sizeof(Arena) + MaxWords * sizeof(U) +
              MaxInstances * Capacity::stride(MaxOps) * sizeof(U) < 256 * 1024 * 1024);

// Exact per-instance snapshot before optimization or pruning. Pass counts
// may differ between the reverse CPU scan and the GPU Jacobi iteration.
struct Facts {
    U count, locals, passes, folds, dead, colors, parallel;
    Key key;
    U live[MaxOps], op[MaxOps], conflicts[MaxLocals], color[MaxLocals];
};

template<U N>
DEVICE inline void finish_body(Program p, Arena &a, U id, const Def &d, BodyStorage<N> &b, Code code,
                               Optimizer &opt, const U *rows, Facts *facts) {
    if (facts) facts[id].parallel = rows != nullptr;
    U serial[MaxLocals] = {};
    if (!rows) {
        serial_conflicts(d, b, serial);
        rows = serial;
    }
    color_locals(d, b, rows);
    if (facts) {
        auto &f = facts[id];
        f.count = d.count;
        f.locals = d.locals;
        f.passes = b.passes;
        f.folds = b.folded;
        f.dead = b.eliminated;
        f.colors = b.colors;
        f.key = a.graph.keys[id];
        for (U i = 0; i < d.count; ++i) {
            f.live[i] = b.live[i];
            f.op[i] = b.ins[i].op;
        }
        for (U i = 0; i < d.locals; ++i) {
            f.conflicts[i] = rows[i];
            f.color[i] = b.color[i];
        }
    }
    bool optimized = false;
    if (p.words[4] == 3 && id < p.words[3] && d.argc == 2 && b.colors <= Registers) {
        bool loop = false;
        U root = opt.trace(p, id, b, loop);
        optimized = root && opt.emit(code, root, loop, b);
        if (!optimized) code.count = 0;
    }
    bool ok = optimized || select(d, b, code);
    U len = 1, t = a.graph.keys[id].type;
    while (p.name(d)[len - 1]) ++len;
    if (t) len += t == Uint ? 4 : 5;
    a.pieces[id].size = {4 * code.count, code.calls, len, b.folded,
        b.eliminated, b.passes, b.colors > Registers ? b.colors - Registers : 0,
        ok ? 0u : id + 1};
}

// With no remaining call edges from any export, all local helpers are dead.
DEVICE inline void prune(Program p, Arena &a) {
    if (p.words[4] != 3 || a.graph.count == p.words[3]) return;
    for (U i = 0; i < p.words[3]; ++i)
        if (a.pieces[i].size.calls) return;
    a.graph.count = p.words[3];
}

DEVICE inline U copy_string(unsigned char *dst, const char *s) {
    U len = 0;
    do { dst[len] = s[len]; } while (s[len++]);
    return len;
}

DEVICE inline U aligned(U n) { return (n + 7) & ~7u; }
// The symbol table starts with STN_UNDEF, then locals, then exports.
DEVICE inline U symbol(U id, U count, U roots) {
    return 1 + (id < roots ? count - roots + id : id - roots);
}

constexpr U ScanWidth = 256;

// One contiguous range per lane. Scan the range totals, then distribute
// offsets. Object ordering is independent of CTA execution order.
DEVICE inline Totals prefix(Arena &a) {
#ifdef __CUDA_ARCH__
    const U lane = threadIdx.x, width = ScanWidth;
#else
    const U lane = 0, width = 1;
#endif
    U n = a.graph.count;
    U begin = lane * n / width, end = (lane + 1) * n / width;
    Totals before{}, total{};
    for (U i = begin; i < end; ++i) total.add(a.pieces[i].size);
#ifdef __CUDA_ARCH__
    __shared__ Totals scan[ScanWidth];
    for (U step = 1; step < width; step *= 2) {
        scan[lane] = total;
        __syncthreads();
        if (lane >= step) total.add(scan[lane - step]);
        __syncthreads();
    }
    scan[lane] = total;
    __syncthreads();
    if (lane) before = scan[lane - 1];
    total = scan[width - 1];
#endif
    for (U i = begin; i < end; ++i) {
        auto &piece = a.pieces[i];
        piece.offset = before.bytes;
        piece.first_call = before.calls;
        piece.name = before.names + 1;
        before.add(piece.size);
    }
    return total;
}

DEVICE inline void layout(Program p, Arena &a, Totals t) {
    auto &out = a.out;
    U n = a.graph.count, first_global = n - p.words[3] + 1;
    U text = sizeof(Elf64_Ehdr), bytes = t.bytes;
    U rela = a.rela = aligned(text + bytes);
    U sym = a.sym = rela + t.calls * sizeof(Elf64_Rela);
    U str = a.str = sym + (n + 1) * sizeof(Elf64_Sym);
    U names = 1 + t.names;
    out.size = 0;
    out.error = t.error;
    if (t.error) return;
    if (str + names + 512 > ObjectLimit) {
        out.error = MaxInstances + 1;
        return;
    }
    out.instances = n;
    out.instructions = bytes / 4;
    out.folded = t.folded;
    out.eliminated = t.eliminated;
    out.iterations = t.iterations;
    out.spills = t.spills;
    auto data = out.bytes;
    // Initialize just the metadata and padding. Every other byte is written
    // by the owner of its slice. No per-request clear of maximum buffers.
    for (U i = text + bytes; i < rela; ++i) data[i] = 0;
    *reinterpret_cast<Elf64_Sym *>(data + sym) = {};
    data[str] = 0;
    data[str + names] = 0;
    U shstr = str + names;
    U shnames = 1;
    const char *labels[] = {".text", ".rela.text", ".symtab", ".strtab", ".shstrtab"};
    U index[5];
    for (U i = 0; i < 5; ++i) {
        index[i] = shnames;
        shnames += copy_string(data + shstr + shnames, labels[i]);
    }
    U section = aligned(shstr + shnames);
    auto sh = reinterpret_cast<Elf64_Shdr *>(data + section);
    for (U i = shstr + shnames; i < section; ++i) data[i] = 0;
    sh[0] = {};
    sh[1] = {index[0], SHT_PROGBITS, SHF_ALLOC | SHF_EXECINSTR, 0, text, bytes, 0, 0, 4, 0};
    sh[2] = {index[1], SHT_RELA, SHF_INFO_LINK, 0, rela, sym-rela, 3, 1, 8, sizeof(Elf64_Rela)};
    sh[3] = {index[2], SHT_SYMTAB, 0, 0, sym, str-sym, 4, first_global, 8, sizeof(Elf64_Sym)};
    sh[4] = {index[3], SHT_STRTAB, 0, 0, str, names, 0, 0, 1, 0};
    sh[5] = {index[4], SHT_STRTAB, 0, 0, shstr, shnames, 0, 0, 1, 0};

    auto &h = *reinterpret_cast<Elf64_Ehdr *>(data);
    h = {};
    h.e_ident[0] = 127;
    h.e_ident[1] = 'E';
    h.e_ident[2] = 'L';
    h.e_ident[3] = 'F';
    h.e_ident[EI_CLASS] = ELFCLASS64;
    h.e_ident[EI_DATA] = ELFDATA2LSB;
    h.e_ident[EI_VERSION] = EV_CURRENT;
    h.e_type = ET_REL;
    h.e_machine = EM_AARCH64;
    h.e_version = EV_CURRENT;
    h.e_ehsize = sizeof(h);
    h.e_shoff = section;
    h.e_shentsize = sizeof(Elf64_Shdr);
    h.e_shnum = 6;
    h.e_shstrndx = 5;
    out.size = section + 6 * sizeof(Elf64_Shdr);
}

DEVICE inline void scatter(Program p, Arena &a, Code code, U id) {
    if (a.out.error) return;
    auto data = a.out.bytes;
    auto symbols = reinterpret_cast<Elf64_Sym *>(data + a.sym);
    auto relocations = reinterpret_cast<Elf64_Rela *>(data + a.rela);
    U n = a.graph.count, roots = p.words[3];
    const auto key = a.graph.keys[id];
    const auto &piece = a.pieces[id];
    auto name = data + a.str + piece.name;
    U len = copy_string(name, p.name(p.def(key.def)));
    if (key.type) {
        name[len - 1] = '.';
        copy_string(name + len, key.type == Uint ? "u64" : "bool");
    }
    U binding = id < roots ? STB_GLOBAL : STB_LOCAL;
    symbols[symbol(id, n, roots)] = {piece.name,
        static_cast<unsigned char>(ELF64_ST_INFO(binding, STT_FUNC)), 0, 1,
        piece.offset, piece.size.bytes};
    auto text = reinterpret_cast<U *>(data + sizeof(Elf64_Ehdr) + piece.offset);
    for (U j = 0; j < piece.size.bytes / 4; ++j) text[j] = code.words[j];
    for (U j = 0; j < piece.size.calls; ++j) {
        const Fixup fix = code.call[j];
        relocations[piece.first_call + j] = {piece.offset + 4 * fix.word,
            ELF64_R_INFO(Wide(symbol(fix.target, n, roots)), R_AARCH64_CALL26), 0};
    }
}
