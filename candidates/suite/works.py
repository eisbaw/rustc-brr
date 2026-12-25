#!/usr/bin/env python3
"""Do the programs that a setup has built do real work like those of another one? works.py PROJECTS SETUP REFERENCE
Runs the programs that "bench.py run" left in targets/, on the sources of the projects, and compares output and exit codes. Times and memory are left out.
If an output differs, REFERENCE runs three more times. If it does not print the same each time, the output says nothing about SETUP ("varies"), but the exit code still has to be the same."""
import importlib.util, os, pathlib, re, shutil, subprocess, sys, tempfile, zipfile
spec = importlib.util.spec_from_file_location('bench', pathlib.Path(__file__).with_name('bench.py')); bench = importlib.util.module_from_spec(spec); spec.loader.exec_module(bench)
SRC = bench.SRC; bad = 0
def put(z, name, text):
    """With a fixed date: writestr(name) takes the current time, and then uv shows other hashes in each run"""
    i = zipfile.ZipInfo(name); i.external_attr = 0o600 << 16; z.writestr(i, text)
def wheels(d):
    """A small index: a needs b and c, c needs an older b, and there are three versions of b."""
    d.mkdir()
    for n, v, need in (('a', '1.0', ['b', 'c>=1; python_version > "3"']), ('b', '1.0', []), ('b', '1.5', []), ('b', '2.0', []), ('c', '1.0', []), ('c', '1.2', ['b<2'])):
        with zipfile.ZipFile(d/f'{n}-{v}-py3-none-any.whl', 'w') as z:
            i = f'{n}-{v}.dist-info'; put(z, f'{n}.py', f'V = "{v}"\n'); put(z, f'{i}/METADATA', f'Metadata-Version: 2.1\nName: {n}\nVersion: {v}\n' + ''.join(f'Requires-Dist: {r}\n' for r in need)); put(z, f'{i}/WHEEL', 'Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n'); put(z, f'{i}/RECORD', '')
def tasks(project, d):
    """Name, arguments, standard input"""
    r = SRC/project
    if project == 'ripgrep': return [('count', ['-j1', '--sort=path', '-c', 'fn', str(SRC)], None), ('regex', ['--sort=path', '-n', r'\b(\w+)_(\d+)\b.*;$', str(r)], None), ('ignore case', ['--sort=path', '-i', '-o', 'straße|error|ünicode', str(SRC/'ruff')], None), ('json', ['--sort=path', '--json', '--no-messages', 'impl.*for', str(r/'crates/printer')], None), ('multiline', ['--sort=path', '-U', '-c', r'\{\n\s+\w+\n', str(SRC/'uv/crates')], None), ('utf-16', ['-a', '-E', 'utf-16', 'x', str(r/'Cargo.toml')], None)]
    if project == 'ruff': return [('check', ['check', '--isolated', '--no-cache', '--preview', '--select', 'ALL', '--output-format', 'concise', str(r/'crates/ruff_linter/resources'), str(r/'python')], None), ('fix', ['check', '--isolated', '--no-cache', '--select', 'ALL', '--diff', str(r/'crates/ruff_linter/resources/test/fixtures/pyupgrade')], None), ('format', ['format', '--isolated', '--no-cache', '--diff', str(r/'crates/ruff_python_formatter/resources'), str(r/'scripts')], None), ('graph', ['analyze', 'graph', str(r/'python')], None)]
    if project == 'rust-analyzer':
        f = (r/'crates/hir-ty/src/infer.rs').read_text(); return [(w, [w], f) for w in ('parse', 'symbols', 'highlight')] + [('analysis', ['analysis-stats', '--no-sysroot', '--disable-proc-macros', '--disable-build-scripts', str(r/'crates/syntax')], None), ('diagnostics', ['diagnostics', '--disable-proc-macros', '--disable-build-scripts', str(r/'crates/stdx')], None)]
    wheels(d/'w'); py = shutil.which('python3'); common = ['--offline', '--no-index', '--find-links', str(d/'w'), '--cache-dir', str(d/'cache'), '--python', py]
    return [('resolve', ['pip', 'compile', '-', *common], 'a\n'), ('resolve, conflict', ['pip', 'compile', '-', *common], 'a\nb>=2\nc>=1.2\n'), ('hashes', ['pip', 'compile', '--generate-hashes', '-', *common], 'a\nc==1.0\n'), ('install', ['pip', 'install', 'a', '--target', str(d/'out'), *common], None), ('list', ['pip', 'list', '--target', str(d/'out'), '--offline', '--python', py], None), ('versions', ['python', 'list', '--offline', '--only-installed'], None)]
def clean(t): t = re.sub(r'\d{4}-\d\d-\d\dT[\d:.]+(Z|[+-]\d\d:\d\d)', 'TIME', t); return re.sub(r'"(secs|nanos)":\d+', 'N', re.sub(r'\d+(\.\d+)?\s?(ms|µs|ns|s|gb|mb|kb|b|ginstr|minstr|ginstrs)\b', 'N', re.sub(r'\d+%|\(\d+/s\)', 'N', t), flags=re.I))
def run(project, setup, only=None):
    x = bench.TARGETS/re.sub(r'\W+', '-', setup)/project/'debug'/bench.PROJECTS[project][1]; out = {}
    with tempfile.TemporaryDirectory(prefix='works') as d:
        d = pathlib.Path(d)
        for name, args, stdin in tasks(project, d):
            if only not in (None, name): continue
            p = subprocess.run([x, *args], input=stdin, capture_output=True, text=True, errors='replace', cwd=d, timeout=900, env={k: v for k, v in os.environ.items() if not k.startswith(('UV_', 'RUFF_', 'CARGO', 'RUST'))} | {'PATH': f'{bench.OFFICIAL}:' + os.environ['PATH'], 'CARGO_HOME': str(bench.B/'cargo-home'), 'CARGO_NET_OFFLINE': 'true', 'NO_COLOR': '1'})
            out[name] = p.returncode, *(
                '\n'.join(sorted(o.split('\n'))) if name == 'fix' else o for o in (clean(t.replace(str(d), 'DIR')) for t in (p.stdout, p.stderr)))  # ruff writes the differences of files in any order
    return out
for project in sys.argv[1].split(','):
    a, b = (run(project, s) for s in sys.argv[2:4])
    for n in b:
        same = a[n] == b[n]; varies = not same and a[n][0] == b[n][0] and any(run(project, sys.argv[3], n)[n] != b[n] for _ in range(3)); bad += not (same or varies)
        print(f'{"ok    " if same else "varies" if varies else "WRONG "} {project} {n}: exit {b[n][0]}, {len(b[n][1])} + {len(b[n][2])} characters' + ('' if same else f'; with {sys.argv[2]}: exit {a[n][0]}, {len(a[n][1])} + {len(a[n][2])}\n' + next((f'      {x[:200]!r}\n   vs {y[:200]!r}' for i in (1, 2) for x, y in zip(a[n][i].split('\n') + [''], b[n][i].split('\n') + ['']) if x != y), '')), flush=True)
print(f'{bad} wrong'); sys.exit(bad > 0)
