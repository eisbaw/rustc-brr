#!/usr/bin/env python3
"""rustc detaches no thread that can end while it is still at it.

  threads.py RUSTC...     (env: CC, a C compiler; TESTDIR)

glibc can free the memory of a thread that ends while `pthread_detach` still reads it (https://sourceware.org/bugzilla/show_bug.cgi?id=19951). It has crashed
the compiler once in some hundred runs of a test. The time between the two instructions cannot be made longer from outside, so this test counts the calls.
Those for threads that stay until the end are harmless: the one that waits for Ctrl-C, and those of the frontend (-Zthreads). A thread has the name of the one
that started it until it gives itself one, so the names below are only a hint.
"""
import os, pathlib, subprocess, sys, tempfile
SHIM = '''#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdlib.h>
#include <unistd.h>
int pthread_detach(pthread_t t) {
    char name[17] = "?"; pthread_getname_np(t, name, sizeof name - 1);
    int f = open(getenv("DETACHED"), O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644), n = 0; while (name[n]) n++; name[n++] = '\\n'; if (f >= 0) { (void)!write(f, name, n); close(f); }
    return ((int (*)(pthread_t))dlsym(RTLD_NEXT, "pthread_detach"))(t);
}
'''
PROGRAM = ''.join(f'pub mod m{i} {{ pub fn f(v: &[u32]) -> Vec<String> {{ v.iter().map(|x| format!("{i} {{x}}")).collect() }} }}\n' for i in range(24)) + '#[derive(Clone, Debug)] pub struct S(pub Vec<u8>);\nfn main() { let mut n = 0;' + ''.join(f' n += m{i}::f(&[1, 2, {i}]).len();' for i in range(24)) + ' println!("{n} {:?}", S(vec![1])); }\n'
CASES = {'dev': '-Cdebuginfo=line-tables-only -Ccodegen-units=256', 'incremental': '-Ccodegen-units=256 -Cincremental={}/inc', 'optimized, with ThinLTO': '-Copt-level=2 -Ccodegen-units=16', 'one unit': '-Copt-level=2 -Ccodegen-units=1',
         'eight threads': '-Zthreads=8 -Ccodegen-units=256', 'an error': '-Ccodegen-units=16 --cfg wrong'}
bad = checks = 0
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
    d = pathlib.Path(d); (d/'shim.c').write_text(SHIM); (d/'m.rs').write_text(PROGRAM + '#[cfg(wrong)] fn wrong() -> i32 { "" }\n')
    subprocess.run([os.environ.get('CC', 'cc'), '-shared', '-fPIC', '-o', d/'shim.so', d/'shim.c', '-ldl'], check=True)
    for rustc in sys.argv[1:]:
        for backend in ('cranelift', 'llvm'):
            for huge in (False, True):
                for name, flags in CASES.items():
                    log = d/'log'; log.write_text(''); env = {**os.environ, 'RUSTC_BOOTSTRAP': '1', 'LD_PRELOAD': str(d/'shim.so'), 'DETACHED': str(log)}; env.pop('MALLOC_CONF', None)
                    if huge: env['MALLOC_CONF'] = 'thp:always'
                    r = subprocess.run([os.path.abspath(rustc), '--edition', '2024', '-Zcodegen-backend=' + backend, *flags.format(d).split(), '-o', d/'m', d/'m.rs'], env=env, capture_output=True, text=True)
                    if 'unsupported builtin codegen backend' in r.stderr: continue
                    checks += 1; found = log.read_text().split('\n')[:-1]; harmless = 1 + 8 * ('-Zthreads=8' in flags)
                    if len(found) > harmless or (r.returncode == 0) == ('wrong' in flags): bad += 1; print(f'WRONG {backend}, {name}{", huge pages" if huge else ""}: exit {r.returncode}, {len(found)} threads detached, {harmless} of them can be harmless: {sorted(set(found))[:6]} {r.stderr[-200:] if len(found) <= harmless else ""}')
print(f'{checks} checks, {bad} wrong'); sys.exit(bad > 0)
