#pragma once
#include "lir.hpp"

namespace lir {
template<unsigned N> struct Row {
    U x[N];
    MIR_HD U operator[](U i) const { return x[i]; }
};

struct Node {
    U owner, local, parent, lo, hi, context, kind, op, name, aux;
    U resolution, crate, def, traits, ntraits, span_parent;
};
struct Body { U def, parent, root, item, value, params, kind; };
struct Site { U type, result, first, count; };
struct Type { U tag, aux, crate, def, first, count; };
struct Operands { U first, count, a, b, c; };
struct Owner { U def, parent, base, size, kind; };
struct Adjustment { U node, kind, aux, type, crate, def; };
struct Capture { U closure, slot, base, use, root, place, stored, first, count, mut, path, cause; };

MIR_HD inline bool equal(const char *a, const char *b) {
    while (*a && *a == *b) { ++a; ++b; }
    return *a == *b;
}
MIR_HD inline bool starts(const char *a, const char *s) {
    while (*s && *a == *s) { ++a; ++s; }
    return !*s;
}

// Only the framing of trusted local fork products is read before dispatch.
// Offsets in this descriptor are words relative to the single upload.
struct Layout {
    U owners, nodes, bodies, edges, adjustments, types, fields, bindings, patterns, captures;
    U owner, node, body, operand, edge, typed, strings, site, type, adj;
    U field, binding, pattern, capture, parameter;
};
struct Image {
    const U *p;
    Layout l;
    MIR_HD const char *text(U k) const { return reinterpret_cast<const char*>(p+l.strings)+k; }
#define TABLE(T,name,offset) MIR_HD const T &name(U j) const { return reinterpret_cast<const T*>(p+l.offset)[j]; }
    TABLE(Owner, owner, owner)
    TABLE(Node, node, node)
    TABLE(Body, body, body)
    TABLE(Operands, args, operand)
    TABLE(Row<12>, typed, typed)
    TABLE(Site, site, site)
    TABLE(Adjustment, adj, adj)
    TABLE(Capture, capture, capture)
    TABLE(Row<2>, field, field)
    TABLE(Row<5>, binding, binding)
    TABLE(Row<3>, pattern, pattern)
    TABLE(Row<3>, param, parameter)
#undef TABLE
    MIR_HD const Type &type(U id) const { return reinterpret_cast<const Type*>(p+l.type)[id-1]; }
    MIR_HD U child(U i, U j) const { return p[l.edge+args(i).first+j]; }
    MIR_HD bool kind(U i, const char *s) const { return equal(text(node(i).kind),s); }
    MIR_HD bool op(U i, const char *s) const { return equal(text(node(i).op),s); }
};
} // namespace lir
