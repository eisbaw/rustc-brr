# The first build, with nothing stored

How fast can a first clean build get? Measurements and small tests; the hypotheses are in Hyp under the tag `first-build`.

* `official.sh`: fetches the official rustc. It is built with profile guidance, link-time optimization and jemalloc, and the
  Nix one is not, so compare with the official one.
* `settings.py PROJECT ROUNDS [summary | early | ...]`: interleaved clean builds under compilers, settings and allocators.
  Run it in `nix-shell -p cargo rustc mold`, pinned to the fast cores. `JEMALLOC`, `MIMALLOC` and `BUMP` name the libraries
  to preload. It checks that `rg` still counts the same matches, so it only works for ripgrep.
* `whatif.py PROJECT CORES`: replays one build under changed costs. Programs there wait only for direct dependencies, but in
  Cargo they wait for all of them, so gains from early metadata come out too large.
* `early.rs`: a driver that writes metadata before function bodies are checked (`EARLY=reorder`), or never checks the bodies
  of libraries (`EARLY=iface`). An experiment, not a compiler to use. Needs the official `rustc-dev` component.
* `interface.sh`: time per crate for interface, bodies and code generation.
* `cachegrind.sh`, `areas.py`: simulated cache and branch misses of the frontend by area. Needs valgrind.
* `bump.c`: an allocator that never frees, to find the limit for allocators.
