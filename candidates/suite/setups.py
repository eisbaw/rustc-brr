# Setups for bench.py. NAME is a compiler with the settings of "tuned", NAME+all has all our flags, the wrapper, and Headstart's Cargo; NAME+hs only what Headstart has:
# its Cargo, and early metadata.
CARGO = pathlib.Path.home()/'topics/cargo-path/target/release/cargo'  # Headstart's, with candidates/rustc-brr/cargo.patch
COMPILERS = {
  'base': B/'base/bin/rustc',  # the official build of the upstream commit that ours starts from (rustc's CI keeps it): what is upstream's doing and what is ours?
  'ctl': B/'fork-ctl/rustc/build-pgo/host/stage2/bin/rustc',  # that commit without any patch, but built and trained like ours: what is due to the training?
  'fork': B/'fork/rustc/build/host/stage1/bin/rustc',  # not optimized with profiles, so compare it only with itself
  'ours': B/'fork-pgo/rustc/build-pgo/host/stage2/bin/rustc',  # built like the official one (candidates/rustc-brr/optimized.sh), so it can be compared with that
  'bolt': B/'ours-bolt/bin/rustc',  # the same after BOLT (H-284bbe36)
  'native': B/'fork-pgo/rustc/build-native/host/stage2/bin/rustc',  # compiled for the processor it runs on
  **{f'v-{d.parent.name}': d.parent/'bin/rustc' for d in (B/'variants').glob('*/variant.json')},  # built in other ways (candidates/compiler-build)
  'ours-2': B/'ours-2/bin/rustc',  # from before the lock-free interners (H-23a2608a)
}
FLAGS = '-Zinterface-hash -Zstable-impl-numbers -Zparallel-metadata -Zearly-collection'
VARIANTS = {  # what a "+..." after the name adds: flags of rustc, variables, or a list of options for Cargo. 'unchecked', 'share', 'beside', 'quick' and 'early' are experiments that no patch here has; 'single' and 'noopt' are in candidates/cranelift, 'noborrow' and 'nochecks' in candidates/dependency-checks
  'exit': '-Zfast-exit', 'meta': '-Zmetadata-beside-lints', 'share': '-Zshare-async-methods', 'clif': '-Zcodegen-backend=cranelift',
  'complete': '-Zcomplete-units', 'unchecked': '-Zearly-metadata-unchecked', 'single': '-Zcranelift-single-pass-regalloc',  # not in "ours + Cranelift" any more: slow programs that need more stack
  'keys': '-Zgeneric-keys',  # finds generic functions of other crates by a hash instead of their types
  'beside': '-Zlink-beside-save',  # writes the library while the state for later edits is saved. No gain in ruff, so it was removed (H-e3f2928f)
  'ahead': '-Zcodegen-beside-metadata',  # generates code when the lints are done, also if the metadata is not
  'noopt': '-Zcranelift-no-opt', 'mir0': '-Zmir-opt-level=0', 'noborrow': '-Zskip-dep-borrowck', 'nochecks': '-Zskip-dep-borrowck -Zskip-dep-checks', 'untrained': f'-Zcodegen-backend={pathlib.Path.home()}/topics/rustbench/untrained/librustc_codegen_cranelift.so',  # candidates/cranelift
  'o0': '-Copt-level=0',  # whatever the project says
  'quick': {'BENCH_CARGO': str(pathlib.Path.home()/'topics/cargo-tuned/target-pgo/aarch64-unknown-linux-gnu/release/cargo')},  # our Cargo with mimalloc, and built with profiles and link-time optimization
  'early': ['-Zearly-start'],  # that Cargo starts rustc for changed crates before it has planned the build (-Zearly-start)
  'relink': {'RUSTC_WRAPPER': str(B/'cutoff-link')},  # the wrapper that only links a program again if nothing that it used has changed
  'nice': {'RUSTC_WRAPPER': str(B/'cutoff-nice')},  # a script: exec nice -n 5 .../cutoff-ours "$@"
  'mopt': {'CARGO_PROFILE_DEV_BUILD_OVERRIDE_OPT_LEVEL': '1'},
  'noembed': ['-Zembed-metadata=no'],  # for Cargo
  'sums': ['-Zchecksum-freshness'],  # Cargo compares the content of source files, not their time
  'noinc': {'CARGO_INCREMENTAL': '0'},
  'keep': {'MALLOC_CONF': 'dirty_decay_ms:-1,muzzy_decay_ms:-1'},  # jemalloc never gives memory back to the kernel
  'again': {'RUSTC_WRAPPER': str(B/'cutoff-again')},  # the wrapper that asks for huge pages for crates that were compiled before. cutoff-ours is that one now, but in all series up to keys-edits.jsonl it was an older one that does not
  'same': {'RUSTC_WRAPPER': str(B/'cutoff-same')},  # a copy of cutoff-ours: how much do two equal setups differ?
  'memory': {'BENCH_STATE': '/dev/shm/rustbench-state'},  # the state for later edits never reaches the disk
  'huge': {'MALLOC_CONF': 'thp:always,metadata_thp:always'},  # bad for full builds on fragmented memory (results/huge-pages.txt)
}
# What "+no-..." takes away, to see what each part gives: a flag of rustc, the wrapper, or early metadata.
WITHOUT = {'no-parallel': ' -Zparallel-metadata', 'no-collection': ' -Zearly-collection', 'no-meta': ' ' + VARIANTS['meta'], 'no-exit': ' ' + VARIANTS['exit'], 'no-skip': None, 'no-hs': None}
def home(name):
    """A home directory of its own for Cargo, as that is where the times are, with the same packages."""
    h = B/f'cargo-home-{name}'; h.mkdir(exist_ok=True); [(h/f.name).symlink_to(f) for f in (B/'cargo-home').iterdir() if f.name in ('registry', 'git', 'config.toml') and not (h/f.name).exists()]; return h
# The candidate, as candidates/rustc-brr/build.sh has put it into the folder brr. It brings its own flags, so nothing is set here: RUSTC is only for bench.py, which reads
# the files of the compiler before a build. Everything else in this file belongs to baselines, older series and experiments.
BRR = {'rustc-brr': {}, 'rustc-brr+llvm': {'BRR_BACKEND': 'llvm'}, 'rustc-brr+noinc': {'CARGO_INCREMENTAL': '0'},
    'rustc-brr+no-keys': {'RUSTFLAGS': '-Zgeneric-keys=no'}, 'rustc-brr+no-ahead': {'RUSTFLAGS': '-Zmacros-ahead=no'}, 'rustc-brr+no-files': {'RUSTFLAGS': '-Zincremental-result-files=1'}, 'rustc-brr+no-parsing': {'RUSTFLAGS': '-Zparallel-parsing=no'}, 'rustc-brr+no-chunks': {'RUSTFLAGS': '-Zmetadata-chunks=0'},
    # In results of 2026-12-27 with "+next" in them (huge-*, links-*, next-*, cargo-early), "rustc-brr" is the version that was published that morning, and "+next" the one after it.
    # huge pages only until the kernel has fewer than N free ones (thpstop.c in this folder): after an edit, and in each compilation
    **{f'rustc-brr+until{n}': {'LD_PRELOAD': str(B/'thp/thpstop.so'), 'THP_MIN': str(n)} for n in (8, 24, 64, 256)},
    **{f'rustc-brr+all-until{n}': {'LD_PRELOAD': str(B/'thp/thpstop.so'), 'THP_MIN': str(n), 'MALLOC_CONF': 'thp:always,metadata_thp:always'} for n in (8, 24, 64, 256)},
    'rustc-brr+all-huge': {'MALLOC_CONF': 'thp:always,metadata_thp:always'},
    'rustc-brr+no-huge': {'MALLOC_CONF': ''},  # no huge pages after an edit
    'rustc-brr+turns': {'MOLD_JOBS': '1'}, 'rustc-brr+turns+no-huge': {'MOLD_JOBS': '1', 'MALLOC_CONF': ''},  # one linker at a time
    'rustc-brr+mold-no-huge': {'MIMALLOC_ALLOW_THP': '0'},  # the allocator of mold does not ask for huge pages
    'rustc-brr+mold-huge': {'MIMALLOC_ALLOW_THP': '1'},  # as before 2026-12-26
    # The same with another Cargo: with link-time optimization and mimalloc (lto), also with profile data (quick), and one that starts rustc before it has planned (-Zearly-start)
    **{'rustc-brr+' + n: {'BENCH_CARGO': str(B/f'brr-{n}/brr')} for n in ('lto', 'quick', 'early', 'prev', 'next', 'base', 'native', 'bolt', 'native-bolt', 'final', 'retrained', 'fast', 'ccnone', 'ccflags', 'ccall', 'combo', 'combo2')},
    # A Cargo that waits in line for the job slots of build scripts (H-9a2bca24), and the same one without that
    "rustc-brr+line": {"BENCH_CARGO": str(B/"brr-line/brr"), "BRR_SCRIPT_LINE": "1"}, "rustc-brr+line-off": {"BENCH_CARGO": str(B/"brr-line/brr")},
    **{"rustc-brr+line-" + n: {"BENCH_CARGO": str(B/"brr-line2/brr"), "BRR_SCRIPT_LINE": n} for n in ("2", "4", "8")},  # at most N borrowed slots for each script
    # That Cargo also builds outside crates without their C library (H-c4fd125b); "-N" with at most N borrowed slots
    **{"rustc-brr+rlib" + n: {"BENCH_CARGO": str(B/"brr-rlib/brr"), **({"BRR_SCRIPT_LINE": n[1:]} if n else {})} for n in ("", "-2", "-4", "-8")},
    # Cargo picks the critical units itself (H-83954817): "SLOTS NICE", limits in percent of the longest path that is still open
    **{"rustc-brr+crit" + n: {"BENCH_CARGO": str(B/"brr-crit/brr"), **e} for n, e in {"0": {}, "-slots": {"BRR_CRITICAL": "90 0"}, "-75": {"BRR_CRITICAL": "90 75"}, "-95": {"BRR_CRITICAL": "90 95"},
        "log": {"BRR_CRITICAL": "90 95", "BRR_CRITICAL_LOG": str(B/"results/crit-now.log")}}.items()},
    # Only long scripts on the longest path get their slots at once, with fixed limits (H-83954817). Before it is the Cargo without this, twice: "same" is a copy, to see how far equal versions are apart.
    "rustc-brr+slots-before": {"BENCH_CARGO": str(B/"brr-crit/brr")}, "rustc-brr+slots-same": {"BENCH_CARGO": str(B/"brr-crit2/brr")}, "rustc-brr+slots-long": {"BENCH_CARGO": str(B/"brr-long/brr")},
    # The script on the longest chain gets all its job slots at once (H-12b4dee1). "+nowlog-" also writes down all calls of the C compilers
    **{"rustc-brr+now" + n: {"BENCH_CARGO": str(B/"brr-now/brr"), **e} for n, e in {"0": {}, "": {"BRR_SLOTS_NOW": "aws-lc-sys"}, "-all": {"BRR_SLOTS_NOW": "aws-lc-sys,tikv-jemalloc-sys,zstd-sys"},
        "-nice": {"BRR_SLOTS_NOW": "aws-lc-sys", "FIRST": (B/"tmp/first.txt").read_text().strip(), "FIRST_NICE": "5"}}.items()},
    **{"rustc-brr+nowlog-" + n: {"BENCH_CARGO": str(B/"brr-nowlog/brr"), "CCLOG": str(B/("results/cclog-" + n)), **e} for n, e in {"0": {}, "now": {"BRR_SLOTS_NOW": "aws-lc-sys"}, "all": {"BRR_SLOTS_NOW": "aws-lc-sys,tikv-jemalloc-sys,zstd-sys"}}.items()},
    # Compilers hand their memory on to one another (H-1e08717f): off, 8 GB, 4 GB, and 8 GB without huge pages
    **{"rustc-brr+pool" + n: {"BENCH_CARGO": str(B/"brr-pool"/("brr" + n))} for n in ("-off", "", "-4", "-small")},
    # The pool in smaller steps, made by Cargo (H-1e08717f); without it; and with smaller ones, which a launcher makes
    "rustc-brr+after": {"BENCH_CARGO": str(B/"brr-after/brr")}, "rustc-brr+after-off": {"BENCH_CARGO": str(B/"brr-after/brr"), "BRR_POOL": ""}, **{"rustc-brr+after-" + n: {"BENCH_CARGO": str(B/"brr-after"/("brr-" + n)), "BRR_POOL": ""} for n in ("4", "2")},
    # The release version, and without its pool of memory
    "rustc-brr+release": {"BENCH_CARGO": str(B.parent/"brr/out-release/brr")}, "rustc-brr+release-off": {"BENCH_CARGO": str(B.parent/"brr/out-release/brr"), "BRR_POOL": ""},
    # Job slots of build scripts (H-e5ddba45): unused ones never went back; they do; no script gets its slots at once; up to 20 instead of 8
    **{"rustc-brr+lend-" + n: {"BENCH_CARGO": str(B/f"brr-lend-{n}/brr")} for n in ("before", "back", "line", "20")},
    # "+release" with a panic of Cargo fixed, which only builds with errors had
    "rustc-brr+fixed": {"BENCH_CARGO": str(B.parent/"brr/out-fixed/brr")},
    # The next version: Cranelift compiles functions that are the same only once, and macros that print positions run ahead; and with each function compiled
    "rustc-brr+coming": {"BENCH_CARGO": str(B.parent/"brr/out-coming/brr")}, "rustc-brr+coming-each": {"BENCH_CARGO": str(B.parent/"brr/out-coming/brr"), "CG_CLIF_SAME_CODE": "off"},
    # The version to publish: as +coming, with faults of the Cranelift backend and of cargo clean fixed
    "rustc-brr+ready": {"BENCH_CARGO": str(B.parent/"brr/out-ready/brr")},
    "rustc-brr+o0": {"CARGO_PROFILE_DEV_OPT_LEVEL": "0"},
    # Without locks for hashes and spans; "-low" also lowers on all threads (H-5025c744). "zero-": object files from an earlier build instead of a backend, the ceiling for a faster one
    **{"rustc-brr+night" + n: {"BENCH_CARGO": str(B/"brr-night/brr"), **e} for n, e in {"": {}, "-low": {"RUSTFLAGS": "-Zparallel-lowering"}, "-pool4": {"BRR_RECORDERS": "4"}}.items()},
    **{"rustc-brr+zero-" + n: {"BENCH_CARGO": str(B/"brr-night/brr"), "BRR_BACKEND_STORE": m + ":" + str(B/"tmp/zero")} for n, m in {"record": "record", "compile": "free-compile", "all": "free-all"}.items()},
    # The crates of tmp/first.txt (on the longest chain) get 7 slots of their own, or all others a lower priority: tmp/first.rs stands before the wrapper
    **{"rustc-brr+first" + n: {"BENCH_CARGO": str(B/"brr-first/brr"), "BRR_SCRIPT_LINE": "8", "FIRST": (B/"tmp/first.txt").read_text().strip(), **e} for n, e in {"": {}, "-own": {"FIRST_OWN": "1"}, "-nice": {"FIRST_NICE": "5"}, "-both": {"FIRST_OWN": "1", "FIRST_NICE": "5"}}.items()},
    # Emulation: the C compilers of the named build scripts take no time (emucc.rs)
    **{"rustc-brr+emu-" + n: {"BENCH_CARGO": str(B/"brr-ccemu/brr"), "EMU_FOR": w, "EMU_STORE": str(B/"tmp/emu-cc"/n)} for n, w in {"none": "", "aws": "aws-lc-sys", "aws-zstd": "aws-lc-sys,zstd-sys"}.items()},
    # A Cargo that gives each build script N job slots of its own (H-6ef1ec16). "+slots" is that Cargo without this
    **{'rustc-brr+slots' + n: {'BENCH_CARGO': str(B/'brr-slots/brr'), **({'BRR_SCRIPT_SLOTS': n} if n else {})} for n in ('', '4', '8', '20')},
    # The next version without one of its new parts. The shared walk over the functions and the new filling of units have no switch
    **{'rustc-brr+next+' + n: {'BENCH_CARGO': str(B/'brr-next/brr'), 'RUSTFLAGS': f} for n, f in {'no-chunks': '-Zmetadata-chunks=0', 'no-visibilities': '-Zearly-visibilities=no', 'neither': '-Zmetadata-chunks=0 -Zearly-visibilities=no'}.items()},
    'rustc-brr+next+turns': {'BENCH_CARGO': str(B/'brr-next/brr'), 'MOLD_JOBS': '1'},  # one linker at a time
    # mold is replaced by keepld.c in this folder, which puts the last program in place again: how much could a faster linker gain at most?
    'rustc-brr+next+bald': {'BENCH_CARGO': str(B/'brr-next/brr'), 'PATH': f'{B}/bald-bin:{OFFICIAL}:{B}/mold/bin:' + os.environ['PATH']},  # the linker Bald (github.com/kevinheavey/bald) under the name of mold
    **{'rustc-brr+next+' + n: {'BENCH_CARGO': str(B/'brr-next/brr'), 'MALLOC_CONF': c} for n, c in {'no-huge': ''}.items()},  # instead of asking only if there are free ones
    'rustc-brr+next+no-link': {'BENCH_CARGO': str(B/'brr-next/brr'), 'PATH': f'{B}/nolink:{OFFICIAL}:{B}/mold/bin:' + os.environ['PATH']},
    # An experiment that is not in this repository. How much could an edit in a body gain at most? Metadata and the list of functions are taken from the last build without a look (keep), and code is generated next to the lints (beside). Only for the scenario "body": anything else gives wrong programs
    **{'rustc-brr+emu' + n: {'BENCH_CARGO': str(B/'brr-emu/brr'), **{v: str(B/'keep') for v in vs}} for n, vs in {'': (), '+keep': ('RBRR_KEEP',), '+beside': ('RBRR_BESIDE',), '+keep+beside': ('RBRR_KEEP', 'RBRR_BESIDE')}.items()},
    # The inliner of rustc, as Cranelift has none: with its own limits, with low ones, and also without making more functions known to other crates
    'rustc-brr+inline': {'RUSTFLAGS': '-Zinline-mir=yes'}, 'rustc-brr+inline20': {'RUSTFLAGS': '-Zinline-mir=yes -Zinline-mir-threshold=20 -Zinline-mir-hint-threshold=20 -Zinline-mir-forwarder-threshold=20'}, 'rustc-brr+inline20-own': {'RUSTFLAGS': '-Zinline-mir=yes -Zinline-mir-threshold=20 -Zinline-mir-hint-threshold=20 -Zinline-mir-forwarder-threshold=20 -Zcross-crate-inline-threshold=never'},
    'rustc-brr+mold-no-huge+no-huge': {'MIMALLOC_ALLOW_THP': '0', 'MALLOC_CONF': ''}, 'rustc-brr+mold-no-huge+turns': {'MIMALLOC_ALLOW_THP': '0', 'MOLD_JOBS': '1'},
    'rustc-brr+jobs6': {'CARGO_BUILD_JOBS': '6'},  # at most 6 compilers and linkers at once
    **{f'rustc-brr+threads{n}': {'RUSTFLAGS': f'--jobs-frontend={n}'} for n in (1, 2, 4)}}  # instead of the 8 of brr
class Setups(dict):
    """The four of bench.py, NAME, NAME+hs, NAME+clif, and NAME+all[+VARIANT...][+no-PART], the last two also with +path or +unknown at the end"""
    def __missing__(s, key):
        if key in BRR: s[key] = {'BENCH_CARGO': str(B/'brr/brr'), 'RUSTC': str(B/'brr/rustc/bin/rustc'), 'CARGO_HOME': str(home('path')), **BRR[key]}, []; return s[key]
        for more in ('+path', '+unknown'):  # Cargo starts the units of the longest path first, with times of earlier builds, or always as if it had never built anything
            if key.endswith(more): env, args = s[key.removesuffix(more)]; s[key] = {**env, 'CARGO_HOME': str(home(more[1:])), **({'BENCH_FORGET': '1'} if more == '+unknown' else {})}, [*args, '-Zcritical-path']; return s[key]
        name, *plus = key.split('+'); env = {**s['tuned'][0], 'RUSTC': str(COMPILERS[name])}; args = []
        if plus == ['hs']: env['BENCH_CARGO'] = str(CARGO); args = ['-Zheadstart']
        elif plus == ['clif']: env['RUSTFLAGS'] += ' ' + VARIANTS['clif']  # the control: what does Cranelift give without any of our work?
        elif plus:
            assert plus[0] == 'all' and all(p in VARIANTS or p in WITHOUT or re.fullmatch(r'(units|threads)\d+', p) for p in plus[1:]), key; more = [VARIANTS[p] for p in plus[1:] if p in VARIANTS]; [env.update(m) for m in more if isinstance(m, dict)]; env['RUSTFLAGS'] += ''.join(' ' + f for f in [FLAGS] + [m for m in more if isinstance(m, str)]); env.setdefault('RUSTC_WRAPPER', str(B/('cutoff' if name == 'fork' else 'cutoff-ours'))); env.setdefault('BENCH_CARGO', str(CARGO)); args = ['-Zheadstart', *(a for m in more if isinstance(m, list) for a in m)]
            for p in plus:  # +units64, +threads4
                if p.startswith('units'): env['CARGO_PROFILE_DEV_CODEGEN_UNITS'] = p[5:]
                if p.startswith('threads'): env['RUSTFLAGS'] = env['RUSTFLAGS'].replace(J, J[:-1] + p[7:])
            for p in set(plus) & WITHOUT.keys():
                if p == 'no-skip': del env['RUSTC_WRAPPER']
                elif p == 'no-hs': args.remove('-Zheadstart')
                else: assert WITHOUT[p] in env['RUSTFLAGS'], key; env['RUSTFLAGS'] = env['RUSTFLAGS'].replace(WITHOUT[p], '')
        s[key] = env, args; return s[key]
SETUPS = Setups(SETUPS)
# Baselines with the official Cranelift backend, default settings otherwise. The stable release has none, so it is rustc's own build of the commit that ours starts from,
# and the same compiler with LLVM. As shipped, this backend cannot unwind: a panic ends the program, also inside catch_unwind.
SETUPS['stock-nightly'] = ({'RUSTC': str(COMPILERS['base'])}, [])
SETUPS['tuned-threads1'] = ({**SETUPS['tuned'][0], 'RUSTFLAGS': SETUPS['tuned'][0]['RUSTFLAGS'].replace(J, J[:-1] + '1')}, [])  # what do the 8 threads of "tuned" cost?
SETUPS['tuned-bald'] = ({**SETUPS['tuned'][0], 'PATH': f'{B}/bald-bin:{OFFICIAL}:{B}/mold/bin:' + os.environ['PATH']}, [])
SETUPS['tuned-turns'] = ({**SETUPS['tuned'][0], 'MOLD_JOBS': '1'}, [])
SETUPS['tuned-mold-no-huge'] = ({**SETUPS['tuned'][0], 'MIMALLOC_ALLOW_THP': '0'}, [])
SETUPS['stock-noinc'] = ({**SETUPS['stock'][0], **VARIANTS['noinc']}, [])  # as in CI, where nobody edits afterwards
SETUPS['stock-clif'] = ({'RUSTC': str(COMPILERS['base']), 'RUSTFLAGS': VARIANTS['clif']}, [])

SETUPS['stock+o0'] = ({**SETUPS['stock'][0], 'CARGO_PROFILE_DEV_OPT_LEVEL': '0'}, SETUPS['stock'][1])
