#pragma once
#include <cstdint>

#ifdef __CUDACC__
#define MIR_HD __host__ __device__
#else
#define MIR_HD
#endif

namespace lir {
using U = uint32_t;
using Tick = unsigned long long;
constexpr U None = ~U(0);
constexpr U Lanes = 64;

// The terminal graph and its input QIN5 stay in one address space. All
// ranges index QIN5 unless explicitly described as program counters.
enum Op : U {
    Unused, Call, Branch, Return, Jump, Resume, Unreachable, Input, Literal,
    Constant, Copy, Move, Place, Field, Borrow, Deref, Aggregate, Closure,
    Upvar, Unary, Binary, Cast, Assign, AssignOp, Join, Unit, Bind,
    PatternPlace, TestVariant, TestLiteral, TestRange, ScopeEnd, Coerce,
    Never, Declare, String, IndexResult
};
enum Arithmetic : U {
    Invalid, Add, Sub, Mul, Eq, Ne, Le, Gt, Not, And, Or
};
enum Mode : U {
    Value, Shared, Mutable, TwoPhase
};
struct Instruction {
    U op, body, site, dst, type, a, b, extra, crate, def;
    U next, other, unwind, flags, first, count;
};
struct Function {
    U def, root, entry, ret, cleanup, error, at, lanes;
};
struct Interval { Tick start, end; };
struct Header { U magic, bodies, nodes, slots; };

constexpr U Magic = 0x3152494c;
static_assert(sizeof(Instruction) == 64 && sizeof(Function) == 32);
MIR_HD inline U begin(U i) { return 1 + 3*i; }
MIR_HD inline U middle(U i) { return 2 + 3*i; }
MIR_HD inline U end(U i) { return 3 + 3*i; }

struct Module {
    Function *fn;
    Instruction *code;
    Interval *times;
    U nodes, slots;

    MIR_HD U ret(U b) const { return begin(nodes + b); }
    MIR_HD U resume(U b) const { return middle(nodes + b); }
    MIR_HD U trap(U b) const { return end(nodes + b); }
    MIR_HD U adjust(U bodies, U row) const { return begin(nodes + bodies) + row; }
};
} // namespace lir
