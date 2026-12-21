# Paused native rustc JIT investigation

Archived at the user’s direction during TASK-062. This is a source snapshot,
outside the build and worker identities. It cannot compile an application.
The last GX10 experiment assembled all 639 shards of the pinned compiler
and loaded one 512-region diagnostic slice. It never executed rustc.
See Hyp H-720059cf for the costs and failure details.

The generator and inventory checker here originally lived in
`candidates/native-rustc-jit`, alongside `candidates/resident-rustc`.
They retain those relative paths. The checker compares declaration counts,
table slots and entry membership. It cannot prove a bijection from every
source function to the correct continuation or the correctness of data,
imports and instructions. The generator relies on prior validation and
the particular pinned module’s opcode subset. It is unsafe for other inputs.

The [unfinished snapshot](unfinished) preserves the later multi-image device
graph attempt and the abandoned launcher scripts. The scripts still assume
the single-image layout and omit the optimizer-constant flag needed for
large modules. The later runtime and host loader require bank descriptors
and generated bank headers instead. These files were separated for archiving
and are incompatible. No working startup, cache validation, device graph
handoff, compiled-program correctness or runtime performance is claimed.
No Justfile recipes or shared compiler changes were retained.
