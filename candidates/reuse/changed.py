"""Clean dev builds of ripgrep after a change, with a store that knows the state before it. Usage: changed.py RIPGREP ROUNDS [NAME...]"""
import collections, os, pathlib, shutil, statistics, subprocess, sys, tempfile, time
HERE = pathlib.Path(__file__).resolve().parent; P = pathlib.Path(sys.argv[1]).resolve(); N = int(sys.argv[2]); W = pathlib.Path(tempfile.mkdtemp(prefix='reuse-')); LOG = W/'log'; MOLD = {'RUSTFLAGS': '-Clink-arg=-fuse-ld=mold'}
# (file, text, text after the change). The round number goes in for N.
EDITS = {
    'body, bottom crate': ('crates/globset/src/lib.rs', 'pub fn is_match<P: AsRef<Path>>(&self, path: P) -> bool {\n        self.is_match_candidate(&Candidate::new(path.as_ref()))\n    }\n\n    /// Tests whether the given path matches this pattern.', None),
    'body, ignore': ('crates/ignore/src/walk.rs', 'fn skip_filesize(\n    max_filesize: u64,\n    path: &Path,\n    ent: &Option<Metadata>,\n) -> bool {\n', 'fn skip_filesize(\n    max_filesize: u64,\n    path: &Path,\n    ent: &Option<Metadata>,\n) -> bool {\n    if max_filesize == 77777N { return true; }\n'),
    'signature, ignore': ('crates/ignore/src/walk.rs', 'fn skip_filesize(\n    max_filesize: u64,\n    path: &Path,\n    ent: &Option<Metadata>,\n) -> bool {\n', '#[allow(dead_code)] fn extra_N(x: &Path) -> Option<u64> { x.to_str().map(|s| s.len() as u64 + N) }\nfn skip_filesize(\n    max_filesize: u64,\n    path: &Path,\n    ent: &Option<Metadata>,\n) -> bool {\n'),
    'body, program': ('crates/core/main.rs', 'fn main() -> ExitCode {\n', 'fn main() -> ExitCode {\n    if std::env::args().count() == 7777N { return ExitCode::from(9); }\n'),
}
EDITS = {k: v for k, v in EDITS.items() if v[2] and (len(sys.argv) < 4 or k in sys.argv[3:])}
def build(tree, target, env):
    shutil.rmtree(target, ignore_errors=True)
    while list((W/'store').glob('part-*')): time.sleep(0.01)
    LOG.write_text(''); t = time.time(); r = subprocess.run(['cargo', 'build', '--offline', '-q'], cwd=tree, env={**os.environ, 'CARGO_TARGET_DIR': str(target), 'REUSE_LOG': str(LOG), **env}, capture_output=True, text=True); w = time.time() - t
    assert r.returncode == 0, r.stderr[-2000:]; return w, [l for l in LOG.read_text().split('\n') if l and not l.startswith('hit')]
try:
    a = W/'tree'; shutil.copytree(P, a, ignore=shutil.ignore_patterns('target')); s = W/'store'; tool = {**MOLD, 'RUSTC_WRAPPER': str(HERE/'bin/reuse'), 'REUSE_STORE': str(s)}; t = W/'t'
    build(a, t, MOLD); shutil.rmtree(t); build(a, t, tool)
    for name, (f, old, new) in EDITS.items():
        p = a/f; text = p.read_text(); assert text.count(old) == 1, (name, text.count(old)); times = collections.defaultdict(list)
        for i in range(N):
            for j, (k, env) in enumerate((('stock', {}), ('stock with mold', MOLD), ('store', tool))):
                p.write_text(text.replace(old, new.replace('N', str(i * 3 + j + 1)))); w, l = build(a, t, env); times[k].append(w)
                if i == 0 and l: print(f'  {name}:', *l, sep='\n    ')
        p.write_text(text); base = statistics.median(times['stock'])
        for k, x in times.items(): print(f'{name:20} {k:24} {statistics.median(x):.3f} s ({min(x):.3f}-{max(x):.3f})  {base / statistics.median(x):.2f}x', flush=True)
finally: shutil.rmtree(W, ignore_errors=True)
