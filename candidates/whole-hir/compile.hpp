#pragma once
#include "image.hpp"

namespace hir {
struct Value {
    U type;
    Arg arg;
};
struct Binding {
    Value place;
    U writable, level;
    Arg constant;
};
struct Flow {
    U initialized, written, moved, unreachable;
    __device__ void join(Flow rhs) {
        initialized &= rhs.initialized;
        written |= rhs.written;
        moved |= rhs.moved;
    }
};
// Each node is visited once, with a continuation at each child edge.
// Frames live in disjoint per-function device memory, including at joins.
struct Frame {
    U parent, expected, step, patch, head, reserved;
    Value value;
    Flow incoming, then_flow;
};

__device__ inline bool integer(U t) { return (t >= U32 && t <= Usize) || t == U8 || t == U16; }
__device__ inline bool reference(U t) { return t == Shared || t == Unique; }
__device__ inline U size(U t) { return (t == Bool || t == U8) ? 1 : t == U16 ? 2 : t == U32 ? 4 : t == Unit ? 0 : 8; }
__device__ inline Value unit() { return {Unit, {}}; }
__device__ inline Arg indirect(Value ref) { return {9, ref.arg.a, 0, 0, 8}; }

// For raw source there is no host MIR arithmetic-overflow lint. Check
// straight-line unsigned expressions at each intermediate width.
__device__ inline bool fold(U op, U type, Arg x, Arg y, Arg &result) {
    Wide a = (Wide(x.b) << 32) | x.a, b = (Wide(y.b) << 32) | y.a;
    Wide limit = type == U32 ? 0xffffffffu : ~Wide(0);
    if ((op == 1 && a > limit - b) || (op == 2 && a < b) ||
        (op == 3 && b && a > limit / b))
        return false;
    Wide v = op == 1 ? a + b : op == 2 ? a - b : op == 3 ? a * b :
             op == 4 ? a & b : op == 5 ? a | b : a ^ b;
    result = {1, U(v), U(v >> 32), 0, size(type)};
    return true;
}

struct Builder {
    Item &f;
    U *p;
    Ins *body;
    const U *layouts;

    __device__ Value local(U type) {
        U slot = f.locals++, n = size(type);
        U layout = type >= AdtBase ? layouts[type - AdtBase] : n | ((n ? n : 1) << 8) | (n << 16);
        p[f.types + slot] = layout;
        n = size_of(layout);
        return {type, {8, slot, 0, 0, n}};
    }
    __device__ U emit(const Ins &ins) {
        body[f.count] = ins;
        return f.count++;
    }
    __device__ void copy(Arg dst, Arg src) {
        if (bytes(dst))
            emit({Copy, 0, bytes(dst) * 8, 0, 0, {src, {}, dst}});
    }
    __device__ void binary(U syntax, Arg dst, Arg a, Arg b) {
        constexpr U ops[] = {Dead, Add, Sub, Mul, And, Or, Xor, Eq, Ne, Lt, Le, Gt, Ge};
        emit({ops[syntax], 0, bytes(dst) * 8, bytes(a) * 8, 0, {a, b, dst}});
    }
    __device__ U block() {
        p[f.blocks + f.nblocks] = f.count;
        return f.nblocks++;
    }
};

// One independent lane per function, including type inference, ownership,
// structured control flow and construction of typed MIR. The subsequent
// passes use a whole CTA per function, parallel over operations and blocks.
__global__ void compile(Tree tree, U *p, Frame *scratch, Status *status, U *num_ops, U source_prefix = 0, const U *layouts = nullptr) {
    U id = blockIdx.x * blockDim.x + threadIdx.x;
    const Header &h = tree.header();
    if (id >= h.items)
        return;
    if (id == 0)
        *reinterpret_cast<Header *>(p) = {Typed, words(h) + (source_prefix ? source_prefix - prefix(h.items) : 0), h.items, capacity(h.ops, h.items), 1, 0};
    const Function &def = tree.func(id);
    U first = capacity(def.first, id), bound = capacity(def.count, 1);
    U start = source_prefix ? source_prefix : prefix(h.items);
    U base = start + h.words + first * 22;
    Item f{1, start + def.name, def.length, source_prefix ? def.mutable_args >> 16 : 0, base + 2 * bound, 0,
           first, 0, def.argc, base + bound, 0, base};
    Builder mir{f, p, reinterpret_cast<Ins *>(p + f.body), layouts};
    Frame *frames = scratch + def.first;
    Binding bindings[32]{};
    Flow flow{};
    auto forget_conditional_values = [&](Flow before) {
        if (source_prefix)
            for (U j = 0; j < 32; ++j)
                if (bindings[j].writable || !(before.initialized & (1u << j)))
                    bindings[j].constant = {};
    };
    U level = 0, reserved = 0, current = def.count;
    auto reject = [&](U code) {
        // The lowest source function wins independently of scheduling.
        U pos = source_prefix ? tree.node(def, current).span : def.first + current - 1;
        Status error = (Status(id) << 32) | (Status(pos) << 8) | code;
        atomicMin(status, error);
    };
    if (reference(def.result)) return reject(Unsupported);
    Value output = mir.local(def.result);
    for (U j = 0; j < def.argc; ++j) {
        if (def.args[j] == Unit) return reject(Unsupported);
        bindings[j] = {mir.local(def.args[j]), (def.mutable_args >> j) & 1, 0};
        flow.initialized |= 1u << j;
    }
    flow.written = flow.initialized;
    mir.block();
    // Rust bool is i1 in the external ABI. Only the low bit is defined.
    for (U j = 0; j < def.argc; ++j) {
        if (def.args[j] == Bool) {
            Arg arg = bindings[j].place.arg;
            mir.emit({And, 0, 8, 8, 0, {arg, {1, 1, 0, 0, 1}, arg}});
        }
    }
    frames[current - 1] = {0, def.result};
    while (current) {
        const Node &n = tree.node(def, current);
        Frame &fr = frames[current - 1];
        auto descend = [&](U child, U expected) {
            frames[child - 1] = {current, expected};
            current = child;
        };
        auto value = [&](U child) { return child ? frames[child - 1].value : unit(); };
        auto access = [&](U key) -> U {
            U bit = 1u << key;
            // A two-phase implicit call reborrow permits reading the place
            // while evaluating later arguments, up to call activation.
            if ((reserved & bit) && n.kind != Load) return Overlap;
            if (flow.moved & bit) return Moved;
            return flow.initialized & bit ? 0u : Uninitialized;
        };
        Value result = unit();
        switch (n.kind) {
        case Literal: {
            U t = n.a ? n.a : fr.expected;
            if (!n.a && !integer(t)) return reject(Unsupported);
            if (t == U32 && n.c) return reject(Mismatch);
            result = {t, {1, n.b, n.c, 0, size(t)}};
            break;
        }
        case Read:
        case Load: {
            if (U err = access(n.a)) return reject(err);
            Value place = bindings[n.a].place;
            bool load = n.kind == Load;
            if (load && !reference(place.type)) return reject(Mismatch);
            if (!load && bindings[n.a].constant.tag == 1) {
                result = {place.type, bindings[n.a].constant};
                break;
            }
            if (!load && reference(place.type)) {
                if (!fr.parent) return reject(Unsupported);
                U parent = tree.node(def, fr.parent).kind;
                if (parent != Let && parent != Invoke) return reject(Unsupported);
                // Call arguments reborrow for the duration of this call.
                // An inferred direct let binding transfers the unique owner.
                if (place.type == Unique) {
                    if (parent == Invoke)
                        reserved |= 1u << n.a;
                    else {
                        if (level) return reject(Unsupported);
                        flow.moved |= 1u << n.a;
                        flow.initialized &= ~(1u << n.a);
                    }
                }
            }
            // Snapshot before evaluating the next operand: it may call a
            // function modifying the referent or reassign this same binding.
            result = mir.local(load ? U64 : place.type);
            mir.copy(result.arg, load ? indirect(place) : place.arg);
            break;
        }
        case Binary: {
            if (fr.step == 0) {
                fr.step++;
                descend(n.b, n.a < 7 ? fr.expected : Infer);
                continue;
            }
            Value left = value(n.b);
            if (fr.step == 1) {
                fr.step++;
                descend(n.c, left.type);
                continue;
            }
            if (!integer(left.type) && !(left.type == Bool && n.a >= 4))
                return reject(Mismatch);
            Arg right = value(n.c).arg;
            if (source_prefix && !flow.unreachable && n.a <= 6 && left.arg.tag == 1 && right.tag == 1) {
                result.type = left.type;
                if (!fold(n.a, left.type, left.arg, right, result.arg)) return reject(12);
                break;
            }
            result = mir.local(n.a < 7 ? left.type : Bool);
            mir.binary(n.a, result.arg, left.arg, value(n.c).arg);
            break;
        }
        case Let: {
            // An explicit mutable reference annotation can request a
            // reborrow, so only support ownership transfer by inference.
            if (reference(n.b)) return reject(Unsupported);
            if (n.d && !fr.step++) {
                descend(n.d, n.b);
                continue;
            }
            U type = n.b ? n.b : value(n.d).type;
            if (type == Unit || (!n.d && !n.b) || bindings[n.a].place.type)
                return reject(Unsupported);
            Value place = mir.local(type);
            bindings[n.a] = {place, n.c, level};
            if (n.d) {
                mir.copy(place.arg, value(n.d).arg);
                if (source_prefix) bindings[n.a].constant = value(n.d).arg;
                flow.initialized |= 1u << n.a;
                flow.written |= 1u << n.a;
            }
            break;
        }
        case Assign:
        case Store: {
            Binding local = bindings[n.a];
            bool store = n.kind == Store;
            U type = store ? U64 : local.place.type;
            if (!type || reference(type)) return reject(Unsupported);
            if (!fr.step++) {
                descend(n.b, type);
                continue;
            }
            if (store || n.c) {
                if (U err = access(n.a)) return reject(err);
            }
            if (store) {
                if (local.place.type != Unique) return reject(Mismatch);
            } else {
                if (!local.writable && (flow.written & (1u << n.a) || level > local.level))
                    return reject(Immutable);
                flow.initialized |= 1u << n.a;
                flow.written |= 1u << n.a;
            }
            Arg dst = store ? indirect(local.place) : local.place.arg;
            if (source_prefix && !store && !flow.unreachable) {
                Arg rhs = value(n.b).arg;
                auto &known = bindings[n.a].constant;
                if (!n.c) known = rhs;
                else if (known.tag != 1 || rhs.tag != 1) known = {};
                else if (!fold(n.c, type, known, rhs, known)) return reject(12);
            }
            if (!n.c)
                mir.copy(dst, value(n.b).arg);
            else if (integer(type) || (type == Bool && n.c >= 4))
                mir.binary(n.c, dst, dst, value(n.b).arg);
            else
                return reject(Mismatch);
            break;
        }
        case Sequence:
            if (fr.step == 0) {
                fr.step++;
                if (n.a) {
                    descend(n.a, Unit);
                    continue;
                }
            }
            if (fr.step == 1 && n.b) {
                fr.step++;
                descend(n.b, fr.expected);
                continue;
            }
            result = value(n.b);
            break;
        case Statement:
            if (!fr.step++) {
                descend(n.a, n.b ? Infer : Unit);
                continue;
            }
            break;
        case While:
        case If: {
            bool loop = n.kind == While;
            if (fr.step == 0) {
                fr.step++;
                // Never carry mutable facts across a backedge or fork.
                forget_conditional_values(flow);
                if (loop) {
                    ++level;
                    mir.emit({Goto, 0, 0, f.nblocks});
                    fr.head = mir.block();
                }
                descend(n.a, Bool);
                continue;
            }
            if (fr.step == 1) {
                fr.step++;
                fr.incoming = flow;
                if (value(n.a).arg.tag == 1 && !value(n.a).arg.a) flow.unreachable = 1;
                fr.patch = mir.emit({Branch, 0, 0, f.nblocks, 0,
                                     {value(n.a).arg, {1, 1, 0, 0, 1}}});
                mir.block();
                descend(n.b, loop || !n.c ? Unit : fr.expected);
                continue;
            }
            if (loop) {
                // No move across the backedge. Initialization can only grow.
                // The condition runs at least once, but the body can be skipped.
                --level;
                flow.join(fr.incoming);
                flow.unreachable = fr.incoming.unreachable;
                forget_conditional_values(fr.incoming);
                mir.emit({Goto, 0, 0, fr.head});
                mir.body[fr.patch].other = mir.block();
                break;
            }
            if (fr.step == 2) {
                fr.step++;
                fr.then_flow = flow;
                flow = fr.incoming;
                forget_conditional_values(fr.incoming);
                if (value(n.a).arg.tag == 1 && value(n.a).arg.a) flow.unreachable = 1;
                Value yes = value(n.b);
                fr.value = mir.local(yes.type);
                mir.copy(fr.value.arg, yes.arg);
                U jump = mir.emit({Goto});
                mir.body[fr.patch].other = mir.block();
                fr.patch = jump;
                if (n.c) {
                    descend(n.c, yes.type);
                    continue;
                }
            }
            result = fr.value;
            mir.copy(result.arg, value(n.c).arg);
            flow.join(fr.then_flow);
            flow.unreachable = fr.incoming.unreachable;
            forget_conditional_values(fr.incoming);
            mir.emit({Goto, 0, 0, f.nblocks});
            mir.body[fr.patch].aux = mir.block();
            break;
        }
        case Construct: {
            // Fields were assigned by the on-device layout pass. Enum
            // discriminants occupy byte zero even for fieldless variants.
            if (fr.step < 2) {
                U arg = fr.step++ ? n.c : n.b;
                if (arg) {
                    descend(arg, Infer);
                    continue;
                }
                if (fr.step == 1) continue;
            }
            result = mir.local(n.a);
            auto put = [&](U offset, Arg v) {
                Arg part = result.arg;
                part.b = offset;
                part.d = bytes(v);
                mir.copy(part, v);
            };
            mir.copy(result.arg, {1, 0, 0, 0, bytes(result.arg)});
            if (n.b) put(0, value(n.b).arg);
            else put(0, {1, n.d, 0, 0, 1});
            if (n.c) put(second_offset(layouts[n.a - AdtBase]), value(n.c).arg);
            break;
        }
        case Project:
        case IsVariant: {
            if (!fr.step++) {
                descend(n.a, Infer);
                continue;
            }
            Arg part = value(n.a).arg;
            if (part.tag != 8) return reject(Mismatch);
            result = mir.local(n.kind == Project ? n.b : U(Bool));
            part.b = n.c;
            part.d = n.kind == Project ? size(n.b) : 1;
            if (n.kind == Project) mir.copy(result.arg, part);
            else mir.binary(7, result.arg, part, {1, n.b, 0, 0, 1});
            break;
        }
        case Invoke: {
            const Function &callee = tree.func(n.a);
            if (!fr.step) {
                U argc = !!n.b + !!n.c + !!n.d;
                if (argc != callee.argc) return reject(Mismatch);
                if (reference(callee.result)) return reject(Unsupported);
                fr.reserved = reserved;
            }
            if (fr.step < callee.argc) {
                U j = fr.step++;
                descend(n.arg(j), callee.args[j]);
                continue;
            }
            reserved = fr.reserved;
            result = mir.local(callee.result);
            Ins call{Call, result.arg.a, callee.argc, f.nblocks, n.a};
            for (U i = 0; i < callee.argc; ++i)
                call.args[i] = value(n.arg(i)).arg;
            mir.emit(call);
            mir.block();
            break;
        }
        default:
            return reject(Unsupported);
        }
        if (fr.expected && result.type != fr.expected) return reject(Mismatch);
        fr.value = result;
        current = fr.parent;
    }
    mir.copy(output.arg, frames[def.count - 1].value.arg);
    mir.emit({Return});
    reinterpret_cast<Item *>(p + 6)[id] = f;
    atomicAdd(num_ops, f.count);
}
} // namespace hir
