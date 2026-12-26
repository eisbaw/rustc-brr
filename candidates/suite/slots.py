#!/usr/bin/env python3
"""slots.py PROJECTS SETUPS [SCENARIO...]: how many of Cargo's job slots are gone at the end of a build, because a compiler ended without returning them? Each one is missing for the rest of the build.
Cargo gets its slots from here, one less than the machine has processors, as when Cargo makes them itself (it always has one of its own)."""
import fcntl, functools, os, subprocess, sys, termios, time
import bench
N = os.cpu_count() - 1; r, w = os.pipe(); [os.set_inheritable(x, True) for x in (r, w)]; subprocess.Popen = functools.partial(subprocess.Popen, close_fds=False)
def free(): return int.from_bytes(fcntl.ioctl(r, termios.FIONREAD, b'\0' * 4), sys.byteorder)
for setup in sys.argv[2].split(','):
    env, args = bench.SETUPS[setup]; bench.SETUPS['slots-' + setup] = ({**env, 'CARGO_MAKEFLAGS': f'-j --jobserver-fds={r},{w} --jobserver-auth={r},{w}'}, args)
for p in sys.argv[1].split(','):
    for setup in sys.argv[2].split(','):
        t = bench.Tree(p, 'slots-' + setup)
        for scenario in sys.argv[3:] or ['clean']:
            os.write(w, b'+' * (N - free())); assert free() == N; s = t.do(scenario); time.sleep(1)
            print(f'{p} {setup} {scenario}: {s:.1f} s, {N - free()} of {N} slots are gone', flush=True)
