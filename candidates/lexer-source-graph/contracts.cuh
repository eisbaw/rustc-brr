#pragma once
#include "shape.cuh"

namespace graph {
// Prefix type trees. Local and generic definitions carry their source byte
// identity, including in the erased lifetime view used for this experiment.
enum Constructor : U {
    StringSlice = 12,
    RowType,
    SumType,
    ParamType,
    SharedRef,
    UniqueRef,
    TupleType,
    ErasedLife,
    CharsType,
    MaybeType,
    ResultType,
    RangeType,
    IteratorItem,
    CallbackArgs
};
constexpr U MaxTerms = 32, MaxParams = 8;
struct Term {
    U code, origin;
};
struct Contract {
    U count, arity, error, bound;
    U binding[MaxParams];
    Term types[MaxTerms];
};
struct Response {
    Reply object;
    Contract signatures[MaxBodies + 1];
};
static_assert(sizeof(Contract) == 304 &&
              sizeof(Response) == sizeof(Reply) + sizeof(Contract) * (MaxBodies + 1));

// This module graph follows the same fixed input files as the source loader.
// A root use must name both the module and the imported definition.
struct Names {
    U count, items[MaxBodies];
};
#ifdef CUDA_MODULE_INDEX
#include "../lexer-module-index/table.cuh"
#endif
struct Module : Graph {
    Names names;
#ifdef CUDA_MODULE_INDEX
    Lookup lookup;
#endif
};
DEVICE void indexType(Resolve q, U i, Names &ns) {
    if (i > q.n() || q.parent(i) || q.a.hidden[i] || q.kind(i) != Name)
        return;
    if (q.word(i, "struct") || q.word(i, "enum") || q.word(i, "use")) {
#ifdef __CUDACC__
        U slot = atomicAdd(&ns.count, 1u);
#else
        U slot = ns.count++;
#endif
        if (slot < MaxBodies)
            ns.items[slot] = i;
    }
}

struct Read {
    Resolve q;
    const Names &ns;
    const Body &body;
    Contract &sig;
    U generic;

    DEVICE bool exported(U index, U token) const {
        if (q.file(index) != body.file || !q.word(index, "use") || !q.word(index + 1, "crate") ||
            q.kind(index + 2) != Path || q.kind(index + 4) != Path)
            return false;
        U name = index + 5;
        if (q.kind(name) != '{')
            return q.equal(name, token) && q.kind(name + 1) == ';';
        for (U i = name + 1; i < q.mate(name); i += 2) {
            if (q.kind(i) != Name || (q.kind(i + 1) != ',' && q.kind(i + 1) != '}'))
                return false;
            if (q.equal(i, token))
                return true;
        }
        return false;
    }

    DEVICE U definition(U token) const {
        U module = body.file, imports = 0;
        if (ns.count > MaxBodies)
            return 0;
        for (U j = 0; j < ns.count; j++) {
            U i = ns.items[j];
            if (exported(i, token)) {
                if (imports++)
                    return 0;
                if (q.word(i + 3, "cursor"))
                    module = 1;
                else if (q.word(i + 3, "unescape"))
                    module = 2;
                else
                    return 0;
            }
        }
        U found = 0;
        for (U j = 0; j < ns.count; j++) {
            U i = ns.items[j];
            if (q.file(i) != module || q.word(i, "use") || !q.equal(i + 1, token))
                continue;
            if (found)
                return 0;
            found = i + 1;
        }
        return found;
    }

    DEVICE bool imported(U token, const char *module) const {
        U count = 0;
        for (U j = 0; j < ns.count; j++) {
            U i = ns.items[j];
            if (q.file(i) == body.file && q.word(i, "use") && q.word(i + 1, "std") && q.kind(i + 2) == Path &&
                q.word(i + 3, module) && q.kind(i + 4) == Path && q.equal(token, i + 5) &&
                q.kind(i + 6) == ';')
                ++count;
        }
        return count == 1;
    }

    DEVICE bool push(U kind, U arity = 0, U origin = 0) {
        if (!kind || sig.count == MaxTerms)
            return false;
        sig.types[sig.count++] = {kind | (arity << 16), origin ? q.at(origin) : 0};
        return true;
    }

    DEVICE bool type(U &at, U end) {
        // Nesting is bounded by the type arena. The stack records the count
        // and delimiter for each list without device recursion.
        U stack[MaxTerms], depth = 0;
        while (at < end) {
            if (q.kind(at) == '&') {
                ++at;
                if (q.kind(at) == Lifetime)
                    ++at;
                bool mut = q.word(at, "mut");
                at += mut;
                if (!push(mut ? UniqueRef : SharedRef, 1))
                    return false;
                continue;
            }
            U name = at++, kind = scalar(q, name), origin = 0;
            if (q.kind(name) == '(') {
                if (q.kind(at) == ')') {
                    ++at;
                    kind = Unit;
                } else
                    kind = TupleType;
            } else if (q.kind(name) == Lifetime)
                kind = ErasedLife;
            else if (q.word(name, "usize"))
                kind = MachineSize;
            else if (q.word(name, "str"))
                kind = StringSlice;
            else if (generic && q.equal(name, generic)) {
                kind = ParamType;
                origin = generic;
            } else if (!kind) {
                origin = definition(name);
                if (origin)
                    kind = q.word(origin - 1, "struct") ? RowType : SumType;
                else if (q.word(name, "Chars") && imported(name, "str"))
                    kind = CharsType;
                else if (q.word(name, "Range") && imported(name, "ops"))
                    kind = RangeType;
                else if (q.word(name, "Option"))
                    kind = MaybeType;
                else if (q.word(name, "Result"))
                    kind = ResultType;
            }
            if (!push(kind, 0, origin))
                return false;
            if (kind == TupleType || q.kind(at) == '<') {
                if (kind != TupleType)
                    ++at;
                stack[depth++] = sig.count - 1;
                continue;
            }
            while (depth) {
                auto &entry = sig.types[stack[depth - 1]];
                entry.code += 1u << 16;
                U tag = entry.code & 65535, arity = entry.code >> 16;
                U close = tag == TupleType ? ')' : '>';
                if (q.kind(at) == ',') {
                    ++at;
                    if (q.kind(at) != close)
                        break;
                }
                if (at >= end || q.kind(at++) != close)
                    return false;
                if (tag != TupleType && arity != (tag == ResultType ? 2u : 1u))
                    return false;
                --depth;
            }
            if (!depth)
                return true;
        }
        return false;
    }

    DEVICE bool receiver() {
        if (body.kind != Method)
            return false;
        U name = body.receiver - 1;
        if (q.kind(name) == '>') {
            if (q.kind(name - 1) != Lifetime || q.kind(name - 2) != '<')
                return false;
            name -= 3;
        }
        return type(name, body.receiver) && name == body.receiver;
    }

    DEVICE bool parameter(U &p, U end) {
        if (sig.arity == MaxParams)
            return false;
        bool ref = q.kind(p) == '&';
        p += ref;
        if (ref && q.kind(p) == Lifetime)
            ++p;
        bool mut = q.word(p, "mut");
        p += mut;
        if (q.kind(p) != Name)
            return false;
        sig.binding[sig.arity++] = q.at(p);
        if (q.word(p, "self")) {
            ++p;
            if (ref && !push(mut ? UniqueRef : SharedRef, 1))
                return false;
            return receiver();
        }
        if (ref || q.kind(p + 1) != ':')
            return false;
        p += 2;
        return type(p, end);
    }

    DEVICE bool parse() {
        U p = body.symbol + 1;
        if (body.kind == Constant) {
            if (q.kind(p++) != ':')
                return false;
            return type(p, body.value - 1) && p == body.value - 1;
        }
        if (q.kind(p) == '<') {
            if (q.kind(p + 1) != Name || q.kind(p + 2) != '>')
                return false;
            generic = p + 1;
            p += 3;
        }
        if (p != body.params)
            return false;
        U end = q.mate(p++);
        while (p < end) {
            if (!parameter(p, end))
                return false;
            if (p < end && q.kind(p++) != ',')
                return false;
        }
        if (p++ != end)
            return false;
        if (q.kind(p) != Arrow) {
            if (!push(Unit))
                return false;
        } else if (q.word(++p, "impl")) {
            if (!q.word(p + 1, "Iterator") || q.kind(p + 2) != '<' || !q.word(p + 3, "Item") ||
                q.kind(p + 4) != '=' || !push(IteratorItem, 1))
                return false;
            p += 5;
            if (!type(p, body.value) || q.kind(p++) != '>' || q.kind(p++) != '+' || q.kind(p++) != Lifetime)
                return false;
        } else if (!type(p, body.value))
            return false;
        if (generic) {
            if (!q.word(p, "where") || !q.equal(p + 1, generic) || q.kind(p + 2) != ':' ||
                !q.word(p + 3, "FnMut") || q.kind(p + 4) != '(')
                return false;
            sig.bound = sig.count;
            if (!push(CallbackArgs, 1, generic))
                return false;
            p += 4;
            if (!type(p, body.value))
                return false;
            p += q.kind(p) == ',';
        }
        return p == body.value;
    }
};

DEVICE void resolveSignature(Resolve q, const Names &ns, U b, Response &r) {
    if (q.a.out.error != ~Wide(0) || b > q.a.out.bodies)
        return;
    auto &body = q.a.out.body[b];
    if (body.kind == Generated || body.kind == Closure)
        return;
    auto &sig = r.signatures[b];
    if (ns.count > MaxBodies || !Read{q, ns, body, sig, 0}.parse()) {
        sig = {};
        sig.error = q.at(body.symbol);
    }
}
} // namespace graph
