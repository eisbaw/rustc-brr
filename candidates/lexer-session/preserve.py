"""Preserve an independently verifiable release compiler before rebuilding the fork."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

home = Path.cwd()
sys.path.insert(0, str(home / "tools"))
import control as c  # noqa: E402


def preserve(cache, prior=None):
    original = (prior / "candidate/rust" if prior else c.CANDIDATE).resolve(strict=True)
    source = c.source(original)
    driver = Path("build/host/stage1/bin/rustc")
    if prior:
        # Legacy copies retained an absolute bootstrap host link. Verify
        # their physical files against the old manifest before relocation.
        manifest = json.loads((original.parent / "build.json").read_text())
        physical = original / "build/aarch64-unknown-linux-gnu/stage1/bin/rustc"
        origin = c.candidate_identity(physical, source)
        if dict(origin, rustc=str(original / driver)) != manifest:
            raise SystemExit("legacy cache differs from recorded compiler")
    else:
        origin = c.verified_candidate(c.CANDIDATE_RUSTC, source)
    copy = cache / "candidate/rust"
    if cache.is_relative_to(original) or copy.is_symlink():
        raise SystemExit("invalid destination")
    if cache.exists():
        if not (copy.parent / "build.json").is_file():
            raise SystemExit("incomplete destination cache")
    else:
        cache.mkdir(parents=True)
        shutil.copytree(original, copy, symlinks=True)
        (cache / "control").symlink_to(c.CONTROL)
        # Compare the complete, still unmodified stage1 tree, including
        # source links. Only retarget known bootstrap links inside the copy.
        stage = copy / "build/aarch64-unknown-linux-gnu/stage1"
        if c.tree_digest(stage, ["."]) != origin["sysroot_sha256"]:
            raise SystemExit("different physical sysroot before relocation")
        for path in (copy / "build").rglob("*"):
            if not path.is_symlink() or not path.readlink().is_absolute():
                continue
            target = path.readlink().relative_to(c.CANDIDATE)
            if target not in (Path("."), Path("build/aarch64-unknown-linux-gnu")):
                raise SystemExit(f"unexpected bootstrap link {path}")
            temp = path.with_name(path.name + ".relocating")
            temp.symlink_to(os.path.relpath(copy / target, path.parent))
            temp.replace(path)
    rustc = copy / driver
    if not rustc.resolve(strict=True).is_relative_to(copy) or any(
        p.is_symlink() and not p.resolve(strict=True).is_relative_to(copy)
        for p in (copy / "build").rglob("*")
    ):
        raise SystemExit("compiler cache escapes the snapshot")

    def payload(root):
        stage = root / "build/aarch64-unknown-linux-gnu/stage1"
        sources = [stage / "lib/rustlib" / n / "rust" for n in ("src", "rustc-src")]
        expected = copy if root == copy else c.CANDIDATE
        if not all(p.is_symlink() and p.resolve() == expected for p in sources):
            raise SystemExit("unexpected sysroot source links")
        return c.tree_digest(stage, ["."], sources)

    if payload(copy) != payload(original):
        raise SystemExit("relocation changed stage1 payload")
    actual = c.candidate_identity(rustc, source)
    # The two rust-src symlinks are hashed by path and now point locally.
    if actual != dict(
        origin, cwd=str(copy), rustc=str(rustc), sysroot_sha256=actual["sysroot_sha256"]
    ):
        raise SystemExit("different candidate after relocation")
    record = copy.parent / "build.json"
    if not record.exists():
        with record.open("x") as f:
            json.dump(actual, f, indent=2)
    verified = c.verified_candidate(rustc, source)
    # Bootstrap installs this driver twice as a single inode. The preloaded
    # compiler resolves it via stage0-sysroot before consulting stage1.
    # Preserve that identity locally, never linking to the live compiler.
    build = rustc.parents[2]
    (lib,) = (build / "stage1/lib").glob("librustc_driver*.so")
    alias = (
        build / "stage0-sysroot/lib/rustlib/aarch64-unknown-linux-gnu/lib" / lib.name
    )
    if not alias.samefile(lib):
        if alias.is_symlink() or alias.stat().st_mode != lib.stat().st_mode:
            raise SystemExit("unexpected bootstrap driver alias")
        with alias.open("rb") as a, lib.open("rb") as b:
            if (
                hashlib.file_digest(a, "sha256").digest()
                != hashlib.file_digest(b, "sha256").digest()
            ):
                raise SystemExit("bootstrap driver contents differ")
        temp = alias.with_name(alias.name + ".relocating")
        temp.hardlink_to(lib)
        temp.replace(alias)
    print(verified["revision"], cache)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("cache", type=Path)
    cli.add_argument("--from-legacy", type=Path)
    args = cli.parse_args()
    preserve(args.cache.resolve(), args.from_legacy)
