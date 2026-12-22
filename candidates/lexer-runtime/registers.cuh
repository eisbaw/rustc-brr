// Specialize straight-line view bodies. The private ABI takes the input
// address, scalar argument and result address in x0..2. Reserve x7..9 for
// them, x0..6 for UTF-8 decoding, and x10..17 for immutable value lanes.
// A move or projection just renames lanes. Calls and joins use stack code.
DEVICE bool leaf() {
    constexpr U limit = 16;
    if (j.t.count > limit || j.nir < 2 || j.ir[j.nir - 1].op != Output)
        return false;
    U budget = 0;
    for (U i = 1; i < j.nir; ++i) {
        auto x = j.ir[i];
        if (x.dst > limit || (x.op != Scalar && x.a > limit) || x.b > limit)
            return false;
        switch (x.op) {
        case Input:
            if (width(x.dst) < 2)
                return false;
            budget += width(x.dst);
            break;
        case Advance:
        case Pick:
            budget += 2;
            break;
        case Scalar:
        case Present:
        case Empty:
        case Difference:
            ++budget;
            break;
        case Project:
        case MoveView:
        case MakeCursor:
        case IndexParam:
        case Length:
        case Propagate:
        case Output:
            break;
        default:
            return false;
        }
    }
    if (budget > 8)
        return false;

    struct Value {
        U lo, hi, last;
    };
    Value values[limit + 1]{};
    auto move = [&](U d, U s) { put(0xaa0003e0 | (s << 16) | d); };
    auto result = [&](Value v) {
        put(0xa9000120 | (v.hi << 10) | v.lo); // stp ..., [x9]
        put(0xf9000920 | v.last);              // str ..., [x9,#16]
        put(0xd65f03c0);
    };
    move(7, 0);
    move(8, 1);
    move(9, 2);
    U next = 10;
    for (U i = 1; i < j.nir; ++i) {
        auto x = j.ir[i];
        Value v{31, 31, 31};
        Value a = values[x.op == Scalar ? 0 : x.a];
        switch (x.op) {
        case Input:
            v.lo = next++;
            v.hi = next++;
            put(0xa94000e0 | (v.hi << 10) | v.lo);
            if (width(x.dst) == 3) {
                v.last = next++;
                put(0xf94008e0 | v.last);
            }
            break;
        case Scalar:
            v.lo = next++;
            literal(v.lo, x.a);
            break;
        case IndexParam:
            v.lo = 8;
            break;
        case Project:
            if (!x.b)
                v = {a.lo, a.hi, 31};
            else
                v.lo = x.b == 1 ? a.hi : a.last;
            break;
        case MoveView:
            v = a;
            break;
        case MakeCursor:
            v = {a.lo, a.hi, values[x.b].lo};
            break;
        case Length:
            v.lo = a.hi;
            break;
        case Difference:
            v.lo = next++;
            put(0xcb000000 | (values[x.b].lo << 16) | (a.lo << 5) | v.lo);
            break;
        case Empty:
            v.lo = next++;
            put(0xf100001f | (a.hi << 5));
            put(0x9a9f17e0 | v.lo);
            break;
        case Advance:
        case Pick:
            move(0, a.lo);
            move(1, a.hi);
            move(2, x.b ? values[x.b].lo : 31);
            move(4, 31);
            advance();
            if (x.op == Advance)
                put(0xa90004e0); // update the borrowed cursor
            v.lo = next++;
            v.hi = next++;
            move(v.lo, 3);
            move(v.hi, 4);
            break;
        case Propagate:
            put(0xb5000080 | a.lo); // cbnz tag, +4
            result({31, 31, 31});
            v.lo = a.hi;
            break;
        case Present:
            v.lo = next++;
            literal(v.lo, 1);
            v.hi = a.lo;
            break;
        case Output:
            result(a);
            break;
        }
        values[x.dst] = v;
    }
    j.words = pos;
    return true;
}
