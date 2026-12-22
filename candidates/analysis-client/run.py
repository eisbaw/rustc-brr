"""TASK-084. Ordinary Cargo caller and signature-edit journey through HIR4."""
from pathlib import Path
import json
import os
import random
import re
import shutil
from statistics import median
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / n) for n in ("analysis-rlib", "whole-instances")]
import run as library
from run import STOCK, FORK, control, require, sha, write
from probe import require_trap
import corpus

MODES = ("stock", "disabled", "cpu", "gpu")
NATIVE = {"cpu", "gpu"}
BUILD = corpus.build_command("client", "release")
CLIENT = """
use subject::{is_whitespace, mix};

fn main() {
    let v = std::hint::black_box(123u64);
    let count = (char::MIN..=char::MAX).filter(|c| is_whitespace(*c)).count();
    println!("{} {} {}", count, mix(v), mix(u64::MAX));
}
"""


def workspace(root):
    work = root / "workspace"
    (work / "subject").mkdir(parents=True)
    (work / "Cargo.toml").write_text("""
[package]
name = "client"
edition = "2021"
version = "0.1.0"
[workspace]
members = ["subject"]
[[bin]]
name = "client"
path = "main.rs"
[dependencies]
subject = { path = "subject" }
[profile.release]
panic = "abort"
codegen-units = 1
incremental = false
""")
    (work / "subject/Cargo.toml").write_text("""
[package]
name = "subject"
version = "0.1.0"
edition = "2021"
[lib]
path = "lib.rs"
crate-type = ["rlib"]
""")
    (work / "main.rs").write_text(CLIENT)
    (work / "subject/lib.rs").write_text(library.subject())
    subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=work, check=True)
    return work


def edit(work, step):
    source, client = work / "subject/lib.rs", work / "main.rs"
    if step == "broken":
        require(client.read_text() == CLIENT, "caller changed before API break")
        source.write_text(source.read_text().replace("mix(x:u64)", "mix(x:u64,delta:u64)")
                          .replace("x + 1u64", "x + delta"))
    if step == "repair":
        client.write_text(CLIENT.replace("mix(v)", "mix(v, 7)").replace("mix(u64::MAX)", "mix(u64::MAX, 7)"))


def settings(target, folder, mode, worker, fault):
    env = {k: v for k, v in corpus.build_env(target).items()
           if not k.startswith(("RUSTC", "GPU_", "HIR_"))}
    env.update(RUSTC=str(FORK if mode == "disabled" else STOCK), RUSTFLAGS="-Zcross-crate-inline-threshold=never")
    if mode in NATIVE:
        env.update(library.settings(worker, mode), RUSTC_WRAPPER=str(HERE / "wrapper.sh"),
                   HIR_STOCK=str(STOCK), HIR_FORK=str(FORK), HIR_ATTEMPT=str(folder), HIR_FAULT=fault,
                   HIR_SYSROOT=str(FORK.parents[1] if fault == "wrong" else control.SYSROOT),
                   GPU_ANALYSIS_INPUT=str(folder / "input"), GPU_ANALYSIS_DUMP=str(folder / "reply"))
    return env


def verify_worker(path, expected):
    actual = sha(path.read_bytes())
    require(actual == expected, f"worker changed at {path}, expected {expected}, got {actual}")


def inspect_worker(folder, archive, mode, edited, log):
    req, reply = ((folder / name).read_bytes() for name in ("input", "reply"))
    obj = library.member(archive)
    scope = req[24:56].decode()
    require(req[:24] == struct.pack("<4s5I", b"HIR4", len(req)//4, len(req)-56, 32, 0, 0)
            and req[56:60] == b"QIN4" and reply[:36] == req[24:56] + struct.pack("<I", 2)
            and reply[132:] == obj, "worker framing or archive differs")
    require(struct.unpack_from("<I", reply, 36 + 48 + 8)[0] == 1 + edited, "wrong mix arity")
    info = library.traces.digest
    receipt = f"GPU receipt crate=subject request={info(req)[::-1].hex()} object={info(obj)[::-1].hex()}"
    require(log.count(receipt) == 1 and log.count(f"analysis backend={mode} bodies=2") == 1
            and f"scope={scope} exports=2 bodies=0 mir_keys=0 linked=1" in log, log[-1600:])
    phases = {k: float(v) for k, v in re.findall(r"(\w+_us)=([\d.]+)", log)}
    require({"pack_us", "setup_us", "region_us", "worker_us", "decode_us", "metadata_us", "archive_us"}
            <= phases.keys(), log[-1600:])
    return dict(request=sha(req), response=sha(reply), elf=sha(obj), phases_us=phases,
                symbols=[f"gq{scope}_is_whitespace", f"gq{scope}_mix"])


def check_dispatch(folder, dirty, fault):
    names = {p.stem for p in folder.glob("*.dispatch")}
    require(names == dirty, (folder, names, dirty))
    for name in names:
        cmd = (folder / f"{name}.dispatch").read_bytes().decode().rstrip("\0").split("\0")
        require(cmd[0] == str(FORK if name == "subject" else STOCK), cmd)
    dispatched = "subject" in names and not fault
    for name in ("input", "reply"):
        require((folder / name).exists() == dispatched, f"wrong dispatch {folder}/{name}")


def attempt(work, folder, target, step, mode, expected_worker, *, fault="", trace=False):
    folder.mkdir(parents=True)
    worker = work.parent / "worker"
    env = settings(target, folder, mode, worker, fault)
    cmd = BUILD
    if trace:
        cmd = ["strace", "-f", "-s", "1024", "-e", "trace=execve", "-o", folder / "exec", *cmd]
    begin = time.monotonic_ns()
    if mode in NATIVE:
        verify_worker(worker, expected_worker)
    result = subprocess.run(cmd, env=env, cwd=work, capture_output=True, timeout=90)
    end = time.monotonic_ns()
    (folder / "cargo.jsonl").write_bytes(result.stdout)
    (folder / "cargo.stderr").write_bytes(result.stderr)
    log = result.stderr.decode()
    broken = step == "broken"
    expected = 101 if broken or fault else 0
    require(result.returncode == expected and "jobserver" not in log, (folder, result.returncode, log[-1700:]))
    messages = [json.loads(line) for line in result.stdout.splitlines()]
    require(messages[-1] == dict(reason="build-finished", success=expected == 0), folder)
    artifacts = {m["target"]["name"]: m for m in messages if m["reason"] == "compiler-artifact"}
    dirty = dict(clean={"subject", "client"}, broken={"subject", "client"}, repair={"client"}, noop=set())[step]
    if fault:
        dirty = {"subject"}
    if mode in NATIVE:
        verify_worker(worker, expected_worker)
        check_dispatch(folder, dirty, fault)
    row = dict(wall_us=(end-begin)/1000, exit=result.returncode, dirty=sorted(dirty),
               source=sha((work / "subject/lib.rs").read_bytes()), client=sha((work / "main.rs").read_bytes()))
    if fault:
        msg = {"missed": "CPU crate parsing forbidden", "wrong": "E0514"}[fault]
        require(msg in log and not artifacts and not list(target.rglob("libsubject*.rlib")), log[-1500:])
        return dict(row, fault=msg)
    if broken:
        require("E0061" in log and "mix" in log, log[-1500:])
    require(set(artifacts) == ({"subject"} if broken else {"subject", "client"}), folder)
    for name, item in artifacts.items():
        require(item["fresh"] == (name not in dirty), (folder, name, item["fresh"]))
    archive, = [Path(p) for p in artifacts["subject"]["filenames"] if p.endswith(".rlib")]
    row["archive"] = sha(archive.read_bytes())
    if mode in NATIVE and "subject" in dirty:
        row.update(inspect_worker(folder, archive, mode, broken, log))
        if trace:
            executed = re.findall(r'execve\("([^"]+)"[^\n]*?= 0', (folder / "exec").read_text())
            require(executed.count(str(worker)) == 1, (folder, executed))
            row["execs"] = executed
    if not broken:
        binary = Path(artifacts["client"]["executable"])
        output = subprocess.check_output([binary], timeout=30)
        require(output == (b"11 124 0\n" if step == "clean" else b"11 130 6\n"), (folder, output))
        row.update(binary=sha(binary.read_bytes()), output=output.decode().strip())
        if mode in NATIVE:
            row["linked"] = library.symbols(binary, "-g")
            if step == "clean":
                require(row["linked"] == row["symbols"], folder)
            if trace or step == "repair":
                row["probes"] = [require_trap(binary, folder / f"trap-{i}", sym)
                                 for i, sym in enumerate(row["linked"])]
    write(folder / "result.json", row)
    return row


def replacement(work, root, worker_hash):
    """Refuse a different binary at the pinned worker path even if Cargo sees a fresh target."""
    worker = root / "worker"
    backup = root / "worker-original"
    worker.rename(backup)
    try:
        # Keep size and timestamps intact so even a metadata-preserving edit
        # must trip the launcher's content check before reusing a target.
        data = bytearray(backup.read_bytes())
        data[-1] ^= 1
        worker.write_bytes(data)
        shutil.copystat(backup, worker)
        folder = root / "replacement"
        try:
            attempt(work, folder, root / "gpu-target", "noop", "gpu", worker_hash)
        except RuntimeError as error:
            require("worker changed at" in str(error) and not list(folder.iterdir()), str(error))
            return dict(reason=str(error), substitute=sha(data))
        raise RuntimeError("unverified replacement accepted")
    finally:
        backup.replace(worker)


def verify_rows(rows, field):
    cpu, gpu = rows["cpu"], rows["gpu"]
    for key in ("request", "response", "elf", "symbols"):
        require(cpu[key] == gpu[key], (field, key))
    for key in ("source", "client"):
        require(len({r[key] for r in rows.values()}) == 1, (field, key))


def timings(work, root, worker_hash):
    rng = random.Random(84)
    pairs = []
    for i in range(6):
        group = root / f"clean-{i}"
        rows = {}
        for mode in rng.sample(MODES, len(MODES)):
            target = group / f"{mode}-target"
            require(not target.exists(), f"dirty target {target}")
            rows[mode] = attempt(work, group / mode, target, "clean", mode, worker_hash)
        verify_rows(rows, group)
        pairs.append(rows)
        print(group.name, {k: v["wall_us"] for k, v in rows.items()}, flush=True)
    medians = {m: median(r[m]["wall_us"] for r in pairs[1:]) for m in MODES}
    ratios = {m: median(r[m]["wall_us"]/r["gpu"]["wall_us"] for r in pairs[1:])
              for m in ("stock", "disabled", "cpu")}
    phases = {m: {k: median(r[m]["phases_us"][k] for r in pairs[1:]) for k in pairs[0][m]["phases_us"]}
              for m in NATIVE}
    print("median us", medians, "paired ratios to CUDA", ratios, flush=True)
    return dict(pairs=pairs, wall_us=medians, ratios=ratios, phases_us=phases)


def journey(work, root, worker_hash):
    rows = {}
    for step in ("clean", "broken", "repair", "noop"):
        edit(work, step)
        group = rows[step] = {}
        for mode in MODES:
            capture = step == "clean" and mode == "gpu"
            folder = root / "capture" if capture else root / step / mode
            group[mode] = attempt(work, folder, root / f"{mode}-target", step, mode,
                                  worker_hash, trace=capture)
        if step in ("clean", "broken"):
            verify_rows(group, step)
    for mode in MODES:
        clean, broken, repair, noop = (rows[s][mode] for s in rows)
        require(clean["archive"] != broken["archive"] == repair["archive"] == noop["archive"]
                and clean["binary"] != repair["binary"] == noop["binary"]
                and clean["client"] == broken["client"] != repair["client"] == noop["client"]
                and clean["source"] != broken["source"] == repair["source"] == noop["source"], mode)
        if mode in NATIVE:
            require(clean["symbols"] != broken["symbols"] == repair["linked"] == noop["linked"], mode)
    return rows


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="analysis-client-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    worker = library.build_worker(root)
    work = workspace(root)
    worker_hash = sha(worker.read_bytes())
    info.update(worker=worker_hash, wrapper=sha((HERE / "wrapper.sh").read_bytes()),
                build=BUILD, lock=sha((work / "Cargo.lock").read_bytes()))
    write(root / "identity.json", info)
    report = timings(work, root, worker_hash)
    write(root / "timing.json", report)
    report["journey"] = journey(work, root, worker_hash)
    report["faults"] = {name: attempt(work, root / name, root / f"{name}-target",
                                      "clean", "gpu", worker_hash, fault=name)
                        for name in ("missed", "wrong")}
    report["replacement"] = replacement(work, root, worker_hash)
    report["device"] = library.traces.profile(root, worker)
    write(root / "results.json", report)
    print("Cargo edits, execution, dispatch and freshness checks passed", flush=True)


if __name__ == "__main__":
    main()
