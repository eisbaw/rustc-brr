# Cranelift as the base for faster builds

[Cranelift](https://cranelift.dev) is a code generator that is part of the source of rustc. It can take the place of LLVM: it makes slower
programs in less time. We did not write it. This directory holds an analysis of what it costs, and changes that build on it.

## Three things to know first

* **The official build of the backend cannot unwind.** Any panic ends the program, also inside `catch_unwind`. The reason is a feature named
  `unwinding`, which is off. Our build switches it on, and all numbers for "ours + Cranelift" include the cost of that.
* **Our fastest setup builds programs that need more stack.** "Ours + Cranelift" uses the register allocator that works in one pass, and with
  it, deep recursion can overflow the stack. That happened with rust-analyzer. [More below](#a-faster-register-allocator-and-many-equal-functions).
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

In a build of `hir_ty` and all that it needs, the 2,646 object files in the libraries that differed were the same, byte for byte, with and without
the change. The libraries differ in metadata, also between two builds without it. The largest memory use rose by at most 5% in the three large
crates of rust-analyzer that we looked at.

On the GX10, with 20 cores and an optimized compiler, whole builds from nothing took this long (medians of 3 to 4 rounds, [raw
data](../suite/results/complete-units.jsonl)). They ran with huge pages, unlike the tables in the [main README](../../README.md), so do not
compare the seconds.

| | LLVM | with `-Zcomplete-units` | Cranelift | with `-Zcomplete-units` |
| --- | ---: | ---: | ---: | ---: |
| ripgrep | 2.11 s | 1.90 s | 1.92 s | 1.80 s |
| rust-analyzer | 17.2 s | 15.8 s | 15.5 s | 14.5 s |
| ruff | 28.1 s | 26.8 s | 19.2 s | 16.3 s |
| uv | 30.6 s | 27.5 s | 26.4 s | 26.0 s |

Builds after an edit took about as long as before with Cranelift. With LLVM, the first edit after a full build took 10% longer in ruff (3.38 and
3.71 s) and 8% longer in uv (1.96 and 2.12 s), and a later edit 5% longer in rust-analyzer (1.88 and 1.98 s). The reason is not known yet.

## A profile for the backend

rustc is built with profile guidance, but its Cranelift backend is not. With a profile, the backend needed about 17% fewer processor cycles,
or about 20% fewer with the allocator below. That was the code of rust-analyzer on the laptop, with a profile from the packages that it
uses. [bootstrap-pgo.patch](bootstrap-pgo.patch) adds the setting `pgo.cranelift` to the build system of rustc, and [train.sh](train.sh)
makes a profile from other crates, those of rustc-perf, and builds the backend with it. With that one, full builds of all four projects need
1% to 3% less processor time on the GX10. That is too little to see it in the time.

## A faster register allocator, and many equal functions

* Cranelift has a second register allocator that works in one pass, and rustc never uses it. On the GX10, it takes 2 to 4% off the processor time
  of whole builds in all four projects. It made ruff 11% faster from nothing. With complete units (see above), it is only 1 to 4% in the other
  projects, and nothing in ruff. In a single build of rust-analyzer on the laptop, the backend took about 30% less processor time with it, and the
  program became 16% larger.
* **This allocator makes programs use more stack.** It gives each value that does not stay in a register its own place on the stack, and never
  uses a place again. In a small recursive function on x86-64, a call needs 1265 bytes instead of 801 with the default allocator (LLVM: 817).
  A rust-analyzer built with "ours + Cranelift" overflows its stack when it analyses its own crate `syntax`: it was aborted in all 4 runs,
  with four slightly different builds. With the Cranelift of the official commit, and with our compiler and LLVM, the analysis ends normally.
  All numbers for "ours + Cranelift" in the [main README](../../README.md#results-so-far) were measured with this allocator. To avoid the
  problem, use LLVM, or leave out `-Zcranelift-single-pass-regalloc` and give up the gain above. We have not yet repeated the analysis with our
  compiler and only this flag left out. A fix is being tested.
* 80% of all functions that Cranelift compiles in a full build of rust-analyzer (counted on the laptop) are the same as an earlier one,
  apart from the names in them. They hold 59% of the instructions. Most of this happens within one crate (64% of the functions), so a cache
  in memory would find them. The two ideas do not add up: with the faster allocator, there is less that a cache could save.

## What we want to find out

Each hypothesis was written down with the condition that refutes it before it was measured (see [hyp](../../hyp)):

| Hypothesis | Expected | Result |
| --- | --- | --- |
| H-077bf376 | Complete units: rust-analyzer from nothing at least 8% faster with Cranelift | **refuted**: 6.5%, but 15% in ruff |
| H-ebc6d542 | Complete units: rust-analyzer and ruff at least 3% faster with LLVM | supported: 8% and 4%, and 10% in uv |
| H-25ce1beb | The register allocator that works in one pass: 15% less time in the backend, ruff at least 3% faster | supported: 30% (one build on the laptop) and 11%, but almost nothing on top of complete units. Programs need more stack with it, see above |
| H-de802df8 | Without Cranelift's optimizer: ruff at least 4% faster (ruff asks for `opt-level = 1`) | **refuted**: 2.5% |
| H-1f5109b3 | Backend built with profile guidance: 12% less time in the backend | **refuted**, as ruff did not get faster. The backend may well need 12% less: 17 to 22% fewer cycles on the laptop with another profile, and 1 to 3% less processor time for whole builds on the GX10 |
| H-9fbeaadf | At least 20% of all compiled functions are the same as an earlier one in the build | supported: 80% |
| H-55e84b11 | If so, a cache of compiled functions makes rust-analyzer at least 3% faster | open |
| H-63c83be1 | A faster hash function in the backend: 2% less time there | open |
| H-812fe1cb | Fewer passes over MIR: ruff and rust-analyzer at least 2% faster | probably not: no fewer cycles in one build of rust-analyzer on the laptop, not measured on the GX10 |
| H-4aa488e3 | Our other changes and Cranelift add up | open |

An earlier one is refuted as well. H-12f866c8 said that Cranelift, with unwinding, makes all four projects of the suite at least 8% faster from
nothing, and slows down no edit by more than 2%. For rust-analyzer it was only 3%, and an edit in ruff took 6% longer. The idle threads above
may be the reason for the first.

## The patches

All of them are for rustc commit `6006fd03947bd7b04ae5cb5f7f9bb66b44dc8c6e`:

* [complete-units.patch](complete-units.patch) goes on top of [rustc.patch](../interface-hash/rustc.patch) of our other work.
* [settings.patch](settings.patch) goes on top of that. It switches on unwinding, and adds `-Zcranelift-single-pass-regalloc` and
  `-Zcranelift-no-opt`. Both are off by default. With the first one, programs need more stack, see above.
* [experiments.patch](experiments.patch) is only for `compiler/rustc_codegen_cranelift`, built alone with Cargo. The variables `CG_CLIF_REGALLOC`
  and `CG_CLIF_OPT` choose the settings of Cranelift, and `CG_CLIF_KEYS` names a file that gets a line with the key of each function. Cargo adds
  the packages that the cache of Cranelift needs to `Cargo.lock` by itself.
