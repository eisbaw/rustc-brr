---
id: DRAFT-001
title: 'Harden rustc-brr: leftovers of the reviews of 2026-12-29'
status: Draft
assignee: []
created_date: '2026-12-29T08:07:00Z'
updated_date: '2026-12-29T22:57:00Z'
labels:
  - rustc-brr
  - hardening
dependencies: []
priority: low
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Rare faults and gaps that the QA and architecture reviews of the release version found and that do not block it. All are listed as limits in candidates/rustc-brr/README.md, or are not known to happen in a real project.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A build script that fails below an outer make never costs it a job slot (6 of 600 failing builds did; idea: the HelperThread of the crate jobserver)
- [x] #2 Below an outer make -jN, a script on the longest path gets no more slots than N (is_critical, ScriptSlots)
- [x] #3 CC that a build script sets for another Cargo is used, although it inherits CC_<host>
- [x] #4 brr-cc gives out no old object if a header that is found first appears, or a file for .incbin changes, between two equal compilations
- [ ] #5 Only the pieces that a compiler has taken from the pool are writable for it (PROT_NONE and mprotect), if that costs nothing
- [x] #6 Tested: /proc mounted with hidepid
- [x] #7 Tested: a jobserver of the fifo kind (make 4.4)
- [x] #8 Flags of .cargo/config.toml count with brr, as with cargo
- [x] #9 cargo expand works with libraries (-Zunpretty=expanded left with an error after printing)
- [x] #10 Messages name files of the standard library as an official compiler does (/rustc/HASH/library/..., or the file of rust-src), not relative as library/core/...: rust.remap-debuginfo in optimized.sh, with a check that the profile still counts
- [x] #11 Known why the second build in tests/times.py was not empty once (step 'there again' of check, 2026-12-29)
- [x] #12 Known how often rustc crashes in pthread_detach (glibc: the thread ends and frees its memory between two instructions of pthread_detach), and whether joining the threads of code generation avoids it at no cost
- [x] #13 Known whether an unmodified rustc with 8 threads also panics now and then for endless recursion (recursion-issue-118590), besides the right error; recursion.sh, 300 runs each
- [x] #14 failing.py also runs with the wrapper, with -Zearly-start and with -Zmemory-pool
- [x] #15 README of the candidate: the table of variables says that builds are slower with BRR_BACKEND=llvm, and that switching the backend compiles everything again; the head of brr names BRR_POOL; the limits are grouped by how much they hurt
- [ ] #16 ruff with opt-level 0 measured, to confirm why its programs are so slow with Cranelift
- [ ] #17 aws-lc-sys and ring: on the laptop, builds with the front end for C took longer than without; looked at on gx10 (realc.py prints the times)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Done in the version after the one of the README: ACs 1, 2 and 4 (branch next: 18f3600, 62a44fe), the flags (0744824), fifo (79ad2fa, tests/make.py), cargo expand (9a38aa8). rustc's own tests (ui: 22063, incremental: 176) were run for the first time; apart from cargo expand, all differences are explained: other but valid errors for programs with endless types, extra lines in lists of queries, and what the flags mean to change.

2026-12-29, #11: the wrapper gave results that are up to date the time of the clock, and cargo check gives a crate its start time as the file system says it, up to a tick earlier. Cargo said: 'the dependency m was rebuilt, 263345ns after last build'. Also in the version published on 2026-12-28 (same lines, 0 of 1200 runs there, 6 of 1200 in the next one). Fixed on the branch next (7eba587): the file system sets the time; times.py looks at the times of all libraries, 65 of 76 steps fail with the old wrapper.
2026-12-29, new: rustc of the branch next ended once with SIGSEGV on the laptop (1 of about 230 runs of times.py, 8 at once), in pthread_detach, called where spawn_work drops the JoinHandle. The core dump shows that the thread was gone and its memory unmapped, after the first of two instructions had marked it as detached. spawn_work is as in the official rustc, which can therefore crash in the same way.

2026-12-29, #12: 8000 compilations of a small library with 256 units on the laptop, 40 at once: no crash. So far 1 crash in about 230 runs of times.py. Known in glibc as BZ #19951. A way out in rustc: the coordinator joins a thread when its result arrives, instead of dropping the JoinHandle.
2026-12-29: the published version is aa5b7ac (public), dc5bb1f here. The next one passes all tests on gx10; same.py failed there first because LLVM with line tables only names functions without the crate, which was a fault of the test.

2026-12-29, evening, in branch next: #12 done in another way. rustc joins the threads for units now, and the thread for huge pages, which can end at once, is never detached. threads.py counts the calls: 11 of 12 cases wrong before, 0 after. #10 is built (rust.remap-debuginfo) and checked on the laptop, gx10 builds it tonight with a new profile. Also fixed there: brr-cc started itself for ever if a build script handed it on as CC (jemalloc), never published; a program without std with its own eh_personality, and targets without unwind tables, made the compiler panic with Cranelift, also in the published version.

2026-12-29, late evening: #10 passes on gx10 with a new profile. #13: 0 of 300 runs panic in each of four cases (unmodified and next, LLVM and Cranelift), so the panic seen once in three runs of the ui tests with 8 threads was not reproduced; it is not explained. #14 and #15 are in branch next (9e5311c). Two more panics with Cranelift were found and fixed (70dda63): saturating arithmetic with u128 and a constant at opt-level 2 and 3, and a crate that defines rust_eh_personality without the lang item; both also in the published version. library.py runs the tests of core, alloc and std: all pass on the laptop at each level, apart from three that compare addresses of equal constants.

2026-12-30, 00:10: #6: with /proc mounted with hidepid=2 or hidepid=4, without capabilities, a build works, and the pool can be opened by its path in /proc/PID/fd: pool.py gives the same results as without (laptop, where the compilers have no jemalloc, so what they take from the pool is not covered). With subset=pid there is no /proc/meminfo, and so no pool; builds work. gx10 does not allow such mounts. New: Cargo's own tests (4428) pass as with the original Cargo, but for the help text, now corrected. With all that brr switches on, 76 more fail: extra files, order of messages, the wrapper's path and settings of brr. One was a fault: cargo clean -p in the old layout of folders left our records, and the next build took the old result (fixed in next, c3716d2).
<!-- SECTION:NOTES:END -->
