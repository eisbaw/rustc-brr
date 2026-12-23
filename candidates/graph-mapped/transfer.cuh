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

// Verify the actual captured dependency in traced runs. Activity timestamps
// alone can report overlapping tails for successive same-stream graph nodes.
void audit_delivery(cudaGraph_t graph) {
    size_t count = 0;
    check(cudaGraphGetNodes(graph, nullptr, &count));
    std::vector<cudaGraphNode_t> nodes(count);
    check(cudaGraphGetNodes(graph, nodes.data(), &count));
    auto kernel = [](cudaGraphNode_t node) -> void * {
        cudaGraphNodeType type;
        check(cudaGraphNodeGetType(node, &type));
        if (type != cudaGraphNodeTypeKernel)
            return nullptr;
        cudaKernelNodeParams params{};
        check(cudaGraphKernelNodeGetParams(node, &params));
        return params.func;
    };
    unsigned links = 0, deliveries = 0;
    for (auto node : nodes) {
        auto fn = kernel(node);
        links += fn == reinterpret_cast<void *>(link_program);
        if (fn != reinterpret_cast<void *>(deliver))
            continue;
        ++deliveries;
        cudaGraphNode_t parent{};
        size_t n = 0;
#if CUDART_VERSION >= 13000
        check(cudaGraphNodeGetDependencies(node, nullptr, nullptr, &n));
#else
        check(cudaGraphNodeGetDependencies(node, nullptr, &n));
#endif
        if (n != 1)
            throw std::runtime_error("unexpected delivery dependencies");
#if CUDART_VERSION >= 13000
        cudaGraphEdgeData edge{};
        check(cudaGraphNodeGetDependencies(node, &parent, &edge, &n));
        if (edge.type != cudaGraphDependencyTypeDefault)
            throw std::runtime_error("non-default delivery dependency");
#else
        check(cudaGraphNodeGetDependencies(node, &parent, &n));
#endif
        if (n != 1 || !parent || kernel(parent) != reinterpret_cast<void *>(link_program))
            throw std::runtime_error("delivery missing linker dependency");
    }
    if (links != 1 || deliveries != 1)
        throw std::runtime_error("unexpected delivery or linker count");
    std::fprintf(stderr, "verified graph link_program -> deliver\n");
}
