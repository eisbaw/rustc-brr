#pragma once

// Diagnostic snapshots only. Run after the terminal stream fence, with the
// request still holding its slot. Exclude timestamps, addresses and stack scratch.
namespace cohort {
inline void dumpFacts(const Request &r, const std::string &path) {
    auto &j=r.job;
    auto &w=j.w;
    auto &q=w.q;
    auto &l=q.l;
    std::ofstream out(path+"/facts.bin",std::ios::binary);
    out<<"LDF1 "<<j.nonce<<"\n";
    auto rows=[&](const char *name,const auto *ptr,U count) {
        size_t bytes=sizeof(*ptr)*count;
        std::vector<unsigned char> data(bytes);
        CUDA(cudaMemcpy(data.data(),ptr,bytes,cudaMemcpyDeviceToHost));
        out<<name<<" "<<count<<" "<<sizeof(*ptr)<<"\n";
        out.write(reinterpret_cast<const char*>(data.data()),bytes);
    };
    rows("packet",q.p,l.typed);
    rows("typed",q.p+l.typed,l.type-l.typed);
    rows("types",q.p+l.type,l.parameter-l.type);
    rows("parameters",q.p+l.parameter,l.binding-l.parameter);
    rows("bindings",q.p+l.binding,l.capture-l.binding);
    rows("captures",q.p+l.capture,l.site-l.capture);
    rows("sites",q.p+l.site,l.adj-l.site);
    rows("adjustments",q.p+l.adj,6*l.adjustments);
    rows("info",j.info,l.nodes);
    rows("signatures",j.state->sig,l.bodies);
    rows("counts",j.state->adjustments,l.bodies);
    rows("failures",j.state->failure,l.bodies);
    rows("functions",w.m.fn,l.bodies);
    rows("instructions",w.m.code,w.m.slots);
    rows("reachable",w.reach,l.bodies);
    rows("exports",j.rows,l.bodies);
    rows("locals",j.bodies,l.bodies);
    rows("places",j.slots,w.m.slots);
    out.close();
    check(bool(out),"dataflow diagnostic write");
}
} // namespace cohort
