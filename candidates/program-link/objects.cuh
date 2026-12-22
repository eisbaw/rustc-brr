#pragma once
#include <elf.h>

namespace pie {
struct Blob {
    const unsigned char *data;
    unsigned size;
};

// ar promises only two-byte alignment. No ELF pointer, including the first
// header of a member, can safely be assumed to have its native alignment.
template <class T> D T obj_load(const unsigned char *p) {
    T value;
    auto bytes = reinterpret_cast<unsigned char *>(&value);
    for (unsigned i = 0; i < sizeof(T); ++i)
        bytes[i] = p[i];
    return value;
}

D bool obj_span(Elf64_Xword at, Elf64_Xword bytes, Elf64_Xword limit) {
    return at <= limit && bytes <= limit - at;
}

struct Object {
    Blob blob;
    Elf64_Shdr sh[32];
    unsigned count, symtab, nsym;

    D Elf64_Sym symbol(unsigned index) const {
        return obj_load<Elf64_Sym>(blob.data + sh[symtab].sh_offset + sizeof(Elf64_Sym) * index);
    }
    D const char *name(unsigned sym) const {
        const auto &strings = sh[sh[symtab].sh_link];
        return reinterpret_cast<const char *>(blob.data + strings.sh_offset + symbol(sym).st_name);
    }
    D const char *section(unsigned sec) const {
        unsigned strings = obj_load<Elf64_Ehdr>(blob.data).e_shstrndx;
        return reinterpret_cast<const char *>(blob.data + sh[strings].sh_offset + sh[sec].sh_name);
    }
};

D bool obj_relocations(const Object &o, const Elf64_Shdr &table) {
    if (table.sh_link != o.symtab || !table.sh_info || table.sh_info >= o.count ||
        table.sh_entsize != sizeof(Elf64_Rela) || table.sh_size % sizeof(Elf64_Rela))
        return false;
    const auto &target = o.sh[table.sh_info];
    if (target.sh_type != SHT_PROGBITS || !(target.sh_flags & SHF_ALLOC))
        return false;
    unsigned end = 0;
    for (unsigned i = 0; i < table.sh_size; i += sizeof(Elf64_Rela)) {
        auto r = obj_load<Elf64_Rela>(o.blob.data + table.sh_offset + i);
        unsigned sym = ELF64_R_SYM(r.r_info), type = ELF64_R_TYPE(r.r_info);
        if (!sym || sym >= o.nsym)
            return false;
        unsigned sec = o.symbol(sym).st_shndx;
        if (sec && (sec >= o.count || !(o.sh[sec].sh_flags & SHF_ALLOC)))
            return false;
        // The personality and LSDA displacements in .eh_frame are unaligned.
        if (type != R_AARCH64_PREL32 && type != R_AARCH64_ABS64 && type != R_AARCH64_CALL26 &&
            type != R_AARCH64_ADR_PREL_PG_HI21 && type != R_AARCH64_ADD_ABS_LO12_NC)
            return false;
        unsigned width = type == R_AARCH64_ABS64 ? 8 : 4;
        if (r.r_offset < end || !obj_span(r.r_offset, width, target.sh_size))
            return false;
        end = r.r_offset + width;
    }
    return true;
}

// Pinned little-endian AArch64 ET_REL subset. Validate both string tables
// before exposing any C string and every symbol before walking relocations.
D bool parse(Blob input, Object &out) {
    if (!input.data || input.size < sizeof(Elf64_Ehdr))
        return false;
    auto h = obj_load<Elf64_Ehdr>(input.data);
    if (h.e_ident[0] != ELFMAG0 || h.e_ident[1] != ELFMAG1 || h.e_ident[2] != ELFMAG2 ||
        h.e_ident[3] != ELFMAG3 || h.e_ident[EI_CLASS] != ELFCLASS64 || h.e_ident[EI_DATA] != ELFDATA2LSB ||
        h.e_ident[EI_VERSION] != EV_CURRENT || h.e_version != EV_CURRENT || h.e_type != ET_REL ||
        h.e_machine != EM_AARCH64 || h.e_phnum || h.e_ehsize != sizeof(h) ||
        h.e_shentsize != sizeof(Elf64_Shdr) || h.e_shoff < sizeof(h) || h.e_shnum > 32 ||
        h.e_shstrndx >= h.e_shnum || !obj_span(h.e_shoff, h.e_shnum * sizeof(Elf64_Shdr), input.size))
        return false;
    out.blob = input;
    out.count = h.e_shnum;
    out.symtab = 0;
    for (unsigned i = 0; i < out.count; ++i) {
        auto &s = out.sh[i];
        s = obj_load<Elf64_Shdr>(input.data + h.e_shoff + i * sizeof(Elf64_Shdr));
        if (!obj_span(s.sh_offset, s.sh_size, input.size) || s.sh_link >= out.count ||
            (s.sh_addralign & (s.sh_addralign - 1)) || s.sh_addralign > input.size)
            return false;
        if (!i) {
            if (s.sh_type != SHT_NULL || s.sh_size)
                return false;
        } else if (s.sh_type == SHT_STRTAB) {
            if (!s.sh_size || input.data[s.sh_offset] || input.data[s.sh_offset + s.sh_size - 1])
                return false;
        } else if (s.sh_type == SHT_SYMTAB) {
            if (out.symtab || s.sh_entsize != sizeof(Elf64_Sym) || s.sh_size % sizeof(Elf64_Sym))
                return false;
            out.symtab = i;
        } else if (s.sh_type != SHT_PROGBITS && s.sh_type != SHT_RELA)
            return false;
    }
    const auto &names = out.sh[h.e_shstrndx];
    if (!out.symtab || names.sh_type != SHT_STRTAB)
        return false;
    const auto &table = out.sh[out.symtab];
    const auto &strings = out.sh[table.sh_link];
    out.nsym = table.sh_size / sizeof(Elf64_Sym);
    if (strings.sh_type != SHT_STRTAB || !table.sh_info || table.sh_info > out.nsym)
        return false;
    for (unsigned i = 0; i < out.nsym; ++i) {
        auto s = out.symbol(i);
        unsigned sec = s.st_shndx, bind = ELF64_ST_BIND(s.st_info);
        if (s.st_name >= strings.sh_size || (bind == STB_LOCAL) != (i < table.sh_info) ||
            (bind != STB_LOCAL && bind != STB_GLOBAL && bind != STB_WEAK) ||
            (bind != STB_LOCAL && !*out.name(i)))
            return false;
        if (!i) {
            if (sec || s.st_name || s.st_info || s.st_other || s.st_value || s.st_size)
                return false;
        } else if (sec == SHN_ABS) {
            if (ELF64_ST_TYPE(s.st_info) != STT_FILE || bind != STB_LOCAL)
                return false;
        } else if (sec == SHN_UNDEF) {
            if (bind == STB_LOCAL || s.st_value || s.st_size)
                return false;
        } else if (sec >= out.count || !obj_span(s.st_value, s.st_size, out.sh[sec].sh_size))
            return false;
    }
    unsigned relocated = 0;
    for (unsigned i = 0; i < out.count; ++i) {
        const auto &s = out.sh[i];
        if (s.sh_name >= names.sh_size || (s.sh_type == SHT_RELA && !obj_relocations(out, s)))
            return false;
        if (s.sh_type == SHT_RELA) {
            if (relocated & (1u << s.sh_info))
                return false;
            relocated |= 1u << s.sh_info;
        }
    }
    return true;
}

D bool obj_decimal(const unsigned char *p, unsigned width, unsigned &number) {
    number = 0;
    unsigned i = 0;
    for (; i < width && p[i] >= '0' && p[i] <= '9'; ++i) {
        unsigned digit = p[i] - '0';
        if (number > (~0u - digit) / 10)
            return false;
        number = number * 10 + digit;
    }
    if (!i)
        return false;
    while (i < width && p[i] == ' ')
        ++i;
    return i == width;
}

D bool obj_is(Blob name, const char *text) {
    for (unsigned i = 0; i < name.size; ++i)
        if (!text[i] || name.data[i] != text[i])
            return false;
    return !text[name.size];
}

// Ignore GNU's precomputed symbol index and Rust metadata. Rebuild the
// candidate set from the actual members, including GNU /offset filenames.
D bool obj_archive(Blob ar, Blob *members, unsigned &used, bool scalar = false) {
    if (!ar.data || ar.size < 8 || !obj_is({ar.data, 8}, "!<arch>\n"))
        return false;
    Blob strings{};
    unsigned prior = used, metadata = 0;
    for (unsigned at = 8; at < ar.size;) {
        if (ar.size - at < 60)
            return false;
        auto header = ar.data + at;
        unsigned n;
        if (header[58] != '`' || header[59] != '\n' || !obj_decimal(header + 48, 10, n))
            return false;
        at += 60;
        if (n > ar.size - at)
            return false;
        Blob file{ar.data + at, n};
        at += n;
        if ((n & 1) && (at == ar.size || ar.data[at++] != '\n'))
            return false;
        Blob name{header, 16};
        while (name.size && header[name.size - 1] == ' ')
            --name.size;
        if (obj_is(name, "/"))
            continue;
        if (obj_is(name, "//")) {
            if (strings.data)
                return false;
            strings = file;
            continue;
        }
        if (!name.size)
            return false;
        if (*header == '/') {
            unsigned pos;
            if (!obj_decimal(header + 1, name.size - 1, pos) || pos >= strings.size ||
                (pos && strings.data[pos - 1] != '\n'))
                return false;
            unsigned end = pos;
            while (end < strings.size && strings.data[end] != '\n')
                ++end;
            if (end == strings.size || end == pos || strings.data[end - 1] != '/')
                return false;
            name = {strings.data + pos, end - pos - 1};
        } else if (header[name.size - 1] == '/')
            --name.size;
        if (obj_is(name, "lib.rmeta") || obj_is(name, "lib.rmeta-link")) {
            if (scalar) {
                unsigned bit = obj_is(name, "lib.rmeta") ? 1 : 2;
                if ((metadata & bit) || n < sizeof(Elf64_Ehdr) || obj_load<unsigned>(file.data) != 0x464c457f)
                    return false;
                metadata |= bit;
            }
            continue;
        }
        if (used == 7 || name.size < 3 || name.data[name.size - 2] != '.' || name.data[name.size - 1] != 'o')
            return false;
        members[used++] = file;
    }
    // A native SRC5 constant has no code. Cargo imports its value from
    // metadata and the consumer materializes it before this link.
    return scalar ? used == prior && metadata == 3 : used > prior;
}

D bool obj_defines(const Object &o, const char *wanted) {
    for (unsigned i = o.sh[o.symtab].sh_info; i < o.nsym; ++i) {
        if (!o.symbol(i).st_shndx)
            continue;
        auto a = o.name(i), b = wanted;
        while (*a && *a == *b) {
            ++a;
            ++b;
        }
        if (*a == *b)
            return true;
    }
    return false;
}

D bool obj_needed(const Object *objects, unsigned count, const Object &candidate) {
    for (unsigned j = 0; j < count; ++j) {
        const auto &o = objects[j];
        for (unsigned i = o.sh[o.symtab].sh_info; i < o.nsym; ++i) {
            auto sym = o.symbol(i);
            if (sym.st_shndx || ELF64_ST_BIND(sym.st_info) != STB_GLOBAL)
                continue;
            auto wanted = o.name(i);
            if (!obj_defines(candidate, wanted))
                continue;
            unsigned k = 0;
            while (k < count && !obj_defines(objects[k], wanted))
                ++k;
            if (k == count)
                return true;
        }
    }
    return false;
}

D bool select(Blob consumer, Blob lexerArchive, Blob unicodeArchive, Blob benchArchive, Object *out,
              unsigned &count) {
    count = 0;
    Blob members[7];
    unsigned used = 0;
    if (!parse(consumer, out[0]) || !obj_archive(lexerArchive, members, used) ||
        !obj_archive(unicodeArchive, members, used))
        return false;
#ifdef GPU_GRAPH_XID
    constexpr bool scalar = true;
#else
    constexpr bool scalar = false;
#endif
    if (!obj_archive(benchArchive, members, used, scalar))
        return false;
    // The next output slot doubles as parsing scratch. Rescan until no new
    // strong import can pull in an earlier archive member.
    unsigned selected = 1, before;
    do {
        before = selected;
        for (unsigned i = 0; i < used; ++i) {
            if (!members[i].data)
                continue;
            if (!parse(members[i], out[selected]))
                return false;
            if (obj_needed(out, selected, out[selected])) {
                members[i].data = nullptr;
                ++selected;
            }
        }
    } while (selected != before);
    count = selected;
    return true;
}
} // namespace pie
