#!/usr/bin/env python3
"""Cargo wrapper for a dedicated diagnostic build with per-unit graph dumps."""

import os
from pathlib import Path
import sys

args = sys.argv[1:]
if "--crate-name" in args and "--out-dir" in args:
    if args[0] != os.environ["PROFILE_RUSTC"]:
        raise RuntimeError("Unexpected compiler during CFG capture")
    crate = args[args.index("--crate-name") + 1]
    metadata, = [a.split("=", 1)[1] for a in args if a.startswith("metadata=")]
    target = Path(os.environ["PROFILE_DUMP"]) / f"{crate}-{metadata}"
    target.mkdir()
    args.extend(["-Zdump-mir=runtime-post-cleanup", "-Zdump-mir-graphviz",
                 f"-Zdump-mir-dir={target}"])
os.execv(args[0], args)
