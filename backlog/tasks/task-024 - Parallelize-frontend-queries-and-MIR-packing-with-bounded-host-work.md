---
id: TASK-024
title: Parallelize frontend queries and MIR packing with bounded host work
status: To Do
assignee: []
created_date: '2026-12-20T21:53:00Z'
updated_date: '2026-12-20T22:12:00Z'
labels:
  - wave2
  - frontend
  - mir
dependencies:
  - TASK-023
priority: high
ordinal: 24000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Own candidates/parallel-prep. Implement an opt-in compiler change to reduce measured frontend or preparation time, including deterministic parallel or pipelined MIR packing and a bounded frontend job policy. Compare against identical serial processing and stock rustc.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Demonstrate the change inside rustc on GX10. Measure work and span, packed bytes, stage breakdown, compiler and Cargo wall on real and large inputs. Guard tiny inputs against launch overhead.
- [ ] #2 Verify serial equivalence, deterministic diagnostics, ABI, clean and edited Cargo results, multiple job counts and bounded memory. Record a matched prediction and measurements in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use rustc's own bounded parallel iterators such as par_map, deterministic relocation of per-body offsets and first error in stable source order. Own fork bundle and gitlink together.

Fresh E-6ad3227e shows early work 61% generic and 47% derive-json. Implement a real optionally reordered frontend schedule on large dependency crates in addition to deterministic MIR pack. Architectural suggestion: add cost-ranked work claiming for the first type-check body pass in rustc_hir_analysis/src/lib.rs:164 and MIR_checking in rustc_interface/src/passes.rs:1199 using rustc_middle/src/hir/map.rs:381. Rank by opt_hir_owner_nodes(id).map_or(1, |o| o.nodes.len()) descending, stable ties. Avoid sorting heavy tasks into contiguous groups. Use jobserver-bound parallel primitives. Preserve exact visitation, diagnostics, coroutine pass and definition freeze. Measure per-pass spans, overhead and full Cargo walls against equal thread count and serial modes. If evidence suggests a better schedule document the choice.

Schedule workers within a total eight-job budget. This dev-channel bootstrap sets CFG_DEFAULT_FRONTEND_JOBS=2. --jobs-frontend=1 disables synchronization, =sync keeps synchronization on one thread. Use a predeclared 1-thread tiny / 4–8 large policy from inventory022-v3 (itertools, serde_core, etc.) before rustc_interface/src/interface.rs:383 initializes locks. Compare fixed counts and same policy with ranking disabled. Reject jobserver warnings. Record how to select the policy without changing the frozen Cargo command for TASK-028.
<!-- SECTION:NOTES:END -->
