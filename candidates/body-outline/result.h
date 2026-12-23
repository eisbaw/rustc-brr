// Shared memory between the rustc wrapper and a body worker.
#pragma once
#include <cstddef>
#include <cstdint>
constexpr uint32_t ResultMagic = 0x424f4459;
constexpr uint32_t MaxEntries = 65536;
struct Entry {
    uint32_t file, bad, name, name_len, open, close, code, size;  // offsets in bytes
};
struct Result {
    uint32_t magic, fns, tokens, statements, ops;
    uint64_t object;
    float read_ms, init_ms, lex_ms, front_ms, back_ms, total_ms;
    char backend[16];
    Entry entry[MaxEntries];
};
constexpr size_t ObjectAt = (sizeof(Result) + 4095) & ~size_t(4095);
constexpr size_t ResultBytes = size_t(256) << 20;
