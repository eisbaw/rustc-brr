#pragma once
#include "select.hpp"
#include "../typed-mir/unwind.hpp"
#ifdef GPU7_HOT
#include "../program-hot/select.hpp"
#endif

enum Section { Null, Text, Data, Rel, Sym, Str, Names, DataRel, Frame, FrameRel, Lsda, N };
struct Object {
    U size;
    U fragment_overflow;
    Elf64_Ehdr header;
    Elf64_Shdr sections[N];
    __device__ unsigned char *address(U sec) {
        return reinterpret_cast<unsigned char *>(&header) + sections[sec].sh_offset;
    }
};
__device__ U align_up(U n, U a) { return (n + a - 1) & ~(a - 1); }

#include "../resident-opt/layout.hpp"

// Only section offsets depend on every function. Compute this compact scan
// once per crate, then construct the actual object in parallel.
__device__ void plan_block(Image x, SectionPiece *pieces, Object *out, size_t capacity) {
    if (x.rejected() || out->fragment_overflow) return;
    U text = 0, data = 0, align = 1, rels = 0, str = 1;
    if (blockDim.x > 1) {
        Span total = parallel_layout(x, pieces);
        text = total.text;
        data = total.data();
        align = total.alignment;
        rels = total.rels;
        str += total.names;
    } else
        for (U i = 0; i < x.h().items; i++) {
            auto &d = x.item(i);
            auto &s = pieces[i];
            if (d.kind == 1) {
                s.offset = text;
                text += s.size;
                s.reloc = rels;
                rels += s.count;
            } else {
                align = max(align, d.first);
                s.offset = align_up(data, d.first);
                s.size = d.count;
                data = s.offset + d.count;
            }
            s.name = str;
            str += d.length;
        }
    auto &e = out->header;
    bool memory = memory_mode(x.h().magic);
    bool typed = (x.h().magic == Typed || x.h().magic == WideMir);
    const char names[] = "\0.text\0.rodata\0.rela.text\0.symtab\0.strtab\0.shstrtab\0.rela.data."
                         "rel.ro\0.rela.eh_frame\0.gcc_except_table";
    constexpr U lsda_name = sizeof(names) - sizeof(".gcc_except_table");
    constexpr U frame_name = lsda_name - sizeof(".rela.eh_frame");
    U names_size = x.unwind() ? sizeof(names) : typed ? lsda_name : memory ? frame_name : 52;
    if (!threadIdx.x) {
        e.e_ident[0] = 127;
        e.e_ident[1] = 'E';
        e.e_ident[2] = 'L';
        e.e_ident[3] = 'F';
        e.e_ident[EI_CLASS] = ELFCLASS64;
        e.e_ident[EI_DATA] = ELFDATA2LSB;
        e.e_ident[EI_VERSION] = 1;
        e.e_type = ET_REL;
        e.e_machine = EM_AARCH64;
        e.e_version = 1;
        e.e_ehsize = e.e_shoff = sizeof(e);
        e.e_shentsize = sizeof(Elf64_Shdr);
        e.e_shnum = x.unwind() ? N : typed ? Lsda : memory ? Frame : DataRel;
        e.e_shstrndx = Names;
        U cursor = sizeof(e) + e.e_shnum * sizeof(Elf64_Shdr);
        auto add = [&](U id, U name, U type, U flags, U bytes, U alignment, U entsize = 0, U link = 0,
                       U info = 0) {
            auto &h = out->sections[id];
            h.sh_name = name;
            h.sh_type = type;
            h.sh_flags = flags;
            h.sh_offset = align_up(cursor, alignment);
            h.sh_size = bytes;
            h.sh_link = link;
            h.sh_info = info;
            h.sh_addralign = alignment;
            h.sh_entsize = entsize;
            cursor = h.sh_offset + bytes;
        };
        add(Text, 1, SHT_PROGBITS, SHF_ALLOC | SHF_EXECINSTR, text, 4);
        add(Data, memory ? 57 : 7, SHT_PROGBITS, memory ? SHF_ALLOC | SHF_WRITE : SHF_ALLOC, data, align);
        add(Rel, 15, SHT_RELA, SHF_INFO_LINK, rels * sizeof(Elf64_Rela), 8, sizeof(Elf64_Rela), Sym,
            Text);
        add(Sym, 26, SHT_SYMTAB, 0, (x.h().items + 1) * sizeof(Elf64_Sym), 8, sizeof(Elf64_Sym), Str,
            x.h().globals + 1);
        add(Str, 34, SHT_STRTAB, 0, str, 1);
        add(Names, 42, SHT_STRTAB, 0, names_size, 1);
        if (memory) {
            U count = 0;
            for (U i = 0; i < x.h().items; ++i)
                if (x.item(i).kind == 2 && x.item(i).locals) {
                    pieces[i].reloc = count;
                    count += x.h().magic == WideMir ? x.item(i).locals : 1;
                }
            add(DataRel, 52, SHT_RELA, SHF_INFO_LINK, count * sizeof(Elf64_Rela), 8,
                sizeof(Elf64_Rela), Sym, Data);
        }
        if (typed) {
            U size = x.unwind() ? cfi::ProgramCieSize : cfi::CieSize;
            U count = x.unwind(), tables = 0;
            for (U i = 0; i < x.h().items; ++i)
                if (x.item(i).kind == 1) {
                    pieces[i].fde = size;
                    pieces[i].fde_reloc = count++;
                    if (x.unwind()) {
                        count++;
                        pieces[i].lsda = tables;
                        tables += pieces[i].lsda_size;
                    }
                    size += pieces[i].fde_size;
                }
            add(Frame, frame_name + 5, SHT_PROGBITS, SHF_ALLOC, size, 8);
            add(FrameRel, frame_name, SHT_RELA, SHF_INFO_LINK, count * sizeof(Elf64_Rela), 8,
                sizeof(Elf64_Rela), Sym, Frame);
            if (x.unwind())
                add(Lsda, lsda_name, SHT_PROGBITS, SHF_ALLOC, tables, 4);
        }
        out->size = cursor <= capacity - 8 ? cursor : 0;
    }
    // Clear only the planned ELF, including padding and relocation addends.
    // The full reserved capacity may be hundreds of MB for large source files.
    __syncthreads();
    if (!out->size) return;
    auto data_bytes = reinterpret_cast<unsigned char *>(&e);
    for (U j = sizeof(e) + e.e_shnum * sizeof(Elf64_Shdr) + threadIdx.x; j < out->size; j += blockDim.x)
        data_bytes[j] = 0;
    __syncthreads();
    if (threadIdx.x) return;
    if (x.unwind()) {
        cfi::program_cie(out->address(Frame));
        auto &rel = *reinterpret_cast<Elf64_Rela *>(out->address(FrameRel));
        rel.r_offset = 19;
        rel.r_info = ELF64_R_INFO(Wide(wide_symbol(x, x.runtime(0)) + 1), R_AARCH64_PREL32);
    } else if (typed)
        cfi::cie(out->address(Frame));
    for (U j = 0; j < names_size; j++)
        out->address(Names)[j] = names[j];
}

__global__ void plan(Image x, SectionPiece *pieces, Object *out, size_t capacity) {
    plan_block(x, pieces, out, capacity);
}

template <class F>
__device__ void write_object_block(U id, Image x, const SectionPiece *pieces, const F *code,
                             Object *out) {
    if (x.rejected() || !out->size || id >= x.h().items) return;
    auto &d = x.item(id);
    const auto &s = pieces[id];
    if (!threadIdx.x) {
        auto &sym = reinterpret_cast<Elf64_Sym *>(out->address(Sym))[id + 1];
        sym.st_name = s.name;
        sym.st_value = d.kind == 3 ? 0 : s.offset;
        sym.st_size = s.size;
        sym.st_info = ELF64_ST_INFO(id < x.h().globals ? STB_LOCAL : STB_GLOBAL,
                                    d.kind == 2 ? STT_OBJECT :
                                    d.kind == 3 && x.h().magic == WideMir && d.locals ? STT_TLS : STT_FUNC);
        sym.st_other = d.visibility;
        sym.st_shndx = d.kind == 3 ? SHN_UNDEF : (d.kind == 1 ? Text : Data);
        if (x.unwind() && id == wide_symbol(x, x.runtime(1))) {
            sym.st_value = 0;
            sym.st_shndx = Lsda;
        }
    }
    for (U j = threadIdx.x; j < d.length; j += blockDim.x)
        out->address(Str)[s.name + j] = reinterpret_cast<const unsigned char *>(x.p + d.name)[j];
    if (d.kind == 3) return;
    if (d.kind == 2) {
        if (x.h().magic == WideMir) {
            for (U j = threadIdx.x; j < d.locals; j += blockDim.x) {
                auto p = x.p + d.argc + 4 * j;
                auto &r = reinterpret_cast<Elf64_Rela *>(out->address(DataRel))[s.reloc + j];
                r.r_offset = s.offset + p[0];
                r.r_info = ELF64_R_INFO(Wide(wide_symbol(x, p[1]) + 1), R_AARCH64_ABS64);
                r.r_addend = Wide(p[2]) | (Wide(p[3]) << 32);
            }
        } else if (!threadIdx.x && d.locals) {
            auto &rel = reinterpret_cast<Elf64_Rela *>(out->address(DataRel))[s.reloc];
            rel.r_offset = s.offset + d.argc;
            rel.r_info = ELF64_R_INFO(Wide(d.locals), R_AARCH64_ABS64);
        }
        for (U j = threadIdx.x; j < d.count; j += blockDim.x)
            out->address(Data)[s.offset + j] =
                reinterpret_cast<const unsigned char *>(x.p + d.body)[j];
        return;
    }
    if (!threadIdx.x && (x.h().magic == Typed || x.h().magic == WideMir)) {
        cfi::record(out->address(Frame) + s.fde, x, d, s, code + d.first);
        auto &rel = reinterpret_cast<Elf64_Rela *>(out->address(FrameRel))[s.fde_reloc];
        rel.r_offset = s.fde + 8;
        rel.r_info = ELF64_R_INFO(Wide(id + 1), R_AARCH64_PREL32);
        if (x.unwind()) {
            auto &lsda = reinterpret_cast<Elf64_Rela *>(out->address(FrameRel))[s.fde_reloc + 1];
            lsda.r_offset = s.fde + 17;
            lsda.r_info = ELF64_R_INFO(Wide(wide_symbol(x, x.runtime(1)) + 1), R_AARCH64_PREL32);
            lsda.r_addend = s.lsda;
            cfi::lsda(out->address(Lsda) + s.lsda, x, d, code + d.first);
        }
    }
    auto *dest = reinterpret_cast<U *>(out->address(Text) + s.offset);
    auto *records = reinterpret_cast<Elf64_Rela *>(out->address(Rel)) + s.reloc;
    for (U pc = threadIdx.x; pc < d.count; pc += blockDim.x) {
        const auto &f = code[d.first + pc];
        const auto &ins = x.ins(d, pc);
        U branches = ins.op == Branch ? 2 : U(ins.op == Goto || ins.op == Call ||
                                              (ins.op == Assert && memory_mode(x.h().magic)));
        if ((x.policy & ssa::Loops) && ins.op==Branch &&
            (x.block_map(d)[ins.aux]==pc+1 || x.block_map(d)[ins.other]==pc+1))
            branches=1;
        for (U j = 0; j < f.n; j++) {
            U word = f.words[j];
            // Wide SwitchInt fragments carry any number of branch fixups.
            bool wide = x.h().magic == WideMir;
#ifdef GPU7_HOT
            if (wide && ins.op == ::wide::Switch && (word & 0xff000000) == hot::Cond) {
                const auto &target = code[d.first + x.block_map(d)[word & 0xffff]];
                U delta = target.offset + target.entry - f.offset - j;
                word = 0x54000000 | ((delta & 0x7ffff) << 5) | ((word >> 16) & 1);
            } else
#endif
            if (wide ? (word >> 24) == 0xfe : j >= f.n - branches) {
                if (wide) word &= 0xffffff;
                const auto &target = code[d.first + x.block_map(d)[word]];
                word = 0x14000000 | ((target.offset + target.entry - f.offset - j) & 0x03ffffff);
            }
            dest[f.offset + j] = word;
        }
        for (U j = 0; j < f.nr; j++) {
            auto &rel = records[f.reloc_offset + j];
            auto fix = f.relocs[j];
            rel.r_offset = s.offset + 4 * (f.offset + fix.at);
            rel.r_info = ELF64_R_INFO(Wide(fix.symbol), fix.kind);
        }
    }
}

template <class F>
__global__ void write_object(Image x, const SectionPiece *pieces, const F *code,
                             Object *out) {
    write_object_block(blockIdx.x, x, pieces, code, out);
}
