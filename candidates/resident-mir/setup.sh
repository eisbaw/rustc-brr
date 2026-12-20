#!/usr/bin/env bash
# The fork's commit is local. Upstream only has its parent.
set -euo pipefail
fork=candidates/resident-mir/rust
base=520023de9bc5a90231e54237a7d453f9ed5f9a13
want=$(git rev-parse ":$fork")
bundle=$PWD/candidates/resident-mir/rust.bundle
git submodule init -- "$fork"
if [[ ! -e "$fork/.git" ]]; then
    git init "$fork"
    git -C "$fork" remote add upstream https://github.com/rust-lang/rust.git
fi
if ! git -C "$fork" cat-file -e "$base^{commit}" 2>/dev/null; then
    git -C "$fork" fetch --depth 1 upstream "$base:refs/remotes/upstream/base"
fi
if ! git -C "$fork" cat-file -e "$want^{commit}" 2>/dev/null; then
    git -C "$fork" fetch "$bundle" refs/heads/gpu/resident-mir
fi
if [[ $(git -C "$fork" rev-parse --verify HEAD 2>/dev/null || true) != "$want" ]]; then
    git -C "$fork" switch --detach "$want"
fi
git -C "$fork" log -1 --oneline
