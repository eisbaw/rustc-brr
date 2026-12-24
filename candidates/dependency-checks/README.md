# Leave out checks of dependencies that can only report errors

In a full build of rust-analyzer, more than half of the processor time goes to crates from crates.io. A good part of it looks for errors in code
that has already been published, which means that it once passed the same checks at its author. Two flags for rustc leave such checks out:

| Flag | What it leaves out in dependencies |
| --- | --- |
| `-Zskip-dep-borrowck` | the borrow checker, except in functions that return `impl Trait` or are `async`: there, its result is needed |
| `-Zskip-dep-checks` | the proof that all types in signatures are well-formed, the comparison of an `impl` with its trait, missing `unsafe`, privacy of types in signatures, all lints |

A dependency is a crate that Cargo compiles with `--cap-lints allow`, so everything from a registry or from git. **Crates of your workspace and path
dependencies are always checked in full.** So is every dependency for wrong types, missing match arms, private fields, overlapping impls, and false
constant assertions. Those assertions often check the platform, so they can fail for you even though they passed for the author.

## What it costs

If a dependency does have such an error, it is no longer reported, and the build may go through with undefined behaviour. That can happen when

* a newer compiler has become stricter, for example after a hole in the borrow checker was closed,
* a dependency comes from git and was never compiled by anybody,
* somebody has edited the sources below `~/.cargo/registry`.

That is why both flags are off by default. It makes sense to build once without them after `Cargo.lock` or the compiler has changed, for example in CI.

## Results so far

rust-analyzer from nothing on a laptop, one build each, with a compiler that was not optimized. The program was the same in all three, byte for byte:

| Checks of dependencies | Processor cycles |
| --- | ---: |
| all | 1109 G |
| no borrow checker | 1017 G (-8.3%) |
| none of the above | 984 G (-11.3%) |

How much faster whole builds get on 20 cores is not measured yet.

## Files

* [rustc.patch](rustc.patch) goes on top of the patches in [candidates/cranelift](../cranelift/README.md).
* `tests.sh RUSTC` checks which errors are still reported, in own crates and in dependencies, and that a program stays the same.
