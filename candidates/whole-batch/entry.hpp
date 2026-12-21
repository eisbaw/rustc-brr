#pragma once
#include "service.hpp"

int main(int argc, char **argv) try {
    if (argc == 2 && !strcmp(argv[1], "--version")) {
        puts(WHOLE_VERSION);
        return 0;
    }
    if (argc == 4 && !strcmp(argv[1], "--serve")) {
        auto single = [](Arena &arena, std::vector<U> &words, U flags, Wide nonce, int64_t) {
            return compile(arena, words, flags, nonce);
        };
        return serve(argv[2], argv[3], single);
    }
    if (argc != 1)
        fail("expected no arguments");
    Header h;
    if (fread(&h, sizeof(h), 1, stdin) != 1 || h.words < 6 || h.words > 16 * 1024 * 1024)
        fail("invalid request size");
    std::vector<U> words(h.words);
    memcpy(words.data(), &h, sizeof(h));
    if (fread(words.data() + 6, 4, h.words - 6, stdin) != h.words - 6 || fgetc(stdin) != EOF ||
        ferror(stdin))
        fail("framing");
    Arena arena;
    U flags = ipc::passes();
    if (getenv("GPU_STACK_ONLY")) flags |= ipc::Stack;
    if (getenv("GPU_SERIAL_PLAN")) flags |= ipc::SerialPlan;
    if (getenv("GPU_TYPED_NO_OPT")) flags |= ipc::NoOpt;
    auto [obj, request, hash] = compile(arena, words, flags);
    Wide receipt[] = {request, hash};
    if (fwrite(&obj->header, 1, obj->size, stdout) != obj->size ||
        fwrite(receipt, sizeof(receipt), 1, stdout) != 1 || fflush(stdout))
        fail("output failed");
} catch (const std::exception& e) {
    fprintf(stderr, "whole backend: %s\n", e.what());
    return 1;
}
