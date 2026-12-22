// One lane per call argument. A pair of words denotes a builtin deref
// followed by an autoref, or an identity. The expression ordinal guards
// against swapped results in the shared grid.
__device__ void adjust_batch(U *p, U group, U lane) {
  for (U i = group * Threads + lane; i < p[2]; i += Groups * Threads) {
    const U *j = p + 4 + 7 * i;
    U *out = p + p[0] + 2 * i;
    U action = 0;
    if (j[0] == j[1] && j[2] <= 1 && j[3] <= j[2] && j[6] <= 1) {
      if (!j[2] && j[4] == j[5])
        action = 1; // identical shared reference
      else if (!j[3])
        action = 2; // shared reborrow, possibly freezing &mut
      else
        action = j[6] ? 4 : 3; // mutable, with or without reservation
    }
    out[0] = i;
    out[1] = action;
  }
  __syncthreads();
}
