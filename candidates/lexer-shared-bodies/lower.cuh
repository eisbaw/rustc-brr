// One independent tree per warp. Keep the ordered builder's working set
// local to its SM. The IR tail still has the full module capacity.
struct LocalBody {
    static constexpr U Nodes = 501, Instructions = 640;
    struct {
        U root;
        Expr nodes[Nodes];
    } t;
    Fact facts[Nodes];
    U parent[Nodes], tail[Nodes], order[Nodes], entry[Nodes], dest[Nodes], cont[Nodes];
    SignatureInfo sig;
    U reason, at, nir;
    struct {
        Inst first[Instructions];
        Inst *global;
        DEVICE Inst &operator[](U k) { return k < Instructions ? first[k] : global[k]; }
    } ir;
};
static_assert(sizeof(LocalBody) + MaskWords * sizeof(U) <= 48 * 1024);

struct BodyCycles {
    Wide load, walk, publish, layout;
#ifdef MATCH_ARMS
    U arms, warps;
    Wide start[4], finish[4];
#endif
};

#ifdef MATCH_ARMS
#include "../lexer-match-arms/lower.cuh"
#else
__global__ void sharedBodies(const Source *s, Arena *a, Module *g, Response *r,
                             BodyCycles *cycles) {
    U b = blockIdx.x + 1, lane = threadIdx.x;
    if (b > a->out.bodies || a->out.error != ~Wide(0))
        return;
    Resolve q{{{*s, *a}}};
    Job &j = g->jobs[b];
    __shared__ LocalBody local;
    Wide start = cycles ? clock64() : 0, loaded = start, walked = start;
    if (candidate(q, *g, *r, b)) {
        U count = j.t.count;
        if (count >= LocalBody::Nodes) {
            if (!lane)
                j.reason = Capacity;
            return;
        }
        for (U i = lane; i <= count; i += 32) {
            local.t.nodes[i] = i ? j.t.nodes[i] : Expr{};
            local.parent[i] = i && i != j.t.root ? j.parent[i] : 0;
            local.tail[i] = i ? j.tail[i] : 0;
            local.order[i] = i ? j.order[i] : 0;
            local.facts[i] = {};
            local.cont[i] = local.entry[i] = local.dest[i] = 0;
        }
        __syncwarp();
        if (!lane) {
            local.t.root = j.t.root;
            local.reason = j.reason;
            local.at = j.at;
            local.ir.global = j.ir;
            if (cycles)
                loaded = clock64();
            if (BodyBuilder<LocalBody>{q, *g, *r, b, local, r->signatures[b]}.run()) {
                j.nir = local.nir;
                j.sig = local.sig;
                j.reason = j.at = 0;
            } else {
                j.nir = 0;
                j.reason = local.reason;
                j.at = local.at;
            }
            if (cycles)
                walked = clock64();
        }
        __syncwarp();
        for (U i = lane + 1; i <= count; i += 32)
            j.facts[i] = j.reason ? Fact{} : local.facts[i];
        for (U k = lane; k < j.nir && k < LocalBody::Instructions; k += 32)
            j.ir[k] = local.ir.first[k];
        __syncwarp();
    }
    if (j.reason)
        return;
    Wide published = cycles ? clock64() : 0;
    collectEdges(*g, b, a->out.bodies);
    __syncwarp();
    if (!j.reason && j.nir && j.ir[0].op == BeginFlow)
        FlowCode{j, nullptr, 0, 0}.layoutWarp();
    __syncwarp();
    if (cycles && !lane)
        cycles[b] = {loaded - start, walked - loaded, published - walked, clock64() - published};
}
#endif
