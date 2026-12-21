#pragma once
#include "../source-queries/index.hpp"
#include "../source-rlib/export.hpp"

namespace source {
enum Step : U {
    Open,
    Next,
    Initializer,
    Update,
    AfterExpr,
    Operand,
    Infix,
    Rhs,
    Paren,
    Args,
    Cond,
    Then,
    Else
};
struct Context {
    Step step;
    U start, min_prec, lhs, op, x, y, z, args[3];
    bool compare, control;
};
struct Local {
    U name, key;
};

__device__ U binary(U k) {
    switch (k) {
    case '+':
        return 1;
    case '-':
        return 2;
    case '*':
        return 3;
    case '&':
        return 4;
    case '|':
        return 5;
    case '^':
        return 6;
    case Equal:
        return 7;
    case NotEqual:
        return 8;
    case '<':
        return 9;
    case LessEqual:
        return 10;
    case '>':
        return 11;
    case GreaterEqual:
        return 12;
    default:
        return 0;
    }
}
__device__ U precedence(U op) {
    constexpr U levels[] = {0, 5, 5, 6, 4, 2, 3, 1, 1, 1, 1, 1, 1};
    return levels[op];
}

// Each continuation owns its expression's left value or statement list.
// Children complete before parents so all HIR edges point backwards.
struct Parser : Cursor {
    U count;
    const Symbols *symbols;
    Function &f;
    Node *nodes;
    Context *stack;
    Local locals[32];
    U visible = 0, depth = 0, err = 0, value = 0;

    __device__ void fail_at(U why = Syntax) {
        if (!err)
            err = why;
    }
    __device__ void expect(U k) {
        if (!eat(k))
            fail_at();
    }
    __device__ U name() {
        U at = pos;
        if (!ident()) {
            fail_at();
            return 0;
        }
        advance();
        return at;
    }
    __device__ U type() {
        if (take("bool"))
            return Bool;
        if (take("u32"))
            return U32;
        if (take("u64"))
            return U64;
        if (take("usize"))
            return Usize;
        if (eat('&')) {
            bool mut = take("mut");
            if (take("u64"))
                return mut ? Unique : Shared;
            fail_at();
            return Infer;
        }
        if (eat('(')) {
            expect(')');
            return Unit;
        }
        fail_at();
        return Infer;
    }
    __device__ U lookup(U at) const {
        for (U j = visible; j; --j)
            if (same(at, locals[j - 1].name))
                return locals[j - 1].key;
        return ~0u;
    }
    __device__ U bind(U at) {
        Cursor pattern{text, tokens, at, end};
        if (pattern.is("None") || pattern.is("Some") || pattern.is("Ok") || pattern.is("Err")) {
            fail_at();
            return 0;
        }
        if (symbols) {
            U item = symbols->lookup(pattern, at);
            if (item != Missing && item >= ConstBase) {
                fail_at(Unsupported);
                return 0;
            }
        }
        if (f.bindings >= 32) {
            fail_at(Limit);
            return 0;
        }
        locals[visible++] = {at, f.bindings};
        return f.bindings++;
    }
    __device__ void signature() {
        expect('(');
        while (!err && !eat(')')) {
            if (f.argc >= 3)
                return fail_at(Limit);
            if (take("mut"))
                f.mutable_args |= 1u << f.argc;
            U at = name();
            if (err)
                return;
            if (lookup(at) != ~0u)
                return fail_at(Duplicate);
            bind(at);
            expect(':');
            f.args[f.argc++] = type();
            if (!eat(',')) {
                expect(')');
                break;
            }
        }
        f.result = eat(Arrow) ? type() : Unit;
    }
    __device__ U node(U kind, U offset, U a = 0, U b = 0, U c = 0, U d = 0) {
        if (f.count == Nodes) {
            fail_at(Limit);
            return 0;
        }
        nodes[f.count] = {kind, offset, a, b, c, d};
        return ++f.count;
    }
    __device__ U number() {
        U at = pos, last = pos + tokens[pos].len, i = at;
        Wide v = 0;
        while (i < last && digit(text[i])) {
            U d = text[i++] - '0';
            if (v > (~Wide(0) - d) / 10) {
                fail_at(Overflow);
                return 0;
            }
            v = v * 10 + d;
        }
        U t = Infer;
        if (i < last) {
            auto suffix = [&](const char *s, U n) {
                if (last - i != n)
                    return false;
                for (U j = 0; j < n; ++j)
                    if (s[j] != text[i + j])
                        return false;
                return true;
            };
            if (suffix("u64", 3))
                t = U64;
            else if (suffix("u32", 3))
                t = U32;
            else if (suffix("usize", 5))
                t = Usize;
            else
                fail_at();
        }
        if (t == U32 && v >> 32) fail_at(Overflow);
        advance();
        return node(Literal, at, t, U(v), U(v >> 32));
    }
    __device__ void push(Step step, U min_prec = 1) {
        if (depth == Depth)
            return fail_at(Limit);
        stack[depth++] = {step, pos, min_prec};
    }
    __device__ void done(U result) {
        --depth;
        value = result;
    }
    __device__ void sequence(Context &c, U part) {
        c.lhs = c.lhs ? node(Sequence, c.start, c.lhs, part) : part;
        c.step = Next;
    }
    __device__ void block_end(Context &c, U tail) {
        expect('}');
        visible = c.x;
        done(node(Sequence, c.start, c.lhs, tail));
    }
    __device__ void statement(Context &c) {
        if (peek() == '}')
            return block_end(c, 0);
        if (eat(';'))
            return;
        if (take("let")) {
            c.z = take("mut");
            c.y = name();
            c.op = eat(':') ? type() : U(Infer);
            if (eat('=')) {
                c.step = Initializer;
                push(Operand);
            } else {
                expect(';');
                sequence(c, node(Let, c.y, bind(c.y), c.op, c.z, 0));
            }
            return;
        }
        // Only direct nested places are accepted as assignment destinations.
        U saved = pos;
        bool store = eat('*');
        if (ident()) {
            U at = name();
            U k = peek();
            if (k == '=' || (k >= AddEq && k <= XorEq)) {
                c.y = lookup(at);
                if (c.y == ~0u)
                    return fail_at(Unknown);
                c.z = store ? Store : Assign;
                c.op = k == '=' ? 0 : k - AddEq + 1;
                advance();
                c.step = Update;
                push(Operand);
                return;
            }
        }
        pos = saved;
        c.control = is("if") || is("while");
        c.step = AfterExpr;
        push(Operand);
    }
    __device__ void primary(Context &c) {
        U at = pos;
        c.step = Infix;
        if (peek() == Number)
            c.lhs = number();
        else if (is("true") || is("false")) {
            c.lhs = node(Literal, at, Bool, is("true"));
            advance();
        } else if (eat('(')) {
            if (eat(')'))
                c.lhs = node(Sequence, at);
            else {
                c.step = Paren;
                push(Operand);
            }
        } else if (is("if") || is("while")) {
            c.op = is("if") ? If : While;
            advance();
            c.step = Cond;
            push(Operand);
        } else {
            bool load = eat('*');
            U key = name();
            if (err)
                return;
            U id = lookup(key);
            if (!load && eat('(')) {
                if (id != ~0u)
                    return fail_at();
                U fn = symbols ? symbols->lookup(*this, key) : Missing;
                if (fn >= count)
                    return fail_at(Unknown);
                c.x = fn;
                if (eat(')'))
                    c.lhs = node(Invoke, at, fn);
                else {
                    c.step = Args;
                    push(Operand);
                }
            } else if (!load && id == Missing && symbols) {
                U item = symbols->lookup(*this, key);
                if (item == Missing || item < ConstBase) return fail_at(Unknown);
                Arg v = symbols->values[item - ConstBase].value;
                c.lhs = node(Literal, at, symbols->entries[item].type, v.a, v.b);
            } else {
                if (id == ~0u)
                    return fail_at(Unknown);
                c.lhs = node(load ? Load : Read, at, id);
            }
        }
    }
    __device__ void parse() {
        signature();
        push(Open);
        expressions(*this);
    }
    __device__ bool postfix(Context &) { return false; }
    __device__ void call(Context &c) {
        c.lhs = node(Invoke, c.start, c.x, c.args[0], c.args[1], c.args[2]);
    }
    template<class P> __device__ void expressions(P &grammar) {
        while (depth && !err) {
            Context &c = stack[depth - 1];
            switch (c.step) {
            case Open:
                expect('{');
                c.x = visible;
                c.step = Next;
                break;
            case Next:
                statement(c);
                break;
            case Initializer:
                expect(';');
                sequence(c, node(Let, c.y, bind(c.y), c.op, c.z, value));
                break;
            case Update:
                if (peek() != '}')
                    expect(';');
                sequence(c, node(c.z, c.start, c.y, value, c.op));
                break;
            case AfterExpr:
                if (peek() == '}')
                    block_end(c, value);
                else {
                    bool semi = eat(';');
                    if (!semi && !c.control)
                        return fail_at();
                    sequence(c, node(Statement, c.start, value, semi));
                }
                break;
            case Operand:
                grammar.primary(c);
                break;
            case Infix: {
                if (grammar.postfix(c)) break;
                U op = binary(peek()), prec = precedence(op);
                // In statement position a control-flow expression ends at
                // its closing brace. A following '*' can start a new store.
                bool end_control =
                    depth > 1 && stack[depth - 2].step == AfterExpr && stack[depth - 2].control;
                if (end_control || prec < c.min_prec) {
                    done(c.lhs);
                    break;
                }
                if (prec == 1 && c.compare)
                    return fail_at();
                c.compare |= prec == 1;
                c.op = op;
                advance();
                c.step = Rhs;
                push(Operand, prec + 1);
                break;
            }
            case Rhs:
                c.lhs = node(Binary, c.start, c.op, c.lhs, value);
                c.step = Infix;
                break;
            case Paren:
                expect(')');
                c.lhs = value;
                c.step = Infix;
                break;
            case Args: {
                if (c.y == 3)
                    return fail_at(Limit);
                c.args[c.y++] = value;
                if (eat(',') && peek() != ')') {
                    push(Operand);
                    break;
                }
                expect(')');
                grammar.call(c);
                c.step = Infix;
                break;
            }
            case Cond:
                c.x = value;
                c.step = Then;
                push(Open);
                break;
            case Then:
                c.y = value;
                if (c.op == If && take("else")) {
                    c.step = Else;
                    push(Open);
                } else {
                    c.lhs = node(c.op, c.start, c.x, c.y);
                    c.step = Infix;
                }
                break;
            case Else:
                c.lhs = node(If, c.start, c.x, c.y, value);
                c.step = Infix;
                break;
            }
        }
        if (pos != end)
            fail_at();
    }
};

__global__ void parse_bodies(const U *request, const Token *tok, const Symbols *symbols, U *tree,
                             Context *stack, Limits cap, Status *status) {
    U id = blockDim.x * blockIdx.x + threadIdx.x;
    U count = tree[2];
    if (id >= count)
        return;
    const char *crate = (const char *)(request + 6);
    U len = request[3];
    const Entry &e = symbols->entries[id];
    Cursor c{crate + len, tok, e.name, e.end};
    Function f{};
    f.name = prefix(cap.items) + id * FunctionWords;
    f.nodes = f.name + NameWords;
    f.mutable_args = e.hidden << 16;
    char *symbol = (char *)(tree + f.name);
    symbol[f.length++] = 'g';
    symbol[f.length++] = '0' + len / 10;
    symbol[f.length++] = '0' + len % 10;
    for (U i = 0; i < len; ++i)
        symbol[f.length++] = crate[i];
    symbol[f.length++] = '_';
    for (U i = 0; i < tok[e.name].len; ++i)
        symbol[f.length++] = c.text[e.name + i];
    symbol[f.length++] = 0;
    c.pos = e.begin;
    Parser parser{c, count, symbols, f, (Node *)(tree + f.nodes), stack + id * Depth};
    parser.parse();
    if (parser.err)
        return reject(status, id, parser.pos, parser.err);
    if (request[0] == LibraryMagic)
        library_symbol(symbol, f, e.name);
    reinterpret_cast<Function *>(tree + 6)[id] = f;
}

// Close the parser epoch before reading any HIR. No lane can observe a
// partially formed tree, even if a different function failed to parse.
__global__ void seal(U *tree, Limits cap, Status *status, U *sizes) {
    Header &h = *reinterpret_cast<Header *>(tree);
    if (*status != ~0ull) {
        h.items = 0;
        return;
    }
    U n = 0;
    for (U i = 0; i < h.items; ++i) {
        Function &f = reinterpret_cast<Function *>(tree + 6)[i];
        f.first = n;
        n += f.count;
        if (n > cap.nodes) {
            h.items = 0;
            return reject(status, i, 0, Limit);
        }
    }
    h.ops = n;
    sizes[1] = h.items;
    sizes[2] = n;
}
} // namespace source
