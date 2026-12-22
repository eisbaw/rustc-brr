#pragma once
#include "image.hpp"
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <vector>
#ifdef GPU_LEXER_COHORT
#include <stdexcept>
#endif

namespace lir {
using Clock = std::chrono::steady_clock;
using Words = std::vector<U>;
static void check(bool valid, const char *why) {
#ifdef GPU_LEXER_COHORT
    // The resident service catches malformed QIN4 packets per client.
    if (!valid) throw std::runtime_error(why);
#else
    if (!valid) { fprintf(stderr,"lexer-mir: %s\n",why); exit(2); }
#endif
}
static double elapsed(Clock::time_point t) {
    return std::chrono::duration<double,std::micro>(Clock::now()-t).count();
}

static Layout frame(const Words &data) {
    const U *h=data.data();
    check(data.size()>=11 && h[0]==0x354e4951,"expected QIN5");
    U pos=11;
    auto take=[&](U n, U width) {
        check(n<=(data.size()-pos)/width,"truncated QIN5 table");
        U at=pos;
        pos+=n*width;
        return at;
    };
    auto count=[&]() { return h[take(1,1)]; };
    Layout l{};
    l.owners=h[2]; l.nodes=h[3]; l.bodies=h[4]; l.edges=h[9];
    check(l.owners && l.bodies && l.nodes && l.bodies<=4096 && l.nodes<=262144,"input capacity");
    take(h[1],5);
    l.owner=take(l.owners,5);
    l.node=take(l.nodes,16);
    l.body=take(l.bodies,7);
    take(h[5],3); take(h[6],3); take(h[8],4);
    l.operand=take(l.nodes,5); l.edge=take(l.edges,1);
    take(h[10],7); l.typed=take(l.nodes,12);
    check(h[7] && h[7]<=4*data.size(),"bad string table length");
    l.strings=take((h[7]+3)/4,1);
    check(!reinterpret_cast<const char*>(h+l.strings)[h[7]-1],"unterminated string pool");
    U candidates=count();
    take(l.nodes,4); take(candidates,9);
    l.types=count(); l.type=take(l.types,6);
    U params=count(); l.parameter=take(params,3);
    check(count()==l.nodes,"wrong number of site records");
    l.site=take(l.nodes,4);
    l.adjustments=count(); l.adj=take(l.adjustments,6);
    l.bindings=count(); l.binding=take(l.bindings,5);
    l.patterns=count(); l.pattern=take(l.patterns,3);
    l.captures=count(); l.capture=take(l.captures,12);
    take(count(),4);
    l.fields=count(); l.field=take(l.fields,2);
    check(pos==data.size(),"unexpected trailing data");
    return l;
}

} // namespace lir
