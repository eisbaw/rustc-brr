// One warp owns a body. Count the instructions in parallel, then use an
// exclusive prefix per tile to give each IR operation a disjoint text range.
// Fixups read only the completed PC table in the later artifact launch.
DEVICE void layoutWarp() {
    U lane = threadIdx.x;
    prologue();
    U start = pos;
    for (U tile = 0; tile < j.nir; tile += 32) {
        U i = tile + lane;
        pos = 0;
        if (i < j.nir)
            instruction(i);
        U sum = pos;
        for (U delta = 1; delta < 32; delta *= 2) {
            U prev = __shfl_up_sync(0xffffffff, sum, delta);
            if (lane >= delta)
                sum += prev;
        }
        if (i < j.nir)
            j.pc[i] = start + sum - pos;
        start += __shfl_sync(0xffffffff, sum, 31);
    }
    if (!lane)
        j.words = start;
}
DEVICE void emitWarp() {
    if (!threadIdx.x)
        prologue();
    for (U i = threadIdx.x; i < j.nir; i += 32) {
        pos = j.pc[i];
        instruction(i);
    }
}
