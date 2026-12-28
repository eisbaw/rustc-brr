#!/usr/bin/env python3
"""Do the tests of a project say the same about code from two compilers? suites.py PROJECTS SETUP REFERENCE
Builds and runs the project's own tests with both setups, after a full build and again after an edit in a library. For each test program, the names of the tests that failed have to be the same,
and how many passed, failed and were ignored. So does Cargo's list of programs that failed, for those that do not say how many. The single lines do not count, because the output of programs that a test starts can end up in the middle of them.
Some tests do not always say the same, because they depend on which one runs first or on time. So a result is wrong if REFERENCE never gives it, in two runs, or in twelve if it is not among the first two.
One that SETUP gives only once in two runs is listed as "once": look at it, it can be chance or a fault that depends on timing.
After the edit, each test program that contains it with REFERENCE has to contain it with SETUP. Documentation tests are left out, and of uv all but the unit tests, because the others need the network."""
import importlib.util, os, pathlib, platform, re, shutil, subprocess, sys, tempfile, time
spec = importlib.util.spec_from_file_location('bench', pathlib.Path(__file__).with_name('bench.py')); bench = importlib.util.module_from_spec(spec); spec.loader.exec_module(bench)
runner = pathlib.Path(tempfile.mkdtemp(prefix='suites'), 'run')  # tests that start Cargo or rustc themselves must not get the setup's variables
runner.write_text('#!/bin/sh\nfor v in $(env | grep -oE "^(RUSTC|RUSTC_[A-Z_]+|RUSTFLAGS|BRR_[A-Z_]+|BENCH_[A-Z_]+|MALLOC_CONF|MIMALLOC_[A-Z_]+|CARGO_UNSTABLE_[A-Z_]+|CARGO_PROFILE_[A-Z_]+|CARGO_ENCODED_[A-Z_]+|CARGO_TARGET_DIR)="); do unset "${v%=}"; done\nexec "$@"\n'); runner.chmod(0o755)
def tests(t):
    """Runs all tests; returns what each one said."""
    e = {**t.env, 'CARGO_TARGET_DIR': str(t.target) + '-suites', f'CARGO_TARGET_{platform.machine().upper()}_UNKNOWN_LINUX_GNU_RUNNER': str(runner), 'INSTA_UPDATE': 'no', 'RUSTC_BOOTSTRAP': '1', 'CARGO_TERM_COLOR': 'never', 'NO_COLOR': '1'}
    what = ['--lib', '--bins', *([] if t.p == 'uv' else ['--tests'])]; b = time.time()
    p = subprocess.run([t.env.get('BENCH_CARGO', 'cargo'), 'test', '--offline', '--workspace', '--no-fail-fast', *what, *t.args], cwd=t.dir, env=e, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', timeout=5400)
    said = {}; t.programs = {}; program = None; k = 0; names = False; n = [0, 0, 0]
    for l in p.stdout.split('\n'):
        if m := re.match(r' +Running (.*?) \((.*)\)$', l): program = m[1]; k = sum(x[0] == program and x[2] == 'started' for x in said); said[program, k, 'started'] = True; t.programs[program, k] = t.dir/m[2]
        elif m := re.search(r'test result: \w+\. (\d+) passed; (\d+) failed; (\d+) ignored', l): said[program, k, 'passed, failed, ignored'] = c = tuple(map(int, m.groups())); n = [a + b for a, b in zip(n, c)]
        elif m := re.search(r'process didn.t exit successfully: .* \(((?:signal|exit status): .*)\)$', l): said[program, k, 'end'] = m[1]  # Cargo says it right after a program that did not end with 0 or 101
        elif re.match(r'    `-p .*`$', l): said['', 0, l.strip()] = 'failed'
        elif l == 'failures:': names = True; continue
        elif names and re.match(r'    \S', l): said[program, k, l.strip()] = 'failed'; continue
        names = names and not l  # "failures:" comes twice: before their output, and before the list
    if (f := pathlib.Path(e['CARGO_TARGET_DIR'], 'debug', t.program)).exists(): t.programs[t.program, 0] = f  # tests of ripgrep and ruff start it
    assert sum(n), p.stdout[-3000:]; said['', 0, 'exit'] = p.returncode; said['', 0, 'tests'] = sum(n)
    versions = sorted(set(re.findall(r'rustc \d[^\\"]*', pathlib.Path(e['CARGO_TARGET_DIR'], '.rustc_info.json').read_text())))
    print(f'    {t.setup}, {", ".join(versions)}: {n[0]} passed, {n[1]} failed, {n[2]} ignored in {sum(x[2] == "started" for x in said)} test programs, exit {p.returncode}, {time.time() - b:.0f} s', flush=True); return said
def new(a, others): return {k for k in set(a).union(*others) if all(a.get(k) != b.get(k) for b in others)}  # what only a says
def main(projects, setup, reference):
    bad = seldom = 0
    for project in projects.split(','):
        trees = [bench.Tree(project, s) for s in (setup, reference)]
        for when in ('after a full build', 'after an edit'):
            print(f'{project}, {when}', flush=True)
            for t in trees:
                shutil.rmtree(str(t.target) + '-suites', ignore_errors=True) if when == 'after a full build' else setattr(t, 'mark', t.edit(t.lib, False))
            a, b = map(tests, trees); stock = [b, tests(trees[1])]; wrong = new(a, stock)
            while wrong and len(stock) < 12: stock.append(tests(trees[1])); wrong = new(a, stock)
            once = wrong - new(tests(trees[0]), stock) if wrong else set(); wrong -= once; varies = {k for c in stock for k in new(c, [b])}
            if when == 'after an edit':
                x, y = ({k for k, f in t.programs.items() if t.mark.encode() in f.read_bytes()} for t in trees)
                for t in trees: assert any(t.mark.encode() in f.read_bytes() for f in bench.files(pathlib.Path(str(t.target) + '-suites', 'debug')) if f.suffix == '.rlib'), f'{t.setup}: the edit was not compiled'
                print(f'    the edit is in {len(x)} and {len(y)} programs'); assert y <= x, f'{setup}: without the edit: {y - x}'  # linkers may leave out what no test uses, and not all do it equally well
            bad += len(wrong); seldom += len(once); print(f'  {"WRONG" if wrong else "ok"}: {b["", 0, "tests"]} tests, {len(wrong)} results differ, {len(once)} once, {len(varies)} vary with {reference}', *(f'    {w}{k}: {a.get(k)}, with {reference} {" or ".join(sorted({str(c.get(k)) for c in stock}))} in {len(stock)} runs' for w, x in (('', wrong), ('once ', once), ('varies ', varies)) for k in sorted(x, key=str)[:20]), sep='\n', flush=True)
        for t in trees: shutil.rmtree(str(t.target) + '-suites', ignore_errors=True); t.restore()
    shutil.rmtree(runner.parent); print(f'{bad} wrong' + f', look at the {seldom} that differ once' * bool(seldom)); sys.exit(bad > 0)
if __name__ == '__main__': main(*sys.argv[1:])
