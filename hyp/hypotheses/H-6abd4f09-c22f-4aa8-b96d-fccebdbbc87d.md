---
id: H-6abd4f09-c22f-4aa8-b96d-fccebdbbc87d
title: The entire typed lexer can run through a single guarded native module with live unwinding
tags: []
archived: false
created_at: 2026-12-22T04:19:23.200138130+00:00
updated_at: 2026-12-22T04:19:23.200149525+00:00
kind: hypothesis
scope: TASK-112 GX10 trusted typed lexer 0.1.0, private ABI for native symbols, independent stock loan and MIR diagnostics
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
All 74 bodies in one resident region can cover the module including callback adapters, direct loan checks, generated trait methods and transparent unwinding. Check linked client behavior and stock solved loan ranges. Report differences in MIR temporaries and unresolved region obligations separately.