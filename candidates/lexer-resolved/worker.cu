#include "profile.cuh"

int main(int argc,char **argv) {
    return infer::run<lexer_resolved::Profile>(argc,argv);
}
