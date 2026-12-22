#pragma once
#include "../lexer-front/core.cuh"

namespace graph {
using namespace front;

// Type identities in the device graph refer to the defining name token.
// This boundary handles local enums with unit and named-field variants.
// No offsets, discriminants or trait selections come from the host.
enum Trait : U { CopyTrait = 1, CloneTrait, EqualTrait, TotalEq, PartialOrder, TotalOrder, Format };
constexpr U MachineSize = 8, Ordering = 9, OptionalOrdering = 10, FormatResult = 11;
constexpr U MaxVariants = 96, MaxFields = 128, MaxNesting = 16;
struct Field {
    U name, type;
};
struct Variant {
    U name, begin, end;
};
struct Shape {
    U name, traits, variants, fields, error;
    Variant arm[MaxVariants];
    Field field[MaxFields];
};
struct Graph : Workspace {
    Shape types[MaxBodies];
};

DEVICE U trait(Resolve q, U i) {
    return q.word(i, "Copy")         ? CopyTrait
           : q.word(i, "Clone")      ? CloneTrait
           : q.word(i, "PartialEq")  ? EqualTrait
           : q.word(i, "Eq")         ? TotalEq
           : q.word(i, "PartialOrd") ? PartialOrder
           : q.word(i, "Ord")        ? TotalOrder
           : q.word(i, "Debug")      ? Format
                                     : 0u;
}

DEVICE U nominal(Resolve q, const Scope &scope, U token) {
    U selected = 0;
    for (U i = 0; i < scope.count; i++) {
        U def = scope.enums[i];
        if (q.file(def) == q.file(token) && q.equal(token, def)) {
            if (selected)
                return 0;
            selected = def;
        }
    }
    return selected ? EnumBase + selected : 0;
}

DEVICE U schema(Resolve q, const Scope &scope, Shape &s) {
    U name = s.name;
    if (nominal(q, scope, name) != EnumBase + name || q.kind(name + 1) != '{')
        return name;
    U item = q.visibility(name - 1);
    U attr = q.mate(item - 1);
    if (!attr || q.kind(attr) != '[' || !q.word(attr + 1, "derive") || q.kind(attr + 2) != '(')
        return name;
    U end = q.mate(attr + 2);
    for (U i = attr + 3; i < end; i += 2) {
        U t = trait(q, i);
        if (!t || (s.traits & (1u << t)) || (i + 1 < end && q.kind(i + 1) != ','))
            return i;
        s.traits |= 1u << t;
    }
    U stop = q.mate(name + 1);
    for (U i = name + 2; i < stop;) {
        if (q.kind(i) != Name || s.variants == MaxVariants)
            return i;
        for (U a = 0; a < s.variants; a++)
            if (q.equal(i, s.arm[a].name))
                return i;
        auto &v = s.arm[s.variants++];
        v = {i++, s.fields, s.fields};
        if (q.kind(i) == '{') {
            U last = q.mate(i);
            if (last == i + 1)
                return i;
            for (++i; i < last;) {
                if (s.fields == MaxFields || q.kind(i) != Name || q.kind(i + 1) != ':' ||
                    q.kind(i + 2) != Name)
                    return i;
                for (U k = v.begin; k < s.fields; k++)
                    if (q.equal(i, s.field[k].name))
                        return i;
                U ty = scalar(q, i + 2);
                if (q.word(i + 2, "usize"))
                    ty = MachineSize;
                if (!ty)
                    ty = nominal(q, scope, i + 2);
                if (!ty || ty == Char)
                    return i + 2;
                s.field[s.fields++] = {i, ty};
                i += 3;
                if (i != last && q.kind(i++) != ',')
                    return i - 1;
            }
            v.end = s.fields;
            ++i;
        }
        if (i != stop && q.kind(i++) != ',')
            return i - 1;
    }
    return s.variants ? 0 : name;
}

DEVICE void declare(Resolve q, Graph &g, U slot) {
    if (q.a.out.error != ~Wide(0) || g.scope.count > MaxBodies || slot >= g.scope.count)
        return;
    Shape &s = g.types[slot];
    s.name = g.scope.enums[slot];
    s.traits = s.variants = s.fields = 0;
    s.error = schema(q, g.scope, s);
}

// The field edges form a directed acyclic graph for the admitted by-value
// types. Require a concrete implementation at every vertex before lowering.
DEVICE const Shape *get(const Graph &g, U token) {
    if (g.scope.count <= MaxBodies)
        for (U n = 0; n < g.scope.count; n++)
            if (g.types[n].name == token)
                return &g.types[n];
    return nullptr;
}
DEVICE bool supports(const Shape &s, U t) {
    U need = 1u << t;
    if (t == CloneTrait || t == CopyTrait)
        need |= (1u << CloneTrait) | (1u << CopyTrait);
    if (t == TotalEq || t == TotalOrder || t == PartialOrder)
        need |= 1u << EqualTrait;
    if (t == TotalOrder)
        need |= (1u << PartialOrder) | (1u << TotalEq);
    return !s.error && (s.traits & need) == need;
}
} // namespace graph
