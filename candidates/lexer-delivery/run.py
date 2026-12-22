"""Exploratory Cargo delivery of the typed first_token graph on GX10."""
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import random
import re
import shutil
import socket
from statistics import median
import subprocess
import sys
import tempfile
import threading
import time

HERE = Path(__file__).resolve().parent
TOKEN = HERE.parent / "lexer-token"
spec = importlib.util.spec_from_file_location("tokens", TOKEN / "run.py")
tokens = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tokens)
from inputs import invoke, write, STOCK, FORK, require, control, sha, unicode_source
from image import Image
import corpus

CLIENT = "token-client"
UNITS = {"unicode_xid", "rustc_lexer", "token_client"}
BUILD = corpus.build_command(CLIENT, "release")
CLOCK = time.monotonic_ns


def setup(root):
    work = root / "project"
    src = work / "src"
    src.mkdir(parents=True)
    for name in ("Cargo.toml", "Cargo.lock"):
        shutil.copyfile(HERE / (name + ".in"), work / name)
    # Share the independent Rust oracle and inputs. No cfg, ffi or native
    # symbols from the private test caller reach the ordinary Cargo client.
    text = (TOKEN / "caller.rs").read_text()
    caller = text.split("#[cfg(not(pristine))]")[0].replace("#[cfg(pristine)]", "")
    caller += text[text.index("fn main()"):]
    require("gpu_" not in caller and "extern" not in caller, "non-stock client")
    (src / "main.rs").write_text(caller)
    lib = unicode_source("rustc_lexer", "0.1.0")
    unicode_source("unicode-xid", "0.2.6")
    shutil.copytree(lib.parents[1], work / "rustc_lexer")
    return work / "rustc_lexer/src/lib.rs"


def build_env(target):
    env = {k: v for k, v in corpus.build_env(target).items()
           if not k.startswith(("RUSTC", "GPU_", "TOKEN_", "LEXER_", "LPB_", "DELIVERY_"))}
    return dict(env, RUSTC=str(STOCK))


def pin(root, *, build=BUILD, lib=None):
    # A distinct control build fixes the dependency identity before we accept
    # any worker request. It cannot provide local lexer answers to the worker.
    d = root / "pin/lexer"
    d.mkdir(parents=True)
    target = root / "pin/target"
    proc = subprocess.run(build, cwd=root / "project", env=build_env(target),
                          capture_output=True, timeout=90)
    (d / "build.out").write_bytes(proc.stdout)
    (d / "build.err").write_bytes(proc.stderr)
    require(not proc.returncode, proc.stderr[-1500:])
    dep, = (target / "release/deps").glob("libunicode_xid-*.rmeta")
    flags = [lib or root / "project/rustc_lexer/src/lib.rs", "--crate-name=rustc_lexer",
             "--edition=2018", "-Cpanic=unwind" if lib else "-Cpanic=abort", "-Copt-level=3",
             "--extern", f"unicode_xid={dep}", "--crate-type=lib"]
    tokens.native.lowering.projection.project(d, FORK, flags, "dep", "QIN4")
    im = Image(d / "dep.qin")
    c, = [c for c in im.crates if im.text(c[3]) == "unicode_xid"]
    require(c[0] == 20, c)
    return dict(xid=[c[1], c[2], im.text(c[4])], hash=sha(dep.read_bytes()), file=dep.name)


def build_workers(root, single=TOKEN / "worker.cu", shared=HERE / "resident.cu"):
    workers = {}
    for folder, source in [("single", single), ("shared", shared)]:
        d = root / folder
        d.mkdir()
        workers[folder] = tokens.native.lowering.compile_workers(d, source)
    return workers


def xid_env(pin):
    return {"LEXER_XID_" + key: str(v) for key, v in zip(("LOW", "HIGH", "SVH"), pin, strict=True)}


@contextlib.contextmanager
def session(root, mode, pin, sessions, *, inline_mir=None):
    # One private socket per process lifetime, one response per fresh crate.
    with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX) as server:
        path = str(Path(tmp) / "token.sock")
        server.bind(path)
        server.listen(1)
        server.settimeout(0.25)
        stop = threading.Event()
        begin = CLOCK()
        env = {**build_env(root / "unused"), **xid_env(pin)}
        if inline_mir is not None:
            require(type(inline_mir) is bool, "invalid LRM1 worker policy")
            if inline_mir:
                env["RUSTC_GPU_INLINE_MIR"] = "1"
        proc = subprocess.Popen([root / "shared" / mode], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                env=env)
        requests = []
        errors = []

        def serve():
            while not stop.is_set():
                try:
                    sock, _ = server.accept()
                except TimeoutError:
                    continue
                try:
                    with sock, sock.makefile("rb") as source:
                        sock.settimeout(45)
                        nonce, image, output, identity = json.loads(source.readline())
                        require(identity == list(map(str, pin)), identity)
                        require(all(Path(p).resolve().is_relative_to(root) and "\n" not in p
                                    for p in (image, output)), output)
                        start = CLOCK()
                        proc.stdin.write(f"{nonce}\n{image}\n{output}\n".encode())
                        proc.stdin.flush()
                        result = proc.stdout.readline()
                        requests.append(dict(nonce=nonce, image=image, output=output,
                                             wall_ns=CLOCK() - start, response=json.loads(result)))
                        sock.sendall(result)
                except Exception as e:
                    errors.append(repr(e))
                    return

        thread = threading.Thread(target=serve, daemon=True)
        try:
            require(proc.stdout.readline() == b"ready\n", mode)
            thread.start()
            sessions[mode] = dict(startup_ns=CLOCK() - begin, pid=proc.pid, requests=requests)
            if inline_mir is not None:
                sessions[mode]["inline_mir"] = inline_mir
            yield path
        finally:
            stop.set()
            if thread.is_alive():
                thread.join(3)
            proc.stdin.close()
            require(proc.wait(timeout=30) == 0 and not errors, errors)


def execute(d, exe, entry, measure):
    invoke(d, "run", ["timeout", "4s", exe])
    values = list(map(json.loads, (d / "run.out").read_text().splitlines()))
    require(len(values) == 71 and all(len(r) == 7 for r in values), values)
    row = dict(output=sha((d / "run.out").read_bytes()), executable=sha(exe.read_bytes()),
               slash=values[0], size=exe.stat().st_size)
    if measure:
        times, checks = [], set()
        for i in range(6):
            name = f"runtime-{i}"
            times.append(invoke(d, name, ["taskset", "-c", "6", exe, "1024"])[0])
            checks.add(int((d / (name + ".out")).read_text()))
        require(len(checks) == 1 and 0 not in checks, checks)
        row.update(runtime_us=times, median_us=median(times[1:]), checksum=checks.pop())
    if entry:
        row["traps"] = [tokens.require_trap(exe, d / ("trap-" + s), s)
                        for s in (entry, "gpu_advance_token", "gpu_bump", "gpu_number",
                                  "gpu_xid_start", "gpu_xid_continue")]
    return row


def verify_object(d, deps, *, bodies=tokens.BODIES, iterator=False):
    receipt = json.loads((d / "receipt.json").read_text())
    obj = (d / "output.o").read_bytes()
    worker = json.loads((d / "worker.out").read_text())
    require(worker["error"] == 0 and sorted(worker["bodies"]) == bodies and
            worker["upload_bytes"] == (d / "input.qin").stat().st_size and
            worker["output_bytes"] == len(obj) and len(worker["samples_us"]) == 1, worker)
    archive, = deps.glob("librustc_lexer-*.rlib")
    meta, = deps.glob("librustc_lexer-*.rmeta")
    member = receipt["member"]
    invoke(d, "members", ["ar", "t", archive])
    names = (d / "members.out").read_text().splitlines()
    require(names.count(member) == 1 and "lib.rmeta" in names, names)
    invoke(d, "native", ["ar", "p", archive, member])
    require(obj == (d / "native.out").read_bytes() and
            sha(obj) == receipt["native_sha256"] and receipt["published"] and
            sha(archive.read_bytes()) == receipt["archive_sha256"] and
            sha((d / "input.qin").read_bytes()) == receipt["image_sha256"] and
            sha(meta.read_bytes()) == receipt["metadata_sha256"], receipt)
    invoke(d, "symbols", ["nm", "-S", d / "output.o"])
    symbols = (d / "symbols.out").read_text().splitlines()
    defs = {l.split()[-1] for l in symbols if " T " in l}
    entry = receipt["entry"]
    require(len(defs) == len(bodies) and entry in defs and
            entry == ("gpu_tokenize_" if iterator else "gpu_first_token_") + receipt["nonce"] and
            {l.split()[-1] for l in symbols if " U " in l} == tokens.IMPORTS, symbols)
    require(obj.count(entry.encode()) == 1, entry)
    # Normalize only the nonce in the symbol spelling for independent builds.
    canonical = obj.replace(entry.encode(), b'X' * len(entry))
    if iterator:
        callback = receipt["callback"]
        require(callback == "gpu_iterator_next_" + receipt["nonce"] and callback in defs
                and obj.count(callback.encode()) == 1, callback)
        canonical = canonical.replace(callback.encode(), b'X' * len(callback))
    return dict(receipt=receipt, worker=worker, normalized=sha(canonical), archive=sha(archive.read_bytes()),
                image=sha((d / "input.qin").read_bytes()), members=names)


def build(root, config, mode, tag, *, target=None, shared=None, fault=None, stale=None,
          error=None, changed=None, probe=False, measure=False):
    d = root / "attempts" / tag
    d.mkdir(parents=True)
    target = target or root / "targets" / tag
    env = build_env(target)
    native = mode in ("cpu", "gpu")
    if mode == "disabled":
        env["RUSTC"] = str(FORK)
    if native:
        worker = HERE / "client.py" if shared else root / "single" / mode
        write(d / "config.json", dict(config, worker=worker, fault=fault, stale=stale))
        env.update(RUSTC_WRAPPER=str(HERE / "wrapper.py"), DELIVERY_ATTEMPT=str(d))
        if shared:
            env["TOKEN_SOCKET"] = shared
    begin = CLOCK()
    run = subprocess.run(BUILD, cwd=root / "project", env=env, capture_output=True, timeout=90)
    wall_ns = CLOCK() - begin
    (d / "cargo.out").write_bytes(run.stdout)
    (d / "cargo.err").write_bytes(run.stderr)
    events = list(map(json.loads, run.stdout.splitlines()))
    built = [r["target"]["name"].replace("-", "_") for r in events if r["reason"] == "compiler-artifact" and not r["fresh"]]
    require(bool(run.returncode) == bool(error) and (not error or error.encode() in run.stderr),
            (d, run.returncode, run.stderr[-1700:]))
    if changed is None:
        changed = UNITS
    require(set(built) == changed and len(built) == len(changed), (d, built, changed))
    sent = {p.stem for p in d.glob("*.dispatch")}
    expected = changed | ({"rustc_lexer"} if fault else {"token_client"} if error else set())
    require(sent == (expected if native else set()), (d, sent, expected))
    deps = target / "release/deps"
    physical = int((d / "worker.out").exists())
    row = dict(mode=mode, shared=bool(shared), wall_ns=wall_ns, exit=run.returncode, built=built,
               requests=physical, fault=fault, tag=tag, pin=config["dep"]["hash"])
    require(physical == int("rustc_lexer" in sent and fault not in ("mir", "dependency")), row)
    entry = None
    if fault:
        require(not list(deps.glob("librustc_lexer-*")) and not (target / "release" / CLIENT).exists(),
                "fault published outputs")
    elif physical:
        row.update(verify_object(d, deps))
        entry = row["receipt"]["entry"]
    if not error:
        row["client"] = execute(d, target / "release" / CLIENT, entry if probe else None, measure)
    write(d / "sample.json", row)
    print(tag, built, physical, round(wall_ns / 1e6, 2), "ms", flush=True)
    return row


def configuration(root, lib):
    identity = pin(root)
    return dict(stock=STOCK, fork=FORK, sysroot=control.SYSROOT, pin=control.PIN[:9], lib=lib,
                xid=identity.pop("xid"), dep=identity)


def trace(root, sample):
    d = root / "attempts" / sample["tag"]
    receipt = sample["receipt"]
    qin = d / "input.qin"
    out = d / "traced.o"
    gpu = receipt["commands"]["worker"]
    require(Path(gpu[0]) == root / "single/gpu", gpu)
    invoke(d, "nsys", ["nsys", "profile", "--trace=cuda", "--sample=none",
                        "--cpuctxsw=none", "--export=sqlite", "-o", d / "device",
                        gpu[0], qin, out, "1"], extra=receipt["env"]["worker"])
    require(out.read_bytes() == (d / "output.o").read_bytes(), "trace object")
    kernels = tokens.KERNELS
    declarations = bytes.fromhex(receipt.get("declarations", ""))
    if declarations:
        kernels = ["mirrorSites", "loadSchema", "signatures", "inferOwners",
                   "publishAdjustments", "propagateErrors", *kernels[2:]]
        kernels.insert(kernels.index("select") + 1, "optimize")
    device = tokens.native.lowering.check_profile(d, qin, sample["worker"]["terminal_bytes"], kernels)
    # Re-run the exact projection in the original Cargo working directory.
    pack = receipt["commands"]["pack"]
    dispatch = json.loads((d / "rustc_lexer.dispatch").read_text())
    path = d / "profile.qin"
    env = dict(build_env(root / "unused"), **receipt["env"]["pack"])
    env["RUSTC_GPU_QUERY_INPUT"] = str(path)
    cmd = [*pack, f"-Zself-profile={d}", "-Zself-profile-events=query-provider,query-keys"]
    proc = subprocess.run(cmd, env=env, cwd=dispatch["cwd"], capture_output=True, timeout=60)
    (d / "profile.err").write_bytes(proc.stderr)
    require(not proc.returncode and qin.read_bytes() == path.read_bytes() + declarations,
            proc.stderr[-1000:])
    projection = tokens.native.lowering.projection
    if declarations:
        require(path.read_bytes().startswith(b"QIN4"), "expected resolved projection")
        providers = projection.resolved.check_providers(d)
    else:
        providers = projection.providers(d)
        require("typeck_root" in providers, providers)
    require(not any((d / "projection").iterdir()), "unexpected host output")
    return dict(device=device, providers=providers, command=cmd)


def same_client(sample, oracle):
    a, b = [v["client"] for v in (sample, oracle)]
    require(a["output"] == b["output"] and
            ("checksum" not in a or a["checksum"] == b["checksum"]), (a, b))


def screen(root, config, shared, report):
    modes = ["stock", "disabled", "cpu", "gpu"]
    rng = random.Random(98)
    schedule = "shared" if shared else "cold"
    rows = report[schedule] = []
    for i in range(4):
        group = {}
        for mode in rng.sample(modes, len(modes)):
            tag = f"{schedule}-{i}-{mode}"
            row = group[mode] = build(root, config, mode, tag, shared=shared.get(mode),
                                      probe=(i == 1 and mode == "gpu"), measure=i == 1)
        for row in group.values():
            same_client(row, group["stock"])
        require(group["cpu"]["normalized"] == group["gpu"]["normalized"], schedule)
        rows.append(group)
    write(root / "progress.json", report)
    print(schedule, {k: median(g[k]["wall_ns"] for g in rows[1:]) / 1e6 for k in modes}, flush=True)


def journey(root, config, report, seeds):
    # Reuse the same source path and target so Cargo itself chooses freshness.
    # A second pristine build from an empty target checks every changed state.
    rows = report["journey"] = {}
    d = root / "attempts" / seeds["gpu"]["tag"]
    original = list(map(json.loads, (d / "run.out").read_text().splitlines()))
    require({r[0] for r in original} == set(range(35)) and
            {r[1] for r in original if r[0] == 5} == set(range(8)) and
            {r[2] for r in original if r[0] == 5 and r[1] <= 1} == set(range(4)), original)
    for mode in ("stock", "gpu"):
        row = rows["noop-" + mode] = build(root, config, mode, "noop-" + mode, changed=set(),
                                         target=root / "targets" / seeds[mode]["tag"])
        require(row["client"]["executable"] == seeds[mode]["client"]["executable"], row)
    lib = config["lib"]
    cursor = lib.with_name("cursor.rs")
    pub = "pub fn first_token("
    restricted = "pub(crate) fn first_token("
    tokens.replace(cursor, r"const EOF_CHAR: char = '\0';", "const EOF_CHAR: char = '/';")
    for step in ("edit", "breaking", "repaired"):
        broken = step == "breaking"
        if broken:
            tokens.replace(lib, pub, restricted)
        elif step == "repaired":
            tokens.replace(lib, restricted, pub)
        error = "E0603" if broken else None
        changed = {"rustc_lexer"} if broken else {"rustc_lexer", "token_client"}
        reference = rows[step + "-fresh-stock"] = build(
            root, config, "stock", step + "-fresh-stock", error=error,
            changed=UNITS - {"token_client"} if broken else UNITS, measure=not broken)
        for mode in ("stock", "gpu"):
            tag = step + "-" + mode
            row = rows[tag] = build(root, config, mode, tag, error=error, changed=changed,
                                    target=root / "targets" / seeds[mode]["tag"],
                                    measure=not broken, probe=not broken and mode == "gpu")
            if not broken:
                same_client(row, reference)
                require(row["client"]["slash"] == [0, 0, 0, 0, 0, 0, 1], row["client"])
        if not broken:
            fresh = rows[step + "-fresh-gpu"] = build(root, config, "gpu", step + "-fresh-gpu")
            same_client(fresh, reference)
            require(fresh["normalized"] == rows[step + "-gpu"]["normalized"] !=
                    seeds["gpu"]["normalized"], "edit did not reach native text")
    require(rows["edit-gpu"]["normalized"] == rows["repaired-gpu"]["normalized"], "repair")
    for fault, msg in (("mir", "forbidden host query mir_built"),
                       ("stale-native", "stale-native archive member differs"),
                       ("stale-metadata", "stale-metadata differs"),
                       ("stale-embedded", "stale-embedded metadata differs")):
        row = rows[fault] = build(root, config, "gpu", fault, changed={"unicode_xid"}, error=msg,
                                  fault=fault, stale=d)
        receipt = json.loads((root / "attempts" / fault / "receipt.json").read_text())
        require(not receipt["published"], row)
        row["failed"] = receipt
    write(root / "progress.json", report)


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="lexer-delivery-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    lib = setup(root)
    config = configuration(root, lib)
    info.update(workers=build_workers(root), baseline=config, command=BUILD,
                sources={str(p.relative_to(root)): sha(p.read_bytes())
                         for p in (root / "project").rglob("*")
                         if p.is_file() and p.suffix in (".rs", ".toml", ".lock")})
    write(root / "identity.json", info)
    report = dict(sessions={})
    screen(root, config, {}, report)
    with contextlib.ExitStack() as stack:
        shared = {m: stack.enter_context(session(root, m, config["xid"], report["sessions"]))
                  for m in ("cpu", "gpu")}
        screen(root, config, shared, report)
    for mode, detail in report["sessions"].items():
        require([r["nonce"] for r in detail["requests"]] ==
                [group[mode]["receipt"]["nonce"] for group in report["shared"]], mode)
    report["trace"] = trace(root, report["cold"][1]["gpu"])
    journey(root, config, report, report["cold"][1])
    finish(root, report)


def finish(root, report):
    receipts = [json.loads(p.read_bytes()) for p in (root / "attempts").glob("*/receipt.json")]
    nonces = [r["nonce"] for r in receipts if "nonce" in r]
    require(len(nonces) == len(set(nonces)), "reused worker nonce")
    samples = [json.loads(p.read_bytes()) for p in (root / "attempts").glob("*/sample.json")]
    requests = {m: sum(r["requests"] for r in samples if r["mode"] == m) for m in ("cpu", "gpu")}
    require(sum(requests.values()) == len(nonces), requests)
    report.update(physical=len(nonces), requests=requests, published=sum(r["published"] for r in receipts))
    write(root / "results.json", report)
    print("verified", report["physical"], "requests", report["published"], "published")


if __name__ == "__main__":
    main()
