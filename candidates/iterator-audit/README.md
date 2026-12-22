# Iterator compiler boundary checks

Run `nix-shell --run 'just iterator-audit'` on GX10 after preparing the
[fused compiler](../iterator-fused/) inputs. The [driver](run.py)
uses fresh workers, isolated targets and copies of the original source.

* [Fragment probes](guards.cpp) exercise stack escapes, frame limits
  and branches crossing instructions that the optimizer could remove.
  The guards depend on the private AArch64 selector conventions.
* A persistent Cargo session submits the original, a conflicting loan,
  an edit, a mismatched native response and the original again. It checks
  the worker process and request identity every time. The invalid borrow
  must reach CUDA and be rejected at the stock byte span. The crossed
  response must fail before metadata generation. Both failures must
  leave the same service available for the next build.
* Compute Sanitizer replays the original and changed resolved inputs
  and compares the optimized objects with the archive members. Separate
  runs exercise eight valid typed inputs and a mixed batch containing
  one invalid unit. Each replay must match the independent reference
  for every successful unit. Diagnostic clock traces include each
  expected stage on all successful units.

These checks use trusted, version-pinned compiler packets. Instrumented
runs are excluded from performance results.
