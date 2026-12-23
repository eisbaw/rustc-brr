// Included in namespace syntax after Body and Result. Allocation order never
// becomes a definition ID. Only the subsequent source-order scan assigns IDs.
struct OwnerPool {
    U count;
    U slot[MaxTokens];
    Body rows[MaxBodies];

    DEVICE bool stage(U token, const Body &body) {
#ifdef __CUDA_ARCH__
        U row = atomicAdd(&count, 1u);
#else
        U row = count++;
#endif
        if (row >= MaxBodies)
            return false;
        rows[row] = body;
        slot[token] = row + 1;
        return true;
    }

    // Called after the discovery kernel, never concurrently with stage().
    DEVICE bool contains(U token) const { return slot[token] != 0; }
    DEVICE const Body &operator[](U token) const { return rows[slot[token] - 1]; }
};
