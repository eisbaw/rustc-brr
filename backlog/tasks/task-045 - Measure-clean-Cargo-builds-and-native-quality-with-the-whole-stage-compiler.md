---
id: TASK-045
title: Measure clean Cargo builds and native quality with the whole-stage compiler
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T09:44:00Z'
labels:
  - wave3
  - whole-crate
  - journey
  - profiling
dependencies:
  - TASK-043
priority: high
ordinal: 45000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/whole-confirmation and freeze the supported policy before sampling. The earlier TASK-028 timings at 4b0cdece6 exercised a single function. Establish new measurements on the frozen five-package suite with complete selected libraries. Keep the early HIR experiment separate wherever source or settings differ.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Verify every selected object and linked output. Include all packages, unselected CPU-only work, disabled-fork controls and workers. A deliberately broken dispatch must invalidate a sample. Report unsupported scenarios rather than changing inputs.
- [x] #2 Apply TESTING.md for at least ten balanced pairs, package and suite intervals, runtime quality, memory, sizes and edit checks. Separate cold and warm runs. Record raw evidence against preregistered predictions in Hyp even on failure.
- [x] #3 Require both TASK-042 dependencies in the timed compiler case. Keep CPU inline policy matched and include disabled fork, pristine and matched LLVM controls. If a flat typed reference is missing, forbid attributing the result solely to GPU execution. Include worker startup and shutdown even outside Cargo. Show the speedup contribution and modeled ceiling from selected units separately. Four CPU graphs at parity require 32× on the fifth to reach 2× overall. Retain every rejection.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Freeze cold 2-slot compiler GPU6+GPU7 and disabled-fork unselected graphs. Verify native and broken-dispatch controls. Run balanced release, persistent, incremental and runtime pairs on GX10. Replay selected-only schedule. Retain all samples in Hyp.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Pre-implementation QA guidance, recheck after TASK-043. Freeze default frontend, jobs=8 across modes. Four unselected graphs run the disabled fork as CPU-only contender (check no GPU dispatches). On compiler compare pristine, disabled, same-fork LLVM with identical materialization, MIR settings, panic, inlining, and cold whole server. Add warm re-pair pristine vs persistent for compiler only, explicitly reuse four CPU rows. No typed flat => configuration-level only. confirmation.orders(seed 520023), confirmation_report.fold/paired/suite support 1 excluded + 10 balanced rounds and 10k paired resamples per package, 132 cold and 22 warm release trials. baseline.trial for dev/noop/leaf/public edits (independent primes) on 4 supported graphs. Estimate total 10–13 minutes plus profiling. Capture selected dev unsupported via --message-format=json and separately verify TASK-042 release edits. Do not change profiles. Report failures.
Use control.preflight + verified_candidate and whole-backend/check.py identity pattern for whole client/server + --version/source digest. corpus.build_env/build_command, baseline.invoke and confirmation.native (11 checked launches after warmup, disclose startup noise E-18950f07, runtime candidate/stock upper CI ≤1.05, sizes, peak single-process RSS plus daemon/device/pinned). Replace historical hardcoded FORK, one-call/one-member, flat, PREP profile checks. Require 2 distinct nonce, crate, object hash receipts inside each measured compiler Cargo window (22 incl warmup for warm service), verify archives and linked executable, Greek input separately, no inline CPU bypass. Mutate missing second receipt and stale same-target switch. Time cold before spawn through successful wait/flush with nested Cargo; for warm report startup, teardown, service totals separately. Use separate pristine/matched profiles and report.schedule/replay FILTERED to selected rustc_lexer + unicode_xid PIDs, zero savings elsewhere, preserve dependencies and early metadata. Default report.schedule removes all crates and overstates selected ceiling. Report compiler ratio contribution to suite as fifth root.

Use whole-cargo/graph.py for compiler activation and archive byte verification. Three uninstrumented trials in E-55117ba4 are diagnostic only. Nsight plus -Zself-profile creates an extra target query ___ in some installations. Keep raw trace, check that only drop_compiler ran there before excluding.

Reuse candidates/whole-batch/resident.py Service(path,slots=2,mode='live',warm=False). With Service(...) as s: env=graph.env(target,'gpu',resident.CLIENT), env.update(s.env), trial=baseline.invoke(...). On exit use s.stats['elapsed_ns'], s.rows(), resident.verify(rows, stderr, receipts). No timing or imports before start included beyond actual process lifetime in cold. Use fresh target each time. Warm persistent collect slices by len(s.rows()). Include startup and teardown separately. Check fresh archives against captured direct references; do not interpose capture on timing. Logs from fresh Cargo units can be replayed. Require actual physical nonces.

Mandatory baseline.check_cargo_config(root) before timed runs. For warm service logs written after send, allow bounded flush validation or compare all warm rows after shutdown. Exclude all timing and archive inspection not part of the revision's build. Control and server startup/shutdown costs included as specified.

Preregistered H-d97d6a6b. Use two slots in live mode, one shared process for both complete libraries only on compiler. Explicitly charge all other packages to the disabled fork. Cold service includes startup and teardown. Persistent compiler pairs count Cargo, worker overhead reported separately.

GX10 just whole-confirmation exit 0 runs/whole-confirmation-upnrme0z, pre/post identities matched. E-e13a6bf3, D-116ff3b5 D-85bb4520 D-2009ecfc retain the 506 total rows incl warmups, release profiles, intervals, dispatch controls and identities. H-d97d6a6b falsified. Cold 0.920× [0.876,0.947], persistent 1.025× [0.977,1.052]. Four CPU-only programs exceed the runtime threshold. E-3030dbb9 records args-cli dev and startup regressions. Real stale, missing-dispatch, same-target switches and release edits passed. Selected dev/incremental rejected, no flat typed CPU comparison. No default recommendation.
<!-- SECTION:NOTES:END -->
