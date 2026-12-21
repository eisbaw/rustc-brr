"""One real Cargo invocation in an isolated, fingerprinted target directory."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from driver import GPU, HERE, HOST, MODULE, STD, SYS, require, sha


def identity():
    """Cover the compiler embedded in the worker and the host's linking inputs."""
    paths = [
        HERE,
        Path(__file__).resolve(),
        HOST,
        GPU,
        MODULE,
        *sorted((SYS / "lib").glob("librustc_driver*.so")),
        *sorted(STD.glob("*.r*")),
    ]
    hashes = {str(f): sha(f) for f in paths}
    manifest = GPU.with_name("launchers.sha256").read_text().splitlines()
    sealed = {file: digest for digest, file in (row.split() for row in manifest)}
    for f in (GPU, MODULE):
        require(sealed[f.name] == hashes[str(f)], f"stale compiler or launcher {f}")
    return hashes


def fingerprint(hashes):
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def validate(target, products):
    for name, digest in products.items():
        p = target / "release/deps" / name
        require(
            not p.is_symlink() and p.is_file() and sha(p) == digest, f"stale output {p}"
        )


def run(work, base, package, mode, trace=None):
    """Serialize access to the ledger. Cargo still schedules up to two units concurrently."""
    started = time.monotonic_ns()
    hashes = identity()
    key = fingerprint(hashes)
    area = base.resolve() / key[:24]
    area.mkdir(parents=True, exist_ok=True)
    target = area / "target"
    log = Path(tempfile.mkdtemp(dir=area, prefix="build-"))
    with (area / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ledger = area / "products.json"
        if ledger.exists():
            products = json.loads(ledger.read_text())
            validate(target, products)
        else:
            require(not target.exists(), f"unowned target {target}")
            products = {}
        env = dict(
            os.environ,
            RUSTC=str(HERE),
            RESIDENT_LOG=str(log),
            RESIDENT_CHAIN=key,
            RUSTC_WRAPPER="",
            RUSTC_WORKSPACE_WRAPPER="",
            CARGO_TARGET_DIR=str(target),
            CARGO_INCREMENTAL="0",
            CARGO_CACHE_RUSTC_INFO="0",
        )
        cmd = [
            "cargo",
            mode,
            "--release",
            "--frozen",
            "--verbose",
            "-j2",
            "-p",
            package,
        ]
        if trace == "nsys":
            cmd = [
                "nsys",
                "profile",
                "--sample=none",
                "--cpuctxsw=none",
                "--trace=cuda",
                "--export=sqlite",
                "-o",
                str(log / "cuda"),
                *cmd,
            ]
        elif trace == "exec":
            cmd = [
                "strace",
                "-ff",
                "-s",
                "4096",
                "-e",
                "trace=execve,execveat,openat",
                "-o",
                str(log / "exec"),
                *cmd,
            ]
        begin = time.monotonic_ns()
        proc = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True)
        cargo_ms = (time.monotonic_ns() - begin) / 1e6
        units = sorted(
            (json.loads(p.read_text()) for p in log.glob("unit-*.json")),
            key=lambda u: u["started_ns"],
        )
        row = dict(
            workspace=str(work),
            argv=cmd,
            target=str(target),
            log=str(log),
            compiler=hashes,
            status=proc.returncode,
            cargo_ms=cargo_ms,
            units=units,
        )
        (log / "stdout").write_text(proc.stdout)
        (log / "stderr").write_text(proc.stderr)
        print(proc.stdout, end="")
        print(proc.stderr, file=sys.stderr, end="")
        for unit in units:
            if unit.get("status") == 0:
                require(unit["chain"] == key, "compiler identity changed")
                products.update(unit["outputs"])
            elif proc.returncode:
                # Cargo deletes a stale binary in deps before it starts a rebuild,
                # even if rustc rejects the new source. Retire only that missing
                # output. Other units and files are still checked on repair.
                for name in unit.get("requested", []):
                    if not (target / "release/deps" / name).exists():
                        products.pop(name, None)
        if proc.returncode == 0:
            require(
                products and all(u.get("status") == 0 for u in units),
                "missing compilation",
            )
            validate(target, products)
        tmp = log / "products.tmp"
        tmp.write_text(json.dumps(products))
        tmp.replace(ledger)
        row["total_ms"] = (time.monotonic_ns() - started) / 1e6
        (log / "run.json").write_text(json.dumps(row, indent=2))
    print(
        "record",
        log,
        "cargo_ms",
        round(cargo_ms, 2),
        "total_ms",
        round(row["total_ms"], 2),
        flush=True,
    )
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("package")
    parser.add_argument("mode", choices=["check", "build"])
    args = parser.parse_args()
    sys.exit(run(args.workspace, args.artifacts, args.package, args.mode)["status"])
