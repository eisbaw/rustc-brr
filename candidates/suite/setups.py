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
# Macros of crates that the four projects use and that read nothing but their input and the environment (their sources were searched for files, clocks, commands and state).
# Not: xflags_macros (writes files), const_random_macro (random), jiff_static and zerocopy_derive (files), rustversion (made by a build script). -Zcache-proc-macros is wrong (H-04396444).
PURE = 'tracing_attributes,salsa_macros,macros,serde_derive,thiserror_impl,clap_derive,async_trait,tokio_macros,ruff_macros,uv_macros,strum_macros,schemars_derive,rkyv_derive,bytecheck_derive,get_size_derive2,is_macro,displaydoc'
VARIANTS = {  # what a "+..." after the name adds: flags of rustc, variables, or a list of options for Cargo. 'unchecked', 'share', 'beside', 'quick' and 'early' are experiments that no patch here has; 'single' and 'noopt' are in candidates/cranelift, 'noborrow' and 'nochecks' in candidates/dependency-checks
  'exit': '-Zfast-exit', 'meta': '-Zmetadata-beside-lints', 'macros': f'-Zcache-macros-of={PURE}', 'share': '-Zshare-async-methods', 'clif': '-Zcodegen-backend=cranelift',
  'complete': '-Zcomplete-units', 'unchecked': '-Zearly-metadata-unchecked', 'single': '-Zcranelift-single-pass-regalloc',  # not in "ours + Cranelift" any more: slow programs that need more stack
  'keys': '-Zgeneric-keys',  # finds generic functions of other crates by a hash instead of their types
  'beside': '-Zlink-beside-save',  # writes the library while the state for later edits is saved. No gain in ruff, so it was removed (H-e3f2928f)
  'ahead': '-Zcodegen-beside-metadata',  # generates code when the lints are done, also if the metadata is not
  'noopt': '-Zcranelift-no-opt', 'mir0': '-Zmir-opt-level=0', 'noborrow': '-Zskip-dep-borrowck', 'nochecks': '-Zskip-dep-borrowck -Zskip-dep-checks', 'untrained': f'-Zcodegen-backend={pathlib.Path.home()}/topics/rustbench/untrained/librustc_codegen_cranelift.so',  # candidates/cranelift
  'o0': '-Copt-level=0',  # whatever the project says
  'quick': {'BENCH_CARGO': str(pathlib.Path.home()/'topics/cargo-tuned/target-pgo/aarch64-unknown-linux-gnu/release/cargo')},  # our Cargo with mimalloc, and built with profiles and link-time optimization
  'early': ['-Zearly-start'],  # that Cargo starts rustc for changed crates before it has planned the build (candidates/early-start)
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
WITHOUT = {'no-parallel': ' -Zparallel-metadata', 'no-collection': ' -Zearly-collection', 'no-meta': ' ' + VARIANTS['meta'], 'no-macros': ' ' + VARIANTS['macros'], 'no-exit': ' ' + VARIANTS['exit'], 'no-skip': None, 'no-hs': None}
VARIANTS['best'] = ' '.join(VARIANTS[v] for v in ('meta', 'macros', 'exit'))
def home(name):
    """A home directory of its own for Cargo, as that is where the times are, with the same packages."""
    h = B/f'cargo-home-{name}'; h.mkdir(exist_ok=True); [(h/f.name).symlink_to(f) for f in (B/'cargo-home').iterdir() if f.name in ('registry', 'git', 'config.toml') and not (h/f.name).exists()]; return h
# The candidate, as candidates/rustc-brr/build.sh has put it into the folder brr. It brings its own flags, so nothing is set here: RUSTC is only for bench.py, which reads
# the files of the compiler before a build. Everything else in this file belongs to baselines, older series and experiments.
BRR = {'rustc-brr': {}, 'rustc-brr+llvm': {'BRR_BACKEND': 'llvm'}, 'rustc-brr+macros': {'BRR_MACROS': PURE}, 'rustc-brr+noinc': {'CARGO_INCREMENTAL': '0'},
    'rustc-brr+no-keys': {'RUSTFLAGS': '-Zgeneric-keys=no'}, 'rustc-brr+no-keys+macros': {'RUSTFLAGS': '-Zgeneric-keys=no', 'BRR_MACROS': PURE},
    'rustc-brr+no-huge': {'MALLOC_CONF': ''},  # no huge pages after an edit
    'rustc-brr+turns': {'MOLD_JOBS': '1'}, 'rustc-brr+turns+no-huge': {'MOLD_JOBS': '1', 'MALLOC_CONF': ''},  # one linker at a time
    'rustc-brr+mold-no-huge': {'MIMALLOC_ALLOW_THP': '0'},  # the allocator of mold does not ask for huge pages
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
SETUPS['tuned-turns'] = ({**SETUPS['tuned'][0], 'MOLD_JOBS': '1'}, [])
SETUPS['stock-noinc'] = ({**SETUPS['stock'][0], **VARIANTS['noinc']}, [])  # as in CI, where nobody edits afterwards
SETUPS['stock-clif'] = ({'RUSTC': str(COMPILERS['base']), 'RUSTFLAGS': VARIANTS['clif']}, [])
