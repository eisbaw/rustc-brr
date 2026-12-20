#!/usr/bin/env bash
# The remote checkout is a build workspace. Keep Git metadata and build caches local.
set -euo pipefail
fork=candidates/resident-mir/rust
dest=topics/rust_gpu_accel
local_head=$(git -C "$fork" rev-parse HEAD)
remote_head=$(ssh gx10 "git -C $dest/$fork rev-parse HEAD")
if [[ "$local_head" != "$remote_head" ]]; then
    echo "Rust HEAD differs on GX10. Align the fork revisions before syncing edits." >&2
    exit 1
fi

# Only transfer tracked paths. With --files-from, rsync does not recurse into gitlinks.
sync_sources() {
    local src=$1
    git -C "$src" ls-files -z |
        rsync -ac --from0 --files-from=- "$src/" "gx10:$dest/$src/"
}

sync_sources .
sync_sources "$fork"
