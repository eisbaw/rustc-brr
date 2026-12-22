#pragma once
#include "model.cuh"
namespace front {
// Infer the Item substitution for Iterator::position from a chain of
// borrowed string iterators. Derive each receiver from its declaration.
enum Receiver : U { Unresolved, Chars, Str, Bytes };
DEVICE U receiver(Resolve q, const Scope &scope, const Tree &t, U i) {
    U calls[16], count = 0;
    for (U step = 0; i && step < 32; ++step) {
        auto x = t.nodes[i];
        if (x.op == MethodCall && x.child && !t.nodes[x.child].next) {
            if (count == 16)
                return Unresolved;
            calls[count++] = x.token;
            i = x.child;
            continue;
        }
        if (x.op != PathExpr || x.first != x.token)
            return Unresolved;
        U def = q.a.resolved[x.token];
        if (!def)
            return Unresolved;
        if (q.a.nodes[def].role == syntax::Local) {
            i = 0;
            for (U k = 1; k <= t.count; ++k) {
                auto p = t.nodes[k];
                if (p.op != LetExpr || !p.child)
                    continue;
                auto pattern = t.nodes[p.child];
                if (pattern.op == PatternExpr && pattern.token == def && pattern.first == pattern.last &&
                    pattern.next && !t.nodes[pattern.next].next)
                    i = pattern.next;
            }
            continue;
        }
        if (q.a.nodes[def].role != syntax::Parameter || q.kind(def + 1) != ':' || q.kind(def + 2) != '&')
            return Unresolved;
        U ty = def + 3;
        ty += q.word(ty, "mut");
        U type = Unresolved;
        if (q.word(ty, "str"))
            type = Str;
        if (q.word(ty, "Chars") && q.kind(ty + 1) == '<' && q.kind(ty + 2) == Lifetime &&
            q.kind(ty + 3) == '>') {
            if (scope.chars[q.file(def)] == 1)
                type = Chars;
        }
        while (count) {
            U call = calls[--count];
            if (type == Chars && q.word(call, "as_str"))
                type = Str;
            else if (type == Str && q.word(call, "bytes"))
                type = Bytes;
            else if (type == Str && q.word(call, "chars"))
                type = Chars;
            else
                return Unresolved;
        }
        return type;
    }
    return Unresolved;
}
DEVICE void closure(Resolve q, U id, Workspace &w) {
    auto f = q.a.out.body[id];
    if (f.kind != Closure || !f.parent || f.value != f.params + 3 || q.kind(f.params + 1) != Name)
        return;
    const auto &t = w.jobs[f.parent].t;
    if (!t.root)
        return;
    for (U i = 1; i <= t.count; ++i) {
        auto x = t.nodes[i];
        auto arg = t.nodes[t.nodes[x.child].next];
        if (x.op != MethodCall || !q.word(x.token, "position") || arg.op != ClosureExpr ||
            arg.token != f.params || arg.next)
            continue;
        U type = receiver(q, w.scope, t, x.child);
        if (type == Bytes || type == Chars)
            w.jobs[id].sig = {f.params + 1, type == Bytes ? U8 : Char, Bool, 0};
    }
}
} // namespace front
