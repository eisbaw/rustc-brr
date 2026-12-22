#pragma once
#include <cstddef>
#include <cstdint>

namespace source_graph {
using Word = uint32_t;
// RX image. Only the two Unicode slice descriptors contain absolute addresses.
constexpr Word Base = 0x400000, Entry = 128, Lexer = 1024, Xid = Lexer + 65536,
               Tables = Xid + 16384, Capacity = Tables + 32768, BundleBytes = 65536;
struct Inputs {
    Word xid[14 + BundleBytes / 4];
    Word bias[14 + 256 / 4];
    Word length;
    char main[2048];
};
struct alignas(16) Product {
    Word xid_error, program_error, address[2], bias, name, length, size;
    Word owners, accepted, words, factory, tag, xid_items, xid_bytes, relocations;
    Word image[Capacity / 4];
};
size_t dependency_bytes();
void dependencies(void *scratch, const Inputs *input, Product *out, Word bytes, Word constant_bytes,
                  void *stream);
} // namespace source_graph
