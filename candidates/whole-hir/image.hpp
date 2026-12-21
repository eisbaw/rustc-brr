#pragma once
#include "../whole-backend/image.hpp"

// HIR1 is a postorder tree, never a stream of MIR operations. Each edge is a
// 1-based function-local node index. A missing edge is zero. Spans are opaque
// keys into a table retained in rustc, including macro expansion contexts.
namespace hir {
constexpr U Magic = 0x31524948; // HIR1
constexpr U Diagnostic = 0x21524948; // HIR!
using Status = unsigned long long;
enum Type : U { Infer, Bool, U32, U64, Usize, Shared, Unique, Unit, U8, U16, AdtBase = 16 };
enum Kind : U {
    Literal = 1, Read, Binary, Let, Assign, Load, Store, Sequence, If, While, Invoke, Statement, Construct, Project, IsVariant
};
enum Reason : U { Mismatch = 1, Uninitialized, Moved, Immutable, Overlap, Unsupported, Limit };

struct Function {
    U name, length, nodes, count, argc, result, args[3], mutable_args, first, bindings;
};
struct Node {
    U kind, span, a, b, c, d;
    __host__ __device__ U arg(U i) const { return i == 0 ? b : i == 1 ? c : d; }
};
static_assert(sizeof(Node) == 24 && sizeof(Function) == 48);

struct Tree {
    const U *p;
    __host__ __device__ const Header &header() const { return *(const Header *)p; }
    __host__ __device__ const Function &func(U i) const { return ((const Function *)(p + 6))[i]; }
    __host__ __device__ const Node &node(const Function &f, U index) const {
        return ((const Node *)(p + f.nodes))[index - 1];
    }
};

// A value-producing if costs branch/copy/goto/copy/goto. Other nodes each
// generate fewer operations. Allow five more for up to three bool inputs, result copy and return.
// Reserve one block start, one layout word and one Ins per possible op.
__host__ __device__ inline U capacity(U nodes, U items) { return nodes * 5 + items * 5; }
__host__ __device__ inline U prefix(U items) { return 6 + 12 * items; }
__host__ __device__ inline U words(const Header &h) {
    return prefix(h.items) + h.words + 22 * capacity(h.ops, h.items);
}

// Validate the frame and index graph, independent of Rust semantics. Requiring
// disjoint contiguous subtrees bounds device traversal even on hostile frames.
inline void shape(Tree tree, const Function &f) {
    U roots[384], depth = 0;
    for (U i = 1; i <= f.count; ++i) {
        auto &n = tree.node(f, i);
        auto edge = [&](U id) {
            if (!depth || roots[--depth] != id)
                fail("HIR child order");
        };
        auto binding = [&] {
            if (n.a >= f.bindings)
                fail("HIR binding");
        };
        if (n.span != f.first + i - 1)
            fail("HIR span");
        switch (n.kind) {
        case Literal:
            if (n.a > Usize || (n.a == Bool && (n.b > 1 || n.c)))
                fail("HIR literal");
            break;
        case Binary:
            if (!n.a || n.a > 12)
                fail("HIR operator");
            edge(n.c);
            edge(n.b);
            break;
        case Let:
            binding();
            if (n.b > Unit || n.c > 1)
                fail("HIR declaration");
            if (n.d)
                edge(n.d);
            break;
        case Assign:
        case Store:
            if (n.c > 6) fail("HIR update");
            edge(n.b);
            [[fallthrough]];
        case Read:
        case Load:
            binding();
            break;
        case If:
            if (n.c)
                edge(n.c);
            [[fallthrough]];
        case While:
            edge(n.b);
            edge(n.a);
            break;
        case Sequence:
            if (n.b)
                edge(n.b);
            if (n.a)
                edge(n.a);
            break;
        case Invoke:
            if (n.a >= tree.header().items || (n.d && !n.c) || (n.c && !n.b))
                fail("HIR call");
            for (int j = 2; j >= 0; --j)
                if (n.arg(j))
                    edge(n.arg(j));
            break;
        case Statement:
            edge(n.a);
            break;
        default:
            fail("HIR node");
        }
        roots[depth++] = i;
    }
    if (depth != 1)
        fail("HIR root");
}

inline size_t validate(Tree tree) {
    const Header &h = tree.header();
    U cursor = prefix(h.items), nodes = 0;
    if (!h.items || h.items > 8192 || cursor > h.words || h.ops > 65536 || h.cgus || h.globals)
        fail("HIR header");
    for (U i = 0; i < h.items; ++i) {
        auto &f = tree.func(i);
        if (f.name != cursor || f.length < 2 || f.length > (h.words - cursor) * 4 ||
            reinterpret_cast<const char *>(tree.p + cursor)[f.length - 1])
            fail("HIR name");
        cursor += (f.length + 3) / 4;
        if (f.nodes != cursor || !f.count || f.count > 384 || f.count > (h.words - cursor) / 6 ||
            f.first != nodes || f.argc > 3 || !f.result || f.result > Unit ||
            f.bindings < f.argc || f.bindings > 32 || (f.mutable_args >> f.argc))
            fail("HIR function");
        for (U j = 0; j < f.argc; ++j)
            if (!f.args[j] || f.args[j] > Unit)
                fail("HIR argument");
        shape(tree, f);
        nodes += f.count;
        cursor += f.count * 6;
    }
    if (nodes != h.ops || cursor != h.words)
        fail("HIR trailing data");
    return 8192 + h.words * 4 + h.items * (4096 + 128 + 256) +
           capacity(nodes, h.items) * (768 + 16 * 24 + 128);
}
} // namespace hir
