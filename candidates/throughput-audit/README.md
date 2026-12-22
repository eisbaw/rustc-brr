# Independent replay of the native Cargo screens

Run the following in the repository's Nix shell. The reader uses the archived
bytes directly. It never executes a retained binary. Keep the Cargo replay
directory name intact so recorded absolute paths resolve to their original
target names.

```bash
set -eu
dest=$(mktemp -d runs/recheck-XXXXXX)
unpack() {
    hash=$(awk '/^sha256:/{print $2}' hyp/data/"$1"-*.md)
    mkdir -p "$dest/$2"
    tar -xzf "hyp/assets/$hash" -C "$dest/$2"
}
unpack D-351e6fec .
unpack D-08e8d614 original-program-blspma7a
unpack D-49fe13ee extra151
unpack D-09462dc2 lexer-inline-xxo9rh3v
just throughput-audit "$dest"/source-throughput-{8,32,64}-* \
    "$dest/original-program-blspma7a" "$dest/extra151" "$dest/lexer-inline-xxo9rh3v"
```

The generated graphs have no library dependencies. The reader reconstructs
fresh work and overlapping GPU requests from their saved Cargo and service
records, packed trace executables and kernel intervals. The other binaries
and profiler databases were discarded.

For the real four-unit package the reader checks the actual workers and the
selected libraries and executables from the cold and persistent trials.
It ties dispatch records to physical responses, replays edit and error
sequences and checks the independent code generation proofs. The timeline
and linker builds are diagnostic. Only the three timed groups after warmup
enter each paired comparison. These screens cannot establish a full-suite
speedup or the program runtime confidence bound.

The separate lexer experiment compares exact printed specialization keys
from both clients and table membership from the metadata encoder logs.
The row checks do not compare attribute values.

## Native final link and cleanup policy

Use the same shell and `unpack` function above. This replay needs only the
following seven archives.

```bash
unpack D-89ae4f8a extra158
unpack D-213faebd program-linked-d39a7xvi
unpack D-4930dbd2 program-linked-5zri4t9g
unpack D-d0a183d6 .
unpack D-52b5500a .
unpack D-d103d9e1 .
unpack D-f5693a41 lexer-fresh-xcsokslc
just link-audit "$dest/extra158" "$dest/program-linked-d39a7xvi" \
    "$dest/program-linked-5zri4t9g" "$dest/program-hot-0xq5jfjk" \
    "$dest/program-runtime-2hcwzr_9" "$dest/program-link-xldlm8f4" \
    "$dest/lexer-fresh-xcsokslc"
```

The reader reconstructs the integrated link packets from the saved consumer
request and the selected archives. Both Cargo trials include matched CPU
workers, the prior static link and stock Rust. Cold timing starts at service
launch for the native paths. The persistent comparison reuses services with
fresh Cargo targets. Both end at Cargo exit. The shared runtime is a separate
deployment dependency. The standalone link comparison instead uses GNU with
the same shared runtime and includes teardown on cold native links.

The runtime optimization screen uses a separate static link. It retains
compile logs and sampled profiles. The reader checks the recorded hashes
and timings for that screen. Only the integrated link and standalone link
screens retain the timed executables for rehashing. The cleanup policy
screen checks invalidation and rejection independently of performance.
