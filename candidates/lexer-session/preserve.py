"""Preserve an independently verifiable release compiler before rebuilding the fork."""

import json
from pathlib import Path
import shutil
import sys

home = Path.cwd()
sys.path.insert(0, str(home / "tools"))
import control as c  # noqa: E402

cache = Path(sys.argv[1]).resolve()
source = c.source(c.CANDIDATE)
origin = c.verified_candidate(c.CANDIDATE_RUSTC, source)
copy = cache / "candidate"
if not copy.exists():
    cache.mkdir(parents=True, exist_ok=True)
    shutil.copytree(c.CANDIDATE, copy / "rust", symlinks=True)
    (cache / "control").symlink_to(c.CONTROL)
rustc = copy / c.CANDIDATE_RUSTC.relative_to(c.CANDIDATE.parent)
actual = c.candidate_identity(rustc, source)
if actual != dict(origin, cwd=str(copy / "rust"), rustc=str(rustc)):
    raise SystemExit("different candidate after relocation")
manifest = copy / "build.json"
if not manifest.exists():
    with manifest.open("x") as f:
        json.dump(actual, f, indent=2)
print(c.verified_candidate(rustc, source)["revision"], cache)
