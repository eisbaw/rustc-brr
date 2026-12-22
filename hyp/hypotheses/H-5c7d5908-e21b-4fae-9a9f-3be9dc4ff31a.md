---
id: H-5c7d5908-e21b-4fae-9a9f-3be9dc4ff31a
title: Core call specialization on the device reduces surplus downstream instances
tags: []
archived: false
created_at: 2026-12-22T15:21:22.560011850+00:00
updated_at: 2026-12-22T15:21:22.560018582+00:00
kind: hypothesis
scope: TASK-180 GX10 original and edited rustc_lexer, typed and resolved, two downstream callers
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Before export, replace proven core calls with equivalent scalar MIR operations. Compared with direct unwind and unchanged parameter usage, expect fewer excess instance occurrences summed over the two clients for each input, without new missing keys, changed attributes or lost CPU/GPU equivalence.