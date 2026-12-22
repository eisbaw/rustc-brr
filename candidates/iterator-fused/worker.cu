#include "compiler.cuh"

int main(int argc,char **argv) {
    return infer::run<fused::Profile>(argc,argv);
}
