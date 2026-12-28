#!/usr/bin/env python3
"""Does rustc stop using huge pages when the kernel has no free ones? huge.py RUSTC
rustc waits for its source, and /proc says whether it would still get huge pages. What this machine has now decides what is right, unless that is close to the limit of 64. With bwrap in PATH,
and if it may be used, rustc also sees other numbers in /proc/buddyinfo."""
import os, pathlib, shutil, subprocess, sys, tempfile, time
RUSTC = os.path.abspath(sys.argv[1]); bad = 0; ASK = 'thp:always,metadata_thp:always'
def blocks(): return min((sum(int(n) << (i - 9) for i, n in enumerate(l.split()[4:]) if i >= 9) for l in open('/proc/buddyinfo') if ' Normal ' in l), default=0)
def enabled(conf, before=()):
    env = {k: v for k, v in os.environ.items() if k != 'MALLOC_CONF'} | ({'MALLOC_CONF': conf} if conf else {})
    with tempfile.TemporaryDirectory() as d:
        p = subprocess.Popen([*before, RUSTC, '--crate-type=lib', '--crate-name=x', '--emit=metadata', f'--out-dir={d}', '-'], stdin=subprocess.PIPE, env=env)
        time.sleep(1); children = [p.pid]  # bwrap starts rustc as another process
        for c in children: children += [int(x) for x in open(f'/proc/{c}/task/{c}/children').read().split()]
        r = [l.split()[1] for c in children if open(f'/proc/{c}/comm').read().strip() == 'rustc' for l in open(f'/proc/{c}/status') if l.startswith('THP_enabled')]
        p.communicate(b'pub fn f() {}'); assert p.returncode == 0 and len(r) == 1, (p.returncode, r); return r[0]
def check(what, got, right):
    global bad; ok = right in (None, got); bad += not ok; print('ok   ' if ok else 'WRONG', f'{what}: huge pages {"on" if got == "1" else "off"}', '' if ok else f'instead of {right}')
now = blocks(); check('not asked for', enabled(None), '1'); check('other settings', enabled('dirty_decay_ms:5000'), '1'); check(f'{now} free blocks, as here', enabled(ASK), None if 48 <= now < 96 else str(int(now >= 64)))
def zone(node, name, *large): return f'Node {node}, zone {name:>8} ' + ' '.join(f'{n:6}' for n in (9000,) * 9 + large) + '\n'
bwrap = shutil.which('bwrap'); usable = bwrap and subprocess.run([bwrap, '--dev-bind', '/', '/', 'true'], capture_output=True).returncode == 0
with tempfile.TemporaryDirectory() as d:
    for what, text, right in ('64 blocks', zone(0, 'DMA', 0, 1) + zone(0, 'Normal', 2, 31), '1'), ('63 blocks, and many in DMA', zone(0, 'DMA', 0, 90) + zone(0, 'Normal', 1, 31), '0'), ('larger blocks', zone(0, 'Normal', 0, 0, 0, 8), '1'), \
            ('two nodes, one is full', zone(0, 'Normal', 0, 900) + zone(1, 'Normal', 9, 0), '0'), ('two nodes', zone(0, 'Normal', 0, 900) + zone(1, 'Normal', 0, 32), '1'), ('no zone Normal', zone(0, 'DMA32', 0, 900), '0'), ('nothing to read', None, '0'):
        if not usable: print('left out, as bwrap does not work here:', what); continue
        f = pathlib.Path(d)/'buddyinfo'; f.unlink(missing_ok=True); f.write_text(text or ''); f.chmod(0o444 if text else 0)  # the last one cannot be opened
        check(what, enabled(ASK, [bwrap, '--dev-bind', '/', '/', '--ro-bind', str(f), '/proc/buddyinfo']), right)
print(f'{now} free blocks here, {bad} wrong'); sys.exit(bad > 0)
