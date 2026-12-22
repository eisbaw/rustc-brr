// The parent walk owns the scrutinee and continuation. Each warp lowers
// a disjoint arm subtree, including nested branches and local loops.
constexpr U ArmWarps = 4;
struct ArmPlan {
    static constexpr U Max = 64;
    struct Piece {
        U root, length, type, coverage, exit, base;
    } pieces[Max];
    U match, count, used, complete, prefix;
};
static_assert(sizeof(LocalBody) + sizeof(ArmPlan) + MaskWords * sizeof(U) <= 48 * 1024);

// Each arm temporarily has its own view of the match result, coverage
// and pending exit. All other mutable facts belong to the arm subtree.
template <typename T> struct PerArm {
    T *array;
    U match;
    T result;
    DEVICE T &operator[](U k) { return k == match ? result : array[k]; }
};
struct ArmBody {
    decltype(LocalBody::t) &t;
    U *parent, *tail, *order, *entry;
    PerArm<U> dest, cont;
    PerArm<Fact> facts;
    Inst *ir;
    U nir, reason, at;
};

// The parser allocates each arm before its descendants. Use disjoint
// scratch slices between successive arm IDs. Slot zero is the fixup sentinel.
DEVICE U slice(ArmPlan &plan, U root, U k) {
    return plan.prefix + (root - plan.pieces[0].root) * 3 / 2 + 2 * k;
}
DEVICE void planArms(LocalBody &w, ArmPlan &plan, U i) {
    if (w.t.nodes[i].op != MatchExpr)
        return;
    // A break or continue cannot target a loop outside the fragment.
    for (U p = w.parent[i]; p; p = w.parent[p]) {
        U op = w.t.nodes[p].op;
        if (op == LoopExpr || op == WhileExpr || op == MatchExpr)
            return;
    }
    U n = 0;
    for (U k = w.t.nodes[w.t.nodes[i].child].next; k; k = w.t.nodes[k].next)
        ++n;
    if (n >= ArmWarps * 2 && n <= ArmPlan::Max)
        atomicMin(&plan.match, i);
}

DEVICE void armWalk(Resolve q, Module &g, Response &r, U b, LocalBody &w, ArmPlan &plan, U k) {
    auto &piece = plan.pieces[k];
    U root = piece.root, match = plan.match;
    U end = k + 1 < plan.count ? plan.pieces[k + 1].root : g.jobs[b].t.count + 1;
    ArmBody job{w.t,
                w.parent,
                w.tail,
                w.order,
                w.entry,
                {w.dest, match, 0},
                {w.cont, match, 0},
                {w.facts, match, {}},
                w.ir.first + slice(plan, root, k),
                1,
                Unsupported,
                0};
    BodyBuilder<ArmBody> walk{q, g, r, b, job, r.signatures[b]};
    walk.instructionLimit = slice(plan, end, k + 1) - slice(plan, root, k);
    if (!walk.tokenSignature() || !walk.walk(root, 0, root))
        return;
    piece.length = job.nir - 1;
    piece.type = job.facts.result.type;
    piece.coverage = job.dest.result;
    piece.exit = job.cont.result;
}

DEVICE bool joinArms(LocalBody &w, ArmPlan &plan) {
    U ty = 0, covered = 0, total = w.nir;
    for (U k = 0; k < plan.count; ++k) {
        auto &piece = plan.pieces[k];
        if (!piece.length || (ty && piece.type && ty != piece.type))
            return false;
        if (piece.type)
            ty = piece.type;
        covered |= piece.coverage;
        piece.base = total;
        total += piece.length;
    }
    // The suffix resumes in the shared instruction buffer.
    if (total > LocalBody::Instructions)
        return false;
    w.nir = total;
    w.facts[plan.match].type = ty;
    w.dest[plan.match] = covered;
    return true;
}

DEVICE void relocateArms(LocalBody &w, ArmPlan &plan, Job &j, U warp, U lane) {
    for (U k = warp; k < plan.count; k += ArmWarps) {
        auto p = plan.pieces[k];
        for (U i = lane + 1; i <= p.length; i += 32) {
            Inst x = w.ir.first[slice(plan, p.root, k) + i];
            bool miss = x.op == FlowCode::Miss || x.op == FlowCode::MissRange;
            if (i == p.exit)
                x.target = w.nir;
            else if (miss || x.op == Jump || x.op == IfZero || x.op == BranchTrue)
                x.target += p.base - 1;
            // These instructions use next for a field or argument index.
            if (!miss && !(x.op == Dispatch && (x.b == 2 || x.b == FlowCode::WithScalar)))
                x.next += p.base - 1;
            j.ir[p.base + i - 1] = x;
        }
    }
}

DEVICE void stageBody(LocalBody &w, Job &j) {
    if (!threadIdx.x) {
        w.t.root = j.t.root;
        w.reason = j.reason;
        w.at = j.at;
        w.ir.global = j.ir;
    }
    for (U i = threadIdx.x; i <= j.t.count; i += blockDim.x) {
        w.t.nodes[i] = i ? j.t.nodes[i] : Expr{};
        w.parent[i] = i && i != j.t.root ? j.parent[i] : 0;
        w.tail[i] = i ? j.tail[i] : 0;
        w.order[i] = i ? j.order[i] : 0;
        w.facts[i] = {};
        w.cont[i] = w.entry[i] = w.dest[i] = 0;
    }
}

__global__ void matchBodies(const Source *s, Arena *a, Module *g, Response *r, BodyCycles *cycles) {
    U b = blockIdx.x + 1, tid = threadIdx.x, warp = tid / 32, lane = tid % 32;
    if (b > a->out.bodies || a->out.error != ~Wide(0))
        return;
    Resolve q{{{*s, *a}}};
    Job &j = g->jobs[b];
    __shared__ LocalBody w;
    __shared__ ArmPlan plan;
    Wide start = cycles ? clock64() : 0, loaded = start, walked = start;
    if (!tid) {
        plan.match = ~0u;
        plan.count = plan.used = plan.complete = 0;
    }
    if (candidate(q, *g, *r, b)) {
        stageBody(w, j);
        __syncthreads();
        if (j.t.count >= 128)
            for (U i = tid + 1; i <= j.t.count; i += blockDim.x)
                planArms(w, plan, i);
        __syncthreads();
        BodyBuilder<LocalBody> main{q, *g, *r, b, w, r->signatures[b]};
        bool ok = false;
        if (!tid) {
            if (cycles)
                loaded = clock64();
            if (plan.match == ~0u)
                ok = main.run();
            else {
                U test = w.t.nodes[plan.match].child, first = w.t.nodes[test].next;
                if (main.beginBody() && main.walk(w.t.root, first) && w.facts[test].type == Char &&
                    w.nir <= LocalBody::Instructions) {
                    plan.prefix = w.nir;
                    U last = 0;
                    for (U k = first; k; k = w.t.nodes[k].next) {
                        if (k <= last || w.t.nodes[k].op != ArmExpr) {
                            plan.count = 0;
                            break;
                        }
                        plan.pieces[plan.count++] = {k, 0, 0, 0, 0, 0};
                        last = k;
                    }
                    if (plan.count &&
                        slice(plan, j.t.count + 1, plan.count) > LocalBody::Instructions)
                        plan.count = 0;
                }
            }
        }
        __syncthreads();
        if (plan.match != ~0u) {
            if (!lane) {
                if (cycles)
                    cycles[b].start[warp] = clock64();
                for (U k = warp; k < plan.count; k += ArmWarps)
                    armWalk(q, *g, *r, b, w, plan, k);
                if (cycles)
                    cycles[b].finish[warp] = clock64();
            }
            __syncthreads();
            if (!tid)
                plan.complete = plan.count && joinArms(w, plan);
            __syncthreads();
            if (plan.complete) {
                relocateArms(w, plan, j, warp, lane);
                __syncthreads();
                for (U i = plan.prefix + tid; i < w.nir; i += blockDim.x)
                    w.ir.first[i] = j.ir[i];
                __syncthreads();
                if (!tid) {
                    plan.used = plan.count;
                    ok = main.walk(plan.match, 0, 0, true) && main.finishBody();
                }
            } else {
                // A failed arm, incompatible type or full slice needs the
                // original ordered diagnostic, including the first bad node.
                stageBody(w, j);
                __syncthreads();
                if (!tid)
                    ok = BodyBuilder<LocalBody>{q, *g, *r, b, w, r->signatures[b]}.run();
            }
        }
        if (!tid) {
            j.nir = ok ? w.nir : 0;
            j.reason = ok ? 0 : w.reason;
            j.at = ok ? 0 : w.at;
            if (ok)
                j.sig = w.sig;
            if (cycles)
                walked = clock64();
        }
        __syncthreads();
        for (U i = tid + 1; i <= j.t.count; i += blockDim.x)
            j.facts[i] = j.reason ? Fact{} : w.facts[i];
        for (U k = tid; k < j.nir && k < LocalBody::Instructions; k += blockDim.x)
            j.ir[k] = w.ir.first[k];
    }
    __syncthreads();
    if (warp || j.reason)
        return;
    Wide published = cycles ? clock64() : 0;
    collectEdges(*g, b, a->out.bodies);
    __syncwarp();
    if (!j.reason && j.nir && j.ir[0].op == BeginFlow)
        FlowCode{j, nullptr, 0, 0}.layoutWarp();
    __syncwarp();
    if (cycles && !lane) {
        auto &c = cycles[b];
        c.load = loaded - start;
        c.walk = walked - loaded;
        c.publish = published - walked;
        c.layout = clock64() - published;
        c.arms = plan.used;
        c.warps = plan.used ? ArmWarps : 0;
    }
}
