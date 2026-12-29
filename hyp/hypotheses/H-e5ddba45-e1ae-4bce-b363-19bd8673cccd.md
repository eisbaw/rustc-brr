---
id: H-e5ddba45-e1ae-4bce-b363-19bd8673cccd
title: If job slots that a build script does not use go back to the build while it runs, which they never did because of a fault, full builds of ruff or uv take at least 2% less time
tags:
- clean-build
- cargo
- job-slots
archived: false
created_at: 2026-12-29T06:41:58.002815781+00:00
updated_at: 2026-12-29T06:41:58.002855520+00:00
kind: hypothesis
scope: rustc-brr, clean dev builds on gx10, -Zscript-slots with -Zcritical-path
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
The architecture review of 2026-12-29 found that try_acquire of the crate jobserver always fails (Unsupported) on a client made with Client::new. So the thread that lends slots to a script ended at the first unused slot, and slots that a script had got at once stayed with it for its whole run, also while configure runs alone. All earlier measurements of own slots for scripts (E-4d5e7f0d, build-long.jsonl, and the choice of 8 as the limit) had this fault. Mechanism: seven idle slots for the seconds in which configure of jemalloc runs, or a script compiles its last file, are cores without work. Against it: with -Zcritical-path the script has to wait in line again after configure.