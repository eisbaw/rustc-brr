#include "compiler.cuh"
#include "../lexer-delivery/service.cuh"

int main() { return serveRequests<infer::run<fused::Profile>>(); }
