#pragma once
#include "model.cuh"

namespace front {

// The Pratt parser is an explicit continuation machine. The value in
// 'returned' belongs to the calling frame until it links or wraps it.
struct Reader {
    enum Step : U {
        Start,
        More,
        Finish,
        Sequence,
        Argument,
        TupleFirst,
        Statement,
        StatementValue,
        Condition,
        BranchValue,
        ArmStart,
        ArmGuard,
        ArmValue,
        ArmList,
        ArmDone,
        FieldStart,
        FieldValue,
        IndexValue
    };
    struct Frame {
        Step step;
        U min, restricted, first, node, tail;
    };
    static constexpr U Depth = 64;
    Resolve q;
    Tree &t;
    U pos, stop, top, returned;
    Frame stack[Depth];

    DEVICE U kind() const { return pos < stop ? q.kind(pos) : 0; }
    DEVICE bool word(const char *s) const { return pos < stop && q.word(pos, s); }
    DEVICE void fail(U token = 0) {
        if (!t.error)
            t.error = token ? token : pos;
    }
    DEVICE bool take(U k) {
        if (kind() != k)
            return false;
        ++pos;
        return true;
    }
    DEVICE bool expect(U k) {
        if (take(k))
            return true;
        fail();
        return false;
    }
    DEVICE U make(U op, U token, U first, U last) {
        if (t.count >= Limit) {
            fail(token);
            return 0;
        }
        t.nodes[++t.count] = {op, token, first, last, 0, 0};
        return t.count;
    }
    DEVICE void begin(Frame &f, U op, U token) {
        f.node = make(op, token, f.first, pos - 1);
        f.tail = 0;
    }
    DEVICE void link(Frame &f, U node) {
        if (t.error)
            return;
        if (f.tail)
            t.nodes[f.tail].next = node;
        else
            t.nodes[f.node].child = node;
        f.tail = node;
    }
    DEVICE void wrap(Frame &f, U op, U token) {
        U left = f.node;
        begin(f, op, token);
        link(f, left);
    }
    DEVICE void push(Step step = Start, U min = 1, U restricted = 0) {
        if (top >= Depth)
            return fail();
        stack[top++] = {step, min, restricted, pos, 0, 0};
    }
    DEVICE void pop(Frame &f) {
        returned = f.node;
        --top;
    }
    DEVICE void finish(Frame &f) {
        if (t.error)
            return;
        t.nodes[f.node].last = pos - 1;
        f.step = More;
    }
    DEVICE void complete(Frame &f) {
        finish(f);
        pop(f);
    }
    DEVICE bool blocklike(U op) const {
        return op == BlockExpr || op == MatchExpr || op == IfExpr || op == WhileExpr || op == LoopExpr;
    }
    DEVICE bool end() const { return !kind() || close(kind()) || kind() == ',' || kind() == ';'; }
    DEVICE bool literal() const {
        return kind() == Number || kind() == String || kind() == Literal || word("true") || word("false");
    }
    DEVICE U path() {
        U token = pos;
        if (!expect(Name))
            return 0;
        while (take(Path)) {
            token = pos;
            if (!expect(Name))
                return 0;
        }
        return token;
    }

    // No implicit syntax in the pattern graph. Preserve destructuring,
    // @ bindings and range patterns as distinct token intervals pending
    // pattern lowering. Do not treat them as unqualified names.
    DEVICE U pattern(U limit) {
        U start = pos;
        if (pos >= limit) {
            fail();
            return 0;
        }
        U op = PatternExpr, token = start;
        if (start + 1 == limit && literal())
            op = Lit;
        else if (start + 1 == limit && word("_"))
            op = Wildcard;
        else if (kind() == Name) {
            U p = start;
            while (p + 2 < limit && q.kind(p + 1) == Path && q.kind(p + 2) == Name)
                p += 2;
            if (p + 1 == limit && (p != start || !q.binding(start))) {
                op = PathExpr;
                token = p;
            }
        }
        pos = limit;
        return make(op, token, start, limit - 1);
    }
    DEVICE void arm(Frame &f) {
        begin(f, ArmExpr, pos);
        take('|');
        for (;;) {
            U p = pos;
            while (p < stop && q.kind(p) != '|' && q.kind(p) != MatchArrow && !q.word(p, "if")) {
                if (close(q.kind(p)) || q.kind(p) == ',')
                    return fail(p);
                p = (open(q.kind(p)) ? q.mate(p) : p) + 1;
            }
            if (p >= stop)
                return fail();
            link(f, pattern(p));
            if (t.error || !take('|'))
                break;
        }
        if (t.error)
            return;
        if (word("if")) {
            ++pos;
            f.step = ArmGuard;
            return push();
        }
        if (!expect(MatchArrow))
            return;
        f.step = ArmValue;
        push();
    }
    DEVICE void binding(Frame &f) {
        begin(f, LetExpr, pos);
        U limit = ++pos;
        while (limit < stop && q.kind(limit) != '=' && q.kind(limit) != ':') {
            if (q.kind(limit) == ';' || close(q.kind(limit)))
                return fail(limit);
            limit = (open(q.kind(limit)) ? q.mate(limit) : limit) + 1;
        }
        if (limit >= stop)
            return fail();
        link(f, pattern(limit));
        if (take(':')) {
            U start = pos;
            U name = path();
            if (t.error)
                return;
            link(f, make(PathExpr, name, start, pos - 1));
        }
        if (!expect('='))
            return;
        f.step = Finish;
        push(Start, 1, f.restricted);
    }
    DEVICE void closure(Frame &f) {
        if (word("move"))
            ++pos;
        for (U j = 1; j <= q.a.out.bodies; ++j) {
            const Body &body = q.a.out.body[j];
            if (body.kind == Closure && body.symbol == pos && body.last < stop) {
                U pipe = pos;
                pos = body.last + 1;
                begin(f, ClosureExpr, pipe);
                return;
            }
        }
        fail();
    }
    DEVICE void prefix(Frame &f) {
        U first = pos;
        f.step = More;
        if (literal()) {
            ++pos;
            return begin(f, Lit, first);
        }
        if (take('{')) {
            begin(f, BlockExpr, first);
            f.step = Statement;
            return;
        }
        if (take('(')) {
            if (take(')'))
                return begin(f, TupleExpr, first);
            f.step = TupleFirst;
            return push();
        }
        if (take('[')) {
            begin(f, ArrayExpr, first);
            f.step = Sequence;
            return;
        }
        if (word("let"))
            return binding(f);
        if (word("if") || word("match") || word("while")) {
            U op = word("if") ? IfExpr : word("while") ? WhileExpr : MatchExpr;
            ++pos;
            begin(f, op, first);
            f.step = Condition;
            return push(Start, 1, 1);
        }
        if (word("loop")) {
            ++pos;
            if (kind() != '{')
                return fail();
            begin(f, LoopExpr, first);
            f.step = BranchValue;
            return push(Start, 15);
        }
        if (word("return") || word("break") || word("continue") || kind() == Range) {
            U op = word("return")     ? ReturnExpr
                   : word("break")    ? BreakExpr
                   : word("continue") ? ContinueExpr
                                      : RangeExpr;
            ++pos;
            begin(f, op, first);
            if (op == ContinueExpr || end())
                return;
            f.step = Finish;
            return push(Start, op == RangeExpr ? 3 : 1, f.restricted);
        }
        if (kind() == '!' || kind() == '-' || kind() == '*' || kind() == '&') {
            bool borrow = kind() == '&';
            ++pos;
            if (borrow && word("mut"))
                ++pos;
            begin(f, borrow ? BorrowExpr : Unary, first);
            f.step = Finish;
            return push(Start, 13, f.restricted);
        }
        if (kind() == '|' || kind() == Either || word("move"))
            return closure(f);
        if (kind() != Name)
            return fail();
        U name = path();
        if (t.error)
            return;
        if (take('!')) {
            if (!expect('('))
                return;
            begin(f, MacroExpr, name);
            f.step = Sequence;
        } else if (!f.restricted && take('{')) {
            begin(f, StructExpr, name);
            f.step = Sequence;
        } else
            begin(f, PathExpr, name);
    }
    DEVICE U precedence() const {
        switch (kind()) {
        case '=':
        case Assignment:
            return 1;
        case Range:
            return 2;
        case Either:
            return 3;
        case Both:
            return 4;
        case Equality:
        case Compare:
        case '<':
        case '>':
            return 5;
        case '|':
            return 6;
        case '^':
            return 7;
        case '&':
            return 8;
        case '+':
        case '-':
            return 10;
        case '*':
        case '/':
        case '%':
            return 11;
        case Name:
            return word("as") ? 12 : 0;
        default:
            return 0;
        }
    }
    DEVICE void more(Frame &f) {
        U op = pos;
        if (f.min > 14)
            return pop(f);
        // A block-valued arm or statement may omit the separator. A
        // following tuple pattern then starts a new arm.
        if (top > 1 && blocklike(t.nodes[f.node].op) && kind() != '.' && kind() != '?' &&
            q.kind(f.first) != '(' &&
            (stack[top - 2].step == ArmValue || stack[top - 2].step == StatementValue))
            return pop(f);
        if (take('?'))
            return wrap(f, TryExpr, op);
        if (take('.')) {
            U member = pos;
            if (!take(Name) && !take(Number))
                return fail();
            if (take('(')) {
                wrap(f, MethodCall, member);
                f.step = Sequence;
            } else
                wrap(f, Member, member);
            return;
        }
        if (take('(')) {
            wrap(f, CallExpr, op);
            f.step = Sequence;
            return;
        }
        if (take('[')) {
            wrap(f, IndexExpr, op);
            f.step = IndexValue;
            return push();
        }
        U prec = precedence();
        if (prec < f.min)
            return pop(f);
        // Comparisons and ranges are non-associative. A parenthesized
        // comparison has its own new Pratt frame around the inner node.
        auto lhs = t.nodes[f.node];
        if (q.kind(f.first) != '(' || q.mate(f.first) != lhs.last) {
            U k = q.kind(lhs.token);
            if ((prec == 2 && lhs.op == RangeExpr) ||
                (prec == 5 && lhs.op == Binary && (k == Equality || k == Compare || k == '<' || k == '>')))
                return fail();
        }
        ++pos;
        if (prec == 12) {
            wrap(f, Cast, op);
            U start = pos;
            U name = path();
            if (t.error)
                return;
            link(f, make(PathExpr, name, start, pos - 1));
            return finish(f);
        }
        wrap(f, prec == 1 ? AssignExpr : prec == 2 ? RangeExpr : Binary, op);
        if (prec == 2 && end())
            return;
        f.step = Finish;
        push(Start, prec + (prec != 1), f.restricted);
    }
    DEVICE U closer(Frame &f) const {
        U op = t.nodes[f.node].op;
        return op == ArrayExpr ? ']' : op == StructExpr ? '}' : ')';
    }
    DEVICE void skipDisabled() {
        while (pos < stop) {
            if (q.a.hidden[pos])
                ++pos;
            else if (kind() == '#' && q.kind(pos + 1) == '[' && q.word(pos + 2, "cfg"))
                pos = q.mate(pos + 1) + 1;
            else
                break;
        }
    }
    DEVICE void step(Frame &f) {
        switch (f.step) {
        case Start:
            return prefix(f);
        case More:
            return more(f);
        case Finish:
            link(f, returned);
            return finish(f);
        case IndexValue:
            link(f, returned);
            if (expect(']'))
                finish(f);
            return;
        case TupleFirst:
            if (take(')')) {
                f.node = returned;
                t.nodes[f.node].first = f.first;
                return finish(f);
            }
            if (!expect(','))
                return;
            begin(f, TupleExpr, f.first);
            link(f, returned);
            f.step = Sequence;
            return;
        case Sequence:
            skipDisabled();
            if (take(closer(f)))
                return finish(f);
            f.step = Argument;
            return push(t.nodes[f.node].op == StructExpr ? FieldStart : Start);
        case Argument:
            link(f, returned);
            if (!take(',') && kind() != closer(f))
                return fail();
            f.step = Sequence;
            return;
        case FieldStart:
            if (!expect(Name))
                return;
            begin(f, FieldExpr, f.first);
            if (take(':')) {
                f.step = FieldValue;
                return push();
            }
            link(f, make(PathExpr, f.first, f.first, f.first));
            return complete(f);
        case FieldValue:
            link(f, returned);
            return complete(f);
        case Statement:
            skipDisabled();
            if (take('}'))
                return finish(f);
            if (take(';'))
                return;
            if (word("fn")) {
                for (U j = 1; j <= q.a.out.bodies; ++j) {
                    const auto &b = q.a.out.body[j];
                    if (b.first == pos && b.kind == Function && b.last < stop) {
                        U start = pos;
                        pos = b.last + 1;
                        link(f, make(PatternExpr, start, start, pos - 1));
                        return;
                    }
                }
                return fail();
            }
            f.step = StatementValue;
            return push();
        case StatementValue:
            link(f, returned);
            if (!take(';') && !blocklike(t.nodes[returned].op) &&
                (kind() != '}' || t.nodes[returned].op == LetExpr))
                return fail();
            f.step = Statement;
            return;
        case Condition:
            link(f, returned);
            if (kind() != '{')
                return fail();
            if (t.nodes[f.node].op == MatchExpr) {
                ++pos;
                f.step = ArmList;
                return;
            }
            f.step = BranchValue;
            return push(Start, 15);
        case BranchValue:
            link(f, returned);
            if (t.nodes[f.node].op == IfExpr && word("else")) {
                ++pos;
                if (kind() != '{' && !word("if"))
                    return fail();
                f.step = Finish;
                return push(Start, 15);
            }
            return finish(f);
        case ArmList:
            if (take('}'))
                return finish(f);
            f.step = ArmDone;
            return push(ArmStart);
        case ArmStart:
            return arm(f);
        case ArmGuard: {
            U first = t.nodes[returned].first - 1;
            U guard = make(PatternExpr, first, first, pos - 1);
            if (t.error)
                return;
            t.nodes[guard].child = returned;
            link(f, guard);
            if (!expect(MatchArrow))
                return;
            f.step = ArmValue;
            return push();
        }
        case ArmValue:
            link(f, returned);
            if (kind() != ',' && kind() != '}' && !blocklike(t.nodes[returned].op))
                return fail();
            return complete(f);
        case ArmDone:
            link(f, returned);
            take(',');
            f.step = ArmList;
            return;
        default:
            return fail();
        }
    }
    DEVICE void run() {
        push();
        U budget = 16 * Limit;
        while (top && !t.error && budget) {
            --budget;
            step(stack[top - 1]);
        }
        if (top || !returned || pos != stop)
            fail();
        if (!t.error)
            t.root = returned;
    }
};

DEVICE U fieldlessVariants(Resolve q, U name) {
    if (!q.word(name - 1, "enum") || q.kind(name) != Name || q.kind(name + 1) != '{')
        return 0;
    U stop = q.mate(name + 1), count = 0;
    for (U p = name + 2; p < stop; p += 2) {
        if (q.kind(p) != Name || ++count > 32 || (p + 1 < stop && q.kind(p + 1) != ','))
            return 0;
        for (U prev = name + 2; prev < p; prev += 2)
            if (q.equal(p, prev))
                return 0;
    }
    return count;
}

// The fieldless Copy expansion is { *self }. Every synthetic node
// inherits the derive site. Payload fields also need generated
// obligations and therefore require another expansion.
DEVICE bool copyClone(Resolve q, const Body &body) {
    U site = body.symbol;
    if (!q.word(site, "Clone") || !fieldlessVariants(q, body.receiver))
        return false;
    U list = q.parent(site), last = q.mate(list);
    U clone = 0, copy = 0;
    for (U p = list + 1; p < last; p += 2) {
        if (q.kind(p) != Name || (p + 1 < last && q.kind(p + 1) != ','))
            return false;
        clone += q.word(p, "Clone");
        copy += q.word(p, "Copy");
    }
    return clone == 1 && copy == 1;
}

DEVICE void parse(Resolve q, U b, Tree &t) {
    auto &body = q.a.out.body[b];
    t.root = t.count = t.error = 0;
    t.nodes[0] = {};
    if (body.kind == Generated) {
        U site = body.symbol;
        if (!copyClone(q, body)) {
            t.error = site;
            return;
        }
        t.root = 1;
        t.count = 3;
        t.nodes[1] = {BlockExpr, site, site, site, 2, 0};
        t.nodes[2] = {Unary, site, site, site, 3, 0};
        t.nodes[3] = {PathExpr, site, site, site, 0, 0};
        return;
    }
    U stop = body.last + (body.kind != Constant);
    Reader r{q, t, body.value, stop, 0, 0, {}};
    r.run();
}
} // namespace front
