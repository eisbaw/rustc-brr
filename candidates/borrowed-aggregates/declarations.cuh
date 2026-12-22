#pragma once
#include "../resident-analysis/native.cuh"

namespace aggregate {

// QIN4 contains the ordinary common image followed by a declaration suffix.
// The optional QIN3 control is joined on dense HIR ids, never on source names.
struct Candidate {
    U crate, method, owner, trait, name, path, receiver, signature, visible;
};
struct Declaration {
    U def, module, visibility, description;
};

enum Ty : U {
    Invalid,
    Bool,
    Char,
    Usize,
    Str,
    Record,
    Shared,
    Mut,
    Chars,
    RefChars,
    MutChars,
    Option,
    Branch,
    Residual,
    Never,
    FnBranch,
    FnResidual,
    FnSome,
    Unit
};
enum Adjustment : U { Plain, Deref, Reborrow, AutoShared, AutoMut, Coerce };
enum Substitution : U { Empty, Scalar, Iter, Erased };
struct Evidence {
    Ty before, after;
    Adjustment adjustment;
    U crate, method;
    Substitution substitution;
    U field;
};

struct Signature {
    U record; // dense struct declaration
    Ty param[2], result;
};

// Core DefIndices are part of the intrinsic ABI of this specific *pinned*
// stock sysroot. Reject another core hash even if the spelling agrees.
enum Core : U {
    StringChars = 47451,
    OptionDecl = 44817,
    Some = 44822,
    Continue = 40890,
    Break = 40893,
    TryBranch = 5127,
    FromResidual = 5130,
    AsStr = 16707,
    Next = 11309,
    Nth = 11329,
    Clone = 3789,
    UnwrapOr = 12122,
    StrLen = 48189,
    StrEmpty = 48190,
    StrChars = 17443
};

struct Query : Image {
    const HostType *control;

    HD const U *suffix() const { return reinterpret_cast<const U *>(text(0)) + (p[7] + 3) / 4; }
    HD const Declaration &decl(U i) const { return reinterpret_cast<const Declaration *>(suffix() + 1)[i]; }
    HD const Candidate &candidate(U i) const {
        return reinterpret_cast<const Candidate *>(&decl(0) + p[3])[i];
    }
    HD bool kind(U i, const char *s) const { return eq(node(i).kind, s); }
    HD U edge(U i, U j = 0) const { return j < syntax(i).count ? edges(i)[j] : 0; }
    HD bool core(U crate) const {
        for (U j = 0; j < p[1]; ++j) {
            const U *c = p + 11 + 5 * j;
            if (crate == c[0])
                return eq(c[3], "core") &&
                       eq(c[4], "Svh { hash: Fingerprint(1130196784395166057, 1466171213824116318) }");
        }
        return false;
    }
    HD bool intrinsic(U i, Core definition) const {
        auto n = node(i);
        return n.target == 1 && n.index == definition && core(n.crate);
    }
    HD bool visible(U site, Candidate c) const {
        if (!c.trait)
            return true;
        auto n = node(site);
        auto list = arguments() + 3 * p[5] + 3 * n.first_trait;
        for (U j = 0; j < n.traits; ++j, list += 3)
            if (list[0] == site && list[1] == c.crate && list[2] == c.owner)
                return true;
        return false;
    }
    HD bool allows(U i, U crate, U method) const {
        return !control || (control[i].crate == crate && control[i].method == method);
    }
    HD Candidate resolve(U site, Ty self) const {
        Candidate found{};
        auto name = node(edge(site)).name;
        for (U j = 0; j < *suffix(); ++j) {
            auto c = candidate(j);
            if (name != c.name || !core(c.crate) || !allows(site, c.crate, c.method) || !visible(site, c))
                continue;
            bool applicable =
                ((self == Chars || self == MutChars) &&
                 (c.method == AsStr || c.method == Clone || c.method == Next || c.method == Nth)) ||
                (self == Str && (c.method == StrLen || c.method == StrEmpty || c.method == StrChars)) ||
                (self == Option && c.method == UnwrapOr);
            if (applicable) {
                if (found.method)
                    return {};
                found = c;
            }
        }
        return found;
    }
    HD Ty type(U i, U record) const {
        auto n = node(i);
        if (!kind(i, "Ty"))
            return Invalid;
        if (op(i, "Ref") && syntax(i).count == 2) {
            auto t = node(edge(i, 1));
            if (t.target == 6 && eq(t.index, "PrimTy(Str)") && syntax(i).tag == 1)
                return Str;
            if (record && t.target == 4 && !t.crate && owner(t.index) && owner(t.index) == impl_of(i))
                return syntax(i).tag == 1 ? Shared : Mut;
            return Invalid;
        }
        if (!op(i, "Path"))
            return Invalid;
        if (n.target == 6)
            return eq(n.index, "PrimTy(Uint(usize))") ? Usize
                   : syntax(i).tag == 1               ? Bool
                   : syntax(i).tag == 2               ? Char
                                                      : Invalid;
        if (intrinsic(i, StringChars))
            return Chars;
        if (intrinsic(i, OptionDecl)) {
            for (U k = 0; k < p[5]; ++k) {
                auto a = arguments() + 3 * k;
                if (node(a[0]).parent == i && kind(a[1], "Ty") && syntax(a[1]).tag == 2 && op(a[1], "Path"))
                    return Option;
            }
        }
        if (record && n.target == 1 && !n.crate && owner(n.index) == record)
            return Record;
        return Invalid;
    }
    HD U impl_of(U i) const { return node(owner(node(i).owner)).parent; }
    HD Signature signature(U j) const {
        auto b = body(j);
        auto d = syntax(b.decl);
        if (eq(b.kind, "Const") && d.count == 1 && op(b.value, "Lit") && type(edge(b.decl), 0) == Char &&
            syntax(b.value).tag == 2)
            return {0, {}, Char};
        if (!eq(b.kind, "AssocFn") || b.params > 2 || !b.params || d.count != 2 * b.params + 1 + d.low ||
            !d.tag || d.high)
            return {};
        for (U k = d.count - d.low; k < d.count; ++k)
            if (!op(edge(b.decl, k), "Elided"))
                return {};
        auto impl = owner(b.parent);
        if (!eq(decl(impl).description, "Impl { of_trait: false }"))
            return {};
        U target = node(impl).aux;
        if (target >= p[3] || node(target).target != 1 || node(target).crate)
            return {};
        U record = owner(node(target).index);
        if (syntax(record).tag != 4 || syntax(record).count != 2 ||
            type(edge(edge(record, 0)), record) != Usize || type(edge(edge(record, 1)), record) != Chars)
            return {};
        Signature s{record};
        for (U k = 0; k < b.params; ++k)
            s.param[k] = type(edge(b.decl, 2 * k + 1), record);
        if ((s.param[0] != Shared && s.param[0] != Mut && s.param[0] != Str) ||
            (b.params == 2 && (s.param[1] != Bool && s.param[1] != Usize)))
            return {};
        s.result = type(edge(b.decl, b.params * 2), record);
        return s;
    }
};
} // namespace aggregate
