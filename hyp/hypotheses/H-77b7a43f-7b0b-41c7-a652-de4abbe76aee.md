---
id: H-77b7a43f-7b0b-41c7-a652-de4abbe76aee
title: A single WASI rustc compiler per Cargo unit on GX10 can produce stock-compatible rlink, rmeta and executable native code without host source compilation
tags:
- rustc
- cargo
- cuda
archived: false
created_at: 2026-12-21T18:36:44.307847276+00:00
updated_at: 2026-12-21T18:59:01.023777181+00:00
kind: hypothesis
scope: ''
assumptions: ''
lifecycle: investigating
untestable_reason: ''
---
Diagnostic TASK-060 with embedded WASI rustc at 7fbfed3f1. Compare frozen release Cargo against pinned stock stage 1 on GX10. The source path excludes CPU parsing and codegen. CPU orchestration, VFS staging, source-free probes, packaging, native linking and prebuilt std are explicit host dependencies.