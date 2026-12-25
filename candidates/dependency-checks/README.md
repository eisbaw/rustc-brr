# Leave out checks of dependencies that can only report errors

In a full build of rust-analyzer, more than half of the processor time goes to crates from crates.io. A good part of it looks for errors in code
that has already been published, which means that it once passed the same checks at its author. Two flags for rustc leave such checks out:

| Flag | What it leaves out in dependencies |
| --- | --- |
| `-Zskip-dep-borrowck` | the borrow checker, except in functions that return `impl Trait` or are `async`: there, its result is needed |
| `-Zskip-dep-checks` | the proof that all types in signatures are well-formed, the comparison of an `impl` with its trait, missing `unsafe`, all lints |

A dependency is a crate that Cargo compiles with `--cap-lints allow`: everything from a registry or from git. **Crates of your workspace and path
dependencies are checked in full**, with two exceptions. `RUSTFLAGS=--cap-lints=allow` makes all crates look like dependencies. And `cargo fix` passes
that option for the crate that it changes, so with `-Zskip-dep-checks`, `cargo fix --edition` misses changes: do not combine them.

Every dependency is still checked for wrong types, missing match arms, privacy, overlapping impls, and false assertions like
`const _: () = assert!(...)`. Those assertions often check the platform, so they can fail for you even though they passed for the author.

## What it costs

If a dependency does have such an error, it is no longer reported. The build may go through with undefined behaviour, or the compiler may crash.
What gets lost is more than wrong borrows: also the use of a moved or uninitialized variable, too short lifetimes, an `impl` without its
supertrait, and an `impl` that does not fit its trait. That can happen when

* Cargo picks other versions of the packages below a dependency than its author had, and one of them has changed a lifetime or a bound,
* your target or combination of features is one that the author never compiled,
* a newer compiler has become stricter, for example after a hole in the borrow checker was closed,
* a dependency comes from git and was never compiled by anybody,
* somebody has edited the sources below `~/.cargo/registry` or in a `vendor` directory.

That is why both flags are off by default. It makes sense to build once without them after `Cargo.lock` or the compiler has changed, for example in CI.

## Results so far

Full builds on a GX10 with 20 cores, with our compiler and Cranelift. Medians of 7 rounds, and of 11 for ruff and uv ([raw data](../suite/results/final.jsonl)):

| Project | Processor time, all checks | with both flags | Time, all checks | with both flags |
| --- | ---: | ---: | ---: | ---: |
| ripgrep | 19 s | 17 s (-10%) | 1.8 s | 1.7 s (-5%) |
| rust-analyzer | 170 s | 158 s (-7%) | 14.9 s | 14.6 s (-2%) |
| ruff | 242 s | 222 s (-8%) | 16.1 s | 15.1 s (-6%) |
| uv | 385 s | 359 s (-7%) | 28.7 s | 26.1 s (-9%) |

The processor time is reliable: it hardly varies between rounds. The time does not say much in ruff and uv, where the disk of the machine is slow
at times. In both, the difference is smaller than the noise.

rust-analyzer hardly waits for the disk. It gets only 2% faster, probably because the last part of its build is a chain of large crates of its own,
which are checked in full.

In an earlier test with rust-analyzer, the program was the same with and without the flags, byte for byte.

## Files

* [rustc.patch](rustc.patch) goes on top of the [patch of rustc-brr](../rustc-brr/rustc.patch), which does not have these flags.
* `tests.sh RUSTC` checks which errors are still reported, in own crates and in dependencies, and that a program stays the same.
