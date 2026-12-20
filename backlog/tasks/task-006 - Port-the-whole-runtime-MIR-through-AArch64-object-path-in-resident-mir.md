---
id: TASK-006
title: Port the whole runtime MIR through AArch64 object path in resident-mir
status: To Do
assignee: []
created_date: '2026-12-20T18:20:00Z'
updated_date: '2026-12-20T18:57:00Z'
labels:
  - port
  - resident-mir
dependencies:
  - TASK-004
references:
  - PRD.md
priority: high
ordinal: 6000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Implement one coherent compiler change in candidates/resident-mir/rust. Internal interfaces can change together. Deliver the entire path for a declared Rust subset before optimizing individual passes.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Drive compilation from the fork. Transfer indexed runtime MIR and facts, perform middle-end transforms, specialization and lowering, select instructions, compute liveness, allocate registers and emit relocatable AArch64 objects on GPU.
- [ ] #2 Link and run a Rust program with calls, control flow and generics on GX10. Trace residency, CPU services and allocations. Fail visibly on unsupported input. No silent LLVM codegen.
- [ ] #3 Expose one opt-in invocation, retain normal rustc as the oracle and make the revision reconstructible on both hosts.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-004. See candidates/resident-mir/README.md. RUSTC_GPU_BACKEND points at a worker receiving indexed runtime MIR via stdin and returning ELF bytes via stdout. Hook rustc_driver_impl after full_analysis before metadata, reject stolen MIR, no stock mono collection. Device owns instance discovery through CALL26 relocation and ELF output. Fixture and ABI must agree with TASK-005. GX10 CUDA requires consistent system compiler and linker per E-025f0631. Hyp P-8524ba3b tests no intermediate callbacks.

Forward-carried from TASK-005. GX10 just oracle --worker /absolute/path/to/worker tests tools/oracle/kernel.rs. Support u64 comparisons x < 10 and n > 0, arithmetic including n -= 1, bool branches and monomorphized choose. Keep step and choose substrings in helper names. The driver requires worker stdout to match the final object bytes, CALL26 from gpu_entry to step and step to choose, and exit 1 plus a GPU unsupported diagnostic without output for each of aggregate, memory, drop and panic=unwind. Run the existing CPU mode first and retain an independent Nsight trace.

Forward-carried from TASK-005 review. The harness also compiles a variant of the pilot replacing x + 3 with x + 7, so the two objects must come from distinct worker dispatches. Use local FUNC symbols for helpers and CALL26 against those symbols with zero addends.
<!-- SECTION:NOTES:END -->
