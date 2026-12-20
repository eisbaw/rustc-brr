---
id: D-d5daeabf-f4bb-4371-9f49-8d425c39bfb0
title: First integrated GX10 confirmation with phase manifests, release pairs, profile and rejected developer validation
tags: []
archived: false
created_at: 2026-12-20T23:08:57.415497362+00:00
updated_at: 2026-12-20T23:08:57.415536402+00:00
kind: data
origin: gx10:~/topics/rust_gpu_accel/runs/confirmation-{release-y_53nlk_,warm-r3obcykg,profile-o2i98ub3,developer-i_kxgeu2}
captured_at: 2026-12-20T23:08:57.415497362+00:00
media_type: application/gzip
size: 43049
sha256: f95f7c8a2ae7e572c2f4950401aa0699803426ccdca39911e9153f0b26ebfbe2
---
just confirmation, base be82e89 plus recorded inputs. Compact per-phase root JSON and JSONL files. initial.json generated locally after collection. Developer command correctly failed in rustc, but verifier expected structured JSON rather than rendered diagnostics on stderr. No dev observations from this attempt.