---
id: TASK-188
title: Recover generated program speed across the lexer and its real Rust caller
status: To Do
assignee: []
created_date: '2026-12-22T15:57:00Z'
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
- [ ] #1 Locate the dominant runtime cost using original caller workloads and inspect the generated code. Preserve stock results, panic and drop behavior, allocations and ABI across unseen inputs. Report executable and text size, compile cost and runtime on the same core against release rustc and the previous candidate.
- [ ] #2 Require at most 5 percent runtime regression under the PRD protocol before recommending the candidate. Keep correctness, throughput and runtime verdicts distinct. Report any remaining gap and first mismatching IR or instruction pattern.
<!-- AC:END -->
