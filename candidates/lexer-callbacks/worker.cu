#include "schedule.cuh"

int main(int argc, char **argv) {
    return native::run<callbacks::Schedule,true>(argc,argv);
}
