// One CUDA context per session. Every request opens a fresh image, creates
// its own arenas and publishes its own new object, as in the cold worker.
#define LEXER_LIBRARY
#include "../lexer-token/worker.cu"
#include "service.cuh"

int main() { return serve<token::Schedule>(); }
