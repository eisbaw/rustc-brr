---
id: E-6ad3d8eb-1a27-4add-bbbd-865f25e6c87b
title: Two native units passed edit invalidation and recovery but missed both speed and quality
tags: []
data:
- D-6d243a18-3231-4019-bc7d-c402c63e53d7
archived: false
created_at: 2026-12-22T07:18:49.987527921+00:00
updated_at: 2026-12-22T07:18:49.987538534+00:00
kind: evidence
source: GX10 clean checkout d3f484355a fork eea37025c just compiler-replay
locator: runs/compiler-program-4it9leq0-proof.tgz
observed_at: 2026-12-22T07:18:49.941585128+00:00
---
Clean checkout. Prepared compiler pair, OS and registry warm. 262 Cargo attempts. 80 GPU library plus 56 program requests, 62 and 54 CPU. Three randomized paired groups, 18 no-ops zero calls. Separate fresh stock references, consumer-only rebuild, edited library and dependent, visibility E0603 with identical .text, four stale substitutions refused and repaired. One device context per trace, 26 or 22 kernels, separate uploads and CPU publication between units. Resolved and typed GPU cold 529.522/564.155 ms including 250.68/253.02 ms startup versus pristine 393.260 ms. Steady 244.882/241.036 versus pristine 362.805, disabled 389.814, lexer-only GPU 276.724/288.288, matched CPU 236.322/248.080. Paired speedup 1.489/1.496x, 0.975/1.019x vs CPU. Consumer edit 113.338/98.352 ms (0.999/1.331x), library 171.845/188.532 (1.730/1.551x). Steady generated runtime 2.336/2.380x stock time, binary 550504 vs 541968 bytes. One slot each, GPU server max RSS 172676 KiB, device pool 16777216 and pinned 2097408 bytes excluding library scratch. Input schema 361.96 ms, pin 421.07 ms and persistent startup 331.7 ms separate. Partial LPB1 metadata and host consumer MIR. Archive preserves per-attempt logs, service records and input/object hashes. Identical payloads share tar hard links. Excludes tools, Cargo targets and raw profiler databases.