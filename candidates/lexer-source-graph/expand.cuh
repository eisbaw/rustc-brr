#pragma once
#include "shape.cuh"

namespace graph {
// Discriminants and fields consume consecutive words of the active value.
// Guard jumps to the next arm. Join skips the other arms of this match.
// The same numeric graph is used by CPU and GPU.
enum Operation : U { Begin = 32, ReadTag, Guard, Value, Bytes, Join, Reject, Finish, AppendWord };
struct Frame {
    const Shape *shape;
    U match, arm, field, miss, exits;
};

struct Expansion {
    Resolve q;
    Graph &g;
    Job &j;
    U site, method;
    Frame stack[MaxNesting];
    U depth;
    bool construct = false;

    DEVICE void fail(U token, U reason = Unsupported) {
        if (!j.reason) {
            j.reason = reason;
            j.at = q.at(token);
        }
    }
    DEVICE U node(U parent, U op, U ty, U index, U binding) {
        if (construct)
            return 0;
        auto &t = j.t;
        if (t.count == Limit) {
            fail(site, Capacity);
            return 0;
        }
        U i = ++t.count;
        t.nodes[i] = {op, site, site, site, 0, 0};
        j.facts[i] = {ty, index, q.at(binding)};
        if (parent) {
            if (j.tail[parent])
                t.nodes[j.tail[parent]].next = i;
            else
                t.nodes[parent].child = i;
        }
        j.tail[parent] = i;
        j.tail[i] = 0;
        return i;
    }
    DEVICE U emit(U op, U a = 0, U b = 0, U target = 0) {
        if (j.nir == MaxIR) {
            fail(site, Capacity);
            return 0;
        }
        U i = j.nir++;
        j.ir[i] = {op, 0, a, b, target, i + 1};
        return i;
    }
    DEVICE void text(const char *s, U n) {
        if (method != Format)
            return;
        for (U i = 0; i < n && !j.reason;) {
            U word = 0, len = 0;
            while (i < n && len < 4)
                word |= U((unsigned char)s[i++]) << (8 * len++);
            emit(Bytes, word, len);
        }
    }
    DEVICE void name(U i) { text(q.src.bytes + q.at(i), q.a.tokens[i].len); }

    DEVICE void enter(U parent, U token, U origin) {
        auto s = get(g, token);
        if (!s || !supports(*s, method))
            return fail(s && s->error ? s->error : origin, Dependency);
        if (depth == MaxNesting)
            return fail(token, Capacity);
        for (U n = 0; n < depth; n++)
            if (stack[n].shape == s)
                return fail(token, Dependency);
        U match = node(parent, MatchExpr, EnumBase + token, s->variants, token);
        stack[depth++] = {s, match, 0, 0, 0, 0};
        emit(ReadTag, EnumBase + token, s->variants);
    }

    DEVICE void run(U receiver) {
        if (!construct)
            j.t.root = j.t.count = j.t.error = 0;
        j.t.nodes[0] = {};
        j.nir = j.imports = j.words = j.reason = j.at = 0;
        U result = method == CloneTrait     ? EnumBase + receiver
                   : method == TotalEq      ? Unit
                   : method == EqualTrait   ? Bool
                   : method == PartialOrder ? OptionalOrdering
                   : method == TotalOrder   ? Ordering
                                            : FormatResult;
        if (!construct) {
            j.sig = {site, EnumBase + receiver, result, 0};
            j.t.root = node(0, BlockExpr, result, method, receiver);
        } else
            j.tail[0] = 0;
        emit(Begin, method, EnumBase + receiver);
        enter(j.t.root, receiver, receiver);
        while (depth && !j.reason) {
            auto &frame = stack[depth - 1];
            auto &s = *frame.shape;
            if (!frame.miss) {
                auto variant = s.arm[frame.arm];
                node(frame.match, ArmExpr, result, frame.arm, variant.name);
                frame.miss = emit(Guard, frame.arm, variant.name);
                name(variant.name);
                frame.field = variant.begin;
                if (variant.end != variant.begin)
                    text(" { ", 3);
            }
            auto variant = s.arm[frame.arm];
            if (frame.field < variant.end) {
                if (frame.field != variant.begin)
                    text(", ", 2);
                auto f = s.field[frame.field++];
                U n = node(j.tail[frame.match], FieldExpr, f.type, frame.field - variant.begin - 1, f.name);
                name(f.name);
                text(": ", 2);
                if (f.type >= EnumBase)
                    enter(n, f.type - EnumBase, f.name);
                else
                    emit(Value, f.type, f.name);
                continue;
            }
            if (variant.end != variant.begin)
                text(" }", 2);
            frame.exits = emit(Join, 0, 0, frame.exits);
            j.ir[frame.miss].target = j.nir;
            frame.miss = 0;
            if (++frame.arm < s.variants)
                continue;
            emit(Reject);
            U branch = frame.exits;
            while (branch) {
                U link = j.ir[branch].target;
                j.ir[branch].target = j.nir;
                branch = link;
            }
            --depth;
        }
        if (construct && !j.reason)
            emit(AppendWord, MachineSize);
        if (!j.reason)
            emit(Finish, method);
    }
};
} // namespace graph
