"""written.py DIR...: what rustc wrote for the files in a build folder, by kind. Each inode counts once. Object files inside an rlib are read from the archive."""
import collections, os, pathlib, re, sys
def members(p):
    """Bytes of object files in an ar archive."""
    n = 0
    with open(p, 'rb') as f:
        assert f.read(8) == b'!<arch>\n', p; names = b''
        while h := f.read(60):
            size = int(h[48:58]); name = h[:16].rstrip()
            if name == b'//': names = f.read(size)
            else:
                if re.fullmatch(rb'/\d+', name): i = int(name[1:]); name = names[i:names.index(b'\n', i)]
                n += size if name.rstrip(b'/').endswith(b'.o') else 0; f.seek(size, 1)
            f.seek(size & 1, 1)
    return n
for d in sys.argv[1:]:
    seen = set(); T = collections.Counter(); N = collections.Counter(); objects = 0; inc = 0
    for r, _, fs in os.walk(d):
        for f in fs:
            p = pathlib.Path(r, f); s = p.lstat()
            if s.st_ino in seen or p.is_symlink(): continue
            seen.add(s.st_ino); g = f.removesuffix('-kept')
            i = '/incremental/' in str(p)
            k = 'incremental ' + (f if f.endswith('.bin') else '.o') if i else next((e for e in ('.early-rmeta', '.rmeta', '.rlib', '.so', '.a', '.items', '.used', '.needs', '.symbols', '.cutoff', '.d') if g.endswith(e)), None) or ('.o of others' if g.endswith('.o') else 'programs and build scripts' if os.access(p, os.X_OK) else 'other')
            T[k] += s.st_size; N[k] += 1
            if k == '.rlib': objects += members(p)
            if k == 'incremental .o': inc += s.st_size
    print(f'== {d}: {sum(T.values())/1e6:.0f} MB'); [print(f'{v/1e6:8.0f} MB {N[k]:6} {k}') for k, v in T.most_common(14)]
    print(f'   object files inside rlibs: {objects/1e6:.0f} MB. Each was written before: {inc/1e6:.0f} MB as incremental files, the rest as temporary ones')
    ours = sum(v for k, v in T.items() if k not in ('.o of others', '.a', 'other', '.d')) + max(0, objects - inc); print(f'   written by rustc, linker and wrapper, with temporary files: {ours/1e6:.0f} MB; share of the objects in rlibs: {objects/ours:.0%}')
