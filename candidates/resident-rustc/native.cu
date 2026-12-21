#include "../whole-backend/object.hpp"
#include "../whole-lexer/compile.hpp"
#include "native.hpp"

// Reserve declared capacities up front. No lengths, flags or compiler
// metadata have to leave the device to size a launch.
constexpr U MaxSymbols = 1024, MaxOperations = 120000, MaxElf = 128 << 20;
struct Backend {
    Bridge *input;
    MemoryFragment *code;
    SectionPiece *pieces;
    Object *output;
    Counts *stats;
    unsigned long long *error;
};

template <class T> T *storage(size_t n = 1) {
    T *p;
    check(cudaMalloc(&p, n * sizeof(T)));
    check(cudaMemset(p, 0, n * sizeof(T)));
    return p;
}
Backend *reserve_backend(Bridge *input) {
    return new Backend{input,
                       storage<MemoryFragment>(MaxOperations),
                       storage<SectionPiece>(MaxSymbols),
                       reinterpret_cast<Object *>(storage<unsigned char>(MaxElf)),
                       storage<Counts>(),
                       storage<unsigned long long>()};
}

__global__ void validate_compilation(Bridge *b, unsigned long long *error) {
    if (!b->size)
        return;
    Image x{b->data};
    if (b->size < sizeof(Header) || b->size > sizeof(b->data) || x.h().magic != WideMir ||
        x.h().words * 4ull != b->size || x.h().items > MaxSymbols || x.h().ops > MaxOperations)
        return;
    wide::validate(x);
    *error = ~0ull;
}
void enqueue_backend(Backend *b) {
    Image x{b->input->data, b->error, &b->output->fragment_overflow};
    validate_compilation<<<1, 1>>>(b->input, b->error);
    check(cudaGetLastError());
    wide::simplify<<<MaxSymbols, 128>>>(x, b->input->data, b->stats);
    check(cudaGetLastError());
    wide::lower_wide<<<MaxSymbols, 128>>>(x, b->code, b->pieces, true);
    check(cudaGetLastError());
    plan<<<1, 1>>>(x, b->pieces, b->output, MaxElf);
    check(cudaGetLastError());
    write_object<<<MaxSymbols, 128>>>(x, b->pieces, b->code, b->output);
    check(cudaGetLastError());
}
std::vector<uint8_t> final_elf(Backend *b) {
    U result[2];
    check(cudaMemcpy(result, b->output, sizeof(result), cudaMemcpyDeviceToHost));
    if (!result[0] || result[0] > MaxElf - 8 || result[1])
        fail("native compilation rejected or capacity exceeded");
    std::vector<uint8_t> bytes(result[0]);
    check(cudaMemcpy(bytes.data(), &b->output->header, bytes.size(), cudaMemcpyDeviceToHost));
    return bytes;
}
