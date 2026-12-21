#pragma once
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

// Trusted, validated modules only (rustc or the generated concurrency probes).
// Decode the control structure once, separately from any Rust source input.
using B = uint8_t;
using U = uint32_t;
using I = int32_t;
using L = unsigned long long;
using J = long long;
using namespace std;
namespace fs = std::filesystem;
constexpr U MaxPages = 32768, Invalid = ~0u;
void ensure(bool ok, const string &why) {
    if (!ok)
        throw runtime_error(why);
}
// Embedded after validation by Wasmtime, never loaded from request data.
extern "C" const B _binary_resident_wasm_start[], _binary_resident_wasm_end[];
struct Reader {
    vector<B> bytes;
    U pos = 0;
    Reader() : bytes(_binary_resident_wasm_start, _binary_resident_wasm_end) {}
    explicit Reader(const fs::path &file) {
        bytes.resize(fs::file_size(file));
        ensure(bool(ifstream(file, ios::binary).read((char *)bytes.data(), bytes.size())),
               file.string());
    }
    U byte() { return bytes.at(pos++); }
    L leb(bool sign = false) {
        L v = 0;
        for (U shift = 0; shift < 64; shift += 7) {
            U b = byte();
            v |= L(b & 127) << shift;
            if (b < 128) {
                if (sign && shift < 57 && b >= 64)
                    v |= ~0ull << (shift + 7);
                return v;
            }
        }
        throw runtime_error("invalid LEB");
    }
    L fixed(U n) {
        L v = 0;
        for (U j = 0; j < n; ++j)
            v |= L(byte()) << (8 * j);
        return v;
    }
    string name() {
        U n = leb();
        ensure(pos + n <= bytes.size(), "name");
        string result((const char *)&bytes[pos], n);
        pos += n;
        return result;
    }
    U addr() {
        ensure(byte() == 0x41, "address initializer");
        U result = leb(true);
        ensure(byte() == 11, "address end");
        return result;
    }
};
struct Op {
    U code = 0, a = 0, b = 0, c = 0;
};
struct Fn {
    U index = 0, params = 0, results = 0, locals = 0, begin = 0, end = 0, host = 0;
};
enum Import {
    NoHost,
    Random,
    ArgSizes,
    Args,
    Env,
    EnvSizes,
    Time,
    Close,
    FdStat,
    Flags,
    FStat,
    Prestat,
    PreName,
    Read,
    Readdir,
    Seek,
    Write,
    Mkdir,
    Stat,
    Link,
    Open,
    Readlink,
    Rmdir,
    Rename,
    Unlink,
    Exit,
    Yield
};
const char *const imports[] = {"",
                               "random_get",
                               "args_sizes_get",
                               "args_get",
                               "environ_get",
                               "environ_sizes_get",
                               "clock_time_get",
                               "fd_close",
                               "fd_fdstat_get",
                               "fd_fdstat_set_flags",
                               "fd_filestat_get",
                               "fd_prestat_get",
                               "fd_prestat_dir_name",
                               "fd_read",
                               "fd_readdir",
                               "fd_seek",
                               "fd_write",
                               "path_create_directory",
                               "path_filestat_get",
                               "path_link",
                               "path_open",
                               "path_readlink",
                               "path_remove_directory",
                               "path_rename",
                               "path_unlink_file",
                               "proc_exit",
                               "sched_yield"};
struct Module : Reader {
    vector<Op> code;
    vector<Fn> types, functions;
    vector<U> table;
    vector<L> globals;
    vector<B> memory;
    U start = Invalid, host = 0, limit = MaxPages;
    void body(Fn &f) {
        U n = leb(), end = pos + n;
        for (U i = leb(); i--;) {
            f.locals += leb();
            byte();
        }
        vector<U> scope;
        f.begin = code.size();
        while (pos < end) {
            U id = code.size(), op = byte();
            Op s{op};
            switch (op) {
            case 2:
            case 3:
            case 4: {
                U type = byte();
                ensure(type == 0x40 || (type >= 124 && type <= 127), "multi-value block");
                s.a = type != 0x40;
                scope.push_back(id);
                break;
            }
            case 5:
                code.at(scope.back()).c = id + 1;
                break;
            case 11:
                if (scope.empty())
                    ensure(pos == end, "unexpected end");
                else {
                    auto &p = code.at(scope.back());
                    p.b = id + 1;
                    if (!p.c)
                        p.c = id;
                    scope.pop_back();
                }
                break;
            case 12:
            case 13:
            case 16:
            case 32:
            case 33:
            case 34:
            case 35:
            case 36:
                s.a = leb();
                break;
            case 14:
                s.a = leb();
                code.push_back(s);
                for (U k = 0; k <= s.a; k++)
                    code.push_back({12, U(leb())});
                continue;
            case 17:
                s.a = leb();
                ensure(leb() == 0, "call table");
                break;
            case 63:
            case 64:
                ensure(byte() == 0, "memory index");
                break;
            case 65:
            case 66:
            case 67:
            case 68: {
                L v = op < 67 ? leb(true) : fixed(op == 67 ? 4 : 8);
                s.a = v;
                s.b = v >> 32;
                break;
            }
            case 252:
                s.code = 256 + leb();
                if (s.code == 266)
                    ensure(!byte() && !byte(), "copy memory");
                else if (s.code == 267)
                    ensure(!byte(), "fill memory");
                else
                    ensure(s.code < 264, "unsupported bulk operation " + to_string(s.code));
                break;
            default:
                if (op >= 40 && op <= 62) {
                    leb();
                    s.a = leb();
                } else
                    ensure(op <= 1 || op == 15 || op == 26 || op == 27 || (op >= 69 && op <= 196),
                           "unsupported opcode " + to_string(op));
            }
            code.push_back(s);
        }
        ensure(scope.empty() && pos == end, "bad body");
        f.end = code.size();
    }
    explicit Module(Reader source = Reader()) : Reader(std::move(source)) {
        ensure(fixed(8) == 0x16d736100ull, "module");
        code.reserve(bytes.size() / 2);
        while (pos < bytes.size()) {
            U kind = byte(), len = leb(), end = pos + len;
            if (kind == 0) {
                pos = end;
                continue;
            }
            U n = leb();
            for (U k = 0; k < n; ++k)
                switch (kind) {
                case 1: {
                    ensure(byte() == 96, "function type");
                    Fn f{k};
                    f.params = leb();
                    pos += f.params;
                    f.results = leb();
                    pos += f.results;
                    ensure(f.results <= 1, "multiple results");
                    types.push_back(f);
                    break;
                }
                case 2: {
                    ensure(name() == "wasi_snapshot_preview1", "module import");
                    string sym = name();
                    ensure(byte() == 0, "nonfunction import");
                    auto f = types.at(leb());
                    auto i = find(begin(imports), std::end(imports), sym);
                    ensure(i != std::end(imports), "unknown import " + sym);
                    f.host = i - begin(imports);
                    functions.push_back(f);
                    ++host;
                    break;
                }
                case 3:
                    functions.push_back(types.at(leb()));
                    break;
                case 4:
                case 5: {
                    if (kind == 4)
                        ensure(byte() == 112, "table");
                    U flags = leb(), size = leb(), maximum = flags ? leb() : MaxPages;
                    ensure(flags <= 1, "memory flags");
                    if (kind == 4)
                        table.resize(size, Invalid);
                    else {
                        limit = min(MaxPages, maximum);
                        ensure(size <= limit, "pages");
                        memory.resize(size * 65536);
                    }
                    break;
                }
                case 6:
                    byte();
                    byte();
                    globals.push_back(addr());
                    break;
                case 7: {
                    string sym = name();
                    U tag = byte(), i = leb();
                    if (!tag && sym == "_start")
                        start = i;
                    break;
                }
                case 9: {
                    ensure(!leb(), "table segment");
                    U offset = addr(), size = leb();
                    for (U j = 0; j < size; ++j)
                        table.at(offset + j) = leb();
                    break;
                }
                case 10:
                    body(functions.at(host + k));
                    break;
                case 11: {
                    ensure(!leb(), "data segment");
                    U offset = addr(), size = leb();
                    ensure(offset + size <= memory.size() && pos + size <= bytes.size(), "data");
                    memcpy(memory.data() + offset, bytes.data() + pos, size);
                    pos += size;
                    break;
                }
                default:
                    throw runtime_error("unknown section " + to_string(kind));
                }
            ensure(pos == end, "section " + to_string(kind));
        }
        ensure(start != Invalid, "no _start");
        if (host)
            fprintf(stderr, "%zu functions %u imports %zu ops %zu initial bytes\n", functions.size(),
                    host, code.size(), memory.size());
    }
};
