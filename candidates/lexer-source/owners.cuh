#pragma once
#include "syntax.cuh"

namespace syntax {
struct Parser : View {
    DEVICE U find(U i, U k) const {
        if (i > n())
            return 0;
        U f = file(i);
        for (; i <= n() && file(i) == f; ++i) {
            if (kind(i) == k)
                return i;
            if (open(kind(i))) {
                if (!mate(i))
                    return 0;
                i = mate(i);
            } else if (close(kind(i)))
                break;
        }
        return 0;
    }
    DEVICE U visibility(U i) const {
        if (word(i - 1, "pub"))
            return i - 1;
        if (kind(i - 1) == ')' && word(mate(i - 1) - 1, "pub"))
            return mate(i - 1) - 1;
        return i;
    }
    DEVICE void configure(U i) const {
        if (i > n() || kind(i) != '#' || kind(i + 1) != '[' || !word(i + 2, "cfg"))
            return;
        U p = i + 4;
        bool invert = word(p, "not");
        if (invert)
            p += 2;
        if (!(word(p, "debug_assertions") || word(p, "test")))
            return error(p, UnsupportedItem);
        U after = mate(i + 1) + 1;
        U last = after - 1;
        if (!invert) {
            if (kind(after) == '{')
                last = mate(after);
            else
                last = find(after, word(after, "mod") ? ';' : ',');
            if (!last)
                return error(after, UnsupportedItem);
        }
        for (U j = i; j <= last; ++j) {
#ifdef __CUDACC__
            atomicExch(&a.hidden[j], 1u);
#else
            a.hidden[j] = 1;
#endif
        }
    }
    DEVICE bool implementation(U i) const { return !parent(i) && kind(i - 1) != Arrow && word(i, "impl"); }
    DEVICE U derive(U i) const {
        U list = parent(i);
        if (!list || kind(list) != '(' || !word(list - 1, "derive") || kind(i) != Name)
            return 0;
        U item = mate(parent(list)) + 1;
        if (word(item, "pub"))
            ++item;
        return word(item, "enum") ? item + 1 : 0;
    }
    DEVICE bool trivial(U list) const {
        for (U i = list + 1; i < mate(list); ++i)
            if (word(i, "Copy"))
                return true;
        return false;
    }
    // Return the number of impl definitions introduced by a built-in derive.
    // Marker traits consume an ordinal even when no function is produced.
    DEVICE U impls(U i) const {
        if (word(i, "PartialEq") || (word(i, "Clone") && trivial(parent(i))))
            return 2;
        return 1;
    }
    DEVICE void discover(U i) const {
        if (i > n() || a.hidden[i])
            return;
        Body b{};
        if (word(i, "mod")) {
            if (parent(i) || file(i) != 0 || (!word(i + 1, "cursor") && !word(i + 1, "unescape")) ||
                kind(i + 2) != ';')
                error(i + 1, UnknownModule);
            return;
        }
        if (word(i, "use") && !parent(i)) {
            if (!word(i + 1, "std") && !word(i + 1, "crate") && !word(i + 1, "self"))
                error(i + 1, MissingImport);
            return;
        }
        if (word(i, "fn") || word(i, "const")) {
            b.first = visibility(i);
            b.symbol = i + 1;
            if (kind(b.symbol) != Name)
                return error(i, UnsupportedItem);
            if (word(i, "const")) {
                b.kind = Constant;
                b.last = find(i + 2, ';');
                b.value = find(i + 2, '=') + 1;
                if (b.value <= 1 || b.value >= b.last)
                    return error(i, UnsupportedItem);
            } else {
                b.params = find(i + 2, '(');
                if (!b.params)
                    return error(i, UnsupportedItem);
                b.value = find(mate(b.params) + 1, '{');
                b.last = mate(b.value);
                if (!b.last)
                    return error(i, UnsupportedItem);
                b.kind = Function;
                // Nested functions in a function block are independent items.
                U block = parent(i);
                if (block && !parent(block)) {
                    for (U j = block - 1; j && file(j) == file(i); --j) {
                        if (kind(j) == ';' || kind(j) == '}' || word(j, "fn"))
                            break;
                        if (implementation(j)) {
                            b.kind = Method;
                            b.receiver = block;
                            break;
                        }
                    }
                }
            }
        } else if (U target = derive(i)) {
            b.kind = Generated;
            b.first = b.last = b.symbol = i;
            b.receiver = target;
            b.value = find(target + 1, '{');
            if (!b.value)
                return error(i, UnsupportedItem);
            if (word(i, "Copy") || word(i, "Eq")) {
                bool required = false;
                for (U j = parent(i) + 1; j < mate(parent(i)); ++j)
                    if (word(j, word(i, "Copy") ? "Clone" : "PartialEq"))
                        required = true;
                if (!required)
                    return error(target, UnavailableDerive);
            }
            if (word(i, "Copy"))
                return;
            if (word(i, "Eq")) {
                bool fields = false;
                for (U j = b.value + 1; j < mate(b.value); ++j)
                    if (kind(j) == '{' || kind(j) == '(')
                        fields = true;
                if (!fields)
                    return;
            } else if (!word(i, "PartialEq") && !word(i, "PartialOrd") && !word(i, "Ord") &&
                       !word(i, "Debug") && !word(i, "Clone"))
                return error(i, UnavailableDerive);
        } else if ((kind(i) == '|' || kind(i) == Either) &&
                   (kind(i - 1) == '(' || word(i - 1, "move") || word(i - 1, "mut") || kind(i - 1) == '=' ||
                    kind(i - 1) == ',')) {
            b.kind = Closure;
            b.first = word(i - 1, "move") ? i - 1 : i;
            b.symbol = b.params = i;
            U end = kind(i) == Either ? i : find(i + 1, '|');
            if (!end)
                return error(i, UnsupportedItem);
            b.value = end + 1;
            if (kind(b.value) == '{')
                b.last = mate(b.value);
            else {
                U j = b.value;
                while (j <= n() && !close(kind(j)) && kind(j) != ',' && kind(j) != ';') {
                    if (open(kind(j))) {
                        if (!mate(j))
                            return error(j, Delimiter);
                        j = mate(j);
                    }
                    ++j;
                }
                b.last = j - 1;
            }
        } else
            return;
        if (b.last < b.first || b.last > n() || file(b.last) != file(i))
            return error(i, UnsupportedItem);
        b.file = file(i);
        b.symbol_at = at(b.symbol);
        b.symbol_len = a.tokens[b.symbol].len;
        b.lo = at(b.first) - src.start[b.file];
        b.hi = at(b.last) + a.tokens[b.last].len - src.start[b.file];
#ifdef GRAPH_OWNER_POOL
        if (!a.pending.stage(i, b))
            reject(a.out, 0, Overflow);
#else
        a.pending[i] = b;
#endif
    }
    DEVICE U contribution(const Body &b, U j) const {
        if (file(j) != b.file || a.hidden[j])
            return 0;
        if (implementation(j) && (b.kind == Generated || j < b.receiver))
            return 1;
        if (b.kind == Generated && j <= b.symbol && derive(j))
            return impls(j);
        return 0;
    }
    DEVICE void identify(U k, bool indexed = false) const {
        if (k > a.out.bodies)
            return;
        auto &b = a.out.body[k];
        U outer = 0, ordinal = 0;
        for (U j = 1; j < k; ++j) {
            auto &o = a.out.body[j];
            if (o.file == b.file && o.first < b.first && o.last > b.last)
                outer = j;
        }
        b.parent = outer;
        if (b.kind == Closure) {
            if (!outer)
                return error(b.first, UnsupportedItem);
            for (U j = outer + 1; j < k; ++j) {
                auto &c = a.out.body[j];
                if (c.kind == Closure && c.first > a.out.body[outer].first && c.last < b.first)
                    ++ordinal;
            }
        } else if (b.kind == Method || b.kind == Generated) {
            if (indexed)
                return;
            for (U j = 1; j <= n(); ++j)
                ordinal += contribution(b, j);
            if (!ordinal)
                return error(b.first, UnsupportedItem);
            --ordinal;
        }
        b.ordinal = ordinal;
    }
};
} // namespace syntax
