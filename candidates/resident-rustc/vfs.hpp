#pragma once
#include "decode.hpp"
#ifndef __CUDACC__
#define DEVICE
#else
#define DEVICE __device__
#endif
// Deterministic, in-memory preview1 services. Trusted compiler only, no
// native handles or syscall forwarding. Files use normalized absolute paths.
constexpr U PathSize = 256, MaxNodes = 192, MaxArgs = 96, MaxFD = 128;
constexpr U OutputCapacity = 8 << 20, OutputSlots = 12;
struct Node {
    char path[PathSize];
    U offset, size, kind, capacity;
};
struct Handle {
    U file, pos;
};
struct Files {
    Node nodes[MaxNodes];
    Handle fd[MaxFD];
    char argv[MaxArgs][PathSize];
    U argc, count, allocated, seed, log_size;
    char log[65536];
};
DEVICE U length(const char *s) {
    U n = 0;
    while (s[n])
        ++n;
    return n;
}
DEVICE bool equal(const char *a, const char *b) {
    while (*a && *a == *b) {
        ++a;
        ++b;
    }
    return *a == *b;
}
DEVICE void put(B *p, L v, U n = 4) {
    for (U j = 0; j < n; ++j)
        p[j] = v >> (8 * j);
}
DEVICE L get(const B *p, U n = 4) {
    L v = 0;
    for (U j = 0; j < n; ++j)
        v |= L(p[j]) << (8 * j);
    return v;
}
struct Vfs {
    Files *fs;
    B *memory, *blob, *output;
    U pages, trap, exitcode, service;
    U file_capacity = OutputCapacity;
    L steps;
    DEVICE int find_file(const char *p) {
        for (U j = 0; j < fs->count; ++j)
            if (fs->nodes[j].kind && equal(p, fs->nodes[j].path))
                return j;
        return -1;
    }
    DEVICE B *data(Node &n) { return (n.capacity ? output : blob) + n.offset; }
    DEVICE int make(const char *p, U k) {
        if (fs->count >= MaxNodes || fs->allocated >= OutputSlots) {
            trap = 102;
            return -1;
        }
        int i = fs->count++;
        auto &n = fs->nodes[i];
        memcpy(n.path, p, length(p) + 1);
        n.kind = k;
        if (k == 4) {
            n.offset = fs->allocated++ * file_capacity;
            n.capacity = file_capacity;
        }
        return i;
    }
    DEVICE B *ptr(L x, L n) {
        if (x > pages * 65536ull || n > pages * 65536ull - x) {
            trap = 101;
            return nullptr;
        }
        return memory + x;
    }
    DEVICE bool path(char *p, U fd, U addr, U n) {
        if (fd >= MaxFD || !fs->fd[fd].file || !ptr(addr, n))
            return false;
        auto &base = fs->nodes[fs->fd[fd].file - 1];
        U j = length(base.path);
        memcpy(p, base.path, j + 1);
        for (U i = 0; i < n;) {
            if (memory[addr + i] == '/') {
                ++i;
                continue;
            }
            U b = i;
            while (i < n && memory[addr + i] != '/')
                ++i;
            if (memory[addr + b] == '.' && i == b + 1)
                continue;
            if (i == b + 2 && memory[addr + b] == '.' && memory[addr + b + 1] == '.')
                return false;
            if (j + i - b + 1 >= PathSize)
                return false;
            if (j > 1)
                p[j++] = '/';
            memcpy(p + j, memory + addr + b, i - b);
            j += i - b;
            p[j] = 0;
        }
        return true;
    }
    DEVICE U stat(Node &n, U addr) {
        B *p = ptr(addr, 64);
        if (!p)
            return 21;
        memset(p, 0, 64);
        put(p + 8, 1 + (&n - fs->nodes), 8);
        p[16] = n.kind;
        put(p + 24, 1, 8);
        put(p + 32, n.size, 8);
        return 0;
    }
    DEVICE U send(U addr, L value, U n = 4) {
        B *p = ptr(addr, n);
        if (!p)
            return 21;
        put(p, value, n);
        return 0;
    }
    DEVICE U io(U op, const L *a) {
        service = op;
        U fd = a[0], x = a[1], y = a[2], z = a[3];
        auto h = fd < MaxFD ? &fs->fd[fd] : nullptr;
        Node *node = h && h->file ? &fs->nodes[h->file - 1] : nullptr;
#ifndef __CUDA_ARCH__
        if (getenv("GUEST_DEBUG"))
            fprintf(stderr, "wasi %s %u %u %u %u\n", imports[op], fd, x, y, z);
#endif
        switch (op) {
        case ArgSizes:
        case EnvSizes:
        case Args:
        case Env: {
            bool env = op == EnvSizes || op == Env;
            U count = env ? 1 : fs->argc, size = 0;
            for (U j = 0; j < count; ++j) {
                const char *s = env ? "RUSTC_ICE=0" : fs->argv[j];
                U n = length(s) + 1;
                if (op == Args || op == Env) {
                    if (send(fd + 4 * j, x + size) || !ptr(x + size, n))
                        return 21;
                    memcpy(memory + x + size, s, n);
                }
                size += n;
            }
            if (op == ArgSizes || op == EnvSizes)
                return send(fd, count) | send(x, size);
            return 0;
        }
        case Time:
            return send(y, 1000000000ull + steps, 8);
        case Random:
            if (!ptr(fd, x))
                return 21;
            for (U j = 0; j < x; ++j) {
                fs->seed = 1664525u * fs->seed + 1013904223;
                memory[fd + j] = fs->seed >> 24;
            }
            return 0;
        case Prestat:
            if (fd != 3)
                return 8;
            return send(x, 0) | send(x + 4, 1);
        case PreName:
            if (fd != 3 || !y)
                return 8;
            return send(x, '/', 1);
        case Close:
            if (!node || fd < 4)
                return 8;
            h->file = 0;
            return 0;
        case FdStat: {
            if (!node && fd > 2)
                return 8;
            B *p = ptr(x, 24);
            if (!p)
                return 21;
            memset(p, 0, 24);
            p[0] = node ? node->kind : 2;
            put(p + 8, 0x3fffffff, 8);
            put(p + 16, 0x3fffffff, 8);
            return 0;
        }
        case FStat:
            if (!node)
                return 8;
            return stat(*node, x);
        case Seek: {
            if (!node)
                return 8;
            L offset = a[1] + (y == 1 ? h->pos : y == 2 ? node->size : 0);
            if (offset > 0xffffffff)
                return 28;
            h->pos = offset;
            return send(z, offset, 8);
        }
        case Write:
        case Read: {
            U done = 0;
            if (!ptr(x, 8ull * y))
                return 21;
            for (U j = 0; j < y; ++j) {
                B *v = memory + x + j * 8;
                U n = get(v + 4);
                B *p = ptr(get(v), n);
                if (!p)
                    return 21;
                if (op == Write && (fd == 1 || fd == 2)) {
                    if (n > sizeof(fs->log) - fs->log_size) {
                        trap = 103;
                        return 51;
                    }
                    memcpy(fs->log + fs->log_size, p, n);
                    fs->log_size += n;
                } else {
                    if (!node || node->kind != 4)
                        return 8;
                    if (op == Write) {
                        if (!node->capacity || L(h->pos) + n > node->capacity)
                            return 51;
                        memcpy(data(*node) + h->pos, p, n);
                        if (h->pos + n > node->size)
                            node->size = h->pos + n;
                    } else {
                        if (h->pos >= node->size)
                            break;
                        if (n > node->size - h->pos)
                            n = node->size - h->pos;
                        memcpy(p, data(*node) + h->pos, n);
                    }
                    h->pos += n;
                }
                done += n;
            }
            return send(z, done);
        }
        case Mkdir:
        case Open:
        case Stat:
        case Readlink:
        case Unlink:
        case Rmdir:
        case Rename: {
            bool lookup = op == Open || op == Stat;
            char p[PathSize];
            if (!path(p, fd, lookup ? y : x, lookup ? z : y))
                return 28;
            int id = find_file(p);
#ifndef __CUDA_ARCH__
            if (getenv("GUEST_DEBUG"))
                fprintf(stderr, "  %s id=%d\n", p, id);
#endif
            if (op == Mkdir)
                return id >= 0 ? 20 : make(p, 3) >= 0 ? 0 : 51;
            if (op == Open) {
                U flags = a[4];
                if (id < 0 && (flags & 1))
                    id = make(p, 4);
                else if (id >= 0 && (flags & 5) == 5)
                    return 20;
                if (id < 0)
                    return 44;
                auto &n = fs->nodes[id];
                if ((flags & 2) && n.kind != 3)
                    return 54;
                if ((flags & 8) && n.capacity)
                    n.size = 0;
                for (U k = 4; k < MaxFD; ++k)
                    if (!fs->fd[k].file) {
                        fs->fd[k] = {U(id + 1), 0};
                        return send(a[8], k);
                    }
                return 33;
            }
            if (id < 0)
                return 44;
            auto &n = fs->nodes[id];
            if (op == Stat)
                return stat(n, a[4]);
            if (op == Readlink)
                return 28;
            if (op == Rename) {
                if (!path(p, z, a[4], a[5]))
                    return 28;
                int dest = find_file(p);
                if (dest >= 0)
                    fs->nodes[dest].kind = 0;
                memcpy(n.path, p, length(p) + 1);
                return 0;
            }
            n.kind = 0;
            return 0;
        }
        case Readdir: {
            if (!node || node->kind != 3)
                return 54;
            U prefix = length(node->path), size = 0;
            B *p = ptr(x, y);
            if (!p)
                return 21;
            for (U i = z; i < fs->count; ++i) {
                auto &f = fs->nodes[i];
                if (!f.kind)
                    continue;
                U j = 0;
                while (j < prefix && f.path[j] == node->path[j])
                    ++j;
                if (j != prefix || (j > 1 && f.path[j++] != '/'))
                    continue;
                U n = 0;
                while (f.path[j + n] && f.path[j + n] != '/')
                    ++n;
                if (n == 0 || f.path[j + n])
                    continue;
                B row[24 + PathSize]{};
                put(row, i + 1, 8);
                put(row + 8, i + 1, 8);
                put(row + 16, n);
                row[20] = f.kind;
                memcpy(row + 24, f.path + j, n);
                U take = (n + 24 < y - size ? n + 24 : y - size);
                memcpy(p + size, row, take);
                size += take;
                if (size == y)
                    break;
            }
            return send(a[4], size);
        }
        case Exit:
            exitcode = fd;
            return 0;
        case Yield:
            return 0;
        default:
            trap = 104;
            return 52;
        }
    }
};
