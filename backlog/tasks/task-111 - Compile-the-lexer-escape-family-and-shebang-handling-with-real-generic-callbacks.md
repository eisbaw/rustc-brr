---
id: TASK-111
title: >-
  Compile the lexer escape family and shebang handling with real generic
  callbacks
status: To Do
assignee: []
created_date: '2026-12-22T03:40:00Z'
updated_date: '2026-12-22T03:43:00Z'
labels:
  - research
  - wave10
  - native
  - closures
  - generics
dependencies:
  - TASK-108
priority: high
ordinal: 114000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Build candidates/lexer-callbacks from the actual typed crate. Use the existing escape control but integrate all 23 outstanding handwritten and closure bodies with live callback state and explicit external obligations. Preserve the true source range and encoding rules.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Check all 17 remaining handwritten roots including nested closures against the typed inventory and stock MIR. Exercise each public API, raw and byte cases and shebang handling, original and changed callbacks, an invalid borrow and an omitted dependency per TESTING.md.
- [ ] #2 On GX10 execute native output against pristine Rust with two independent callback types. Measure a single device-resident region and equivalent CPU algorithm. Separate private callback trampolines, externally provided functions and generic export requirements.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Prove device callback execution here. Downstream specialization from exported MIR belongs to TASK-115.
<!-- SECTION:NOTES:END -->
