#pragma once
#include "../lexer-source/resolve.cuh"
namespace front {
using namespace syntax;
constexpr U Limit = 1024;
enum Op : U {
    Invalid,
    BlockExpr,
    Lit,
    PathExpr,
    Binary,
    Unary,
    Cast,
    CallExpr,
    MethodCall,
    Member,
    IfExpr,
    ReturnExpr,
    MatchExpr,
    ArmExpr,
    Wildcard,
    LetExpr,
    ClosureExpr,
    TupleExpr,
    IndexExpr,
    BorrowExpr,
    AssignExpr,
    StructExpr,
    WhileExpr,
    LoopExpr,
    BreakExpr,
    ContinueExpr,
    RangeExpr,
    TryExpr,
    MacroExpr,
    PatternExpr,
    FieldExpr,
    ArrayExpr
};
struct Expr {
    U op, token, first, last, child, next;
};
struct Tree {
    U root, count, error;
    Expr nodes[Limit + 1];
};
enum Type : U { Unknown, Unit, Bool, Char, U8, U32, Never, Numeric, EnumBase = 64 };
enum Failure : U {
    Syntax = 1,
    Signature,
    Unsupported,
    Unbound,
    TypeMismatch,
    Incomplete,
    Capacity,
    Dependency
};
enum Instruction : U {
    ConstantValue = 1,
    Parameter,
    CopyValue,
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
    Add,
    Sub,
    Mul,
    Invert,
    Narrow,
    Dispatch,
    Jump,
    IfZero,
    IfEqual,
    Return,
    External
};
struct Inst {
    U op, dst, a, b, target, next;
};
struct Fact {
    U type, value, def;
};
struct SignatureInfo {
    U param, input, result, variants;
};
constexpr U MaxIR = 2 * Limit;
enum Import : U { XidStart = 1, XidContinue };
struct Job {
    Tree t;
    SignatureInfo sig;
    U reason, at, nir, words, imports;
    Fact facts[Limit + 1];
    Inst ir[MaxIR];
    U parent[Limit + 1], tail[Limit + 1], order[Limit + 1], entry[Limit + 1], dest[Limit + 1],
        cont[Limit + 1], pc[MaxIR + 1];
};
struct Scope {
    U count, enums[MaxBodies], chars[Files];
};
struct Workspace {
    Scope scope;
    Job jobs[MaxBodies + 1];
#ifdef WARP_DEPENDENCIES
    U edges[MaxBodies / 32][MaxBodies];
#endif
};
struct Record {
    U op, start, end, token, child, next, type, value, binding;
};
struct Summary {
    U root, count, reason, at, input, result, first, offset, nir, word, words, symbol;
};
constexpr U Nodes = 8192, Instructions = 4096, Text = 16384;
struct Sym {
    U name, info;
    Wide value, size;
};
struct Elf {
    Wide header[8];
    Wide sections[6][8];
    char names[48 * (MaxBodies + 3)];
    Sym symbols[MaxBodies + 3];
    Wide relocations[Instructions][3];
    U text[Text];
};
struct Reply {
    Result inventory;
    U error, nodes, nir, words, symbols, bytes;
    U imports[MaxBodies + 1];
    Summary summary[MaxBodies + 1];
    Record expressions[Nodes];
    Inst ir[Instructions];
    Elf elf;
};
static_assert(sizeof(Sym) == 24 && sizeof(Summary) == 48 && sizeof(Record) == 36);
} // namespace front
