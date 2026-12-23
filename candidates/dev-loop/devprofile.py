"""Per-process pass times of single-edit rebuilds. Reuses the edit sites of devloop.py."""
import os, re, shutil, pathlib, subprocess, time, statistics
src = open('devloop.py').read().split("for p in SITES.values(): edit(p)")[0]; exec(src)
LOG = pathlib.Path('/tmp/passlog'); os.environ.update(PASSLOG=str(LOG), RUSTC_WRAPPER=str(pathlib.Path('passlog.sh').resolve()), RUSTC_BOOTSTRAP='1', RUSTFLAGS='-Ztime-passes')
KEEP = 'type_check_crate MIR_borrow_checking codegen_crate codegen_to_LLVM_IR LLVM_passes finish_ongoing_codegen link_binary run_linker macro_expand_crate resolve_crate coherence_checking generate_crate_metadata incr_comp_prepare_load_dep_graph incr_comp_persist_dep_graph incr_comp_serialize_result_cache incr_comp_intern_dep_graph_debug monomorphization_collector_graph_walk total'.split()
try:
    for kind in ('build', 'check'):
        for site, p in SITES.items():
            shutil.rmtree(LOG, ignore_errors=True); LOG.mkdir()
            edit(p); run(['cargo', kind, '--offline'], '/tmp/rg-p-' + kind)
            shutil.rmtree(LOG); LOG.mkdir(); edit(p)
            d, _ = run(['cargo', kind, '--offline'], '/tmp/rg-p-' + kind)
            print(f'\n== {kind}, {site}: wall {d*1000:.0f} ms')
            rows = []
            for f in LOG.iterdir():
                t = f.read_text(); w = re.search(r'^WALL (\d+) (\d+) (\d+) (.*)$', t, re.M)
                name = re.search(r'--crate-name (\S+)', w[4]); ps = {}
                for x, n in re.findall(r'time:\s+([\d.]+);.*?\t(\S+)$', t, re.M): ps[n] = ps.get(n, 0) + float(x) * 1000
                rows.append((int(w[2]), name[1] if name else '(probe)', int(w[1]) / 1000, ps))
            if not rows: continue
            zero = min(r[0] for r in rows)
            for s, n, w, ps in sorted(rows, key=lambda r: r[0]):
                print(f'  +{(s-zero)/1e6:4.0f} ms {n}: {w:.0f} ms | ' + ', '.join(f'{k} {ps[k]:.0f}' for k in KEEP if ps.get(k, 0) >= 3))
finally:
    for p, s in clean.items(): (R/p).write_text(s)
