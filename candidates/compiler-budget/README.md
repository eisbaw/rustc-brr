# Where the wall time goes

Run `nix-shell --run 'just compiler-budget'` locally to read the archived
[compiler package](../../hyp/evidence/E-6ad3d8eb-1a27-4add-bbbd-865f25e6c87b.md)
and [eight binaries](../../hyp/evidence/E-b5b61f17-b511-4748-949d-1a2f358635df.md).
The full reports are in the content-addressed Hyp assets. No builds are rerun.
The two screens used different workloads and are reported separately.

Each measured row partitions the original build wall into startup, time to
lexer dispatch, host projection and preparation, library request through
response, archive publication, time to first consumer submission, all
consumer activity through the last service finish, and the remaining time
through Cargo exit. The prefix includes CPU dependencies. The tail includes
linking and Cargo bookkeeping. The worker's finish timestamp marks its
completed send. Other targets can already be linking at this point.

For an optimistic fixed-schedule calculation, subtract the library request
interval and the union of consumer intervals from send to finish. This also
removes concurrent host work during those intervals. Keep all other gaps,
startup, argument preparation and publication. A redesigned dependency graph
can change the gaps. The result is a sensitivity calculation for this
schedule only. The budget is one tenth of the paired stock wall. Read the
individual rows before adding segments because medians need not sum.
