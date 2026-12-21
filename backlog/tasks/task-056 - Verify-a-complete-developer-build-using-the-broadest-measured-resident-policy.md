---
id: TASK-056
title: Verify a complete developer build using the broadest measured resident policy
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T10:41:00Z'
updated_date: '2026-12-21T20:03:00Z'
labels:
  - wave4
  - whole-crate
  - journey
  - confirmation
dependencies:
  - TASK-054
  - TASK-055
  - TASK-055.01
  - TASK-055.02
priority: high
ordinal: 57000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/source-confirmation. Freeze the strongest supported policy and declare unsupported modes before confirmation. Run from a fresh checkout with Nix and Just through Cargo build, native execution and edits. Keep the existing five-workload contract.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Run TESTING.md with at least ten balanced pairs, all five packages, cold and persistent workers, matched CPU controls, sizes, quality, memory, no-ops and edits. Report command, coverage, wall times, 95% intervals and every rejection in Hyp.
- [x] #2 For clean and dirty selected units require fresh physical receipts, real native ownership and no answer cache. For fresh units and no-ops require zero submissions even when Cargo replays stderr. Count metadata-only requests separately. Missing dispatch or duplicated GPU and CPU bodies must invalidate a sample.
- [x] #3 Hold the 2× and 1.05 gates fixed across cold and warm runs with the same preregistered contender. Count full service lifetime for the primary ratio. Report configuration comparisons when no equivalent flat CPU is available. Keep raw source throughput and burst diagnostics separate.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Freeze mask 31 per graph and paired comparisons for both lifetimes. Restore fork, collect pristine and GPU profiles, verify ownership and mutations, developer and five-package release controls on GX10. Record every failure in Hyp and hand off native bottlenecks.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-052 handoff. Refer to candidates/source-cargo/source_graph.py and journey.py for mixed graph activation, fresh vs dirty physical nonces, server identity, library ownership and Unicode + lexer traps. Include actual CPU stages and service lifetime. Current selector requires O3 release; dev runs remain CPU unless separately ported. Recheck source membership against any new units and pass masks. E-50801f5c and E-1c3d2d02.

TASK-054. Build just source-flat-worker after native changes. Reuse candidates/source-flat-cpu/compare_flat.py FLAT and verify_service, Service(..., executable=FLAT) with identical client, mask and server-digest tracking. Classify by verified binary, never the common GPU-prefixed driver logs. CPU control supports SRC1–4, GPU4 typed and GPU7 wide in the scope tested, one host thread per active crate (4 independent or 2 dependent slots), no CUDA. Revalidate identical selected request, native objects, counters and executable against the actual frozen candidate. New input formats, future executable boundaries and any differing inline policy remain ineligible for GPU-specific attribution unless independently checked. Report full configuration comparisons instead.

QA and architect pre-review. Preregister per-package allowlist and one policy for both lifetimes. Start with compiler SRC4 + GPU7 mask 31, then add only independently verified 055 tiny, 055.01 args-cli+pico-args and 055.02 itertools+generic-owned instances. bench_input is used in all five packages. Select it deliberately by graph, count constant/interface submissions separately and never charge derive-json as accelerated if CPU-only. Keep 055.02 bench_input host constraint. Require matched ownership/inline materialization, entry/cleanup and caller traps before inclusion.
Adapt whole-confirmation/confirm.py collect/summarize, replacing PACKAGE, hard-coded 2 and developer skips with manifest-driven units and source_graph.physical/inspect, Service.completed slices, compare_flat.verify_service and parity (request, object, counter, executable). Verify cumulative totals and uniqueness after wait4. Match dirty Cargo artifact identities including target/kind/profile to observed requests, reconstructed source bytes and archived ELF. Reject extra CPU witnesses via graph.unique_root-style checks, including suffixed copies. Mutate dropped/replayed nonce, duplicate witness and stale ABI. Eight cores/jobs, balanced pristine/disabled/matched LLVM/GPU and flat where genuinely equivalent. Use confirmation.orders and stats.fold/suite for 11 blocks and separate cold and warm gates across all five. Do not silently recycle cold CPU-only rows. Fresh release edits need active mask and same-target prime. Unsupported dev needs explicit rejection and paired disabled reporting. Charge launch through daemon exit cold (use full lifetime for fold), startup separately persistent, gate both suites independently via confirmation_report.suite and native quality. Keep all raw JSONL trials and failures, affinity and hashes. Isolate traced replay, use Cargo UTC build epoch and interval union.
E-35ad31e2 compiler stock/GPU 0.6683 cold, 1.3488 warm, flat/GPU 0.4900/0.9736. Generated 2.4516/3.3185 is outside denominator. At compiler’s observed ratio and derive-json parity the other three need geometric mean 3.63× cold or 2.87× warm. Rerun 048 DAG savings and isolate service startup, remaining host/LLVM, selection and quality. E-ce6c45a8 lexer/Unicode inner loops 25.72×/5.03× slower require separate qualification even if process launch masks them. Configuration comparisons only on any new boundary lacking exact flat parity.

For tiny use RUSTC_GPU_PROGRAM=tiny RUSTC_GPU_SOURCE_RLIB=bench_input RUSTC_GPU_SOURCE_CONSTANT=bench_input with GPU_SSA_MASK=31 or 0. Bench_input receipt is SRC5 metadata only, never ELF. Matched LLVM clears both raw selectors. Source-programs handles raw/interface FNV, independent symbol and unwind audit, duplicate private std names via contiguous text offsets. Do not mix GPU_HIR into executable requests.

For args-cli see candidates/source-args/check_args.py. Cargo package and binary file args-cli, rustc selector args_cli. Combine SRC5 bench_input with GPU7 indexed pico_args and args_cli at mask 31. Use RUSTC_GPU_WHOLE=pico_args RUSTC_GPU_WIDE=pico_args RUSTC_GPU_INSTANCES=1 RUSTC_GPU_UNWIND=pico_args RUSTC_GPU_PROGRAM=args_cli plus both bench_input source selectors. Preserve all but the source selectors in matched LLVM. In the clean graph the two independent library requests can arrive in either order. Match by fingerprints and reconcile physical rows, counters, archive objects, final bodies and executable with captures. See Ownership(anchor=...) for library offset, default main for program and diagnostic single-body CPU substitution.

TASK-055.02 on GX10. Use candidates/source-itertools/check_itertools.py environment for whole generic: RUSTC_GPU_WHOLE=itertools, RUSTC_GPU_WIDE=itertools, RUSTC_GPU_UNWIND=itertools, RUSTC_GPU_INSTANCES=1, RUSTC_GPU_PROGRAM=generic, shared service backend and mask 31. Bench_input and either remained stock CPU controls in this package-only protocol. For a combined graph disambiguate by actual unit and declaration policy. Monitor native quality before selecting generic as a default. Whole itertools plus caller compiled correctly, but warm runtime regressed 10.67× [8.99,17.85], .text 402868 vs 238712. Cold Cargo 0.898× warm 1.090× with equivalent shared CPU schedule indistinguishable. Host type checking and optimized MIR dominate. See H-4e62ffd0 E-b42af5ae.

Current user priority is execution efficiency through the original rustc source code, startup/CPU/GPU attribution and native paths. No interpreter or Wasm execution. Segregate the warm SRC1 restricted compiler result E-5b056ec5 from all Cargo timings. In addition to the pre-agreed full gate, profile and rank native rustc source stages and named queries (including frontend, type check, borrow check, MIR construction, optimization, metadata, native backend, host pack/submit and linker) with actual stage times and candidate critical path ceilings. Include the most expensive real crate in each graph. Identify actionable compiler paths in the fork and potential parallel work within and across crates. Distinguish real overlap from ready units. Use time-union accounting and fresh GX10 profiles, retain explicit hypothesis predictions and negative evidence. Supply original-rustc source pointers for highest-priority work. No changes to the measured compiler in this task.

GX10 nix-shell just worker batch flat whole-worker source-flat-worker, just source-confirmation profiles developer and just source-confirmation profiles release all exited 0. No compiler edits. One preregistered H-a17fe940 policy, ten balanced pairs after excluded warmup, eight cores/jobs. E-abdab29a dev controls, E-4c22c8d9 ownership, deliberate mutations, edits, raw traces and ordinary revalidation, E-66008582 full release gates. E-c230042b profile overlap and selection corrections supersede two historical selected fields in E-ac68dfc2. Rebuilt 198 ordinary controls against all recorded program executable digests after adding ordinary symbol checks. Archive observations apply to rebuilds only. See 057 and 058 handoffs.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Verified the native resident policy on all five packages in 484 clean release and 440 dev workflow observations including warmups. Stock/contender cold 0.655× [0.650,0.664], warm 1.078× [1.072,1.091]. Both fail the 2× and 1.05 gates. Generic execution 17× slower persistent. Selected release remains experimental and selected dev explicitly rejects. No matched flat CPU comparison established GPU-specific acceleration. See H-a17fe940 and candidates/source-confirmation.
<!-- SECTION:FINAL_SUMMARY:END -->
