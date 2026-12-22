---
id: H-dd3afb42-47ab-433d-9a15-87d1aaac5e9e
title: Parallel token indexing and table rows halve full-bundle native compilation on GB10
tags: []
archived: false
created_at: 2026-12-22T12:36:29.553875071+00:00
updated_at: 2026-12-22T12:36:29.553879259+00:00
kind: hypothesis
scope: TASK-169 GX10 original 1484-range unicode-xid 0.2.6 registry sources, complete SRC4 request to native ELF. Original GPU against indexed GPU. Compare both CPU schedules separately.
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Build a dense device token index and an ordered square-bracket index. Validate and emit table elements concurrently without changing the source, static table bytes or CPU boundary. Compare unprofiled warm resident request time, including scratch and terminal publication. Screen fresh Cargo latency independently.