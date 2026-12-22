#pragma once
#include "../resident-analysis/native.cuh"
#include <cub/block/block_scan.cuh>

// The trusted reader bounds both the body list and the import table at 256.
// Each thread owns at most one entry in each list.
constexpr U LayoutThreads = 256;
struct Sizes {
    U text, definitions, local_names, relocations, imports, import_names, bad;

    __device__ Sizes operator+(const Sizes &b) const {
        return {text + b.text, definitions + b.definitions, local_names + b.local_names,
                relocations + b.relocations, imports + b.imports, import_names + b.import_names, bad + b.bad};
    }
};

__device__ U string_bytes(const char *p) {
    U len = 0;
    while (p[len])
        ++len;
    return len + 1;
}

__device__ void emit_symbol(Elf64_Sym &sym, char *strings, U offset, const char *name) {
    sym = {};
    sym.st_info = ELF64_ST_INFO(STB_GLOBAL, STT_FUNC);
    sym.st_name = offset;
    do {
        strings[offset++] = *name;
    } while (*name++);
}

__global__ void parallel_layout(Image q, Result *r, const U *conflicts, Output *output) {
    using Scan = cub::BlockScan<Sizes, LayoutThreads>;
    __shared__ Scan::TempStorage storage;
    __shared__ U first_use[LayoutThreads], linked[LayoutThreads], names[LayoutThreads];
    __shared__ U duplicate, section_bytes;
    constexpr U absent = ~0u;
    U j = threadIdx.x;
    first_use[j] = absent;
    if (!j)
        duplicate = absent;
    __syncthreads();

    Sizes size{};
    bool emits = j < q.count() && native(q, j);
    names[j] = emits ? q.node(q.body(j).decl).name : absent;
    if (j < q.count()) {
        auto &f = r[j];
        apply_conflict(f, conflicts + j * MaxOps);
        size.bad = f.error != Ok;
        if (emits) {
            size.text = 4 * (1 + Words * f.count);
            size.definitions = 1;
            size.local_names = string_bytes(q.text(names[j]));
            for (U k = 1; k <= f.count; ++k) {
                auto x = f.mir[k];
                if (x.op == Invoke) {
                    atomicMin(&first_use[x.b], j * MaxOps + k);
                    ++size.relocations;
                }
                if (x.op == Drop || x.type == Param) {
                    f.error = Type;
                    f.at = x.node;
                    ++size.bad;
                    break;
                }
            }
        }
    }
    __syncthreads();

    // QIN interns all names. Only the earliest duplicate is reported, and
    // analysis errors have priority over any collision.
    if (emits)
        for (U i = 0; i < j; ++i)
            if (names[i] == names[j]) {
                atomicMin(&duplicate, j);
                break;
            }
    if (first_use[j] != absent) {
        size.imports = 1;
        size.import_names = string_bytes(q.text(q.imports()[j].symbol));
    }
    Sizes offset, total;
    Scan(storage).ExclusiveSum(size, offset, total);
    __syncthreads();
    auto &out = *output;
    if (total.bad || !total.definitions || duplicate != absent) {
        if (!j)
            out.bad = total.bad ? total.bad : U(duplicate != absent);
        if (!total.bad && j == duplicate) {
            r[j].error = Duplicate;
            r[j].at = q.body(j).decl;
        }
        return;
    }

    // Imported symbols are numbered in first-use order, but their names
    // are stored in import table order, ahead of the local definitions.
    if (size.imports) {
        U index = total.definitions + 1;
        for (U i = 0; i < q.p[10]; ++i)
            index += first_use[i] < first_use[j];
        linked[j] = index;
    }
    U end_text = sizeof(Elf) + total.text;
    U rela = (end_text + 7) & ~7u;
    U sym = rela + total.relocations * sizeof(Elf64_Rela);
    U str = sym + (1 + total.definitions + total.imports) * sizeof(Elf64_Sym);
    auto bytes = out.elf.bytes();
    auto symbols = reinterpret_cast<Elf64_Sym *>(bytes + sym);
    if (!j) {
        if (end_text != rela)
            *reinterpret_cast<U *>(bytes + end_text) = 0;
        symbols[0] = {};
        section_bytes = section_names(out.elf, str);
        finish_elf(out, rela, sym, str, str + section_bytes + total.import_names + total.local_names);
    }
    __syncthreads();

    if (size.imports)
        emit_symbol(symbols[linked[j]], bytes + str, section_bytes + offset.import_names,
                    q.text(q.imports()[j].symbol));
    if (emits) {
        out.pieces[j].text = sizeof(Elf) + offset.text;
        auto &s = symbols[1 + offset.definitions];
        emit_symbol(s, bytes + str, section_bytes + total.import_names + offset.local_names, q.text(names[j]));
        s.st_shndx = Text;
        s.st_value = offset.text;
        s.st_size = size.text;
        if (size.relocations) {
            auto fixup = reinterpret_cast<Elf64_Rela *>(bytes + rela) + offset.relocations;
            for (U k = 1; k <= r[j].count; ++k) {
                auto x = r[j].mir[k];
                if (x.op == Invoke) {
                    fixup->r_offset = offset.text + 4 * (1 + (k - 1) * Words + 2);
                    fixup->r_info = ELF64_R_INFO(uint64_t(linked[x.b]), R_AARCH64_CALL26);
                    fixup->r_addend = 0;
                    ++fixup;
                }
            }
        }
    }
}
