#include "schedule.cuh"

int main(int argc, char **argv) {
    return native::run<lexer_module::Schedule,true>(argc,argv);
}
