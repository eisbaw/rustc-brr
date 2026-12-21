---
id: E-07e58f87-f2e7-4d1e-a08d-dc5dc1d0adf8
title: GX10 native regression gates and clean base-only bundle restoration pass on 616db92ce
tags: []
data:
- D-5b67aced-a821-4269-aa04-06e2cd38869d
archived: false
created_at: 2026-12-21T10:23:58.743586373+00:00
updated_at: 2026-12-21T10:23:58.743591051+00:00
kind: evidence
source: GX10 just resident-opt whole-backend whole-memory typed-mir whole-source whole-regalloc whole-hir coverage cargo-gpu differential and just oracle --worker runs/worker, exit 0
locator: runs/046-d.log, runs/046-final-oracle.log
observed_at: 2026-12-21T10:23:58.737062971+00:00
---
The restored compiler matches 616db92ce10c1c6f34f20a78258bb0681ab08f21 after nix-shell just setup with a depth-one local fetch of 520023de9bc5a90231e54237a7d453f9ed5f9a13, bundle and gitlink. Clean git status and git fsck --connectivity-only passed. The GX10 dev and release checkouts both fast-forwarded using the bundle. D-4cf38186 and D-5b67aced share native source digest 3dcffdb524520cf2a98713b9339b2a00172822c8e21acc4a092f1e58383cdc90 and candidate digest 0af39fca0a885eabae927866b2365ed433d832e0b34015558890f6e13c7cd3f8. The two recipe groups independently rebuilt workers and the executable hashes differ. Each identity is retained. The final confirmation changes only the profile epoch logic, test and docs relative to these compiler inputs.

The common differential seed 520023 exercised 160 programs and 11360 vectors at O0 and O3 and caught the deliberate mutation. The oracle exercised two kernels over 68 ABI inputs with four explicit rejections, four call edges and four control fixtures. Pressure tests inspected five save and restore pairs and carried ten live register sentinels across 256 calls. The mutated register assignment caused 255 disagreements. HIR and direct source each compiled the 512-function scale fixture. Source rejection includes literal-only nested subtraction, canonical byte offset 16, code 12, an oversized file, a symlink output alias and four independently rebound ELF corruptions. The CPU-entry guard, driver capture and worker replay are separate checks. Runtime quality remains poor on GPU4, for example adler2 was 43.39 times as slow as the pristine native reference, 95% paired interval [24.26,43.56]. These are correctness controls outside the five-package timing sample.