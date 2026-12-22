---
id: TASK-171
title: Compile the original lexer source into the resident device analysis pipeline
status: In Progress
assignee: []
created_date: '2026-12-22T12:32:00Z'
updated_date: '2026-12-22T15:16:00Z'
labels:
  - research
  - wave19
  - native
  - source
  - lexer
dependencies:
  - TASK-167
priority: high
ordinal: 174000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-source. Remove the host-generated per-source query packet from the measured original lexer build. Follow the pinned lib.rs, cursor.rs, unescape.rs, module structure, scopes, patterns, lifetimes, closure capture and derives through the device pipeline. Feed stock answers only to a comparison tool. Keep an explicit rejection frontier.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Require a source-only upload plus identified toolchain and dependency facts. Trace all 74 owners and original definitions by path and span. Include edits changing identities and control flow, derive obligations, bad loans and wrong imports. Compare diagnostics and compiled stock callers against the reference. Quantify remaining gaps under TASK-067, TASK-115 and TASK-149.
- [ ] #2 Measure host and GPU costs through the terminal response and any remaining metadata work. No invented declarations, fixture-specific answers or hidden host queries. Preserve negative results and unimplemented scope.
- [x] #3 Separate raw admission from host publication. Inventory each host fact and prohibit per-source syntax, resolution or typing inputs even in warm services. Keep TASK-067, TASK-115 and TASK-149 open until their own gates pass. If rejected record first failure, accepted and blocked owner counts and a reproducer.
- [x] #4 Allowlist source-independent toolchain facts and identified dependency facts. Disable host queries and remove precomputed packets. A novel edit must change device output. The 74-owner inventory applies only to original source. Compare edited inventories to their independent stock equivalents.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-16a2ee2e F-0db347d8. Starting from a byte-only source request on GX10. Use a separate stock compiler inventory to check owners, spans and edits. The existing QIN4 projection is a comparison path only. No credit for native generation from indexing alone.

E-78e7a5e1 falsifies H-16a2ee2e for this candidate. Reproduce in a pinned GX10 tree with just lexer-source. Only three fixed-order raw files, offsets, release cfg and built-in syntax/derive rules. No dependency or query packets. One upload 28152 B and one reply 23664 B. Stock comparison only after workers exit. 4847 tokens and 74/74 original owners matched by path and span, valid edits match stock incl new closure (76) and derive edit (73). CPU and GPU agree bytewise on all 10 inputs. Diagnostic positions agree on E0499/E0502/E0433. Missing Clone reported 16 bytes earlier than E0277.
First missing input is the expanded resolved expression tree for inference. Raw typed 0, blocked 74, no GPU metadata, executable or caller. TASK-067, TASK-115 and TASK-149 unchanged, all 35 optimized MIR bodies and 66 attribute values unavailable from raw path. Original projection remains required. Keep AC1/2 open through actual compilation and publication.
Three groups after warmup. Terminal warm service us CUDA 2208.781 vs parallel CUDA 382.719, indexed one-core CPU 275.536. Implementation numbering 1348 to 16.6 us. Remaining delimiter and lookup kernels 136 and 80 us. Source read and CUDA startup (~192ms) separate. Python renders names and compares stock after timing. This is a source inventory experiment only.

TASK-178 E-cb605b18 extends raw source beyond inventory. The source worker now types and emits 11 original scalar bodies on GX10. First missing expansion is TokenKind Clone. 63 original bodies remain blocked and stock still supplies the test adapter and UnicodeXID implementation. Keep the full pipeline gates open.
<!-- SECTION:NOTES:END -->
