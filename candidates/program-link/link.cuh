// Final link for the pinned native compiler package. No host symbol or layout inputs.
#pragma once
#include <elf.h>
#include <stdint.h>
#ifdef __CUDACC__
#define D __device__ inline
#else
#define D inline
#endif
#include "objects.cuh"

namespace pie {
using Byte = unsigned char;
constexpr unsigned Limit = 256 * 1024, MaxSymbols = 256, MaxImports = 64, MaxFdes = 256;
constexpr unsigned Header = 640, Strings = 2048, Symbols = 12288, Hash = 14000, Rela = 14592;
constexpr unsigned Entry = 18432, Stubs = Entry + 64, Code = 20480, Page = 65536;
constexpr unsigned DynBytes = 24 * sizeof(Elf64_Dyn);
struct Inputs {
    Blob objects[4], libraries[3];
#ifdef GPU_GRAPH_XID
    bool resident;
#endif
    char loader[256], search[1024], stdname[128];
};
struct Result {
    unsigned error, size, objects, imports, fdes, relocations, main_pc, lexer_pc;
    alignas(16) Byte image[Limit];
};
struct Target {
    unsigned pc, slot;
    const char *external;
};
struct Link {
    Result out;
    Object obj[8];
    unsigned base[8][32], absBase[8][32], nabs;
    Target targets[8][MaxSymbols];
    unsigned long long prefix[8][MaxSymbols];
    unsigned frame[MaxFdes];
    unsigned eh, hdr, rw, got, dyn, strsize, dynsize;
};
D void fail(Link &l, unsigned code) {
#ifdef __CUDA_ARCH__
    atomicCAS(&l.out.error, 0u, code);
#else
    if (!l.out.error)
        l.out.error = code;
#endif
}
D bool failed(Link &l) {
#ifdef __CUDA_ARCH__
    return atomicAdd(&l.out.error, 0u) != 0;
#else
    return l.out.error != 0;
#endif
}
D unsigned alignUp(unsigned v, unsigned a) { return (v + a - 1) & ~(a - 1); }
D bool same(const char *a, const char *b) {
    while (*a && *a == *b) {
        ++a;
        ++b;
    }
    return *a == *b;
}
D bool suffix(const char *s, const char *end) {
    unsigned n = 0, m = 0;
    while (s[n])
        ++n;
    while (end[m])
        ++m;
    return n >= m && same(s + n - m, end);
}
template <typename T> D T load(const Byte *p) {
    T v;
    for (unsigned i = 0; i < sizeof(T); ++i)
        reinterpret_cast<Byte *>(&v)[i] = p[i];
    return v;
}
template <typename T> D void put(Byte *p, T v) {
    for (unsigned i = 0; i < sizeof(T); ++i)
        p[i] = reinterpret_cast<Byte *>(&v)[i];
}
D unsigned word(const Byte *p) { return load<uint32_t>(p); }
D unsigned str(Link &l, const char *s) {
    unsigned at = l.strsize;
    do {
        if (Strings + l.strsize >= Symbols) {
            fail(l, 2);
            return 0;
        }
        l.out.image[Strings + l.strsize++] = *s;
    } while (*s++);
    return at;
}

// Resolve definitions against the runtime's own SysV dynamic hash table.
// The three trusted DSOs are pinned by digest before loading the service.
D bool exported(Blob lib, const char *name) {
    if (lib.size < sizeof(Elf64_Ehdr))
        return false;
    auto h = load<Elf64_Ehdr>(lib.data);
    if (h.e_machine != EM_AARCH64 || h.e_type != ET_DYN || h.e_shoff > lib.size ||
        h.e_shnum > (lib.size - h.e_shoff) / 64)
        return false;
    auto section = [&](unsigned i) { return load<Elf64_Shdr>(lib.data + h.e_shoff + 64 * i); };
    for (unsigned i = 1; i < h.e_shnum; ++i) {
        auto table = section(i);
        if (table.sh_type != SHT_HASH)
            continue;
        if (table.sh_link >= h.e_shnum || table.sh_size < 8 || table.sh_offset > lib.size ||
            table.sh_size > lib.size - table.sh_offset)
            return false;
        auto syms = section(table.sh_link);
        if (syms.sh_link >= h.e_shnum || syms.sh_offset > lib.size ||
            syms.sh_size > lib.size - syms.sh_offset)
            return false;
        auto strings = section(syms.sh_link);
        if (strings.sh_offset > lib.size || strings.sh_size > lib.size - strings.sh_offset)
            return false;
        auto p = lib.data + table.sh_offset;
        unsigned n = word(p), m = word(p + 4), hash = 0;
        if (!n || 2ull + n + m > table.sh_size / 4 || m > syms.sh_size / 24)
            return false;
        for (auto s = name; *s; ++s) {
            hash = (hash << 4) + unsigned(*s);
            unsigned hi = hash & 0xf0000000;
            hash = (hash ^ (hi >> 24)) & ~hi;
        }
        unsigned j = word(p + 8 + 4 * (hash % n));
        for (unsigned k = 0; j && j < m && k < m; ++k) {
            auto sym = load<Elf64_Sym>(lib.data + syms.sh_offset + j * 24);
            if (sym.st_shndx && ELF64_ST_BIND(sym.st_info) != STB_LOCAL && sym.st_name < strings.sh_size &&
                same(name, reinterpret_cast<const char *>(lib.data + strings.sh_offset + sym.st_name)))
                return true;
            j = word(p + 8 + 4 * (n + j));
        }
    }
    return false;
}

D void begin(Link &l, const Inputs &in) {
    auto &r = l.out;
#ifdef GPU_GRAPH_XID
    if (in.resident) {
        for (unsigned i=0; i<3; ++i) {
            if (!parse(in.objects[i],l.obj[i]) || (i && !obj_needed(l.obj,i,l.obj[i]))) {
                fail(l,1);
                return;
            }
        }
        r.objects=3;
    } else
#endif
    if (!select(in.objects[0], in.objects[1], in.objects[2], in.objects[3], l.obj, r.objects) || !r.objects ||
        r.objects > 8) {
        fail(l, 1);
        return;
    }
    unsigned pos = Code;
    // Lay out all retained code, constants, LSDA, frame data and writable homes.
    for (unsigned pass = 0; pass < 3; ++pass) {
        if (pass == 1)
            l.eh = pos = alignUp(pos, 8);
        if (pass == 2) {
            pos = alignUp(pos + 4, 4);
            l.hdr = pos;
            pos += 12 + 8 * r.fdes;
            l.rw = pos = alignUp(pos, Page);
            l.dyn = pos;
            pos += DynBytes;
            l.got = pos;
            pos += 8 * MaxImports;
        }
        for (unsigned i = 0; i < r.objects; ++i) {
            auto &o = l.obj[i];
            if (o.nsym > MaxSymbols || o.count > 32) {
                fail(l, 3);
                return;
            }
            for (unsigned s = 1; s < o.count; ++s) {
                auto &sh = o.sh[s];
                if (!(sh.sh_flags & SHF_ALLOC) || !sh.sh_size)
                    continue;
                bool frame = same(o.section(s), ".eh_frame");
                if (pass != (frame ? 1u : (sh.sh_flags & SHF_WRITE) ? 2u : 0u))
                    continue;
                if (sh.sh_type != SHT_PROGBITS || sh.sh_addralign > Page || (sh.sh_flags & SHF_TLS) ||
                    (pass == 2 && !same(o.section(s), ".data.rel.ro"))) {
                    fail(l, 4);
                    return;
                }
                if (sh.sh_addralign)
                    pos = alignUp(pos, sh.sh_addralign);
                if (pos >= Limit || sh.sh_size > Limit - pos) {
                    fail(l, 5);
                    return;
                }
                l.base[i][s] = pos;
                if (frame) {
                    unsigned off = 0;
                    while (off < sh.sh_size) {
                        auto p = o.blob.data + sh.sh_offset + off;
                        if (sh.sh_size - off < 8) {
                            fail(l, 6);
                            return;
                        }
                        unsigned len = word(p);
                        if (len < 4 || len > sh.sh_size - off - 4) {
                            fail(l, 7);
                            return;
                        }
                        if (word(p + 4)) {
                            if (r.fdes == MaxFdes || len < 12) {
                                fail(l, 8);
                                return;
                            }
                            l.frame[r.fdes++] = pos + off;
                        }
                        off += 4 + len;
                    }
                }
                pos += sh.sh_size;
            }
        }
    }
    if (!r.fdes || pos > Limit || pos - l.rw > Page) {
        fail(l, 9);
        return;
    }
    r.size = pos;
    for (unsigned i = 0; i < r.objects; ++i) {
        auto &o = l.obj[i];
        for (unsigned s = 1; s < o.count; ++s) {
            auto &rel = o.sh[s];
            if (rel.sh_type != SHT_RELA)
                continue;
            if (rel.sh_info >= o.count || !l.base[i][rel.sh_info] || rel.sh_size % 24) {
                fail(l, 10);
                return;
            }
            unsigned n = rel.sh_size / 24;
            if (o.sh[rel.sh_info].sh_flags & SHF_WRITE) {
                l.absBase[i][s] = l.nabs;
                l.nabs += n;
            }
            r.relocations += n;
        }
    }
    if (l.nabs > 64 || r.relocations > 2048) {
        fail(l, 11);
        return;
    }
}

// One lane per definition. Most imported symbols have no possible match in
// the application, so the common scan need only read compact name prefixes.
D unsigned long long prefixOf(const char *p) {
    unsigned long long v = 0;
    for (unsigned k = 0; k < 8 && p[k]; ++k)
        v = (v << 8) | unsigned(p[k]);
    return v;
}
D void catalog(Link &l, unsigned id) {
    if (l.out.error)
        return;
    unsigned i = id / MaxSymbols, j = id % MaxSymbols;
    if (i >= l.out.objects || !j || j >= l.obj[i].nsym)
        return;
    auto &o = l.obj[i];
    auto sym = o.symbol(j);
    if (sym.st_shndx && ELF64_ST_BIND(sym.st_info) != STB_LOCAL)
        l.prefix[i][j] = prefixOf(o.name(j));
}
D void resolve(Link &l, const Inputs &in, unsigned id) {
    if (failed(l))
        return;
    unsigned i = id / MaxSymbols, j = id % MaxSymbols;
    if (i >= l.out.objects || !j || j >= l.obj[i].nsym)
        return;
    const auto &o = l.obj[i];
    auto sym = o.symbol(j);
    auto &t = l.targets[i][j];
    if (sym.st_shndx) {
        if (sym.st_shndx < o.count && l.base[i][sym.st_shndx] && sym.st_value <= o.sh[sym.st_shndx].sh_size)
            t.pc = l.base[i][sym.st_shndx] + sym.st_value;
        return;
    }
    const char *key = o.name(j);
    if (!*key) {
        fail(l, 12);
        return;
    }
    auto prefix = prefixOf(key);
    for (unsigned k = 0; k < l.out.objects; ++k) {
        auto &a = l.obj[k];
        for (unsigned n = a.sh[a.symtab].sh_info; n < a.nsym; ++n) {
            if (l.prefix[k][n] != prefix)
                continue;
            auto d = a.symbol(n);
            if (!d.st_shndx || ELF64_ST_BIND(d.st_info) == STB_LOCAL || !same(a.name(n), key))
                continue;
            if (t.pc || d.st_shndx >= a.count || !l.base[k][d.st_shndx] ||
                d.st_value >= a.sh[d.st_shndx].sh_size) {
                fail(l, 13);
                return;
            }
            t.pc = l.base[k][d.st_shndx] + d.st_value;
        }
    }
    if (t.pc)
        return;
    // Keep references to the local allocation shims indexed. Their calls
    // target the shared standard library's public entry points.
    for (unsigned op = 0; op < 4; ++op) {
        auto old = op == 0   ? "___rdl_alloc"
                   : op == 1 ? "___rdl_dealloc"
                   : op == 2 ? "___rdl_realloc"
                             : "___rdl_alloc_zeroed";
        auto pub = op == 0   ? "___rust_alloc"
                   : op == 1 ? "___rust_dealloc"
                   : op == 2 ? "___rust_realloc"
                             : "___rust_alloc_zeroed";
        if (!suffix(key, old))
            continue;
        for (unsigned n = 1; n < o.nsym; ++n)
            if (l.prefix[i][n] == prefix && suffix(o.name(n), pub))
                key = o.name(n);
    }
    if (!exported(in.libraries[same(key, "_Unwind_Resume") ? 1 : 0], key)) {
        fail(l, 14);
        return;
    }
    t.external = key;
}
D unsigned addImport(Link &l, const char *name) {
    auto &r = l.out;
    unsigned slot = r.imports++;
    if (slot >= MaxImports) {
        fail(l, 15);
        return 0;
    }
    Elf64_Sym symbol{};
    symbol.st_name = str(l, name);
    symbol.st_info = ELF64_ST_INFO(STB_GLOBAL, STT_FUNC);
    put(r.image + Symbols + 24 * (slot + 1), symbol);
    Elf64_Rela entry{};
    entry.r_offset = l.got + 8 * slot;
    entry.r_info = ELF64_R_INFO(uint64_t(slot + 1), R_AARCH64_GLOB_DAT);
    put(r.image + Rela + 24 * slot, entry);
    // Each veneer loads an eagerly bound GOT entry and tail calls the import.
    unsigned pc = Stubs + slot * 8;
    put(r.image + pc, 0x58000010u | ((unsigned(entry.r_offset) - pc) / 4 << 5));
    put(r.image + pc + 4, 0xd61f0200u);
    return slot;
}
D void plan(Link &l, const Inputs &in) {
    if (failed(l))
        return;
    auto &r = l.out;
    l.strsize = 1;
    unsigned std = str(l, in.stdname), gcc = str(l, "libgcc_s.so.1"), libc = str(l, "libc.so.6"),
             path = str(l, in.search);
    if (!exported(in.libraries[2], "__libc_start_main")) {
        fail(l, 16);
        return;
    }
    addImport(l, "__libc_start_main");
    for (unsigned i = 0; i < r.objects; ++i) {
        auto &o = l.obj[i];
        for (unsigned j = 1; j < o.nsym; ++j) {
            auto &t = l.targets[i][j];
            if (t.external) {
                t.slot = addImport(l, t.external);
                t.pc = Stubs + t.slot * 8;
            } else if (t.pc) {
                if (same(o.name(j), "main"))
                    r.main_pc = t.pc;
                if (same(o.name(j), "gpu_rust_62"))
                    r.lexer_pc = t.pc;
            }
        }
    }
    if (failed(l))
        return;
    if (!r.main_pc || !r.lexer_pc || !r.imports || r.imports >= MaxImports) {
        fail(l, 17);
        return;
    }
    // Minimal SysV hash. The main executable exports no dynamic definitions.
    put(r.image + Hash, 1u);
    put(r.image + Hash + 4, r.imports + 1);
    auto dynamic = [&](int tag, uint64_t value) {
        Elf64_Dyn e{};
        e.d_tag = tag;
        e.d_un.d_val = value;
        put(r.image + l.dyn + l.dynsize, e);
        l.dynsize += 16;
    };
    dynamic(DT_NEEDED, std);
    dynamic(DT_NEEDED, gcc);
    dynamic(DT_NEEDED, libc);
    dynamic(DT_RUNPATH, path);
    dynamic(DT_STRTAB, Strings);
    dynamic(DT_STRSZ, l.strsize);
    dynamic(DT_SYMTAB, Symbols);
    dynamic(DT_SYMENT, 24);
    dynamic(DT_HASH, Hash);
    dynamic(DT_RELA, Rela);
    dynamic(DT_RELASZ, 24 * (r.imports + l.nabs));
    dynamic(DT_RELAENT, 24);
    dynamic(DT_FLAGS, DF_BIND_NOW);
    dynamic(DT_FLAGS_1, DF_1_NOW | DF_1_PIE);
    dynamic(DT_DEBUG, 0);
    dynamic(DT_NULL, 0);
    // AArch64 Linux entry. rtld_fini arrives in x0, argc and argv on the stack.
    unsigned delta = r.main_pc - (Entry + 6 * 4);
    unsigned start[] = {0xaa1f03fd,
                        0xaa1f03fe,
                        0xaa0003e5,
                        0xf94003e1,
                        0x910023e2,
                        0x910003e6,
                        0x10000000u | ((delta & 3) << 29) | ((delta >> 2) << 5),
                        0xaa1f03e3,
                        0xaa1f03e4,
                        0x94000000u | ((Stubs - (Entry + 9 * 4)) / 4),
                        0xd4200000};
    for (unsigned i = 0; i < sizeof(start) / 4; ++i)
        put(r.image + Entry + 4 * i, start[i]);
    unsigned length = 0;
    do {
        r.image[Header + length] = in.loader[length];
    } while (in.loader[length++]);
    Elf64_Ehdr h{};
    h.e_ident[0] = 0x7f;
    h.e_ident[1] = 'E';
    h.e_ident[2] = 'L';
    h.e_ident[3] = 'F';
    h.e_ident[EI_CLASS] = ELFCLASS64;
    h.e_ident[EI_DATA] = ELFDATA2LSB;
    h.e_ident[EI_VERSION] = EV_CURRENT;
    h.e_type = ET_DYN;
    h.e_machine = EM_AARCH64;
    h.e_version = 1;
    h.e_entry = Entry;
    h.e_ehsize = 64;
    h.e_phoff = 64;
    h.e_phentsize = 56;
    h.e_phnum = 8;
    h.e_shoff = 1024;
    h.e_shnum = 7;
    h.e_shstrndx = 1;
    h.e_shentsize = 64;
    put(r.image, h);
    auto ph = [&](unsigned i, unsigned type, unsigned flags, unsigned off, unsigned sz, unsigned mem,
                  unsigned align) {
        Elf64_Phdr p{type, flags, off, off, off, sz, mem, align};
        put(r.image + 64 + 56 * i, p);
    };
    ph(0, PT_PHDR, PF_R, 64, 448, 448, 8);
    ph(1, PT_INTERP, PF_R, Header, length, length, 1);
    ph(2, PT_LOAD, PF_R | PF_X, 0, l.rw, l.rw, Page);
    ph(3, PT_LOAD, PF_R | PF_W, l.rw, r.size - l.rw, Page, Page);
    ph(4, PT_DYNAMIC, PF_R | PF_W, l.dyn, l.dynsize, l.dynsize, 8);
    ph(5, PT_GNU_EH_FRAME, PF_R, l.hdr, 12 + 8 * r.fdes, 12 + 8 * r.fdes, 4);
    ph(6, PT_GNU_STACK, PF_R | PF_W, 0, 0, 0, 16);
    ph(7, PT_GNU_RELRO, PF_R, l.rw, r.size - l.rw, Page, 1);
    unsigned names = 1536, at = names + 1;
    auto sh = [&](unsigned i, const char *name, unsigned type, unsigned flags, unsigned off, unsigned sz,
                  unsigned link, unsigned entsize) {
        Elf64_Shdr s{};
        s.sh_name = at - names;
        do {
            r.image[at++] = *name;
        } while (*name++);
        s.sh_type = type;
        s.sh_flags = flags;
        s.sh_addr = flags ? off : 0;
        s.sh_offset = off;
        s.sh_size = sz;
        s.sh_addralign = (type == SHT_STRTAB) ? 1 : 8;
        s.sh_entsize = entsize;
        s.sh_link = link;
        if (type == SHT_DYNSYM)
            s.sh_info = 1;
        put(r.image + 1024 + i * 64, s);
    };
    sh(2, ".dynstr", SHT_STRTAB, SHF_ALLOC, Strings, l.strsize, 0, 0);
    sh(3, ".dynsym", SHT_DYNSYM, SHF_ALLOC, Symbols, 24 * (1 + r.imports), 2, 24);
    sh(4, ".rela.dyn", SHT_RELA, SHF_ALLOC, Rela, 24 * (r.imports + l.nabs), 3, 24);
    sh(5, ".dynamic", SHT_DYNAMIC, SHF_ALLOC | SHF_WRITE, l.dyn, l.dynsize, 2, 16);
    sh(6, ".eh_frame", SHT_PROGBITS, SHF_ALLOC, l.eh, l.hdr - l.eh, 0, 0);
    sh(1, ".shstrtab", SHT_STRTAB, 0, names, at - names + 10, 0, 0);
    put(r.image + l.hdr, 0x3b031b01u);
    put(r.image + l.hdr + 4, l.eh - (l.hdr + 4));
    put(r.image + l.hdr + 8, r.fdes);
}
D void materialize(Link &l, unsigned id) {
    if (l.out.error)
        return;
    unsigned i = id / (32 * 128), sec = (id / 128) % 32;
    if (i >= l.out.objects || !l.base[i][sec])
        return;
    auto &o = l.obj[i];
    auto &s = o.sh[sec];
    for (unsigned j = id % 128; j < s.sh_size; j += 128)
        l.out.image[l.base[i][sec] + j] = o.blob.data[s.sh_offset + j];
}
D void relocate(Link &l, unsigned id) {
    if (failed(l))
        return;
    unsigned i = id / (32 * 128), sec = (id / 128) % 32;
    if (i >= l.out.objects)
        return;
    auto &o = l.obj[i];
    if (sec >= o.count)
        return;
    auto &sh = o.sh[sec];
    if (sh.sh_type != SHT_RELA)
        return;
    auto &target = o.sh[sh.sh_info];
    auto &r = l.out;
    for (unsigned j = id % 128; j < sh.sh_size / 24; j += 128) {
        auto rel = load<Elf64_Rela>(o.blob.data + sh.sh_offset + 24 * j);
        unsigned kind = ELF64_R_TYPE(rel.r_info), sym = ELF64_R_SYM(rel.r_info);
        unsigned width = kind == R_AARCH64_ABS64 ? 8 : 4;
        if (sym >= o.nsym || target.sh_size < width || rel.r_offset > target.sh_size - width ||
            rel.r_addend < 0 || rel.r_addend >= Limit) {
            fail(l, 18);
            return;
        }
        unsigned pc = l.base[i][sh.sh_info] + rel.r_offset;
        auto &t = l.targets[i][sym];
        unsigned v = t.pc + unsigned(rel.r_addend);
        if (!t.pc || v >= r.size || (t.external && rel.r_addend)) {
            fail(l, 19);
            return;
        }
        Byte *ptr = r.image + pc;
        unsigned ins = word(ptr);
        if ((kind == R_AARCH64_ABS64) != bool(target.sh_flags & SHF_WRITE)) {
            fail(l, 20);
            return;
        }
        if (kind == R_AARCH64_ABS64) {
            if (pc & 7) {
                fail(l, 21);
                return;
            }
            Elf64_Rela fix{};
            fix.r_offset = pc;
            fix.r_info =
                t.external ? ELF64_R_INFO(uint64_t(t.slot + 1), R_AARCH64_ABS64) : R_AARCH64_RELATIVE;
            fix.r_addend = t.external ? 0 : v;
            put(r.image + Rela + 24 * (r.imports + l.absBase[i][sec] + j), fix);
        } else if (kind == R_AARCH64_PREL32) {
            put(ptr, v - pc);
        } else if (kind == R_AARCH64_CALL26) {
            if ((ins & 0xfc000000) != 0x94000000 || (v | pc) & 3) {
                fail(l, 22);
                return;
            }
            put(ptr, 0x94000000u | (((v - pc) >> 2) & 0x03ffffff));
        } else if (kind == R_AARCH64_ADR_PREL_PG_HI21) {
            if ((ins & 0x9f000000) != 0x90000000) {
                fail(l, 23);
                return;
            }
            if (t.external)
                v = l.got + 8 * t.slot;
            unsigned d = (v >> 12) - (pc >> 12);
            put(ptr, (ins & 0x9f00001f) | ((d & 3) << 29) | (((d >> 2) & 0x7ffff) << 5));
        } else if (kind == R_AARCH64_ADD_ABS_LO12_NC) {
            if ((ins & 0xffc00000) != 0x91000000) {
                fail(l, 24);
                return;
            }
            put(ptr, t.external ? (0xf9400000u | (ins & 1023) | ((((l.got + 8 * t.slot) & 4095) >> 3) << 10))
                                : ((ins & 0xffc003ff) | ((v & 4095) << 10)));
        } else {
            fail(l, 25);
            return;
        }
    }
}

D void unwind(Link &l, unsigned id) {
    auto &r = l.out;
    if (failed(l) || id >= r.fdes)
        return;
    unsigned pos = l.frame[id];
    auto pc = [&](unsigned at) { return at + 8 + word(r.image + at + 8); };
    unsigned here = pc(pos), rank = 0;
    if (here < Code || here >= l.eh) {
        fail(l, 26);
        return;
    }
    for (unsigned j = 0; j < r.fdes; ++j) {
        unsigned other = pc(l.frame[j]);
        if (other == here && j != id) {
            fail(l, 27);
            return;
        }
        rank += other < here;
    }
    put(r.image + l.hdr + 12 + 8 * rank, here - l.hdr);
    put(r.image + l.hdr + 16 + 8 * rank, pos - l.hdr);
}
} // namespace pie
