---
id: TASK-095
title: Compile the entire first_token graph on GPU from one typed lexer image
status: To Do
assignee: []
created_date: '2026-12-22T01:50:00Z'
updated_date: '2026-12-22T01:52:00Z'
labels:
  - research
  - wave8
  - native
  - backend
  - analysis
dependencies:
  - TASK-092
priority: high
ordinal: 98000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/lexer-token port the Cursor and Token family, aggregate and enum payloads, projected references, CTFE for EOF_CHAR, branch and range patterns, iterator intrinsics and unicode-xid calls together. Use lexer-native as the stable foundation. Take the complete unmodified typed unit. Include all local code in one submission. Use the parallel schedule only if verified independently.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Apply the larger graph protocol in TESTING.md with the full execution and refusal probes. Resolve all 27 callable bodies and the constant or reconcile stock differences. Include a sentinel mutation that affects ordinary and pattern use. Require correct diagnostics and no host MIR or local helper code.
- [ ] #2 Show the GX10 trace from typed input to native member, CPU-equivalent controls, stock execution and artifact quality. Preserve the whole library result and explicit import attribution.
- [ ] #3 Check NUL to slash sentinel edit from TESTING.md in both lookahead and patterns. Inject the invalid loan in a reachable body. Verify stock uses the identical dependency.
- [ ] #4 Corrupt one EOF_CHAR pattern and the ordinary nth_char value independently. Require detection, including Slash to LineComment on slash and termination on //abc under the sentinel edit.
<!-- AC:END -->
