#pragma once
#include <elf.h>
#include "aarch64.hpp"

constexpr U ObjectLimit = 1024 * 1024;
static_assert(MaxInstances * (MaxCode * 4 + MaxOps * sizeof(Elf64_Rela) + 128)
              + 4096 < ObjectLimit);

struct Result {
    U size, error, instances, instructions, folded, eliminated, iterations, spills;
    alignas(8) unsigned char bytes[ObjectLimit];
};
struct Arena {
    Graph graph;
    Body bodies[MaxInstances];
    Code code[MaxInstances];
    U errors[MaxInstances];
    Result out;
};
static_assert(sizeof(Arena) + MaxWords * sizeof(U) < 256 * 1024 * 1024);

DEVICE inline U copy_string(unsigned char *dst, const char *s) {
    U len = 0;
    do { dst[len] = s[len]; } while (s[len++]);
    return len;
}

DEVICE inline U aligned(U n) { return (n + 7) & ~7u; }
DEVICE inline U symbol(U id, U count) { return id ? id : count; }

// A zero-initialized request owns the complete file. Export follows all local
// symbols. Prefix sums in instance order keep layout deterministic.
DEVICE inline void object(Program p, Arena &a) {
    auto &out = a.out;
    U n = a.graph.count;
    out.instances = n;
    U text = sizeof(Elf64_Ehdr), bytes = 0, calls = 0;
    for (U i = 0; i < n; ++i) {
        if (a.errors[i]) {
            out.error = 100 * a.errors[i] + i;
            return;
        }
        bytes += 4 * a.code[i].count;
        calls += a.code[i].calls;
        const Body &b = a.bodies[i];
        out.folded += b.folded;
        out.eliminated += b.eliminated;
        out.iterations += b.passes;
        if (b.colors > Registers) out.spills += b.colors - Registers;
    }
    out.instructions = bytes / 4;
    U rela = aligned(text + bytes);
    U sym = rela + calls * sizeof(Elf64_Rela);
    U str = sym + (n + 1) * sizeof(Elf64_Sym);
    auto data = out.bytes;
    auto symbols = reinterpret_cast<Elf64_Sym *>(data + sym);
    auto relocations = reinterpret_cast<Elf64_Rela *>(data + rela);
    U names = 1, offset = 0, r = 0;
    for (U i = 0; i < n; ++i) {
        const auto key = a.graph.keys[i];
        auto &s = symbols[symbol(i, n)];
        s.st_name = names;
        names += copy_string(data + str + names, p.def(key.def).name);
        if (key.type) {
            data[str + names - 1] = '.';
            names += copy_string(data + str + names, key.type == Uint ? "u64" : "bool");
        }
        const auto &code = a.code[i];
        s.st_info = ELF64_ST_INFO(i ? STB_LOCAL : STB_GLOBAL, STT_FUNC);
        s.st_shndx = 1;
        s.st_value = offset;
        s.st_size = 4 * code.count;
        for (U j = 0; j < code.count; ++j)
            reinterpret_cast<U *>(data + text + offset)[j] = code.words[j];
        for (U j = 0; j < code.calls; ++j) {
            const Fixup fix = code.call[j];
            relocations[r].r_offset = offset + 4 * fix.word;
            relocations[r++].r_info = ELF64_R_INFO(symbol(fix.target, n), R_AARCH64_CALL26);
        }
        offset += s.st_size;
    }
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
    sh[1] = {index[0], SHT_PROGBITS, SHF_ALLOC | SHF_EXECINSTR, 0, text, bytes, 0, 0, 4, 0};
    sh[2] = {index[1], SHT_RELA, SHF_INFO_LINK, 0, rela, sym-rela, 3, 1, 8, sizeof(Elf64_Rela)};
    sh[3] = {index[2], SHT_SYMTAB, 0, 0, sym, str-sym, 4, n, 8, sizeof(Elf64_Sym)};
    sh[4] = {index[3], SHT_STRTAB, 0, 0, str, names, 0, 0, 1, 0};
    sh[5] = {index[4], SHT_STRTAB, 0, 0, shstr, shnames, 0, 0, 1, 0};

    auto &h = *reinterpret_cast<Elf64_Ehdr *>(data);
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
