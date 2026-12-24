#!/usr/bin/env python3
"""Is the machine code after real commits that of a build from nothing? equal.py PROJECT SETUP N
Goes through the newest N commits as replay.py does, one after the other in the same target directory, so that sessions and left-out
libraries add up. After each, builds from nothing in another directory, and compares:
 * every function and constant in every library: its bytes, and what they refer to (debug information is left out);
 * the names and sizes of all functions in the program.
Crates share instances of generic functions, and the symbol names the crate that made the instance. A library that was left out can keep
its own copy where a build from nothing takes the one of another crate. That is counted apart, and only if the code is the same:
without that crate in all names, every function has to be equal, and every surplus copy has to be in another library too."""
import collections, hashlib, re, shutil, struct, subprocess, sys, time
import replay
private = re.compile(r'^(\.L|anon\.|\$|switch\.table|__covrec|$)|\.llvm\.')
def plain(name): return name
def shared(name):
    """The name without the crate that made the instance."""
    return re.sub(r'C(s[0-9A-Za-z]*_)?\d+\w+$', '', name) if name.startswith(('_R', '.text._R')) else name
def code(f, short=plain):
    """{name: set of hashes}: a constant without a stable name counts by its content"""
    b = f.read_bytes(); got = collections.defaultdict(set); i = 8
    while i < len(b):
        size = int(b[i+48:i+58]); d = memoryview(b)[i+60:i+60+size]; i += 60 + size + size % 2
        if d[:5] != b'\x7fELF\x02': continue
        off, = struct.unpack_from('<Q', d, 0x28); num, idx = struct.unpack_from('<HH', d, 0x3c)
        first = struct.unpack_from('<IIQQQQIIQQ', d, off); num = num or first[5]; idx = first[6] if idx == 0xffff else idx
        s = list(struct.iter_unpack('<IIQQQQIIQQ', d[off:off + 64 * num])); raw = {}
        def text(sec, at):
            if sec not in raw: raw[sec] = bytes(d[s[sec][4]:s[sec][4] + s[sec][5]])
            return raw[sec][at:raw[sec].index(b'\0', at)].decode(errors='replace')
        names = [text(idx, h[0]) for h in s]; relocations = {h[7]: h for h in s if h[1] == 4}; symbols = {}; done = {}
        table = next((h for h in s if h[1] == 2), None)
        if table is None: continue
        wide = next((h for h in s if h[1] == 18), None); entries = list(struct.iter_unpack('<IBBHQQ', d[table[4]:table[4] + table[5]]))
        def section(e, k): return struct.unpack_from('<I', d, wide[4] + 4 * k)[0] if e[3] == 0xffff and wide else e[3]
        def target(k, depth):
            e = entries[k]; name = text(table[6], e[0]) if e[0] else ''; sec = section(e, k)
            if e[1] & 15 != 3 and not private.search(name): return short(name)
            return f'{hashed(sec, depth + 1)}+{e[4]}' if 0 < sec < len(s) and depth < 4 else 'deep'
        def hashed(k, depth=0):
            if k in done: return done[k]
            h = s[k]; m = hashlib.md5(d[h[4]:h[4] + h[5]] if h[1] != 8 else str(h[5]).encode())
            if k in relocations:
                r = relocations[k]
                for at, info, add in struct.iter_unpack('<QQq', d[r[4]:r[4] + r[5]]): m.update(f'{at} {info & 0xffffffff} {target(info >> 32, depth)} {add}'.encode())
            if depth == 0: done[k] = m.hexdigest()
            return m.hexdigest()
        for k, h in enumerate(s):
            if h[1] not in (1, 8, 14, 15) or not h[2] & 2 or not h[5] or names[k].startswith(('.eh_frame', '.rmeta', '.note', '.gcc_except_table')): continue
            got['private' if re.search(r'\.L|anon\.|\.llvm\.', names[k]) or names[k].count('.') == 1 else short(names[k])].add(hashed(k))
    return got
sizes = lambda f: collections.Counter((x[3], int(x[1], 16)) for x in (l.split() for l in subprocess.run(['nm', '-S', '--defined-only', str(f)], capture_output=True, text=True).stdout.split('\n')) if len(x) == 4 and x[2] in 'tTwW')
def libs(d): return {str(f.relative_to(d)): f for g in ('deps/lib*.rlib', 'build/*/*/out/lib*.rlib') for f in d.glob(g)}
def compare(edited, clean, program):
    """What differs between two target directories, what differs only in who has a copy of an instance, and how much was compared."""
    a, b = libs(edited), libs(clean); wrong = []; copies = []; count = 0; assert b, 'no libraries'; every = {}
    def anywhere(l, name):  # the code of an instance in all libraries of one of the builds
        if id(l) not in every:
            every[id(l)] = e = collections.defaultdict(set)
            for f in l.values():
                for k, h in code(f, shared).items(): e[k] |= h
        return every[id(l)][name]
    for n, f in sorted(b.items()):
        if n not in a: wrong.append(f'{n} is missing'); continue
        x, y = code(a[n]), code(f); count += len(y); keys = [k for k in sorted(x.keys() | y.keys()) if k != 'private' and x.get(k) != y.get(k)]
        if not keys: continue
        x, y = code(a[n], shared), code(f, shared); really = {k for k in x.keys() | y.keys() if k != 'private' and x.get(k) != y.get(k) and not (k not in y and x[k] <= anywhere(b, k) or k not in x and y[k] <= anywhere(a, k))}
        for k in keys: (wrong if shared(k) in really else copies).append(f'{n}: {k[:200]} ' + ('only from nothing' if k not in code(a[n]) else 'only after the edits' if k not in code(f) else 'differs'))
    x, y = sizes(edited/program), sizes(clean/program); kinds = [{(shared(n), s) for n, s in z} for z in (x, y)]
    for k in ((x - y) + (y - x)).keys(): (copies if all((shared(k[0]), k[1]) in z for z in kinds) else wrong).append(f'program: {k[0][:200]} {k[1]} bytes, ' + ('more often from nothing' if y[k] > x[k] else 'more often after the edits'))
    return wrong, copies, f'{count} functions and constants in {len(b)} libraries, {len(y)} functions in the program'
if __name__ == '__main__':
    P, S, N = sys.argv[1:4]; commits, trees = replay.prepare(P, [S], int(N)); go = replay.go
    t = trees[S]; bad = 0; clean = t.target.parent/(P + '-clean'); go(t, commits[0] + '^1'); shutil.rmtree(t.target, ignore_errors=True); t.cargo('build', t.target)
    for c in commits:
        time.sleep(1.1); go(t, c); t.log.unlink(missing_ok=True); w = t.cargo('build', t.target); same, did = replay.log(t)
        shutil.rmtree(clean, ignore_errors=True); t.cargo('build', clean); wrong, copies, what = compare(t.target/'debug', clean/'debug', t.program); bad += bool(wrong)
        print(f'{c[:9]} {w:6.2f} s, compiled {len(did)}, same {len(same)}: {what}, {len(wrong)} differences, {len(copies)} in who has a copy', *(f'{n} in {k}' for k, n in collections.Counter(re.split(':| is missing', x)[0] for x in wrong).most_common(8)), *wrong[:8], *(f'(copy) {x}' for x in copies[:4]), sep='\n    ', flush=True)
    print(f'{len(commits)} commits, {bad} with differences'); sys.exit(bad > 0)
