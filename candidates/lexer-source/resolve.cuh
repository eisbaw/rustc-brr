#pragma once
#include "owners.cuh"

namespace syntax {
// Name and scope edges are constructed in three passes. During binding lookup
// never overwrite the declaration table, since users can span many blocks.
struct Resolve : Parser {
    DEVICE bool binding(U i) const {
        return kind(i) == Name && !word(i, "mut") && !word(i, "ref") && !word(i, "_") &&
               kind(i - 1) != Path && kind(i + 1) != Path &&
               !(src.bytes[at(i)] >= 'A' && src.bytes[at(i)] <= 'Z');
    }
    DEVICE Node classify(U i, U known = MaxBodies + 1) const {
        U b = known > MaxBodies ? 0 : known;
        for (U j = 1; known > MaxBodies && j <= a.out.bodies; ++j) {
            const auto &v = a.out.body[j];
            if (i >= v.first && i <= v.last)
                b = j;
        }
        Node x{b, 0, 0, parent(i)};
        if (a.hidden[i])
            return {};
        if (!b) {
            if (word(i, "use"))
                x.role = Import;
            if (kind(i) == Lifetime)
                x.role = TypeLifetime;
            return x;
        }
        const auto &o = a.out.body[b];
        if (o.kind == Generated || i == o.symbol)
            return x;
        U k = kind(i);
        if (k == Lifetime)
            x.role = TypeLifetime;
        if (i < o.value) {
            if (i > o.params && binding(i) &&
                ((o.kind == Closure && i < o.value) ||
                 (parent(i) == o.params && (word(i, "self") || kind(i + 1) == ':'))))
                return {b, Parameter, i, o.last + 1};
            return x;
        }
        if (k == '&')
            return {b, word(i + 1, "mut") ? Mutable : Shared, 0, parent(i)};
        if (k == MatchArrow || k == '?' || k == Both || k == Either || word(i, "match") || word(i, "if") ||
            word(i, "while") || word(i, "loop"))
            return {b, Branch, 0, parent(i)};
        if (word(i, "return") || word(i, "break") || word(i, "continue"))
            return {b, Return, 0, parent(i)};
        if (k != Name)
            return x;
        if (kind(i + 1) == '!')
            return {b, Macro, 0, parent(i)};
        if (kind(i - 1) == '.')
            return {b, kind(i + 1) == '(' ? Call : Field, 0, parent(i)};
        if (binding(i)) {
            U j = word(i - 1, "mut") ? i - 2 : i - 1;
            if (word(j, "let")) {
                U end = mate(parent(i));
                if (word(j - 1, "while") || word(j - 1, "if"))
                    end = mate(find(i + 1, '{'));
                return {b, Local, i, end};
            }
            if (kind(parent(i)) == '(') {
                U list = parent(i);
                if (word(list - 1, "let"))
                    return {b, Local, i, mate(parent(list))};
                if (word(list - 2, "let"))
                    return {b, Pattern, i, mate(find(mate(list) + 1, '{'))};
            }
            // A match binding is visible in the guard and this arm only.
            U head = i;
            while (parent(head) && kind(parent(head)) == '(')
                head = parent(head);
            U left = head - 1;
            for (; left > o.value && kind(left) != ',' && kind(left) != '{' && kind(left) != '}'; --left)
                if (kind(left) == MatchArrow || word(left, "if") || kind(left) == '=' || kind(left) == ';')
                    break;
            if ((kind(left) == ',' || kind(left) == '{' || kind(left) == '}') && parent(head)) {
                U j = head;
                for (; j <= o.last && parent(j) == parent(head); ++j) {
                    if (kind(j) == MatchArrow) {
                        U end = kind(j + 1) == '{' ? mate(j + 1) : find(j + 1, ',');
                        if (!end)
                            end = mate(parent(head));
                        return {b, Pattern, i, end};
                    }
                    if (kind(j) == ',' || word(j, "let") || kind(j) == ';')
                        break;
                    if (open(kind(j)))
                        j = mate(j);
                }
            }
        }
        if (kind(i + 1) == '(')
            x.role = Call;
        return x;
    }
    DEVICE U lookup(U i) const {
        auto x = a.nodes[i];
        if (!x.body || kind(i) != Name || x.binding || x.role == Field || kind(i - 1) == '.' ||
            kind(i - 1) == Path)
            return 0;
        U root = x.body;
        while (root && a.out.body[root].kind == Closure)
            root = a.out.body[root].parent;
        if (!root)
            return 0;
        U begin = a.out.body[root].first;
        for (U j = i - 1; j >= begin; --j) {
            auto y = a.nodes[j];
            if (y.binding != j || y.scope <= i || !equal(i, j))
                continue;
            if (y.role == Local) {
                // The initializer of a shadowing declaration sees the old name.
                U stop = find(j + 1, ';');
                if (stop && stop >= i)
                    continue;
            }
            return j;
        }
        return 0;
    }
    DEVICE void check_loan(U i) const {
        auto x = a.nodes[i];
        if (x.role != Mutable || kind(i - 1) != '=' || !a.nodes[i - 2].binding)
            return;
        U base = a.resolved[i + 2];
        if (!base)
            return;
        for (U j = base + 1; j < i; ++j) {
            if ((a.nodes[j].role != Mutable && a.nodes[j].role != Shared) || kind(j - 1) != '=')
                continue;
            U place = j + 1 + (a.nodes[j].role == Mutable);
            U alias = j - 2;
            if (a.resolved[place] != base || a.nodes[alias].role != Local || parent(j) != parent(i))
                continue;
            for (U k = i + 3; k < a.nodes[alias].scope && k <= n(); ++k) {
                if (a.resolved[k] == alias) {
                    error(i, a.nodes[j].role == Mutable ? DuplicateBorrow : SharedBorrow);
                    return;
                }
            }
        }
    }
    struct Facts {
        U bindings, captures, branches, lifetimes, patterns, loans, macro_calls, edges, fingerprint;
        DEVICE void store(Body &b) const {
            b.bindings = bindings;
            b.captures = captures;
            b.branches = branches;
            b.lifetimes = lifetimes;
            b.patterns = patterns;
            b.loans = loans;
            b.macro_calls = macro_calls;
            b.edges = edges;
            b.fingerprint = fingerprint;
        }
    };
    DEVICE Facts facts(U id, U lane, U stride) const {
        const auto &b = a.out.body[id];
        Facts result{};
        for (U i = b.first + lane; i <= b.last; i += stride) {
            auto node = a.nodes[i];
            if (node.body != id)
                continue;
            if (node.binding)
                ++result.bindings;
            if (node.role == Pattern)
                ++result.patterns;
            if (node.role == TypeLifetime)
                ++result.lifetimes;
            if (node.role == Branch)
                ++result.branches;
            if (node.role == Mutable || node.role == Shared)
                ++result.loans;
            if (node.role == Macro)
                ++result.macro_calls;
            if (a.resolved[i])
                ++result.edges;
            U hash = 2166136261u ^ (i - b.first);
            for (U j = 0; j < a.tokens[i].len; ++j)
                hash = (hash ^ U(src.bytes[at(i) + j])) * 16777619u;
            result.fingerprint += hash ^ (node.role * 31 + node.scope * 131 + a.resolved[i]);
            if (b.kind == Closure && a.resolved[i] && a.nodes[a.resolved[i]].body != id) {
                bool first = true;
                for (U j = b.first; j < i; ++j)
                    if (a.resolved[j] == a.resolved[i])
                        first = false;
                if (first)
                    ++result.captures;
            }
        }
        return result;
    }
};
} // namespace syntax
