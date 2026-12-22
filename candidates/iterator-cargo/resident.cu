#define LEXER_LIBRARY
#include "../lexer-iterator/worker.cu"
#include "../lexer-delivery/service.cuh"

int main() { return serve<iterator_backend::Schedule>(); }
