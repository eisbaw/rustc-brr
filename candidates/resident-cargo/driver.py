#!/usr/bin/env python3
"""Cargo adapter. Only source-free probes and final -Zlink-only use stage1."""

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
TRIPLE = "aarch64-unknown-linux-gnu"
SYS = (ROOT / "runs/control/rust/build/host/stage1").resolve()
HOST = SYS / "bin/rustc"
GPU = ROOT / "runs/resident-rustc/gpu"
MODULE = GPU.with_name("resident.wasm")
STD = SYS / "lib/rustlib" / TRIPLE / "lib"
PROBE = """- --crate-name ___ --print=file-names --crate-type bin --crate-type rlib
--crate-type dylib --crate-type cdylib --crate-type staticlib --crate-type proc-macro
--print=sysroot --print=split-debuginfo --print=crate-name --print=cfg -Wwarnings""".split()


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def parse(args):
    """Accept only the frozen release profile, ordinary Rust libraries and bins."""
    options = {}
    externs = []
    codegen = {}
    inputs = []
    it = iter(args)
    for arg in it:
        if arg.endswith(".rs") and not arg.startswith("-"):
            inputs.append(Path(arg).resolve(strict=True))
            continue
        key, sep, value = arg.partition("=")
        if not sep:
            value = next(it, "")
        require(value and not value.startswith("@"), f"invalid argument {arg}")
        if key == "-C":
            k, _, v = value.partition("=")
            require(k not in codegen, k)
            codegen[k] = v
        elif key == "--extern":
            name, _, raw = value.partition("=")
            require(re.fullmatch(r"\w+", name) and raw, value)
            externs.append(Path(raw))
        elif key == "--check-cfg" or key == "--cfg":
            continue
        else:
            require(key not in options, key)
            options[key] = value
    require(len(inputs) == 1, "one Rust source required")
    name = options.pop("--crate-name")
    kind = options.pop("--crate-type")
    output = Path(options.pop("--out-dir"))
    emit = options.pop("--emit")
    require(kind in ("lib", "rlib", "bin") and re.fullmatch(r"\w+", name), kind)
    require(output.is_absolute() and output.resolve(strict=True) == output, output)
    require(options.pop("--edition") in ("2018", "2021", "2024"), "unsupported edition")
    require(options.pop("--cap-lints", "allow") == "allow", "cap-lints")
    require(
        options
        == {
            "--error-format": "json",
            "--json": "diagnostic-rendered-ansi,artifacts,future-incompat",
            "-L": f"dependency={output}",
        },
        f"unsupported Cargo options {options}",
    )
    require(
        emit
        in (
            "dep-info,metadata",
            "dep-info,link" if kind == "bin" else "dep-info,metadata,link",
        ),
        emit,
    )
    require(re.fullmatch("[0-9a-f]{16}", codegen.pop("metadata")), "invalid metadata")
    extra = codegen.pop("extra-filename")
    require(re.fullmatch("-[0-9a-f]{16}", extra), extra)
    require(
        codegen
        == {
            "opt-level": "3",
            "embed-bitcode": "no",
            "codegen-units": "16",
            "strip": "debuginfo",
        },
        codegen,
    )
    for ext in externs:
        require(ext.parent == output and ext.suffix in (".rlib", ".rmeta"), ext)
    return inputs[0], output, name + extra, kind, emit.split(","), externs


def stage(vfs, source, externs):
    files = sorted(source.parent.rglob("*.rs"))
    require(source in files, source)
    files.extend(f for f in sorted(STD.iterdir()) if f.suffix in (".rlib", ".rmeta"))
    for ext in externs:
        files.append(ext)
        if ext.suffix == ".rlib":
            files.append(ext.with_suffix(".rmeta"))
    for f in files:
        require(f.is_file() and not f.is_symlink(), f)
        dest = vfs / f.relative_to("/")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, dest)
    return files


def metrics(stdout, nonce):
    tokens = stdout.split()
    row = dict(pair.split("=") for pair in tokens)
    require(
        len(tokens) == len(row)
        and row["request"] == str(nonce)
        and row["guest"] == "0"
        and row["empty"] in ("0", "1")
        and int(row["end_ns"]) > int(row["begin_ns"]) > 0
        and int(row["steps"]) > 0
        and int(row["calls"]) > 0,
        "missing or stale GPU receipt",
    )
    return row


def notices(stderr, dest, output, publish):
    """Forward diagnostics immediately, delay artifact notices until installation."""
    pending = []
    for line in stderr.splitlines():
        if line.startswith("{"):
            item = json.loads(line)
            if "$message_type" in item and item["$message_type"] == "artifact":
                path = Path(item["artifact"])
                if path.parent == dest and path.name in publish:
                    item["artifact"] = str(output / path.name)
                    pending.append(json.dumps(item))
            else:
                print(line, file=sys.stderr)
        elif not re.fullmatch(
            r"(?:[0-9]+ functions .* initial bytes|GPU (?:wide|program) .*)", line
        ):
            print(line, file=sys.stderr)
    return pending


def child_env():
    # subprocess closes Cargo jobserver FDs. Neither probe nor link-only has rustc workers.
    return {
        k: v
        for k, v in os.environ.items()
        if k not in ("CARGO_MAKEFLAGS", "MAKEFLAGS", "MFLAGS")
    }


def compile_unit(args, record):
    source, output, stem, kind, emit, externs = parse(args)
    link = "link" in emit
    dep = stem + ".d"
    meta = "lib" + stem + ".rmeta"
    request = stem + ".rlink"
    final = stem if kind == "bin" else f"lib{stem}.rlib"
    products = [dep]
    if "metadata" in emit:
        products.append(meta)
    publish = products.copy()
    if link:
        products.append(request)
        publish.append(final)
    nonce = secrets.randbits(63) + 1
    record.update(
        stem=stem,
        link=link,
        requested=publish,
        request=nonce,
        chain=os.environ["RESIDENT_CHAIN"],
    )
    require(
        Path(os.environ["CARGO_TARGET_DIR"]) / "release/deps" == output,
        "unowned target",
    )
    with tempfile.TemporaryDirectory(dir=output, prefix=".resident-") as work:
        root = Path(work)
        vfs, dest = root / "vfs", root / "build"
        (vfs / dest.relative_to("/")).mkdir(parents=True)
        files = stage(vfs, source, externs)
        opts = [
            "--sysroot",
            str(SYS),
            "--target",
            TRIPLE,
            "-Zcross-crate-inline-threshold=never",
        ]
        for arg in args:
            if arg.endswith(".rs"):
                continue
            opts.append(str(dest) if arg == str(output) else arg)
        cmd = [
            GPU,
            "cargo-link" if link else "cargo-check",
            vfs,
            dest,
            str(nonce),
            *(dest / p for p in products),
            "--",
            *opts,
        ]
        if link:
            cmd.append("-Zno-link")
        cmd.append(source)
        record["inputs"] = {str(f): sha(vfs / f.relative_to("/")) for f in files}
        record["command"] = list(map(str, cmd))
        proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
        record.update(
            device=proc.returncode, diagnostics=proc.stderr, counters=proc.stdout
        )
        pending = notices(proc.stderr, dest, output, publish)
        if proc.returncode:
            return 1
        receipt = metrics(proc.stdout, nonce)
        record["receipt"] = receipt
        require(receipt["trap"] == receipt["status"] == "0", receipt)
        native = link and receipt["empty"] == "0"
        require(not link or kind != "bin" or native, "no executable object")
        expected = set(products)
        if native:
            expected.add("result.o")
        require({f.name for f in dest.iterdir()} == expected, expected)
        record["products"] = {f: sha(dest / f) for f in expected}
        if native:
            (dest / "result.o").rename(dest / (stem + ".rcgu.o"))
        if link:
            started = time.monotonic_ns()
            proc2 = subprocess.run(
                [HOST, *opts, "-Zlink-only", dest / request],
                env=dict(child_env(), RUSTC_BOOTSTRAP="1", PATH="/usr/bin:/bin"),
                text=True,
                capture_output=True,
            )
            record.update(
                linker=proc2.returncode,
                link_ms=(time.monotonic_ns() - started) / 1e6,
                linker_log=proc2.stderr,
            )
            pending.extend(notices(proc2.stderr, dest, output, publish))
            if proc2.returncode:
                return 1
        d = dest / dep
        d.write_text(
            d.read_text().replace(str(dest), str(output))
            + "\n# env-dep:RESIDENT_CHAIN="
            + record["chain"]
            + "\n"
        )
        record["outputs"] = {f: sha(dest / f) for f in publish}
        for f in publish:
            os.replace(dest / f, output / f)
        for notice in dict.fromkeys(pending):
            print(notice, file=sys.stderr)
    return 0


def main(args):
    if args in (["-vV"], ["--print=sysroot"], PROBE):
        return subprocess.run(
            [HOST, *args], stdin=subprocess.DEVNULL, env=child_env()
        ).returncode
    log = Path(os.environ["RESIDENT_LOG"])
    record = dict(argv=args, started_ns=time.monotonic_ns())
    try:
        record["status"] = compile_unit(args, record)
        return record["status"]
    finally:
        record["elapsed_ms"] = (time.monotonic_ns() - record["started_ns"]) / 1e6
        with (log / f"unit-{os.getpid()}.json").open("x") as f:
            json.dump(record, f)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, KeyError, OSError) as exc:
        sys.exit(f"resident Cargo: {exc}")
