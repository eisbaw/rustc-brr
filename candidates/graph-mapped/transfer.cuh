// Included inside source_graph. Each graph owns a pinned input and output.
// Neither host buffer can be reused before the submitting stream synchronizes.
template <class T> void map_buffer(T **host, T **mapped) {
    check(cudaHostAlloc(host, sizeof(T), cudaHostAllocMapped));
    check(cudaHostGetDevicePointer(mapped, *host, 0));
}

template <class T> __device__ void transfer(const T *src, T *dst) {
    static_assert(sizeof(T) % sizeof(Word) == 0);
    auto i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < sizeof(T) / sizeof(Word)) {
        auto off = i * sizeof(Word);
        memcpy(reinterpret_cast<char *>(dst) + off, reinterpret_cast<const char *>(src) + off,
               sizeof(Word));
    }
}

constexpr unsigned Lanes = 128;
template <class T>
constexpr unsigned blocks = (sizeof(T) / sizeof(Word) + Lanes - 1) / Lanes;

__global__ void ingest(const Request *src, Request *dst) { transfer(src, dst); }
__global__ void deliver(const Product *src, Product *dst) { transfer(src, dst); }
