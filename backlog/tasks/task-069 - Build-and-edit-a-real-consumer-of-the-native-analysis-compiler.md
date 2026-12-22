---
id: TASK-069
title: Build and edit a real consumer of the native analysis compiler
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-21T20:54:00Z'
updated_date: '2026-12-22T09:25:00Z'
labels:
  - wave5
  - research
  - journey
  - cargo
dependencies:
  - TASK-067
  - TASK-068
priority: high
ordinal: 72000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/analysis-journey. Follow the documented Nix and Just setup in a clean checkout. Exercise both entry points on a normal Cargo library and downstream binary using the pinned lexer pair. Keep the unsupported paths visible.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Build from fresh targets, run the stock client and frozen executable, make one API edit and rebuild. Verify ownership, changed outputs, fresh no-op and compiler identity.
- [x] #2 Trace one broken delivery with a swapped response or hidden CPU query. Require rejection and recovery. Report both policies and select the next one by matched correctness, time including packing and code quality. Record infeasibility if neither qualifies.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Measure the actual Cargo boundary with pristine dependencies and no fallbacks. Attempt both handoffs on clean and edited inputs. Verify stock import on the control, diagnostic failures on the candidates, physical delivery, tripwire rejection and subsequent recovery.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
If neither approach improves elapsed time, keep correct designs available for explicitly labeled coverage research. A timing miss prevents promotion as a performance winner. A correctness miss must be repaired first.

For the edit use a disposable path copy of rustc_lexer with the pinned initial bytes. Edit its public API and adjust its caller. Check dirty physical receipts and a fresh no-op. The default public bench_input edit misses this selected library. Keep this proof outside the frozen comparison. If both designs fail correctness, stop expansion and revisit the architecture before the conditional coverage work.

Resolved candidate E-87080ff9 currently refuses the real lexer after partial analysis. Exercise this refusal against the real stock consumer, public edit and recovery. No valid rlib yet. Do not treat successful reduction objects as a full library.

H-b41ed67c and F-f320f34d preregistered. Use stock, disabled and both candidates on pristine source path copy and API edit. Keep failed imports and missing metadata explicit.

E-cec501d7 stock caller E0514 even on disabled fork, using a disposable frozen path copy. See D-2685639e/run.sh for working fresh Cargo edit, no-op, host-analysis GPU6/7 receipts and stock import control. The query boundary must use the existing explicit RUSTC_GPU_SOURCE_ABI plus stock --sysroot protocol for actual stock dependencies. Test a mismatched sysroot.

Both candidates measured and unsupported at whole-lexer scope. E-87080ff9 and E-bbcbe053. E-28bd659a validates the explicit pinned query session using stock unicode_xid. Run the stated failure and recovery journey now before expansion.

E-0dbf5144 H-b41ed67c falsified on 66c55a2a7. True Cargo attempts and edit each stopped with no library. Stock and disabled graph outputs and invalidation passed, pristine import of disabled correctly refused. Restoring the sysroot and query policy after injected faults reproduced the normal refusal. No pre-MIR winner, AC1 still open for successful native output. E-d61477b9 only 114/2190 expressions under accepted roots.

TASK-084 provides a separate reduced success control for the delivery boundary. It cannot replace this full lexer journey.

E-8a5980c4 and E-e0c7fb3a recheck, A-5ae5287e still falsified. Driver, metadata layout and early HIR coverage barriers remain. The GPU7 86-definition archive runs under the fork client but pristine rejects E0514. Canonical lexer-only pack median 5.987 ms leaves 4.134 ms across the entire graph even in the optimistic E-6b46fdf7 replay, so also address startup and host work.

E-70bbf7f3 proves real edits and stock linking with the reduced first_token interface. The unchanged compiler benchmark needs tokenize, including its opaque iterator and closure. E-730ca6e9 stock imports at the concrete MIR entry provide a later control only. Keep AC1 open.

E-837e1995 unchanged compiler package now executes GPU-generated tokenize under the typed path with a host adapter and restricted metadata. Does not satisfy full-library dual path. Six fresh schedule replays E-6e791c70 show 1.87x even with the whole lexer compile free.

E-098b6365: the real Cargo workflow handles the tested tokenizer API from resolved Rust with changes and repair. Host adapter remains required and this does not meet full original metadata, API and language obligations.

E-fe68533e, E-511213e7, E-64bfd706. Both full-library Cargo entries pass in fresh targets including pristine caller, edit, visibility failure E0603, repair, fresh no-op, compiler pin, crossed reply, host typeck refusal and recovery. Cold release 0.430x/0.428x resolved/typed GPU. Warm service 1.509x/1.493x vs matched CPU 1.574x/1.507x. No GPU placement win. Neither meets the program-time gate. Leave AC1 pending the clean-checkout replay after upstream parity on TASK-067 and TASK-068. No TASK-073 admission.

Independent clean GX10 clone 2a7a8705bc, E-752b458f. Both upstream entry policies reached real stock callers, visibility error E0603, recovery, edited clean reference and no-op through the restricted launcher. No full coverage credit. E-0a5c1a13 shows four CPU forwarding bodies and 31 original bodies absent from the archive, E-ba4b4836 still lacks complete place and loan mapping. TASK-073 admission remains closed.

E-99809429 real clean replay of original exports passes AC1 in both policies after Le fix and isolated leaf base. E-2b7b7ca3 reconciles 174 attempts. Neither policy qualifies for default. Keep status pending TASK-067 original instance parity and TASK-115 full inventory.
<!-- SECTION:NOTES:END -->
