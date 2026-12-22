---
id: TASK-095
title: Compile the entire first_token graph on GPU from one typed lexer image
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T01:50:00Z'
updated_date: '2026-12-22T02:06:00Z'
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
- [x] #1 Apply the larger graph protocol in TESTING.md with the full execution and refusal probes. Resolve all 27 callable bodies and the constant or reconcile stock differences. Include a sentinel mutation that affects ordinary and pattern use. Require correct diagnostics and no host MIR or local helper code.
- [x] #2 Show the GX10 trace from typed input to native member, CPU-equivalent controls, stock execution and artifact quality. Preserve the whole library result and explicit import attribution.
- [x] #3 Check NUL to slash sentinel edit from TESTING.md in both lookahead and patterns. Inject the invalid loan in a reachable body. Verify stock uses the identical dependency.
- [x] #4 Corrupt one EOF_CHAR pattern and the ordinary nth_char value independently. Require detection, including Slash to LineComment on slash and termination on //abc under the sentinel edit.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-28544115. Compile the 27 functions and EOF_CHAR directly from real QIN5, matching 71 stock token cases and independent controls. Account for both unicode-xid predicates at the native link and every reachable local callee. Pilot GX10 probe95-qi8_ahrn checks stock Slash 1 to LineComment 1 and E0499 at bytes 1957..1963. Keep the lexer-native reference schedule independent of TASK-094.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
H-28544115 E-5e2c1d66 controls, E-cc73bdc2 serial layout, E-c2610f60 verified execution and E-dca21e6b confirms four distinct immediate operands. All 27 functions, constant, 1,019 expressions in reached owners. Six trap probes, 71 field comparisons per version, changed slash and two independent sentinel use mutations. E0499 bytes 1957..1963. Parallel placement 1693 to 882 µs original, CPU 581, host projection 58 ms, worker 293 ms. Private ABI, no local host helpers. Stock unicode-xid called via two external relocations. Program 18.38 vs stock 1.18 ms. Full library rejects nested owner 23. Three sanitizer checks passed. No 2× or 1.05 win.
<!-- SECTION:FINAL_SUMMARY:END -->
