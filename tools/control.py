"""Build and verify the matched GX10 release compilers before timing."""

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
CANDIDATE = ROOT / "runs/candidate/rust"
CANDIDATE_RUSTC = CANDIDATE / "build/host/stage1/bin/rustc"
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


def candidate_sources(native=False):
    """Fingerprint candidate inputs. Build products belong in runs/ or target/."""
    base = ROOT / "candidates"
    files = []
    for path, dirs, names in os.walk(base):
        dirs[:] = [n for n in dirs if n not in (".git", "__pycache__", "target")
                   and Path(path, n) != FORK]
        for name in names:
            if name.endswith((".md", ".bundle")):
                continue
            if native and not name.endswith((".cu", ".cuh", ".h", ".hpp", ".cpp", "build.sh")):
                continue
            files.append(Path(path, name).relative_to(base))
    return tree_digest(base, sorted(files))


def worker_sources():
    # The daemon and one-shot workers share native code across candidate folders.
    return candidate_sources(native=True)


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
            "worker_sources_sha256": worker_sources(), "candidates_sha256": candidate_sources(),
            "tools_sha256": tree_digest(ROOT, ["tools", "Justfile", "shell.nix",
                                                "candidates/resident-mir/dev.toml"])}


def pin_inputs():
    manifest = json.dumps(dict(inputs(), parent_revision=output("git", "rev-parse", "HEAD")), indent=2) + "\n"
    subprocess.run(["ssh", "gx10", "set -eu; mkdir -p topics/rust_gpu_accel/runs/control; "
                    "cd topics/rust_gpu_accel/runs/control; tmp=$(mktemp); "
                    "cat > \"$tmp\"; mv \"$tmp\" inputs.json"],
                   input=manifest, text=True, check=True)


def require_clean(root, label):
    if output("git", "status", "--porcelain", cwd=root) or (root / "bootstrap.toml").exists():
        raise SystemExit(f"{label} must be clean without local bootstrap configuration")
    ignored = [path for path in output("git", "ls-files", "-o", "-i", "--exclude-standard",
                                       "--", ".", ":!build/", cwd=root).splitlines()
               if "__pycache__" not in Path(path).parts]
    if ignored:
        raise SystemExit(f"Unexpected ignored inputs in {label}: {ignored}")


def verify_sources():
    expected = json.loads((CONTROL / "inputs.json").read_text())
    actual = inputs()
    for key, value in actual.items():
        if value != expected[key]:
            raise SystemExit(f"GX10 {key} differs from intended sources. Check edits and stale files.")
    actual["parent_revision"] = expected["parent_revision"]
    require_clean(SOURCE, "Control")
    control = source(SOURCE)
    if control["revision"] != PIN:
        raise SystemExit(f"Wrong control revision, expected {PIN}")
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


def build_identity(src, sysroot=SYSROOT):
    if not list(sysroot.glob("lib/rustlib/aarch64-unknown-linux-gnu/lib/libproc_macro-*.rlib")):
        raise SystemExit(f"Missing proc_macro in {sysroot}. Build the whole library.")
    return {"source_sha256": src["sha256"], "revision": src["revision"], "bootstrap": BUILD,
            "sysroot_sha256": tree_digest(sysroot, ["."])}


def check_build_env():
    # The bootstrap shim also reads RUSTC_* and appends MAGIC_EXTRA_RUSTFLAGS
    # after Cargo's flags. Some switches are triggered by presence alone.
    overrides = {"RUST_BOOTSTRAP_CONFIG", "RUSTC", "MAGIC_EXTRA_RUSTFLAGS",
                 "CARGO_ENCODED_RUSTFLAGS", "CARGO_INCREMENTAL"}
    prefixes = ("RUSTFLAGS", "CARGOFLAGS", "RUSTC_", "CARGO_PROFILE_", "CARGO_BUILD_")
    for key in os.environ:
        if (key in overrides or key.startswith(prefixes) or
                (key.startswith("CARGO_TARGET_") and key.endswith(("_RUSTFLAGS", "_LINKER")))):
            raise SystemExit(f"Unset {key} for a reproducible bootstrap")


def candidate_source(root, fork):
    require_clean(root, "Candidate")
    if source(root) != fork:
        raise SystemExit("Candidate sources differ from the pinned fork")
    subprocess.run(["git", "merge-base", "--is-ancestor", PIN, "HEAD"], cwd=root, check=True)


def candidate_identity(rustc, fork):
    sysroot = rustc.parents[1]
    root = sysroot.parents[2]
    if not sysroot.resolve(strict=True).is_relative_to(root.resolve(strict=True)):
        raise SystemExit("Candidate sysroot escapes its checkout")
    candidate_source(root, fork)
    identity = build_identity(fork, sysroot)
    version = output(rustc, "-Vv")
    drivers = sorted(sysroot.glob("lib/librustc_driver*.so"))
    if (f"commit-hash: {fork['revision']}" not in version or
            "host: aarch64-unknown-linux-gnu" not in version or
            Path(output(rustc, "--print", "sysroot")).resolve() != sysroot.resolve() or
            not drivers or any(path.is_symlink() for path in [rustc, *drivers])):
        raise SystemExit(f"Unexpected stage 1 candidate compiler: {version}")
    return {**identity, "version": version, "rustc": str(rustc), "cwd": str(root),
            "sha256": tree_digest(sysroot, ["bin/rustc", *drivers])}


def verified_candidate(rustc, fork):
    record = rustc.parents[5] / "build.json"
    if not record.is_file():
        raise SystemExit("Missing candidate build record. Run just candidate.")
    current = candidate_identity(rustc, fork)
    if current != json.loads(record.read_text()):
        raise SystemExit("Candidate compiler, sysroot or bootstrap options changed. Run just candidate.")
    return current


def build_candidate():
    check_build_env()
    fork = preflight()["fork"]
    if not CANDIDATE.exists():
        subprocess.run(["git", "clone", "--no-local", FORK, CANDIDATE], check=True)
        subprocess.run(["git", "remote", "set-url", "origin", "https://github.com/rust-lang/rust.git"],
                       cwd=CANDIDATE, check=True)
    candidate_source(CANDIDATE, fork)
    subprocess.run(BUILD, cwd=CANDIDATE, check=True)
    # The same immutable input fingerprint must match both before and after x.py.
    identity = candidate_identity(CANDIDATE_RUSTC, fork)
    record = CANDIDATE.parent / "build.json"
    tmp = record.with_suffix(".tmp")
    tmp.write_text(json.dumps(identity, indent=2) + "\n")
    tmp.replace(record)
    print(record)


def build():
    check_build_env()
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
    elif sys.argv[1:] == ["native"]:
        print(worker_sources())
    elif sys.argv[1:] == ["worker"]:
        (ROOT / "runs/worker.json").write_text(json.dumps(worker_identity()) + "\n")
    elif sys.argv[1:] == ["build"]:
        build()
    elif sys.argv[1:] == ["candidate"]:
        build_candidate()
    elif sys.argv[1:] == ["preflight"]:
        print(json.dumps(preflight(), indent=2))
    else:
        raise SystemExit("Usage: control.py pin|native|worker|build|candidate|preflight")
