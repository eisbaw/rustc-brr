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
