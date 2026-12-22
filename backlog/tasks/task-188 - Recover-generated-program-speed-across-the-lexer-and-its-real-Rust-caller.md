---
id: TASK-188
title: Recover generated program speed across the lexer and its real Rust caller
status: In Progress
assignee: []
created_date: '2026-12-22T15:57:00Z'
updated_date: '2026-12-22T23:01:00Z'
labels:
  - research
  - wave21
  - native
  - codegen
  - quality
dependencies:
  - TASK-183
priority: high
ordinal: 191000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-runtime. Profile the actual scaled caller from E-4c7817c5. Port a connected optimization and code generation pipeline across the module and caller, including iterator specialization, control flow, memory and call ABI. Keep host and device algorithms matched.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Locate the dominant runtime cost using original caller workloads and inspect the generated code. Preserve stock results, panic and drop behavior, allocations and ABI across unseen inputs. Report executable and text size, compile cost and runtime on the same core against release rustc and the previous candidate. Check changed output. Report both scaled runtime and process time.
- [ ] #2 Require the PRD upper 95 percent bound on runtime regression to be at most 5 percent under the PRD protocol before recommending the candidate. Keep correctness, throughput and runtime verdicts distinct. Report any remaining gap and first mismatching IR or instruction pattern.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
After E-84ab5ddc compare the new unmodified four-crate benchmark output with prior projected GPU and pristine stock from E-4c7817c5. Keep the private runtime and the Cargo runtime verdicts distinct.

H-a43cc763 falsified by E-fa8e51ed on GX10. The four token dispatch owners account for 1,854 of 5,270 PC samples in the direct executable. Scaled program took 3.595× stock time [3.570, 3.607]. Separate CPU program runtime from build latency. Investigate aggregate stack traffic across all 74 bodies, including cursor helpers.

Correction to prior note. E-fa8e51ed timing is superseded due to timed wait polling. E-1cbead12 H-8cf4fe1f 5a8c8a89 just lexer-runtime on GX10. Blocking wait scaled ms stock 0.599, prior 4.823, direct 4.909 and register variant 3.044. Paired improvement 38%, stock ratio 5.069 [5.023,5.140]. Lexer code 57096 to 50756 B. 64 stock tests plus QEMU. No PRD recommendation. Private ABI, syscall caller and no drop, panic or allocation parity. CPU 0.952/1.166 ms vs GPU 1.396/3.896 ms for one/eight warm builds. Remaining gap includes aggregate traffic and calls.
<!-- SECTION:NOTES:END -->
