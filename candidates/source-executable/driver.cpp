#include "client.hpp"

int main(int argc, char **argv) try {
    if (argc == 2 && !strcmp(argv[1], "--version")) {
        puts(WHOLE_VERSION);
        return 0;
    }
    direct::check(argc == 4, "expected CRATE FILE OUTPUT");
    struct stat existing{};
    direct::check(lstat(argv[3], &existing) && errno == ENOENT, "expected a new output");
    auto data = direct::input(argv[1], argv[2]);
    auto product = direct::submit(data);
    direct::install(argv[3],product.file.data(),product.file.size(),0755);
    direct::receipt(argv[1],product);
    return 0;
} catch (const std::exception &e) {
    fprintf(stderr, "error: %s\n",e.what());
    return 1;
}
