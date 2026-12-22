---
id: TASK-124
title: >-
  Compile the frozen compiler executable and lexer in the same native Cargo
  build
status: To Do
assignee: []
created_date: '2026-12-22T06:26:00Z'
updated_date: '2026-12-22T06:28:00Z'
labels:
  - research
  - wave12
  - native
  - executable
dependencies:
  - TASK-121
priority: high
ordinal: 127000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/compiler-program. Carry the consumer of the real rustc_lexer archive through the native whole-program compiler. Start with GPU7 indexed monomorphic MIR from the paired fork, including all closures, allocator, drop and unwind work. Use native resolved and typed workers for the dependency. Integrate with the same driver and context where possible. Keep the CPU consumer and original stock archive as independent controls. No generated replacement main or prebuilt local code. This later boundary for the consuming binary does not meet the earlier analysis gates. Include an independent check of packet freshness and the full closure of executable mono items. Use only a single terminal transfer per selected unit.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Exercise the unchanged locked compiler workspace. Trace the consumer and lexer separately from accepted packet through GPU-native AArch64 emission, link and execution. Compare pristine outputs including Unicode and unwinding on a bad invocation. Prove the executed symbols and reject a missing or stale product. Record every remaining CPU phase, import and extra context.
- [ ] #2 Compare paired release builds on GX10 against pristine, disabled, the lexer-only service and the identical CPU schedules. Keep jobs, CGUs, panic and optimization fixed. Report time to the last link, transfers, startup, worker residency, actual concurrency, generated program runtime and remaining gap to 2x and 1.05. Preserve failures if the binary is refused.
- [ ] #3 Add the pinned program metadata session and absolute pristine sysroot check for imported LPB1 archives. Test the wrong pin, default fork isolation, selector with LLVM and pristine archive control separately. Require failed delivery when only the consumer reply is missing or stale. Force a diagnostic panic after acquiring the input and observe cleanup independently of exit status.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Include per-CGU substituted mono keys, shims and drop glue, imports, exports, relocations and unwind/personality entries tied to linked objects. Fail closed on duplicate definitions, unresolved layouts and selected LLVM fallback. Traps cover only executed paths.
<!-- SECTION:NOTES:END -->
