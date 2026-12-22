"""GX10 raw-source screen. All workers finish before private stock comparison."""

from pathlib import Path
import os
import json
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from statistics import median

import client
import verify

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-source"))
import run as raw  # noqa: E402
from run import control, require, write, sha, unicode_source  # noqa: E402

OUT = raw.ROOT / "runs/lexer-front"
MODES = ["cpu-indexed", "parallel"]


def edited(root, source):
    folders = dict(raw.variants(root, source))

    def edit(case, file, before, after):
        if case not in folders:
            folders[case] = root / case
            shutil.copytree(source, folders[case] / "src")
        path = folders[case] / "src" / file
        s = path.read_text()
        require(s.count(before) == 1, before)
        path.write_text(s.replace(before, after))

    n = secrets.randbelow(3000) + 130
    edit(
        "control",
        "unescape.rs",
        "x <= 0x7F",
        f"if x == 0 {{ return false; }}\n    x <= {n}",
    )
    edit("predicate", "unescape.rs", r"b != b'\r'", r"b != b'!'")
    # Change a public function signature, adapting every use inside the crate.
    lib = (source / "lib.rs").read_text()
    old = lib[
        lib.index("pub fn is_id_start") : lib.index(
            "/// True if `c` is valid as a non-first"
        )
    ]
    body = old.split("{", 1)[1].rsplit("}", 1)[0].strip()
    new = lib.replace("is_id_start(", "start_bool(").replace(
        "UnicodeXID::start_bool(", "UnicodeXID::is_id_start("
    )
    new = new.replace(
        old.replace("is_id_start(", "start_bool(").replace(
            "UnicodeXID::start_bool(", "UnicodeXID::is_id_start("
        ),
        "pub fn is_id_start(c: char) -> u32 { ("
        + body
        + ") as u32 }\npub fn start_bool(c: char) -> bool { is_id_start(c) != 0 }\n",
    )
    edit("public", "lib.rs", lib, new)
    return folders, n


def trap(folder, worker=OUT):
    # Capture all opens and process creations on a cold and two warm
    # compilations. Do this separately from timing and before any oracle.
    marker = folder / "forbidden"
    guard = folder / "no-rustc"
    guard.write_text('#!/bin/sh\ntouch "' + str(marker) + '"\nexit 113\n')
    guard.chmod(0o700)
    env = dict(
        raw.ENV,
        RUSTC=str(guard),
        RUSTC_WRAPPER=str(guard),
        RUSTC_WORKSPACE_WRAPPER=str(guard),
        GPU_WHOLE_SOCKET=str(marker),
        RUSTC_GPU_BACKEND=str(guard),
    )
    path = folder / "events.log"
    subprocess.run(
        [
            "strace",
            "-f",
            "-e",
            "trace=execve,execveat,open,openat,connect",
            "-s",
            "512",
            "-o",
            path,
            worker / "gpu",
            folder / "src",
            folder / "trapped.bin",
            "3",
        ],
        cwd=folder,
        env=env,
        check=True,
        capture_output=True,
        timeout=60,
    )
    events = path.read_text().splitlines()
    calls = [line for line in events if re.search(r"\bexecve(at)?\(", line)]
    require(
        len(calls) == 1 and str(worker / "gpu") in calls[0] and not marker.exists(),
        calls,
    )
    require(
        (folder / "trapped.bin").read_bytes() == (folder / "parallel.bin").read_bytes(),
        "trapped result",
    )
    require(
        not any(
            re.search(r"\.qin|\.rmeta|\.rlib|rustc_driver|no-rustc|forbidden", line)
            for line in events
        ),
        "host answer access",
    )
    for name in raw.FILES:
        require(sum(str(folder / "src" / name) in line for line in events) == 3, name)
    return dict(processes=len(calls), source_opens=9, events=len(events))


def thir(folder, xid):
    cmd = [
        control.RUSTC,
        "--edition=2018",
        "--crate-type=rlib",
        "--crate-name=rustc_lexer",
        "--cap-lints=allow",
        "-O",
        "--extern",
        f"unicode_xid={xid}",
        folder / "src/lib.rs",
        "-Zunpretty=thir-flat",
    ]
    p = subprocess.run(
        cmd,
        cwd=folder,
        env=dict(raw.ENV, RUSTC_BOOTSTRAP="1"),
        capture_output=True,
        check=True,
        timeout=90,
    )
    (folder / "thir.out").write_bytes(p.stdout)
    return parse_thir(p.stdout.decode())


def parse_thir(text):
    return {
        int(s.split(":")[1].split()[0]): s
        for s in re.split(r"(?=^DefId\()", text, flags=re.M)
        if s.startswith("DefId(")
    }


def screen(
    *,
    worker=OUT,
    edits=edited,
    decode=verify.decode,
    compare=verify.compare,
    caller=client.test,
    extra=5,
    response=verify.SIZE,
    required=11,
    abi="private scalar u32, external UnicodeXID supplied at final link by stock Rust",
    trap_edits=(),
):
    root = Path(tempfile.mkdtemp(dir=worker.parent, prefix=worker.name + "-"))
    print(root)
    identity = control.preflight()
    cpus = os.sched_getaffinity(0)
    core = max(
        cpus,
        key=lambda i: int(
            Path(f"/sys/devices/system/cpu/cpu{i}/cpu_capacity").read_text()
        ),
    )
    identity.update(core=core)
    write(root / "identity.json", identity)
    source = unicode_source("rustc_lexer", "0.1.0").parent
    cases, n = edits(root, source)
    report = dict(
        cases={},
        cutoff=n,
        workers={m: sha((worker / m).read_bytes()) for m in ("cpu", "gpu")},
        inputs=[
            "three raw sources in fixed order",
            "four byte offsets",
            "release cfg and builtin rules",
            "pinned UnicodeXID predicate signatures, no implementations",
        ],
        complete=False,
        abi=abi,
        original_rust_metadata=False,
    )
    os.sched_setaffinity(0, {core})
    for case, folder in cases.items():
        groups = []
        files = raw.inputs(folder / "src")
        for group in range(5 if case == "original" else 1):
            trial = root / f"group-{group}" if group else folder
            if group:
                shutil.copytree(folder / "src", trial / "src")
            order = MODES if (group % 2) == 0 else MODES[::-1]
            trial_data = {
                m: raw.launch(
                    m,
                    trial,
                    12 if case == "original" else 3,
                    output=worker,
                    response=response,
                )
                for m in order
            }
            require(
                all(
                    (trial / (m + ".bin")).read_bytes()
                    == (folder / "parallel.bin").read_bytes()
                    for m in MODES
                ),
                case,
            )
            groups.append(trial_data)
        r = decode(raw, folder, "parallel")
        require(bool(r["error"]) == (case in raw.INVALID), (case, r["error"]))
        write(folder / "product.json", r)
        row = report["cases"][case] = dict(
            sha256=[sha(f) for f in files],
            response=sha((folder / "parallel.bin").read_bytes()),
            groups=groups,
            **{k: v for k, v in r.items() if k != "owners"},
        )
        if case == "original":
            row["warm_us"] = {
                m: median(g[m]["median_ns"] for g in groups[1:]) / 1000 for m in MODES
            }
            print("warm us", row["warm_us"])
            require(r["body_count"] == 74 and r["accepted"] >= required, "coverage")
        print(case, row.get("parsed"), r["accepted"], r["blocked"], r["error"])
    report["trap"] = trap(cases["original"], worker)
    if trap_edits:
        report["edit_traps"] = {case: trap(cases[case], worker) for case in trap_edits}
    report["trace"] = raw.profile(
        root,
        "parallel",
        output=worker,
        response=response,
        extra=extra,
        reference="cpu-indexed",
    )
    write(root / "workers.json", report)
    os.sched_setaffinity(0, cpus)
    xid = root / "libunicode_xid.rlib"
    raw.stock(
        root,
        "xid",
        [
            control.RUSTC,
            "--edition=2015",
            "--crate-name=unicode_xid",
            "--crate-type=lib",
            "-O",
            "-Cembed-bitcode=no",
            "--cfg",
            'feature="default"',
            unicode_source("unicode-xid", "0.2.6"),
            "-o",
            xid,
        ],
    )
    for case, folder in cases.items():
        row = report["cases"][case]
        require(row["sha256"] == [sha(f) for f in raw.inputs(folder / "src")], case)
        r = json.loads((folder / "product.json").read_text())
        row["stock"] = raw.compare_stock(case, folder, xid, r)
        if case in raw.INVALID:
            continue
        stock = json.loads((folder / "stock.json").read_text())
        row["verified"] = compare(raw, folder, r, stock, thir(folder, xid))
        row["client"] = caller(raw, case, folder, r, xid, stock)
        print(case, "stock checked", len(row["verified"]), row["client"]["observed"])
    original = report["cases"]["original"]
    for case in ("change", "control", "predicate", "public"):
        row = report["cases"][case]
        require(row["object"] != original["object"], case)
        if case != "public":
            require(row["client"]["observed"] != original["client"]["observed"], case)
    require(
        report["cases"]["public"]["verified"]["is_id_start"]["signature"] == [3, 5],
        "public type",
    )
    require(
        report["workers"]
        == {m: sha((worker / m).read_bytes()) for m in ("cpu", "gpu")},
        "worker changed",
    )
    write(root / "results.json", report)
    print(root / "results.json")


if __name__ == "__main__":
    screen()
