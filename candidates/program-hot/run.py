"""Measure GPU7 code selection against the original Cargo archives, outside Cargo."""

from collections import Counter
from contextlib import ExitStack
from pathlib import Path
import os
import random
import re
import runpy
import shutil
from statistics import median
import subprocess
import sys
import tempfile
from time import monotonic_ns as clock

from sample import build_sampler, sample

HERE = Path(__file__).resolve().parent
p = runpy.run_path(str(HERE.parent / "original-program/run.py"))["program"]
import probes  # noqa: E402

require = p.require
digest = p.wrapper.digest
runs = p.control.ROOT / "runs"
workers = runs / "program-hot"
frozen = "fn main() { let answer = 42; }"
cases = {
    "startup": "",
    "frozen": frozen,
    "scaled": (frozen + " ") * 2048,
    "unicode": "fn ωμέγα() { let café42 = αβ; } " * 1024,
}
selectors = ("base", "hot")
devices = ("cpu", "gpu")


def retain(origin, info):
    r = p.read(origin / "results.json")
    old = p.read(origin / "identity.json")
    require(
        r["checkout"]["pristine"]
        and old["parent_revision"] == r["checkout"]["parent"]
        and old["fork"] == info["fork"]
        and old["sysroot_sha256"] == info["sysroot_sha256"],
        "wrong replay",
    )
    ref = r["traces"]["resolved"]["row"]
    job = p.read(origin / "attempts" / ref["tag"] / "compiler.dispatch")
    require(
        job["command"][job["command"].index("--out-dir") + 1]
        == str(origin / "targets" / ref["tag"] / "release/deps"),
        job,
    )
    require(
        (origin / "project/compiler/src/main.rs").read_bytes()
        == (p.cargo.corpus.SUITE / "compiler/src/main.rs").read_bytes(),
        "changed source",
    )
    oracle = origin / "targets/steady-0-stock/release/compiler"
    require(digest(oracle) == r["steady"][0]["stock"]["binary"], oracle)
    for lexer, tag in (("stock", "steady-0-stock"), ("resolved", ref["tag"])):
        deps = origin / "targets" / tag / "release/deps"
        proof = r["proof"][lexer + "-native"]
        require(proof["deps"] == {k: digest(deps / k) for k in proof["deps"]}, lexer)
        if lexer != "stock":
            (lib,) = deps.glob("librustc_lexer-*.rlib")
            require(
                digest(lib) == ref["import"]["archive"]
                and digest(lib.with_suffix(".rmeta")) == ref["import"]["metadata"],
                lib,
            )
    return r, ref, job, oracle


def run_binary(exe, text):
    begin = clock()
    res = subprocess.run([exe, text], env={}, capture_output=True, timeout=10)
    elapsed = clock() - begin
    require(res.returncode == 0 and not res.stderr, (exe, res.stderr[:180]))
    return elapsed, int(res.stdout)


def load_sample():
    return p.control.output(
        "nvidia-smi",
        "--query-gpu=timestamp,utilization.gpu,clocks.sm,temperature.gpu,power.draw",
        "--format=csv",
    )


def disassemble(obj, d):
    asm = subprocess.check_output(["objdump", "-d", obj], text=True)
    (d / "disassembly").write_text(asm)
    names = Counter(re.findall(r"^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+(\S+)", asm, re.M))
    require(names["ret"] > 0, d)
    return dict(
        instructions=names.total(), opcodes=dict(names), size=obj.stat().st_size
    )


def capture(origin, root, lexer, mode):
    d = root / (lexer + "-" + mode)
    d.mkdir()
    raw = (origin / "proof" / lexer / "native/request").read_bytes()
    proc = subprocess.run(
        [workers / (mode + "-cpu")],
        input=raw,
        env=dict(p.cargo.delivery.build_env(d), GPU_SSA_MASK="31"),
        capture_output=True,
        check=True,
    )
    (d / "log").write_bytes(proc.stderr)
    obj = d / "consumer.o"
    obj.write_bytes(proc.stdout[:-16])
    key = f"{probes.checksum(raw):016x}"
    product = f"{probes.checksum(obj.read_bytes()):016x}"
    if mode == "base":
        require(
            (origin / "proof" / lexer / "native/reply").read_bytes() == proc.stdout,
            "different baseline",
        )
    return dict(request=key, object=product, sha256=digest(obj), **disassemble(obj, d))


def main(origin):
    info = p.control.preflight()
    info["candidate"] = p.control.verified_candidate(p.FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="program-hot-", dir=runs))
    print(root, flush=True)
    r, ref, job, oracle = retain(origin, info)
    expected = {k: run_binary(oracle, v)[1] for k, v in cases.items()}
    require(expected["frozen"] == 16 and expected["scaled"] == 30721, expected)
    result = dict(
        origin=origin,
        source=digest(origin / "results.json"),
        identity=info,
        reference=ref,
        expected=expected,
        tools={},
        objects={},
        trials=[],
        services={},
        profiles={},
        load=[],
    )
    servers = {}
    paths = {}
    original = Path(job["cwd"])
    edit = root / "edit"
    shutil.copytree(original / "compiler/src", edit / "compiler/src")
    delta = p.cargo.corpus.edit(edit, "compiler", "leaf")
    cleanup = root / "cleanup"
    (cleanup / "compiler/src").mkdir(parents=True)
    shutil.copyfile(
        origin / "proof/typed/cleanup/cleanup.rs", cleanup / "compiler/src/main.rs"
    )
    rng = random.Random(157)

    def build(group, name, src):
        lexer, selector = name.split("/", 1)
        d = root / group / name
        d.mkdir(parents=True)
        args = [
            a.replace("/targets/" + ref["tag"] + "/", "/targets/steady-0-stock/")
            if lexer == "stock"
            else a
            for a in job["command"]
        ]
        args[args.index("--out-dir") + 1] = str(d)
        env = p.cargo.delivery.build_env(d)
        extra = {}
        if selector != "stock":
            args[0] = str(p.FORK)
            args += ["--sysroot", str(p.control.SYSROOT)]
            if selector == "llvm":
                extra = p.program_env("llvm")
            else:
                srv = servers[selector]
                srv.check_identity()
                n = len(srv.rows())
                extra = p.program_env(
                    workers / (selector.split("-")[0] + "-client"), srv
                )
        env.update(extra)
        begin = clock()
        proc = subprocess.run(args, cwd=src, env=env, capture_output=True, timeout=90)
        cost = clock() - begin
        (d / "err").write_bytes(proc.stderr)
        require(not proc.returncode, (d, proc.stderr[-750:]))
        (exe,) = [x for x in d.glob("compiler-*") if not x.suffix]
        row = dict(
            command=args,
            cwd=src,
            env=extra,
            compile_ns=cost,
            binary=digest(exe),
            bytes=exe.stat().st_size,
        )
        log = proc.stderr.decode()
        if selector in servers:
            receipts = [
                p.resident.fields(line[4:])
                for line in log.splitlines()
                if line.startswith("GPU receipt ")
            ]
            physical = row["physical"] = srv.completed(n + 1)[-1]
            p.resident.verify([physical], log, receipts, expected_flags=248)
            if src == original:
                obj = result["objects"][lexer + "-" + selector.split("-")[0]]
                require(all(obj[k] == physical[k] for k in ("request", "object")), d)
        else:
            require("GPU receipt" not in log and "GPU resident" not in log, d)
        if src == cleanup:
            row["panic"] = probes.panic(d, exe, True)
        else:
            row["panic"] = probes.panic(d, exe)
            for key in ("frozen", "unicode"):
                require(
                    run_binary(exe, cases[key])[1]
                    == expected[key] + (delta if src == edit else 0),
                    d,
                )
        p.write(d / "result.json", row)
        return exe, row

    with ExitStack() as stack:
        for mode in selectors:
            version = p.resident.sha(
                f"program-hot/{mode}/{p.control.worker_sources()}".encode()
            )
            for dev in (*devices, "client"):
                k = mode + "-" + dev
                binary = workers / k
                require(p.control.output(binary, "--version") == version, k)
                result["tools"][k] = dict(version=version, sha256=digest(binary))
                if dev == "client":
                    continue
                if dev == "cpu":
                    require(
                        not re.search(
                            "nvidia|cuda", p.control.output("ldd", binary), re.I
                        ),
                        k,
                    )
                srv = servers[k] = stack.enter_context(
                    p.resident.Service(
                        root / k,
                        slots=1,
                        warm=True,
                        executable=binary,
                        experiment_version=version,
                    )
                )
                result["services"][k] = srv.stats
            for lexer in ("stock", "resolved"):
                result["objects"][lexer + "-" + mode] = capture(
                    origin, root, lexer, mode
                )
        for lexer in ("stock", "resolved"):
            require(
                result["objects"][lexer + "-hot"]["sha256"]
                != result["objects"][lexer + "-base"]["sha256"],
                ("unchanged object", lexer),
            )
        names = [
            lexer + "/" + consumer
            for lexer in ("stock", "resolved")
            for consumer in ("stock", "llvm", *servers)
        ]
        for trial in range(4):
            result["load"].append(load_sample())
            group = {}
            for name in rng.sample(names, len(names)):
                exe, row = build(str(trial), name, original)
                if trial:
                    require(digest(paths[name]) == row["binary"], name)
                paths[name] = exe
                group[name] = row
            require(group["stock/stock"]["binary"] == digest(oracle), "changed stock")
            require(
                group["resolved/base-gpu"]["binary"] == ref["binary"], "changed native"
            )
            for lexer in ("stock", "resolved"):
                for m in selectors:
                    a, b = [group[lexer + "/" + m + "-" + dev] for dev in devices]
                    require(a["binary"] == b["binary"], m)
            result["trials"].append(group)
            p.write(root / "progress.json", result)
            print("consumer group", trial, flush=True)
        for src in (edit, cleanup):
            for dev in devices:
                _, diagnostic = build(src.name + "-probe", "resolved/hot-" + dev, src)
                previous = result.setdefault("probes", {}).setdefault(
                    src.name, diagnostic["binary"]
                )
                require(previous == diagnostic["binary"], (src, dev))

    for name, srv in servers.items():
        events = srv.rows()
        require(len(events) == 8 + (2 if name.startswith("hot") else 0), name)
        counters = p.resident.counter_rows(
            (srv.path / "stderr").read_text(), name.split("-")[-1], events
        )
        result["services"][name]["counters"] = counters
    affinity = os.sched_getaffinity(0)
    try:
        os.sched_setaffinity(0, {6})
        for i, group in enumerate(result["trials"]):
            result["load"].append(load_sample())
            for name in rng.sample(names, len(names)):
                (exe,) = [
                    f for f in (root / str(i) / name).glob("compiler-*") if not f.suffix
                ]
                require(digest(exe) == group[name]["binary"], name)
                times = group[name]["runtime"] = {}
                for k, v in cases.items():
                    times[k] = []
                    for _ in range(6):
                        ns, value = run_binary(exe, v)
                        require(value == expected[k], (name, k, value))
                        times[k].append(ns)
        so = build_sampler(root)
        for k in (
            "stock/stock",
            "resolved/llvm",
            "stock/base-gpu",
            "stock/hot-gpu",
            "resolved/base-gpu",
            "resolved/hot-gpu",
        ):
            result["profiles"][k] = sample(
                paths[k], so, cases["scaled"], f"{expected['scaled']}\n".encode(), 60
            )
            require(
                result["profiles"][k]["sha256"] == result["trials"][-1][k]["binary"], k
            )
    finally:
        os.sched_setaffinity(0, affinity)
    summary = result["medians"] = {}
    for name in names:
        groups = result["trials"][1:]

        def mid(f):
            return median(f(g[name], g) for g in groups)

        def elapsed(row, k):
            return median(row["runtime"][k][1:])

        m = summary[name] = dict(compile_ms=mid(lambda row, g: row["compile_ns"] / 1e6))
        if name.split("/")[1] in servers:
            m["worker_us"] = mid(
                lambda row, g: row["physical"]["complete"] - row["physical"]["begin"]
            )
        for k in cases:
            m[k] = dict(
                ms=mid(lambda row, g: elapsed(row, k) / 1e6),
                ratio=mid(
                    lambda row, g: elapsed(row, k) / elapsed(g["stock/stock"], k)
                ),
            )
        print(name, m["compile_ms"], m["scaled"], flush=True)
    require(
        p.control.inputs() == {k: info[k] for k in p.control.inputs()},
        "compiler changed",
    )
    retain(origin, info)
    p.write(root / "results.json", result)
    print(root / "results.json")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
