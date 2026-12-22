---
id: H-327fd3db-ea3e-4291-aef8-db1af1ea75d0
title: The unmodified unescape_char graph can run through typed CUDA lowering to a fresh native ELF object
tags: []
archived: false
created_at: 2026-12-22T01:33:48.807952933+00:00
updated_at: 2026-12-22T01:33:48.807958255+00:00
kind: hypothesis
scope: TASK-090 GX10 frozen lexer, QIN5 entry and private AArch64 call boundary, unescape_char and all nine reachable local bodies. Compare stock Rust consumer, one CPU thread and one GPU upload.
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Lower values, places and branches, check moves and loans, optimize and select instructions on the device. Execute both unedited and changed source with a private ABI. Include malformed escapes and offsets, traps, invalid loan and missing local body. Measure startup and projection separately. Preserve whole-module result.