#!/usr/bin/env python3
"""Select all four units. Cargo gets a publication only after its receipt exists."""

import os
import sys

if __name__ == "__main__" and len(sys.argv) > 1 and "--out-dir" not in sys.argv:
    os.execv(sys.argv[1], sys.argv[1:])

import json
from pathlib import Path
import runpy
import subprocess
from time import monotonic_ns as clock
from types import SimpleNamespace
import re

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "lexer-library"))
import wrapper as w  # noqa: E402

XID = "unicode_xid"
BIAS = "bench_input"
LEX = "rustc_lexer"
BIN = "compiler"


def program():
    return runpy.run_path(str(BASE / "original-program/run.py"))["program"]


def checksum(data):
    h = 0xCBF29CE484222325
    for byte in data:
        h = ((h ^ byte) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def load(file):
    return json.loads(file.read_text())


def write(file, data):
    with file.open("x") as f:
        json.dump(data, f, indent=2, default=str)


def member(lib):
    (name,) = [
        s
        for s in subprocess.check_output(["ar", "t", lib], text=True).splitlines()
        if s.endswith(".resident_gpu.rcgu.o")
    ]
    return subprocess.check_output(["ar", "p", lib, name])


def artifact(deps, name):
    (lib,) = deps.glob("lib" + name + "-*.rlib")
    return dict(
        path=str(lib),
        archive=w.digest(lib),
        metadata=w.digest(lib.with_suffix(".rmeta")),
    )


def selected(folder, deps, name, args, cfg=None):
    inherited = cfg and cfg.get("inherit", {}).get(name)
    if inherited:
        w.check(not (folder / (name + ".json")).exists(), "unexpected recompile")
        folder = folder.parent / inherited["tag"]
        old = load(folder / "config.json")
        w.check(
            old["graph_id"] == inherited["parent"] != cfg["graph_id"]
            and all(
                old[k] == cfg[k] for k in ("server", "deps", "policy", "socket", "fork")
            ),
            "wrong graph lineage",
        )
    file = folder / (name + ".json")
    w.check(file.exists(), "missing current graph receipt for " + name)
    rec = load(file)
    if inherited:
        w.check(
            rec["graph_id"] == inherited["parent"]
            and w.digest(file) == inherited["sha256"],
            "changed parent receipt",
        )
    current = artifact(deps, name)
    w.check(
        all(current[k] == rec[k] for k in current),
        "stale archive or metadata for " + name,
    )
    if args is not None:
        (external,) = [a.split("=", 1)[1] for a in args if a.startswith(name + "=")]
        path = Path(current["path"])
        w.check(
            Path(external) == (path.with_suffix(".rmeta") if name == XID else path),
            "wrong Cargo import " + name,
        )
    return rec


def owner(cfg, name):
    return cfg.get("inherit", {}).get(name, {}).get("parent", cfg.get("graph_id"))


def scalar_or_bundle(folder, cfg, row, name, deps, args):
    cmd = [cfg["fork"], *args, "--sysroot", cfg["sysroot"]]
    result = w.run(folder, row, name, cmd, cfg["selectors"])
    row.update(artifact(deps, name))
    log = result.stderr.decode()
    (nonce,) = re.findall(r"^GPU resident nonce=(\d+) bytes=\d+$", log, re.M)
    row["nonce"] = int(nonce)
    if name == XID:
        (proof,) = re.findall(
            r"^GPU receipt crate=unicode_xid request=(\w+) object=(\w+)", log, re.M
        )
        (row["scope"],) = re.findall(r"^GPU library scope=(\w+) exports=2 ", log, re.M)
        w.check(checksum(member(row["path"])) == proof[1], "wrong Unicode member")
    else:
        (proof,) = re.findall(
            r"^GPU constant crate=bench_input request=(\w+) interface=(\w+)", log, re.M
        )
        ((row["type"], row["value"]),) = re.findall(
            r"^GPU scalar name=BIAS type=(u32|u16) value=(\d+)$", log, re.M
        )
    row["request"], row["product"] = proof
    return result


def publish(folder, cfg, row, deps, args, server):
    rec = selected(folder, deps, XID, args, cfg)
    w.check(rec["graph_id"] == owner(cfg, XID), "crossed Unicode producer")
    cfg["dep"] = dict(
        file=Path(rec["path"]).with_suffix(".rmeta").name, hash=rec["metadata"]
    )
    sys.path.insert(0, str(BASE / "compiler-program"))
    import submission as p

    def execute(folder, row, tag, cmd, env):
        return w.run(folder, row, tag, cmd, dict(env, RUSTC_GPU_GRAPH_XID="1"))

    diagnostics = w.deliver(
        folder,
        cfg,
        args,
        row,
        execute=execute,
        submit=lambda folder, cfg, row: p.submit(server, folder, cfg, row),
    )
    row["path"] = artifact(deps, LEX)["path"]
    row["product"] = checksum(member(row["path"]))
    row["xid"] = rec["metadata"]
    return subprocess.CompletedProcess(args, 0, b"", diagnostics)


def compile_binary(folder, cfg, row, deps, args, server):
    receipts = []
    for name in (LEX, XID, BIAS):
        rec = selected(folder, deps, name, None if name == XID else args, cfg)
        w.check(rec["graph_id"] == owner(cfg, name), "crossed graph producer")
        receipts.append(rec)
    w.check(receipts[0]["xid"] == receipts[1]["metadata"], "wrong lexer dependency")
    row["imports"] = {
        name: rec["archive"] for name, rec in zip((LEX, XID, BIAS), receipts)
    }
    env = cfg["program_env"].copy()
    if "graph_id" in cfg:
        keys = [r["product"] for r in receipts]
        if cfg.get("fault") == "changed":
            keys[2] = f"{int(keys[2], 16) ^ 1:016x}"
        # The producer receipts supply the inner identity independently of
        # whole-client's socket routing. Siblings may have identical code.
        env["GPU_GRAPH_OWNER"] = str(cfg["graph_id"])
        if cfg.get("fault") == "header":
            env["GPU_GRAPH_OWNER"] = str(cfg["redirect"])
        elif "redirect" in cfg:
            env["GPU_GRAPH_ID"] = str(cfg["redirect"])
        if cfg.get("fault") == "header":
            env["RUSTC_GPU_BACKEND"] = str(Path(__file__).resolve())
        env["GPU_GRAPH_MEMBERS"] = ",".join(keys)
    cmd = [cfg["fork"], *args, "--sysroot", cfg["sysroot"]]
    return w.run(folder, row, "program", cmd, env)


def crossed_frame():
    """Negative control. Keep the correct transport ID but use the other live graph in the PIE header."""
    import struct

    folder = Path(os.environ["GRAPH_ATTEMPT"])
    cfg = load(folder / "config.json")
    data = sys.stdin.buffer.read()
    magic, words, size, graph = struct.unpack_from("<4I", data)
    w.check(
        cfg.get("fault") == "header"
        and magic == 0x32454950
        and words * 4 == size + 48 == len(data)
        and graph == cfg["redirect"] != cfg["graph_id"],
        "bad header control",
    )
    with (folder / "crossed.pie").open("xb") as f:
        f.write(data)
    # whole-client writes ipc::Frame.pad from GPU_GRAPH_ID. It sends stdin verbatim.
    env = cfg["program_env"]
    result = subprocess.run(
        [env["RUSTC_GPU_BACKEND"]], input=data, env={**os.environ, **env}, timeout=30
    )
    return result.returncode


def main(stock, *args):
    folder = Path(os.environ["GRAPH_ATTEMPT"])
    cfg = load(folder / "config.json")
    w.check(stock == cfg["stock"], stock)
    server = SimpleNamespace(**cfg["server"])
    w.check(Path(f"/proc/{server.pid}/exe").samefile(cfg["worker"]), "wrong worker")
    deps = Path(args[args.index("--out-dir") + 1])
    w.check(str(deps) == cfg["deps"], deps)
    name = args[args.index("--crate-name") + 1]
    # Cargo compares the tracked source settings on subsequent dependency
    # builds. Do not select the same backend for the lexer and executable.
    for key in cfg["selectors"]:
        if key not in ("GPU_WHOLE_SERVER", "GPU_WHOLE_DIGEST", "GPU_WHOLE_SOCKET"):
            os.environ.pop(key, None)
    row = dict(
        begin_ns=clock(), cwd=os.getcwd(), args=args, graph_id=cfg.get("graph_id")
    )
    try:
        if name in (XID, BIAS):
            result = scalar_or_bundle(folder, cfg, row, name, deps, args)
        elif name == LEX:
            result = publish(folder, cfg, row, deps, args, server)
        elif name == BIN:
            result = compile_binary(folder, cfg, row, deps, args, server)
        else:
            raise RuntimeError(f"unselected crate {name}")
    except w.CompilerError as e:
        sys.stderr.buffer.write(e.diagnostics)
        return 1
    row["end_ns"] = clock()
    write(folder / (name + ".json"), row)
    sys.stdout.buffer.write(result.stdout)
    sys.stderr.buffer.write(result.stderr)
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 1:
        sys.exit(crossed_frame())
    sys.exit(main(*sys.argv[1:]))
