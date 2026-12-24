# Cranelift as the base for faster builds

[Cranelift](https://cranelift.dev) is a code generator that is part of the source of rustc. It can take the place of LLVM: it makes slower
programs in less time. We did not write it. This directory holds an analysis of what it costs, and changes that build on it.

## Two things to know first

* **The official build of the backend cannot unwind.** Any panic ends the program, also inside `catch_unwind`. The reason is a feature named
  `unwinding`, which is off. Our build switches it on, and all numbers for "ours + Cranelift" include the cost of that.
* **The stable release of Rust has no Cranelift.** So "official + Cranelift" is rustc's own build of the commit that our compiler starts from.

## Where the time goes

Samples of the processor time in a complete dev build of rust-analyzer (official compiler, 8 threads for the frontend, laptop with x86-64):

| Part | With LLVM | With Cranelift |
| --- | ---: | ---: |
| The library that generates code | 23% | 13% |
| rustc itself | 67% | 76% |
| Everything else (allocator, C library, linker) | 10% | 11% |

The two shares are not quite the same thing: Cranelift's holds the translation from MIR, about 4% for LLVM, which counts as rustc there.

That was the official backend. With unwinding switched on, its share is 16 to 17%, because landing pads and their tables have to be made.

So a code generator that takes no time at all would save about a sixth of the processor time that is left. Most of the rest is in rustc: types,
traits, borrow checks and metadata. That does not make Cranelift the wrong base, but it limits what work on Cranelift alone can give.

Inside the backend:

| Part | Share of the backend |
| --- | ---: |
| Register allocation | 28% |
| Choosing instructions | 22% |
| Translating MIR to Cranelift's input | 22% |
| Object files and debug information | 5% |
| Optimizer, construction of the input, emission | 8% |
| The rest, 4% of it hashing | 15% |

`groups.py` makes the second table from a profile. The first one is the output of `perf report --sort dso`.

## One thread holds up the others

With the unstable option for several frontend threads, rustc translates the first few codegen units on all of them. After that, one thread translates unit after unit, and others compile them. LLVM
takes long for a unit, so there is enough to do for many threads. Cranelift is faster than the translation can deliver. In the crate `hir_ty`
(256 units, 8 processors) one thread translated all the time while 1.2 threads compiled on average. `timeline.py` shows this for a crate.

[complete-units.patch](complete-units.patch) adds `-Zcomplete-units`: each thread translates a unit and compiles it, then takes the next one. It
works with LLVM as well, but uses at most as many threads as the frontend has. LLVM could use all processors before, so it may gain less, or
lose.

| Crate, alone on 8 processors, Cranelift | Code generation before | after | Share of the whole crate that this saves |
| --- | ---: | ---: | ---: |
| `hir_def` | 3.8 s | 2.2 s | 16% |
| `hir_ty` | 6.8 s | 2.9 s | 21% |
| `ide_assists` | 2.7 s | 1.3 s | 15% |

These are single builds on a laptop in use (two for `hir_def` before the change), with a compiler that was built without profile guidance. In a
fully optimized one, translation is faster, so the gain may be smaller. A fourth crate is left out because the disk was full during its build. The largest memory use of a crate rose by at most 5%. In a
build of `hir_ty` and all that it needs, the 2,646 object files in the libraries that differed were the same, byte for byte, with and without the
change. The libraries differ in metadata, also between two builds without it.

On the GX10, with 20 cores and an optimized compiler, whole builds from nothing took this long (medians of 3 to 4 rounds,
[raw data](../suite/results/complete-units.jsonl)):

| | LLVM | with `-Zcomplete-units` | Cranelift | with `-Zcomplete-units` |
| --- | ---: | ---: | ---: | ---: |
| ripgrep | 2.11 s | 1.90 s | 1.92 s | 1.80 s |
| rust-analyzer | 17.2 s | 15.8 s | 15.5 s | 14.5 s |
| ruff | 28.1 s | 26.8 s | 19.2 s | 16.3 s |
| uv | 30.6 s | 27.5 s | 26.4 s | 26.0 s |

Builds after an edit took about as long as before with Cranelift. With LLVM, the first edit after a full build took 10% longer in ruff (3.38 and
3.71 s) and 8% longer in uv (1.96 and 2.12 s), and a later edit 5% longer in rust-analyzer (1.88 and 1.98 s). The reason is not known yet.

## A profile for the backend

rustc is built with profile guidance, but its Cranelift backend is not. With a profile, the backend needed about 17% fewer processor cycles, or
about 20% fewer with the allocator below. That was the code of rust-analyzer on the laptop, with a profile from the packages that it uses. [bootstrap-pgo.patch](bootstrap-pgo.patch) adds the setting
`pgo.cranelift` to the build system of rustc, and [train.sh](train.sh) makes a profile from other crates, those of rustc-perf, and builds the backend
with it. What that one gives is not measured yet.

## A faster register allocator, and many equal functions

Two experiments with rust-analyzer on the laptop, one build each, with unwinding switched on:

* Cranelift has a second register allocator that works in one pass, and rustc never uses it. It took about 30% off the processor time of the
  backend and 5.6% off that of the whole build. The program is 16% larger. On the GX10 it made ruff 11% faster from nothing. With complete units (see
  above) it is only 1 to 4% in the other projects, and nothing in ruff.
* 80% of all functions that Cranelift compiles are the same as one that it compiled before in this build, apart from the names in them. They
  hold 59% of the instructions. Most of this happens within one crate (64% of the functions), so a cache in memory would find them. The two
  ideas do not add up: with the faster allocator, there is less that a cache could save.

## What we want to find out

Each hypothesis was written down with the condition that refutes it before it was measured (see [hyp](../../hyp)):

| Hypothesis | Expected | Result |
| --- | --- | --- |
| H-077bf376 | Complete units: rust-analyzer from nothing at least 8% faster with Cranelift | **refuted**: 6.5%, but 15% in ruff |
| H-ebc6d542 | Complete units: rust-analyzer and ruff at least 3% faster with LLVM | supported: 8% and 4%, and 10% in uv |
| H-25ce1beb | The register allocator that works in one pass: 15% less time in the backend, ruff at least 3% faster | supported: 30% and 11%, but almost nothing on top of complete units |
| H-de802df8 | Without Cranelift's optimizer: ruff at least 4% faster (ruff asks for `opt-level = 1`) | **refuted**: 2.5% |
| H-1f5109b3 | Backend built with profile guidance: 12% less time in the backend | 17 to 22% on the laptop with another profile, builds not measured yet |
| H-9fbeaadf | At least 20% of all compiled functions are the same as an earlier one in the build | supported: 80% |
| H-55e84b11 | If so, a cache of compiled functions makes rust-analyzer at least 3% faster | open |
| H-63c83be1 | A faster hash function in the backend: 2% less time there | open |
| H-812fe1cb | Fewer passes over MIR: ruff and rust-analyzer at least 2% faster | open |
| H-4aa488e3 | Our other changes and Cranelift add up | open |

An earlier one is refuted as well. H-12f866c8 said that Cranelift, with unwinding, makes all four projects of the suite at least 8% faster from
nothing, and slows down no edit by more than 2%. For rust-analyzer it was only 3%, and an edit in ruff took 6% longer. The idle threads above
may be the reason for the first.

## The patches

All of them are for rustc commit `6006fd03947bd7b04ae5cb5f7f9bb66b44dc8c6e`:

* [complete-units.patch](complete-units.patch) goes on top of [rustc.patch](../interface-hash/rustc.patch) of our other work.
* [settings.patch](settings.patch) goes on top of that. It switches on unwinding, and adds `-Zcranelift-single-pass-regalloc` and
  `-Zcranelift-no-opt`.
* [experiments.patch](experiments.patch) is only for `compiler/rustc_codegen_cranelift`, built alone with Cargo. The variables `CG_CLIF_REGALLOC`
  and `CG_CLIF_OPT` choose the settings of Cranelift, and `CG_CLIF_KEYS` names a file that gets a line with the key of each function. Cargo adds
  the packages that the cache of Cranelift needs to `Cargo.lock` by itself.
