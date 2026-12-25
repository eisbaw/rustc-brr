#!/usr/bin/env python3
"""Does equal.py notice a difference? equal_test.py DEBUG PROGRAM CRATE: DEBUG is target/debug of a finished build, CRATE a big library in it.
Compares DEBUG with a copy of itself, then changes one byte in a function and one in a constant of CRATE, and takes the library away. Each has to be found, and at least
half as many functions in the libraries as in the program: with Cranelift, whose functions are all in sections of one name, an older equal.py compared almost nothing."""
import pathlib, re, shutil, struct, sys, tempfile
import equal
D, P, CRATE = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]; X = pathlib.Path(tempfile.mkdtemp(prefix='equal-', dir=D.parent))/'debug'; bad = 0
def library(): return next(f for n, f in equal.libs(X).items() if f'/lib{CRATE}-' in n)
def change(kind):
    """Changes a byte in the first section of this kind with more than 200 bytes"""
    f = library(); b = bytearray(f.read_bytes()); i = 8
    while i < len(b):
        size = int(b[i+48:i+58]); o = i + 60; i += 60 + size + size % 2; d = bytes(b[o:o+size])
        if d[:5] != b'\x7fELF\x02': continue
        off, = struct.unpack_from('<Q', d, 0x28); num, idx = struct.unpack_from('<HH', d, 0x3c); s = [struct.unpack_from('<IIQQQQIIQQ', d, off)]; num = num or s[0][5]; idx = s[0][6] if idx == 0xffff else idx
        s = [struct.unpack_from('<IIQQQQIIQQ', d, off + 64 * k) for k in range(num)]
        for h in s:
            at = s[idx][4] + h[0]
            if d[at:d.index(b'\0', at)].startswith(kind) and h[5] > 200: b[o + h[4] + 101] ^= 1; f.write_bytes(b); return
    sys.exit(f'{f.name} has no big section {kind}')
def check(what, want, prepare=lambda: None):
    global bad
    shutil.rmtree(X, ignore_errors=True); shutil.copytree(D, X, ignore=shutil.ignore_patterns('incremental', '*.rmeta', '*.d')); prepare()
    wrong, copies, n = equal.compare(X, D, P); in_libraries, in_program = int(n.split()[0]), int(re.search(r'(\d+) functions in the program', n)[1]); ok = (len(wrong) > 0) == want and in_libraries > in_program / 2; bad += not ok
    print(f'{"ok   " if ok else "WRONG"} {what}: {n}, {len(wrong)} differences')
try:
    check('the same', False); check('one byte in a function', True, lambda: change(b'.text.')); check('one byte in a constant', True, lambda: change(b'.rodata')); check('a library is missing', True, lambda: library().unlink())
finally: shutil.rmtree(X.parent)
sys.exit(bad > 0)
