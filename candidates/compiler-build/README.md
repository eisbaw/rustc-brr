# Which flags is our compiler itself built with?

rustc is a program like any other, so its own compile flags decide how fast it runs. This folder holds them as data, builds one compiler for each
set of flags, and compares them. The code that the compiler produces should not change, and all variants share one standard
library. We checked `small`, `trained`, `bolt` and `best`: ripgrep built by them gives the same output in all tasks of [works.py](../suite/works.py).

[variants.nix](variants.nix) is the list. `base` follows the official build for 64-bit Arm: thin LTO, one codegen unit per crate, jemalloc, protected
symbols, and a profile from training runs. Every other variant says only what it changes:

| Variant | What is different from `base` | Full build: ripgrep, rust-analyzer | First edit: ripgrep, rust-analyzer | Hypothesis |
| --- | --- | ---: | ---: | --- |
| `mimalloc` | mimalloc instead of jemalloc; it asks for huge pages by itself | -8%, **+26%** | -15%, -13% | H-d7da06d2, falsified |
| `small` | mimalloc without huge pages | -1%, 0% | -5%, 0% | H-d1261f08, falsified |
| `native` | compiled for the processor it runs on; atomic operations are instructions instead of calls | 0%, -2% | +1%, -2% | H-a2c68efa, open: ruff and uv are missing |
| `page4k` | jemalloc for memory pages of 4 KB instead of 64 KB | +1%, 0% | +3%, +2% | H-1d5d868c, falsified |
| `o2` | `opt-level` 2 instead of 3 | +3%, 0% | -4%, -1% | H-c407c508, falsified |
| `relr` | packed address fix-ups, for a faster start of each process | +1%, 0% | -1%, 0% | H-6f649fb9, falsified: a process starts 4% slower instead of faster |
| `trained` | a new profile, made with the flags that we measure, Cranelift included | -1%, -1% | 0%, +1% | H-71e1a1fb, falsified |
| `bolt` | code ordered by BOLT | -2%, -3% | +1%, 0% | H-7ea1200e, falsified: 3% was predicted for both |
| `best` | `native`, `small` and `trained` together | -2%, -1% | -4%, 0% | H-3ec528b2, falsified: 5% less elapsed time was predicted, it is 3% |
| `fat` | fat LTO | not built | not built | H-822345cf, inconclusive: one process needs more than the 14 GB that were free, so it was never measured |

The numbers are processor time compared with `base`, medians of 4 rounds in turns on the GX10, with "ours + Cranelift", then still with the
single-pass allocator. Less is better. "First edit" is the first build after an edit inside a function that follows a full build. It also saves state for
later edits, so it does more work than those, which we did not measure here. In the data, it is named `body`. They come from two
series, each with its own `base`: [variants.jsonl](results/variants.jsonl) (`mimalloc` to `relr`, without `small`) and
[variants2.jsonl](results/variants2.jsonl) (the others). A second copy of our compiler, built with the same settings as `base`, differs from it by up to
1.4%, so smaller numbers mean nothing by themselves. Elapsed time varies more, by about 4%. H-2e579d92 needs no build: jemalloc is told not to give memory
back (`+keep` in [setups.py](../suite/setups.py)). That changes 0 to 2%, and is falsified as well.

What we learn from it:

* **The flags of the official build are close to the best.** No variant saves more than 3% in a full build of both projects. `best` puts three of them
  together, without BOLT, and saves 1% to 2%. Whether they add up is too small for us to measure.
* **What matters is huge pages, not the allocator.** mimalloc is only much faster or slower while it uses them. They help after the first edit and
  in a full build of ripgrep, and hurt in one of rust-analyzer. In the second series, `mimalloc` had -10% and +19% in full builds, and -14% and
  -12% after the first edit. Why they hurt in one project and help in the other is a guess. mimalloc also needs more memory in ripgrep: 1970 MB
  for all processes instead of 1290 ([memory.jsonl](results/memory.jsonl), made by [memory.py](../suite/memory.py)).
* A process that has nothing to do gets cheaper: an empty library takes 22.0 ms of processor time with `base`, 19.3 ms with `small` and 18.0 ms with `best`
  ([start.txt](results/start.txt)).

## How to use it

```
nix eval --json path:.#variants | jq .native           # the settings of a variant
export STD=.../stage2 CARGO_BIN=.../bin                # see the top of build.sh
nix run path:. -- native SOURCE WORK OUT               # builds it
python3 start.py 150 OUT/bin/rustc OTHER/bin/rustc   # what does a process cost that has nothing to do?
```

WORK is the folder of [optimized.sh](../interface-hash/optimized.sh) and then [train.sh](../cranelift/train.sh), which make the profiles. SOURCE
is `WORK/source/rustc`, with [bootstrap-pgo.patch](../cranelift/bootstrap-pgo.patch). The benchmark finds a compiler as `v-NAME` if OUT is
`variants/NAME` in its folder. `v-slots` is `base` from a SOURCE that also has
[regalloc2-stack-slots.patch](../cranelift/regalloc2-stack-slots.patch). The training for `trained` and `best` still uses the single-pass
allocator. Each compiler keeps its settings in `variant.json`. A build stops if less than half of its functions are in the profile, because LLVM
ignores a profile that does not fit without a word.

## What the flake does not pin

The flake pins the tools: Nixpkgs, BOLT, mimalloc, CMake and the settings. The build itself is not a Nix derivation. It runs in a source tree
outside the store, downloads the bootstrap compiler and LLVM of rustc's CI (it checks the hash of the first, but not of LLVM), and links with the
C compiler and glibc of the machine. That is on purpose for now: a compiler linked with the glibc of Nix would differ from the official one in
more than its flags. So the same flake gives the same settings on another machine, but not the same bytes. It also needs systemd, for the limit of
memory. We only tried it on the GX10, and `native` and `best` are made for its processor.
