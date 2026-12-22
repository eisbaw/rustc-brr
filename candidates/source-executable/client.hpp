#pragma once
#include "../whole-batch/ipc.hpp"
#include <elf.h>
#include <fcntl.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <stdexcept>
#include <string>
#include <vector>

// The device receives only the crate name, file contents and frame sizes.
// A trusted local compiler server owns every source and link decision.
namespace direct {
using Bytes = std::vector<unsigned char>;
inline void check(bool valid, const char *why) {
    if (!valid) throw std::runtime_error(why);
}
struct File {
    int fd;
    ~File() { if (fd >= 0) close(fd); }
};
inline uint64_t fingerprint(const void *start, size_t n) {
    auto p = static_cast<const unsigned char *>(start);
    uint64_t hash = 0xcbf29ce484222325ULL;
    while (n--) hash = (hash ^ *p++) * 0x100000001b3ULL;
    return hash;
}
inline Bytes input(const std::string &name, const char *path) {
    check(!name.empty() && name.size() <= 63 &&
          name.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_0123456789") == std::string::npos &&
          !(name.front() >= '0' && name.front() <= '9'), "invalid crate name");
    File source{open(path, O_RDONLY | O_CLOEXEC | O_NONBLOCK)};
    struct stat s{};
    check(!fstat(source.fd, &s) && S_ISREG(s.st_mode) && s.st_size > 0 &&
          s.st_size <= 256 * 1024, "expected a regular Rust source up to 256 KiB");
    uint32_t size = s.st_size, len = name.size(), words = 6 + (size + len + 3) / 4;
    uint32_t header[] = {0x36435253, words, size, len, 0, 0};
    Bytes payload(words * 4);
    memcpy(payload.data(), header, sizeof header);
    memcpy(payload.data() + sizeof header, name.data(), len);
    auto dest = payload.data() + sizeof header + len;
    size_t i = 0;
    while (i < size) {
        auto n = read(source.fd, dest + i, size - i);
        check(n > 0, "source truncated");
        i += n;
    }
    unsigned char extra;
    check(read(source.fd, &extra, 1) == 0, "source changed");
    return payload;
}

struct Product {
    Bytes file;
    uint64_t nonce, request, object;
};
inline Product submit(Bytes &payload) {
    auto addr = ipc::address();
    File channel{socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0)};
    int fd = channel.fd;
    ipc::Frame req, resp;
    req.bytes = payload.size();
    req.flags = ipc::passes();
    check(getrandom(&req.nonce, 8, 0) == 8 && req.nonce, "nonce unavailable");
    req.sent = ipc::now();
    auto until = req.sent + 30000000;
    check(fd >= 0 && !connect(fd, reinterpret_cast<sockaddr *>(&addr), sizeof addr)
          && ipc::peer(fd), "service unavailable");
    check(ipc::transfer(fd, &req, sizeof req, until, true) &&
          ipc::transfer(fd, payload.data(), payload.size(), until, true) &&
          !shutdown(fd, SHUT_WR) && ipc::transfer(fd, &resp, sizeof resp, until, false),
          "compiler transaction failed");
    req.bytes = resp.bytes;
    check(!memcmp(&req, &resp, sizeof req) && resp.bytes > 16 && resp.bytes <= ipc::Limit + 16,
          "invalid response envelope");
    Product p{Bytes(resp.bytes - 16), req.nonce, 0, 0};
    uint64_t hashes[2];
    check(ipc::transfer(fd, p.file.data(), p.file.size(), until, false) &&
          ipc::transfer(fd, hashes, sizeof hashes, until, false), "short response");
    p.request = fingerprint(payload.data(), payload.size());
    p.object = fingerprint(p.file.data(), p.file.size());
    check(hashes[0] == p.request && hashes[1] == p.object, "crossed executable reply");
    if (p.file.size() == 16 && !memcmp(p.file.data(), "HIR!", 4)) {
        uint32_t diag[4];
        memcpy(diag, p.file.data(), sizeof diag);
        fprintf(stderr, "SRC6 diagnostic=%u location=%u context=%u\n", diag[1],diag[2],diag[3]);
        throw std::runtime_error("device refused source");
    }
    Elf64_Ehdr h;
    check(p.file.size() >= sizeof h, "short executable");
    memcpy(&h, p.file.data(), sizeof h);
    check(!memcmp(h.e_ident, "\177ELF\2\1", 6) && h.e_type == ET_EXEC && h.e_machine == EM_AARCH64 &&
          h.e_phoff == sizeof h && h.e_phnum == 2 && h.e_phentsize == sizeof(Elf64_Phdr)
          && p.file.size() >= sizeof h + 2 * sizeof(Elf64_Phdr), "unsupported executable");
    Elf64_Phdr segments[2];
    memcpy(segments, p.file.data() + sizeof h, sizeof segments);
    auto &load = segments[0];
    check(load.p_type == PT_LOAD && load.p_flags == (PF_R | PF_X) && !load.p_offset &&
          load.p_filesz <= p.file.size() && load.p_memsz == load.p_filesz &&
          h.e_entry >= load.p_vaddr && h.e_entry - load.p_vaddr < load.p_filesz &&
          segments[1].p_type == PT_GNU_STACK && !(segments[1].p_flags & PF_X),
          "invalid program headers");
    return p;
}

inline void install(const std::string &dest, const unsigned char *data, size_t size, mode_t mode) {
    std::string temp = dest + ".XXXXXX";
    File f{mkstemp(temp.data())};
    check(f.fd >= 0, "cannot create output");
    try {
        size_t pos = 0;
        while (pos < size) {
            auto n = write(f.fd, data + pos, size - pos);
            check(n > 0, "output write failed");
            pos += n;
        }
        check(!fchmod(f.fd, mode), "permissions failed");
        int status = close(f.fd);
        f.fd = -1;
        check(!status && !rename(temp.c_str(),dest.c_str()), "cannot publish output");
    } catch (...) {
        unlink(temp.c_str());
        throw;
    }
}
inline void receipt(const std::string &name, const Product &p) {
    fprintf(stderr,"SRC6 crate=%s nonce=%llu request=%016llx object=%016llx bytes=%zu\n",
            name.c_str(), (unsigned long long)p.nonce,(unsigned long long)p.request,
            (unsigned long long)p.object, p.file.size());
}
}
