# Immediate dominators of real MIR control flow

Run `just mir-graphs` in the project Nix shell on GX10. The recipe compiles
the probe for sm_121 and runs it against the captured inputs. No rustc build
is needed. Inspect `runs/mir-graphs-*/result.json` and `real.csv`. The latter
uses batch 0 for the entire corpus and positive IDs keyed by the unit rows
in the JSON. For Compute Sanitizer, run `runs/dom <run-directory>/checks`
and `runs/dom <run-directory>/real` under the selected tool.

[The replay](replay_cfg.py) checks the pinned TASK-022 inventory and
each package's uncompressed graph digest. Hyp D-7423d3bf stores the five
`mir/graphs.jsonl` files concatenated in inventory order under gzip.
Every control-flow successor participates, including unwind and duplicate
edges. A unit without runtime dumps appears in the empty list. All CFGs
are mapped back to the original block order. The entry dominates itself.
Unreachable blocks get the sentinel UINT_MAX.

[The native benchmark](dom.cu) starts each method from identical in-memory
successor lists. Single-thread CPU Lengauer–Tarjan uses DFS numbering and
reusable scratch. GPU preparation builds predecessor offsets and reverse
postorder maps. For at most 32 reachable blocks, one warp intersects
dominator bitsets. The largest strict dominator in reverse postorder is
the immediate dominator. A strict dominator occurs on the DFS tree path
to the dominated vertex, and all its strict dominators form a chain.

For larger graphs, a thread block starts with a spanning tree formed by
choosing the earliest predecessor of each reachable non-entry block.
Each iteration moves a parent up to the common ancestor of itself and all
its predecessors in the previous tree. Every true dominator stays on the
path because it dominates every predecessor. Parent indices only decrease.
At convergence the ancestor sets satisfy the dominance equations. A
32-ancestor jump table accelerates long paths, and warp reductions handle
joins with at least eight incoming edges. The replay rejects inputs above
4,096 blocks.

One warmup precedes 20 alternating CPU/GPU pairs. GPU wall includes
packing, transfers, kernels, synchronization and remapping. Device events
time uploads, both grid launches and downloads. Setup, parsing, I/O and
output comparisons are separate. A deliberate output mutation must fail.
The aggregate mixes compiler units from different builds and tests the
potential of batching only. Per-unit timings use independent submissions.
Neither mode emits code or measures the rustc query critical path.
See Hyp H-48af167c for the original bottleneck, refinement and verdict.
