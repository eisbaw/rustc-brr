"""Build and identify the unmodified GX10 control before measuring anything."""

import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

import corpus

ROOT = corpus.ROOT
CONTROL = ROOT / "runs/control"
SOURCE = CONTROL / "rust"
FORK = ROOT / "candidates/resident-mir/rust"
PIN = "520023de9bc5a90231e54237a7d453f9ed5f9a13"
SYSROOT = SOURCE / "build/host/stage1"
RUSTC = SYSROOT / "bin/rustc"
BUILD = [
    "python3", "x.py", "build", "--stage", "1", "-j", "6",
    "--set", "llvm.download-ci-llvm=true", "--set", "rust.download-rustc=false",
    "--set", "rust.incremental=false", "--set", "rust.debug-assertions=false",
    "--set", "rust.lto=off", "--set", "rust.optimize=true",
    "--set", "rust.omit-git-hash=false", "compiler/rustc", "library",
]


def output(*args, cwd=ROOT):
    return subprocess.check_output(args, cwd=cwd, text=True).strip()


def tree_digest(root, entries, skip=()):
    """Hash names, contents, symlink targets and executable bits in stable order."""
    digest = hashlib.sha256()

    def visit(path):
        if path in skip or path.name in (".git", "__pycache__"):
            return
        if path.is_symlink():
            payload = b"link:" + os.fsencode(os.readlink(path))
        elif path.is_dir():
            for child in sorted(path.iterdir()):
                visit(child)
            return
        else:
            with path.open("rb") as stream:
                payload = hashlib.file_digest(stream, "sha256").digest()
            payload += b"x" if path.stat().st_mode & 0o111 else b"-"
        digest.update(os.fsencode(path.relative_to(root)) + b"\0" + payload + b"\0")

    for entry in entries:
        visit(root / entry)
    return digest.hexdigest()


def source(root):
    # Gitlinks are sufficient for uninitialized dependencies. Check any populated
    # checkout independently so a dirty submodule cannot masquerade as its pin.
    links = {}
    for line in output("git", "ls-tree", "-r", "HEAD", cwd=root).splitlines():
        if line.startswith("160000 "):
            _, _, pin, name = line.split(maxsplit=3)
            links[name] = pin
            sub = root / name
            if sub.exists() and any(sub.iterdir()):
                if (not (sub / ".git").exists()
                        or output("git", "rev-parse", "HEAD", cwd=sub) != pin
                        or output("git", "status", "--porcelain", cwd=sub)):
                    raise SystemExit(f"Submodule differs from pin: {sub}")
    skip = {root / "build", *(root / name for name in links)}
    return {"revision": output("git", "rev-parse", "HEAD", cwd=root),
            "submodules": links, "sha256": tree_digest(root, ["."], skip)}


def worker_sources():
    base = ROOT / "candidates/resident-mir"
    return tree_digest(base, ["worker.cu", *sorted(base.glob("*.hpp"))])


def worker_identity():
    return {"sources": worker_sources(),
            "binary": hashlib.sha256((ROOT / "runs/worker").read_bytes()).hexdigest()}


def verified_worker():
    current = worker_identity()
    if current != json.loads((ROOT / "runs/worker.json").read_text()):
        raise SystemExit("CUDA worker or its sources changed. Run just worker again.")
    return current


def inputs():
    corpus.cases()
    return {"fork": source(FORK), "corpus_sha256": corpus.digest(),
            "worker_sources_sha256": worker_sources(),
            "tools_sha256": tree_digest(ROOT, ["tools", "Justfile", "shell.nix",
                                                "candidates/resident-mir/dev.toml"])}


def pin_inputs():
    manifest = json.dumps(dict(inputs(), parent_revision=output("git", "rev-parse", "HEAD")), indent=2) + "\n"
    subprocess.run(["ssh", "gx10", "set -eu; mkdir -p topics/rust_gpu_accel/runs/control; "
                    "cd topics/rust_gpu_accel/runs/control; tmp=$(mktemp); "
                    "cat > \"$tmp\"; mv \"$tmp\" inputs.json"],
                   input=manifest, text=True, check=True)


def verify_sources():
    expected = json.loads((CONTROL / "inputs.json").read_text())
    actual = inputs()
    for key, value in actual.items():
        if value != expected[key]:
            raise SystemExit(f"GX10 {key} differs from intended sources. Check edits and stale files.")
    actual["parent_revision"] = expected["parent_revision"]
    if output("git", "status", "--porcelain", cwd=SOURCE) or (SOURCE / "bootstrap.toml").exists():
        raise SystemExit("Control must be clean without local bootstrap configuration")
    control = source(SOURCE)
    if control["revision"] != PIN:
        raise SystemExit(f"Wrong control revision, expected {PIN}")
    ignored = [path for path in output("git", "ls-files", "-o", "-i", "--exclude-standard",
                                       "--", ".", ":!build/", cwd=SOURCE).splitlines()
               if "__pycache__" not in Path(path).parts]
    if ignored:
        raise SystemExit(f"Unexpected ignored inputs in control: {ignored}")
    return actual, control


def preflight():
    """Call once per experiment and attach the resulting identity to its samples."""
    actual, control = verify_sources()
    build = json.loads((CONTROL / "build.json").read_text())
    if build != build_identity(control):
        raise SystemExit("Control sources, bootstrap options or sysroot changed. Rebuild first.")
    version = output(RUSTC, "-Vv")
    if f"commit-hash: {PIN}" not in version or "host: aarch64-unknown-linux-gnu" not in version:
        raise SystemExit(f"Unexpected stage 1 compiler: {version}")
    return {**actual, **build, "rustc": str(RUSTC), "version": version,
            "rustc_sha256": hashlib.sha256(RUSTC.read_bytes()).hexdigest(),
            "sysroot": output(RUSTC, "--print", "sysroot"),
            "cargo": output("cargo", "-Vv"), "stock": output("rustc", "-Vv"),
            "linker": output("ld", "--version").splitlines()[0],
            "host": platform.uname()._asdict(), "cpus": os.cpu_count(),
            "gpu": output("nvidia-smi", "--query-gpu=name,driver_version", "--format=csv"),
            "cuda": output("nvcc", "--version")}


def build_identity(control):
    if not list(SYSROOT.glob("lib/rustlib/aarch64-unknown-linux-gnu/lib/libproc_macro-*.rlib")):
        raise SystemExit("Missing proc_macro in control sysroot. Build the whole library with just control.")
    return {"source_sha256": control["sha256"], "revision": PIN, "bootstrap": BUILD,
            "sysroot_sha256": tree_digest(SYSROOT, ["."])}


def build():
    overrides = {"RUST_BOOTSTRAP_CONFIG", "RUSTFLAGS", "RUSTFLAGS_BOOTSTRAP",
                 "RUSTFLAGS_NOT_BOOTSTRAP", "CARGO_ENCODED_RUSTFLAGS", "CARGO_BUILD_RUSTFLAGS"}
    for key, value in os.environ.items():
        if value and (key in overrides or (key.startswith("CARGO_TARGET_") and key.endswith("_RUSTFLAGS"))):
            raise SystemExit(f"Unset {key} for a reproducible bootstrap")
    if not SOURCE.exists():
        subprocess.run(["git", "init", SOURCE], check=True)
        subprocess.run(["git", "remote", "add", "origin", "https://github.com/rust-lang/rust.git"],
                       cwd=SOURCE, check=True)
        subprocess.run(["git", "fetch", "--depth=1", "origin", PIN], cwd=SOURCE, check=True)
        subprocess.run(["git", "checkout", "--detach", PIN], cwd=SOURCE, check=True)
    _, before = verify_sources()
    subprocess.run(BUILD, cwd=SOURCE, check=True)
    _, after = verify_sources()
    if before != after:
        raise SystemExit("Control changed during bootstrap")
    (CONTROL / "build.json").write_text(json.dumps(build_identity(after), indent=2) + "\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        pin_inputs()
    elif sys.argv[1:] == ["worker"]:
        (ROOT / "runs/worker.json").write_text(json.dumps(worker_identity()) + "\n")
    elif sys.argv[1:] == ["build"]:
        build()
    elif sys.argv[1:] == ["preflight"]:
        print(json.dumps(preflight(), indent=2))
    else:
        raise SystemExit("Usage: control.py pin|worker|build|preflight")
