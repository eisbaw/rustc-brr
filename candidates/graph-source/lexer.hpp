#pragma once
#include "frame.hpp"
#include "../lexer-source/syntax.cuh"
namespace source_graph {
struct Request {
    Inputs rest;
    syntax::Source lexer;
};
// All spans refer back to the same request. No host identities or names.
struct Span {
    Word at, size;
};
struct Exports {
    Span factory, kind, len, enumeration;
    Span variants[96];
    Word count, ready;
    Word imports[2], sites[2];
};
struct Compiler;
Compiler *create();
size_t lexer_bytes();
void destroy(Compiler *);
void compile(Compiler *, syntax::Source *, Word, Exports *, Product *);
} // namespace source_graph
