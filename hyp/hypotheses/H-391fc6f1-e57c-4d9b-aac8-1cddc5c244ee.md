---
id: H-391fc6f1-e57c-4d9b-aac8-1cddc5c244ee
title: If rustc remembers by a hash of the content that a crate from crates.io has passed its checks, and leaves them out the next time, a full build in a new folder takes at least 4% less time in ripgrep and ruff
tags:
- clean-build
- dependencies
- checks
archived: false
created_at: 2026-12-25T17:21:24.731706130+00:00
updated_at: 2026-12-25T17:21:24.731735891+00:00
kind: hypothesis
scope: GX10, idle GPU, our optimized compiler with Cranelift (final setup); second full build of the same Cargo.lock, compiler and flags in a new build folder; medians of rounds in which the setups take turns
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
The user allowed this on 2026-12-25 only if a hash shows that the crate is the same and not modified.

What is known: -Zskip-dep-borrowck and -Zskip-dep-checks, which trust every dependency, take 5% less time in ripgrep, 6% in ruff and 2% in rust-analyzer (candidates/dependency-checks). This is the upper bound. Here, the checks are left out only with a local record that this compiler has done them on this content.

The key is a hash of the content of all files that the last compilation read (from its dep-info), the arguments, the variables that it read, the compiler, and the crate hash of each crate below it. The checksum in Cargo.lock, a version or the time of a file are not enough, because somebody can have edited the registry folder. No match means all checks. Nothing leaves the machine, and nothing comes from elsewhere.

Limits: the first build with a new compiler or version of a crate gains nothing. It is another scenario than 'clean' and must not be reported as that: whoever accepts state from earlier builds can also use a local cache of outputs such as sccache, which should be measured next to it.