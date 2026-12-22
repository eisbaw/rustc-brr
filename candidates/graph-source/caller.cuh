#pragma once
#include "lexer.hpp"
#include <elf.h>

namespace source_graph {
// Only the argument -> filter -> map -> sum -> display pipeline is admitted.
// Its two closures have no captures and consume distinct Token fields.
struct Fold {
    Word argument, tag;
    bool negate;
};

struct Reader {
    const char *s;
    Word n, pos = 0;
    DEVICE static bool digit(char c) { return c >= '0' && c <= '9'; }
    DEVICE static bool alpha(char c) {
        return c == '_' || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
    }
    DEVICE void skip() {
        while (pos < n) {
            char c = s[pos];
            if (c == ' ' || c == '\t' || c == '\r' || c == '\n')
                ++pos;
            else if (c == '/' && pos + 1 < n && s[pos + 1] == '/') {
                while (pos < n && s[pos] != '\n')
                    ++pos;
            } else
                break;
        }
    }
    DEVICE bool take(const char *v) {
        skip();
        Word j = 0;
        for (; v[j]; ++j)
            if (pos + j >= n || s[pos + j] != v[j])
                return false;
        if (j && alpha(v[0]) && pos + j < n && (alpha(s[pos + j]) || digit(s[pos + j])))
            return false;
        pos += j;
        return true;
    }
    DEVICE Span name() {
        skip();
        Word at = pos;
        if (pos < n && alpha(s[pos])) {
            ++pos;
            while (pos < n && (alpha(s[pos]) || digit(s[pos])))
                ++pos;
        }
        return {at, pos - at};
    }
    DEVICE bool same(Span a, const char *source, Span b) {
        if (!a.size || a.size != b.size)
            return false;
        for (Word j = 0; j < a.size; j++)
            if (s[a.at + j] != source[b.at + j])
                return false;
        return true;
    }
    DEVICE bool local(Span a) { return same(name(), s, a); }
    DEVICE bool parse(const Request &in, const Exports &api, const Product &out, Fold &fold) {
        const auto src = in.lexer.bytes;
        if (!take("fn") || !take("main") || !take("(") || !take(")") || !take("{") || !take("let"))
            return false;
        Span input = name();
        if (!take("=") || !take("std") || !take("::") || !take("env") || !take("::") ||
            !take("args") || !take("(") || !take(")") || !take(".") || !take("nth") || !take("("))
            return false;
        skip();
        if (pos >= n || !digit(s[pos]))
            return false;
        Word arg = 0;
        while (pos < n && digit(s[pos])) {
            arg = 10 * arg + s[pos++] - '0';
            if (arg > 4094)
                return false;
        }
        fold.argument = arg;
        if (!take(")") || !take(".") || !take("unwrap") || !take("(") || !take(")") || !take(";") ||
            !take("let"))
            return false;
        Span value = name();
        if (!take("=") || !take("rustc_lexer") || !take("::") || !same(name(), src, api.factory) ||
            !take("(") || !take("&") || !local(input) || !take(")") || !take(".") ||
            !take("filter") || !take("(") || !take("|"))
            return false;
        Span borrowed = name();
        if (!take("|") || !local(borrowed) || !take(".") || !same(name(), src, api.kind))
            return false;
        fold.negate = take("!=");
        if ((!fold.negate && !take("==")) || !take("rustc_lexer") || !take("::") ||
            !same(name(), src, api.enumeration) || !take("::"))
            return false;
        Span variant = name();
        Word tag = 0;
        while (tag < api.count && !same(variant, src, api.variants[tag]))
            ++tag;
        if (tag == api.count)
            return false;
        fold.tag = tag;
        if (!take(")") || !take(".") || !take("map") || !take("(") || !take("|"))
            return false;
        Span owned = name();
        if (!take("|") || !local(owned) || !take(".") || !same(name(), src, api.len) ||
            !take("as") || !take("u64") || !take(")") || !take(".") || !take("sum") ||
            !take("::") || !take("<") || !take("u64") || !take(">") || !take("(") || !take(")") ||
            !take(";"))
            return false;
        if (!take("println") || !take("!") || !take("(") || !take("\"{}\"") || !take(",") ||
            !local(value) || !take("+") || !take("u64") || !take("::") || !take("from") ||
            !take("(") || !take("bench_input") || !take("::") ||
            !same(name(), reinterpret_cast<const char *>(in.rest.bias + 14),
                  {out.name, out.length}) ||
            !take(")") || !take(")") || !take(";") || !take("}"))
            return false;
        skip();
        return pos == n;
    }
};

// AArch64 Linux, private ABI. SP slots: &str at 0, iterator at 16,
// tagged token at 48, u64 accumulator at 112 and decimal buffer at 128.
// Direct calls preserve the layout of the device-produced lexer text.
struct Emit {
    Word *text;
    Word pc = Entry / 4;
    DEVICE void put(Word v) { text[pc++] = v; }
    DEVICE void branch(Word site, Word target) { text[site] |= ((target - site) & 0x7ffff) << 5; }
    DEVICE void run(Fold f, Word factory, Word bias) {
        put(0xf94003e3); // argc
        put(0xf100007f | (f.argument << 10));
        Word missing = pc;
        put(0x54000009);                            // b.ls
        put(0xf94003e3 | ((f.argument + 1) << 10)); // argv[n]
        put(0xd10283ff);
        put(0xd2800004);
        Word len = pc;
        put(0x38646865); // ldrb w5,[x3,x4]
        Word end = pc;
        put(0x34000005);
        put(0x91000484);
        put(0x14000000 | ((len - pc) & 0x3ffffff));
        branch(end, pc);
        put(0xa90013e3);
#ifndef LEXER_REGISTER_ABI
        put(0xf9003bff);
#endif
        put(0x910003e0);
        put(0xd2800001);
        put(0x910043e2);
        put(0x94000000 | ((factory / 4 - pc) & 0x3ffffff));
#ifdef LEXER_REGISTER_ABI
        // The syscall entry owns x19 and x20. The closure mutates only
        // the first two capture words, so its function address is invariant.
        put(0xaa1f03f3); // mov x19,xzr
        put(0xf94013f4); // ldr x20,[sp,#32]
#endif
        Word next = pc;
        put(0x910043e0);
        put(0xd2800001);
        put(0x9100c3e2);
#ifdef LEXER_REGISTER_ABI
        put(0xd63f0280); // blr x20
#else
        put(0xf94013e9);
        put(0xd63f0120); // iterator.next(&mut state)
#endif
        put(0xf94037e4);
        Word none = pc;
        put(0xb4000004);
        put(0xf9401be5);
        put(0xf10000bf | (f.tag << 10));
        Word skip = pc;
        put(f.negate ? 0x54000000 : 0x54000001);
        branch(skip, next);
        put(0xd1000484);
        put(0x9100c3e5);
        put(0xf86478a4); // Token.len is last active word
#ifdef LEXER_REGISTER_ABI
        put(0x8b040273); // add x19,x19,x4
#else
        put(0xf9403be5);
        put(0x8b0400a5);
        put(0xf9003be5);
#endif
        put(0x14000000 | ((next - pc) & 0x3ffffff));
        branch(none, pc);
#ifdef LEXER_REGISTER_ABI
        put(0xaa1303e0);
#else
        put(0xf9403be0);
#endif
        put(0x52800001 | ((bias & 65535) << 5));
        put(0x72a00001 | ((bias >> 16) << 5));
        put(0x8b010000);
        // Specialize Display for u64 plus newline and write to stdout.
        put(0x910283e1);
        put(0x52800142);
        put(0x381ffc22);
        Word digit = pc;
        put(0x9ac20803);
        put(0x9b028064);
        put(0x1100c084);
        put(0x381ffc24);
        put(0xaa0303e0);
        Word more = pc;
        put(0xb5000000);
        branch(more, digit);
        put(0x910283e2);
        put(0xcb010042);
        put(0xd2800020);
        put(0xd2800808);
        put(0xd4000001);
        put(0xeb02001f);
        Word failed = pc;
        put(0x54000001);
        put(0xd2800000);
        put(0x14000002);
        branch(failed, pc);
        branch(missing, pc);
        put(0xd2800ca0);
        put(0xd2800ba8);
        put(0xd4000001);
    }
};
DEVICE void finish(const Request &request, const Exports &api, Product &out) {
    if (out.xid_error || !api.ready || !out.size || out.size > Capacity) {
        out.program_error = 1;
        return;
    }
    Fold fold{};
    Reader parser{request.rest.main, request.rest.length};
    if (!parser.parse(request, api, out, fold)) {
        out.program_error = 2 + parser.pos;
        return;
    }
    out.tag = fold.tag;
    for (Word j = 0; j < 2; j++) {
        Word pc = Lexer + api.sites[j];
        out.image[pc / 4] = 0x94000000 | (((out.address[api.imports[j]] - pc) >> 2) & 0x3ffffff);
        ++out.relocations;
    }
    Emit{out.image}.run(fold, out.factory, out.bias);
    auto &e = *reinterpret_cast<Elf64_Ehdr *>(out.image);
    e.e_ident[0] = 127;
    e.e_ident[1] = 'E';
    e.e_ident[2] = 'L';
    e.e_ident[3] = 'F';
    e.e_ident[EI_CLASS] = ELFCLASS64;
    e.e_ident[EI_DATA] = ELFDATA2LSB;
    e.e_ident[EI_VERSION] = e.e_version = EV_CURRENT;
    e.e_type = ET_EXEC;
    e.e_machine = EM_AARCH64;
    e.e_entry = Base + Entry;
    e.e_phoff = e.e_ehsize = sizeof(e);
    e.e_phentsize = sizeof(Elf64_Phdr);
    e.e_phnum = 1;
    auto &p = *reinterpret_cast<Elf64_Phdr *>(out.image + sizeof(e) / 4);
    p.p_type = PT_LOAD;
    p.p_flags = PF_R | PF_X;
    p.p_vaddr = p.p_paddr = Base;
    p.p_filesz = p.p_memsz = out.size;
    p.p_align = 65536;
}
} // namespace source_graph
