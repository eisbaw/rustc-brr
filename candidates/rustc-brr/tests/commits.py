#!/usr/bin/env python3
"""Does a build after many real commits give the program of a build from nothing? commits.py BRR REPOSITORY PACKAGE PROGRAM [EVERY] -- ARGUMENTS OF THE PROGRAM   (TARGET: folder for the builds)
Goes through all commits of a clone from the oldest to the newest one and builds PROGRAM after each, always on top of the last build. After every EVERY (10) commits, and at the end, it also
builds from nothing, without incremental compilation, and compares the warnings and what the program prints. {} in the arguments is the repository."""
import os, pathlib, re, shutil, subprocess, sys, time
cut = sys.argv.index('--'); BRR, REPO, PACKAGE, PROGRAM, *EVERY = sys.argv[1:cut]; BRR, REPO = os.path.abspath(BRR), os.path.abspath(REPO); EVERY = int(EVERY[0]) if EVERY else 10; T = pathlib.Path(os.environ.get('TARGET', REPO + '-target'))
def run(*a, **k): return subprocess.run(a, cwd=REPO, capture_output=True, text=True, errors='replace', **k)
def build(folder, more={}):
    t = time.time(); p = run(BRR, 'build', '-p', PACKAGE, '--bin', PROGRAM, env={**os.environ, 'CARGO_TARGET_DIR': str(T/folder), 'CARGO_TERM_COLOR': 'never', **more})
    said = sorted(re.sub(r'\n +(Compiling|Finished|Fresh|Locking|Adding|Updating|Download\w+) .*', '', '\n' + part) for part in re.sub(r'(?m)^ +(Compiling|Finished|Fresh|Locking|Adding|Updating|Download\w+|Blocking) .*\n', '', p.stderr).split('\n\n')); return p.returncode, said, time.time() - t
def used(folder): p = subprocess.run([T/folder/'debug'/PROGRAM, *(a.replace('{}', REPO) for a in sys.argv[cut + 1:])], cwd=REPO, capture_output=True); return p.returncode, p.stdout, p.stderr
commits = run('git', 'rev-list', '--reverse', '--first-parent', 'HEAD').stdout.split(); start = run('git', 'rev-parse', '--abbrev-ref', 'HEAD').stdout.strip(); wrong = compared = 0; most = 0
try:
    for n, c in enumerate(commits):
        p = run('git', 'checkout', '-q', c); assert p.returncode == 0, p.stderr
        code, said, took = build('again'); most = max([most, *(len(list(d.glob('query-cache-*.bin'))) for d in (T/'again/debug/incremental').glob('*/s-*'))])
        print(f'{n + 1}/{len(commits)} {c[:9]} {took:.1f} s, exit {code}', flush=True)
        if n % EVERY and n + 1 < len(commits): continue
        shutil.rmtree(T/'nothing', ignore_errors=True); code2, said2, _ = build('nothing', {'CARGO_INCREMENTAL': '0'}); compared += 1; assert code2 == 0, said2
        a, b = used('again') if code == 0 else None, used('nothing')
        if (code, said, a) != (code2, said2, b): wrong += 1; print('WRONG after', c, 'the build' * (code != code2), 'the messages' * (said != said2), 'the program' * (a != b), [x for x in said if x not in said2][:3], [x for x in said2 if x not in said][:3])
        else: print(f'    as from nothing: {len(b[1])} bytes of output, {len(said)} messages')
finally: run('git', 'checkout', '-q', start)
print(f'{len(commits)} commits, {compared} times compared with a build from nothing, up to {most} older files with results: {wrong} wrong'); sys.exit(wrong > 0)
