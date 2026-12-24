"""huge_pages.py PROJECT,... SETUP ROUNDS: builds from nothing with and without huge pages. SETUP has to ask for them (MALLOC_CONF=thp:always,metadata_thp:always for the official compiler)."""
import ctypes, sys, bench
def vm(): return {l.split()[0]: int(l.split()[1]) for l in open("/proc/vmstat")}
G = bench.Gpu(); libc = ctypes.CDLL(None, use_errno=True); T = [bench.Tree(p, sys.argv[2]) for p in sys.argv[1].split(',')]
for i in range(int(sys.argv[3])):
    for t in T:
        for off in ((0, 1) if i % 2 else (1, 0)):
            assert libc.prctl(41, off, 0, 0, 0) == 0  # PR_SET_THP_DISABLE: no huge pages for this process and all that it starts
            G.wait("idle"); a = vm(); w = t.do("clean"); b = vm(); print(t.p, "without" if off else "with   ", f"{w:6.2f} s, {t.cpu:.0f} s of processor time, waits {t.stalls}, GPU {G.mean(*t.window):.0f} %,", {k: b[k] - a[k] for k in ("thp_fault_alloc", "thp_fault_fallback", "compact_stall", "compact_fail", "pswpin", "pswpout")}, flush=True)
