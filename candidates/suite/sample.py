#!/usr/bin/env python3
"""sample.py PROJECT SETUP SCENARIO CRATE [MS]: what does the main thread of rustc do while it compiles CRATE after an edit? Stops it every MS milliseconds with gdb (15) and prints a line for each stop:
the time, how many threads are busy, the phases from the outside in, and the innermost functions. For the time that -Ztime-passes has no name for. gdb stops all threads, so the order of things stays, but the times are only rough. SETUP is one of rustc-brr.
sample.py --show STACKS: only prints; the stacks of all threads stay in tmp/sample/stacks."""
import sys, os, pathlib, shutil, re
def sample():
    import bench
    p, setup, scenario, crate, *ms = sys.argv[1:]; ms = int(ms[0]) if ms else 15; D = bench.B/'tmp/sample'; shutil.rmtree(D, ignore_errors=True); (D/'bin').mkdir(parents=True)
    env, args = bench.SETUPS[setup]; real = pathlib.Path(env['RUSTC']).resolve(); brr = pathlib.Path(env['BENCH_CARGO']).resolve().parent
    (D/'gdb.py').write_text(f'''
import gdb, os, signal, threading
for c in 'set pagination off', 'set print thread-events off', 'handle SIGINT stop print nopass', 'handle SIGPIPE nostop noprint pass', 'starti': gdb.execute(c, to_string=True)
pid = gdb.selected_inferior().pid; n = 0; out = open({str(D/'stacks')!r}, 'a')
while gdb.selected_inferior().pid:
    out.write(f'== {{n}}\\n' + gdb.execute('thread apply all bt', to_string=True)); n += {ms}
    t = threading.Timer({ms / 1000}, os.kill, (pid, signal.SIGINT)); t.start()
    try: gdb.execute('continue', to_string=True)
    except gdb.error: break
    t.cancel()
''')
    (D/'bin/rustc').write_text(f'''#!/usr/bin/env python3
import os, sys
a = [{str(real)!r}, *sys.argv[1:]]
os.environ['SHELL'] = '/bin/sh'  # the one of Nix may be too new for the system's gdb
if not (os.path.exists({str(D/'on')!r}) and '--crate-name' in a and a[a.index('--crate-name') + 1] == {crate!r}): os.execv(a[0], a)
os.execvp('gdb', ['gdb', '-batch', '-return-child-result', '-x', {str(D/'gdb.py')!r}, '--args', *a])
'''); (D/'bin/rustc').chmod(0o755); (D/'lib').symlink_to(real.parent.parent/'lib'); (D/'rustc').symlink_to(D); shutil.copy(brr/'brr', D/'brr'); (D/'cargo').symlink_to(brr/'cargo'); shutil.copy(brr/'wrapper', D/'wrapper')
    bench.SETUPS['sample'] = ({**env, 'BENCH_CARGO': str(D/'brr')}, args); t = bench.Tree(p, 'sample'); (t.do('clean') if not t.target.exists() else setattr(t, 'state', 'clean')); t.do('first'); print(f'{p}, {setup}, {scenario}: {t.do(scenario):.2f} s'); (D/'on').touch(); t.do(scenario)
    return D/'stacks'
BORING = re.compile(r'rustc_query_impl|rustc_middle/src/(query|dep_graph|ty/context/tls)|/?library/|registry/src|rustc_data_structures|rustc_serialize|rustc_session/src/utils|scoped_tls|thread_pool')
WAITS = re.compile('futex|syscall|sched_yield|wait|poll|nanosleep|epoll|clock')
NO_PHASE = re.compile('driver_impl|interface/(interface|util)|ty/context|set_session_globals|create_and_enter|^{closure|create_session_globals|resolver_for_low|fatal_error|with_session_globals|intravisit|ast/visit|decode |stable_hash ')
def show(stacks, depth=5):
    for part in open(stacks).read().split('== ')[1:]:
        ms, _, rest = part.partition('\n'); busy = 0; mains = []
        for thread in rest.split('\nThread ')[1:]:
            frames = re.findall(r'^#\d+\s+(?:0x[0-9a-f]+ in )?(.*?)(?: \(.*?\))? (?:at|from) (.*)$', thread, re.M)
            if not frames: continue
            idle = bool(WAITS.search(frames[0][0])); busy += not idle
            names = [re.sub('<.*', '', n)[:44] + ' ' + re.sub(r'.*?compiler/(rustc_)?|/src|\.rs|:\d+', '', at)[:44] for n, at in frames if not BORING.search(at) and 'compiler/' in at]
            if len(names) > 2 and any('driver_impl/src/lib.rs' in at for _, at in frames): mains.append((idle, names))
        idle, names = max(mains, key=lambda m: len(m[1]), default=(True, []))  # a thread that helps out has a short stack of its own
        print(f'{ms:>5} {busy:2} busy', 'WAITS' * idle, ' > '.join([n for n in reversed(names) if not NO_PHASE.search(n)][:depth]), ' ... ', ' < '.join(names[:2]))
if __name__ == '__main__': show(sys.argv[2] if sys.argv[1] == '--show' else sample())
