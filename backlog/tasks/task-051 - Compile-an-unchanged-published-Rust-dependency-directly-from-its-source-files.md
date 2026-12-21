---
id: TASK-051
title: Compile an unchanged published Rust dependency directly from its source files
status: To Do
assignee: []
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T10:43:00Z'
labels:
  - wave4
  - whole-crate
  - compiler
  - dependency
dependencies:
  - TASK-050
priority: high
ordinal: 52000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/source-unicode for the complete pinned unicode-xid 0.2.6. Extend the GPU frontend through module resolution, the UnicodeXID trait implementation, character literals, statics, slices, binary search and closure instantiation. Supply pinned dependency declarations and reusable unspecialized library sources or templates with provenance. Include all preparation and initialization costs.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compile all unchanged registry source files under the frozen features and profile. Compare device objects, statics, relocations and reachable generics with a matched CPU materialization. Demonstrate both GPU entry points execute in an unmodified Rust client on every scalar.
- [ ] #2 Prove the source compiler never imports a host-selected body or a CPU-specialized search routine. Mutate a predicate and a table index in separate safe controls. Reject stale library inputs, report all CPU stages and retain GX10 evidence in Hyp.
- [ ] #3 Frame a bounded file bundle and unspecialized library inputs. Resolve modules and active cfg on the GPU. Verify device-derived dep-info, public UNICODE_VERSION and both inline trait calls. In separate disposable path copies change tables.rs alone, then the library template at the same path. Require redispatch, changed input identity, stale reply rejection and parity with clean builds.
<!-- AC:END -->
