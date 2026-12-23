"""How much machine code in a clean debug build is the same function compiled again? Usage: dup.py TARGET/debug"""
import collections, hashlib, io, pathlib, re, struct, sys
def members(b):
    at, names = 8, b''
    while at + 60 <= len(b):
        n, size = b[at:at+16].decode().strip(), int(b[at+48:at+58]); d = b[at+60:at+60+size]
        if n == '//': names = d
        elif n not in ('/', '/SYM64/'): yield (names[int(n[1:]):].split(b'/\n')[0].decode() if n[0] == '/' else n.rstrip('/')), d
        at += 60 + size + (size & 1)
strip = lambda s: re.sub(r'17h[0-9a-f]{16}E', 'E', s)
def functions(b):
    if b[:4] != b'\x7fELF': return
    off, n, sx = struct.unpack_from('<Q', b, 40)[0], *struct.unpack_from('<HH', b, 60)
    H = [struct.unpack_from('<IIQQQQIIQQ', b, off + 64 * i) for i in range(n)]
    cs = lambda t, i: b[H[t][4] + i:b.index(b'\0', H[t][4] + i)].decode(); name = [cs(sx, h[0]) for h in H]
    st = next((i for i, h in enumerate(H) if h[1] == 2), None)
    if st is None: return
    def sym(i):
        s = struct.unpack_from('<IBBHQQ', b, H[st][4] + 24 * i)
        return strip(cs(H[st][6], s[0])) if s[0] else re.sub(r'[0-9a-f]{32}|\.\d+$', '', name[s[3]]) if s[3] < n else '?'
    rel = {h[7]: h for h in H if h[1] == 4}
    for i, h in enumerate(H):
        if h[1] == 1 and h[2] & 4 and h[5]:
            m = hashlib.sha256(b[h[4]:h[4]+h[5]])
            if i in rel:
                for r in range(rel[i][4], rel[i][4] + rel[i][5], 24):
                    o, inf, add = struct.unpack_from('<QQq', b, r); m.update(f'{o} {inf & 0xffffffff} {sym(inf >> 32)} {add}'.encode())
            yield strip(name[i]), h[5], m.digest()
seen = collections.Counter(); size = {}; N = B = 0
D = pathlib.Path(sys.argv[1])
for f in sorted(D.glob('deps/*.rlib')) + sorted(D.glob('deps/*.rcgu.o')) + sorted(D.glob('incremental/*/*/*.o')):
    b = f.read_bytes()
    for n, d in (members(b) if f.suffix == '.rlib' else [(f.name, b)]):
        for s, z, h in functions(d): seen[(s, h)] += 1; size[(s, h)] = z; N += 1; B += z
u = sum(size.values())
print(f'{N} functions, {B/1e6:.1f} MB of code; distinct {len(seen)} ({100*len(seen)/N:.0f}%), {u/1e6:.1f} MB ({100*u/B:.0f}%)')
for (s, h), c in seen.most_common(4): print(f'  {c}x {s[:110]}')
