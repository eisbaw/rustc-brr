#include "optimize.cuh"

int main(int argc, char **argv) {
    return native::run<quality::Schedule,true>(argc,argv);
}
