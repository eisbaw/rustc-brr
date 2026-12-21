---
id: TASK-029
title: Stress parallel compiler boundaries and replay the documented workflow
status: Done
assignee:
  - '@harden'
created_date: '2026-12-20T21:54:00Z'
updated_date: '2026-12-21T00:23:00Z'
labels:
  - wave2
  - hardening
  - verification
dependencies:
  - TASK-028
  - TASK-036
  - TASK-037
priority: high
ordinal: 29000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Consolidate hardening of the wave after the parallel designs stabilize. Review switch combinations and data ownership. Reproduce the normal GX10 developer path with the final fork and candidate commands.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Pass adversarial sizes, deterministic repeated schedules, malformed and stale inputs, seeded differential builds and intentional mutation checks. Run Compute Sanitizer on the new CUDA paths. Fix confirmed defects and retain reproducers.
- [x] #2 Validate documented examples, the clean fork restoration and identity gates, run local and remote regression checks and sync the final sources. Report verified scope and residual limitations in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Exercise GPU1/2/3 using the final matched release pair. Reproduce ignored compiler options and malformed wire cases, fix verified defects, run seeded linked differentials and adversarial replays plus Compute Sanitizer. Verify fresh restoration and documented regression commands and record scope in Hyp.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
If hardening changes compiler behavior, repeat affected confirmation trials and supersede stale results.

TASK-027 reviewers identified a possible late-flush race. Ensure unit-streams/queue_probe.py and measurement harness read service logs after shutdown or definite flush for the last response, so a delayed post-send write cannot cause a false incomplete-burst failure. Add regression coverage if confirmed. Preserve trace correlation and single-request-only IR fact snapshots.

Read-only reviewer findings to confirm before fixing, with mutation tests:
- Fix docs resident-mir README to restore in local clone (GX10 rsync root has no .git). GX10 just build before dev oracle, coverage and cargo-gpu. Replay sanitizer preserving identity.json schedule markers incl warp+lanes on mixed 63/64/65 and loop/spill requests. Check dom.cu with runs/dom and runs/mir-graphs-qsod3u66/{checks,real}.
- queue_probe.py should verify batch.manifest before capture. Keep native identities for flat-worker and event probes too. Ensure identities include actual build recipes (Justfile flags or factor into tracked build script). Reject stale binary even if inputs repinned. Verify drift mutation.
- Construct a legal overcapacity GPU5 response alongside good requests, e.g. 4096 roots with distinct 1023-byte names if feasible, verify device error, zero output, correct partner and slot reuse in stream and batch. Confirm malformed GPU5 root with uninitialized Return and partial branch definition can't emit undefined value. Validate definite initialization when applicable.
- Driver: explicitly reject unsupported force frame pointers/unwind table flags when requested, check disassembly/readelf and false positives. Confirm stale same-symbol response from distinct captured request. Use a request-bound response check from worker before installing if confirmed; preserve raw worker ELF APIs for independent comparisons, no silent fallback. Retest affected trials per results. This project assumes trusted local worker executables.
- Add a formal Hyp falsification criterion for H-bc35a064 recording the EXISTING preregistered P-24062ad4 threshold and identify it as a post-run transcription. Do not revise predictions after seeing data.

User asked if we actually utilize the GPU. E-2038e744 on GX10 natural traces showed compiler kernels occupied 0.00631% of classify Cargo wall, 39 single-block grids and one three-block grid across all three graphs. During hardening add reproducible CUPTI kernel union per same traced build wall, per-grid launch dimensions and job counts to the stream report. Verify against existing trace including concurrent intervals; do not present this as measured SM occupancy. Incorporate into TESTING guidance for next wave.

Latest user instruction reprioritizes complete resident GPU stages. Focus hardening on the new whole-crate path and its reproducible compiler, device safety, ABI, stale response, inventory completeness, one submission, no host intermediates and actual emission. Do not spend more time on old per-query or per-leaf experiments. Earlier read-only speculative checks unique to retired experiments are deferred. Keep prior narrow benchmark explicitly pinned as historical. No repeat timing of retired candidates.

Whole-port hardening after TASK-036. Architect confirms d9f6b9c3f emitter supports only u128 Shl yet malformed Shr with aux=128 passes image.hpp. Require rejection of unsupported wide combinations, 128-bit arg/result, incompatible call signatures and unsupported instrumentation flags (profile generate/sanitizer). Test nonzero upper limb shifted 0,1,63,64,65,127,128,255 with wrapping, narrow u8/u16/bool calls across backedges, exact LLVM output. Recheck against current fork. Reuse Compute Sanitizer on final whole + resident optimizer code, fixtures and adversarial inputs. Device-residency and ABI are the focus.

TASK-037 parent review. Confirm that validate_memory rejects every operand over 64 bytes, particularly tag 9 (unbounded aggregate destination let large offsets enter LDUR/STUR encoding). Mutate a captured wire image. The rustc encoder size() already caps at 64. Recheck earlier note about GPU1/2 Shr since current validator looks to reject it with s.aux == 128. Test bool arguments explicitly. For TASK-037 verify the three no_std adler2 exports plus internal function, state fixtures and paired constant, abort and bad-image cases. Exercise activation controls with new RUSTC_GPU_MEMORY.

Forward-carried from TASK-037. Fresh-cache source prep via cargo info adler2@2.0.1 --registry crates-io is verified. For each of adler2 and state use runs/whole-memory-u8g5h5gf/NAME/record/request and compare with reply. Compute Sanitizer writes its banner to stdout, so use --log-file as documented. A packed constant tuple argument must be sliced by ABI component byte offset, including padding. Regressions should verify (7,42) -> 49. Body::caller_location_span and span_as_caller_location need a stable span-to-alloc map because reevaluating yields fresh allocation IDs.

Fork 52ff6e01b. GX10 seeded final whole-gate-iqmsot8w and whole-memory-botb_aj5 exited 0. E-1f3cf020 and D-77ae79e4 record raw results, scope and earlier full regression, 46 malformed images rejected and 12288 vectors checked. Nine Compute Sanitizer replays matched. Prior stale worker and invalid flags rejected. Restored clean shallow fork with just setup. F-5937b4d7 transcribes P-24062ad4 post-run. Latest hardening focused on complete GPU1/2/3 stages. Deferred narrow paths per superseding scope, wide SwitchInt and custom targets remain unsupported. Parent and nested reviews GO per orchestrator.
<!-- SECTION:NOTES:END -->
