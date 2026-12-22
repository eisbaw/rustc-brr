"""One real dependency selected from Cargo's frozen four-unit compiler graph."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import random
from statistics import median
import subprocess
import time

from inputs import FORK, STOCK, invoke, require, sha, write
from wrapper import digest, export_env

HERE = Path(__file__).resolve().parent
MODES = ("stock", "disabled", "resolved-cpu", "resolved-gpu", "typed-cpu", "typed-gpu")
clock = time.monotonic_ns


def build(root, cargo, cfg, mode, tag, *, target=None, shared=None, changed=None, error=None,
          edited=False, measure=False, wrong=None, probe=None, traps=False):
    d = root/"attempts"/tag
    d.mkdir(parents=True)
    target = target or root/"targets"/tag
    env = cargo.delivery.build_env(target)
    native = "-" in mode
    fault = bool(probe or wrong)
    expected = cargo.UNITS if changed is None else changed
    if mode == "disabled":
        env["RUSTC"] = str(FORK)
    begin = clock()
    if native:
        policy, device = mode.split("-")
        worker = root/"shared"/device
        config = dict(cfg, worker=worker, policy=policy, probe=probe, wrong=wrong)
        if shared:
            config["socket"] = shared[device]
        elif policy == "resolved":
            # Include the actual external inventory in every cold start.
            reader = json.loads((root/"core.json").read_text())
            invoke(d,"core",reader["cmd"],extra=reader["extra"])
            require(digest(d/"core.out") == cfg["schema"], "stale external declarations")
        write(d/"config.json",config)
        env.update(RUSTC_WRAPPER=str(HERE/"wrapper.py"), LPB_WRAPPER=str(HERE/"wrapper.py"),
                   LPB_FORK=str(FORK), LPB_WORKER=str(worker), LPB_ATTEMPT=str(d),
                   RUSTC_GPU_LIBRARY=policy, **export_env(cfg))
        if "driver" in cfg:
            # Cargo compares the consumer's rustc env-dep entries at every build.
            # The persistent compiler runs outside Cargo's process tree.
            if "program_env" in cfg:
                env.update(cfg["program_env"])
                require(env["GPU_WHOLE_SERVER"] == env.pop("LPB_WORKER"), mode)
            env.update(ITERATOR_SOCKET=cfg["driver"], DELIVERY_ATTEMPT=str(d),
                       RUSTC_WRAPPER=str(root/"client"), LPB_WRAPPER=str(root/"client"))
    if cfg.get("discovery"):
        env.update(DISCOVERY_NEXT=env.get("RUSTC_WRAPPER", ""), DISCOVERY_RUSTC=env["RUSTC"],
                   DISCOVERY_LOG=str(d), **cfg["discovery"])
    start = clock()
    cwd = cfg.get("project",root/"project")
    if cfg.get("artifact_clock"):
        from artifact_clock import timed_cargo
        p, end = timed_cargo(d, cargo.BUILD, env, cwd)
    else:
        p = subprocess.run(cargo.BUILD, env=env, cwd=cwd, capture_output=True, timeout=100)
        end = clock()
    (d/"cargo.err").write_bytes(p.stderr)
    (d/"cargo.out").write_bytes(p.stdout)
    events = list(map(json.loads,p.stdout.splitlines()))
    built = [r["target"]["name"].replace("-","_") for r in events
             if r["reason"]=="compiler-artifact" and not r["fresh"]]
    require(bool(p.returncode)==bool(error) and
            (not error or error.encode() in p.stdout+p.stderr), (d,p.returncode,p.stderr[:1500]))
    require(set(built)==expected and len(built)==len(expected), (d,built,expected))
    sent = {f.stem:json.loads(f.read_text())["begin_ns"] for f in d.glob("*.dispatch")}
    expected_sent = expected | ({"rustc_lexer"} if fault else {"compiler"} if error else set())
    require(set(sent)==(expected_sent if native else set()), (d,sent,expected_sent))
    for name in sent:
        cargo.check_dispatch(d/(name+".dispatch"))
    row = dict(tag=tag, mode=mode, start_ns=begin, elapsed_ns=end-begin, cargo_ns=end-start,
               rebuilt=built, dispatch=sent, exit=p.returncode)
    if "rustc_lexer" in sent:
        receipt = row["receipt"] = json.loads((d/"receipt.json").read_text())
        require(("published_ns" in receipt) != fault, tag)
        if not fault:
            require(receipt["begin_ns"] < receipt["accepted_ns"] < receipt["finished_ns"] <
                    receipt["published_ns"] <= sent["compiler"],tag)
            invoke(d,"text",["objcopy","-O","binary","--only-section=.text",d/"native.o",d/"code.bin"])
            row["text"] = digest(d/"code.bin")
            row["service_ns"] = receipt["published_ns"]-receipt["begin_ns"]
            row["worker_ns"] = receipt["finished_ns"]-receipt["accepted_ns"]
            row["ready_to_consumer_ns"] = sent["compiler"]-receipt["published_ns"]
    exe = target/"release/compiler"
    if native and cfg.get("original_mir") and not fault:
        archive, = (exe.parent/"deps").glob("librustc_lexer-*.rlib")
        row["import"] = dict(archive=digest(archive), metadata=digest(archive.with_suffix(".rmeta")))
        if "compiler" in sent:
            args = json.loads((d/"compiler.dispatch").read_text())["command"]
            require([a for a in args if a.startswith("rustc_lexer=")] == [f"rustc_lexer={archive}"], tag)
        if "receipt" in row:
            require(all(row["receipt"][k] == v for k,v in row["import"].items()), tag)
    if fault:
        require(not list((exe.parent/"deps").glob("librustc_lexer-*")) and not exe.exists(), d)
    if not error:
        cargo.check_binary(d,exe,row,cfg.get("bias",0),edited,False,measure)
        if traps:
            args,_ = cargo.corpus.cases()["compiler"]
            entries = (("gpu_rust_62", "gpu_advance_token") if cfg.get("original_mir") else
                       ("gpu_rust_63","gpu_rust_65","gpu_rust_229","gpu_advance_token"))
            row["traps"] = [cargo.require_trap(exe,d/("trap-"+s),s,args=args) for s in entries]
            cargo.escape(d,exe.parent/"deps")
    write(d/"sample.json",row)
    print(tag, built, round(row["elapsed_ns"]/1e6,2), "ms", flush=True)
    return row


def screen(root, cargo, cfg, report, shared=None):
    name = "steady" if shared else "cold"
    groups = report[name] = []
    rng = random.Random(115+int(bool(shared)))
    for i in range(4):
        rows = {}
        for mode in rng.sample(MODES,len(MODES)):
            rows[mode] = build(root,cargo,cfg,mode,f"{name}-{i}-{mode}",shared=shared,
                               measure=i>0,traps=i==1 and mode.endswith("-gpu"))
        for policy in ("typed","resolved"):
            a,b = [rows[policy+"-"+device]["receipt"] for device in ("gpu","cpu")]
            require(a["object"]==b["object"] and a["packet"]==b["packet"], name)
        require(len({r["text"] for r in rows.values() if "text" in r})==1, name)
        require(all(r["output"]==rows["stock"]["output"] for r in rows.values()),name)
        groups.append(rows)
        write(root/"progress.json",report)
    report[name+"_medians"] = {m:dict(
        build_ms=median(g[m]["elapsed_ns"] for g in groups[1:])/1e6,
        speedup=median(g["stock"]["elapsed_ns"]/g[m]["elapsed_ns"] for g in groups[1:]),
        runtime_ratio=median(g[m]["runtime_median_ns"]/g["stock"]["runtime_median_ns"] for g in groups[1:]))
        for m in MODES}
    print(name,report[name+"_medians"],flush=True)


def edit(root,cargo,cfg,shared,report):
    lib,_ = cargo.stock_graph.journey.prepare(root/"path")
    config = dict(cfg,project=root/"path/workspace",lib=lib)
    targets = {mode:root/"targets"/("path-"+mode) for mode in MODES}
    original = lib.read_bytes()
    closure = ("if input.is_empty() {", "if input.len() <= 1 {")
    api = ("pub fn tokenize(", "pub(crate) fn tokenize(")
    rows = report["edits"] = {}
    for step,patch in (("path",None), ("edit",closure), ("revert",closure[::-1]),
                       ("breaking",api), ("repair",api[::-1]), ("noop",None)):
        if patch:
            cargo.delivery.tokens.replace(lib,*patch)
        bad = step=="breaking"
        changed = (cargo.UNITS if step=="path" else set() if step=="noop" else
                   {"rustc_lexer"} if bad else {"rustc_lexer","compiler"})
        group = rows[step] = {}
        for mode in MODES:
            group[mode] = build(root,cargo,config,mode,f"{step}-{mode}",target=targets[mode],
                                shared=shared,changed=changed,error="E0603" if bad else None,
                                edited=step=="edit")
            if not bad:
                require(group[mode]["output"]==group["stock"]["output"], (step,mode))
            if step=="noop":
                require(group[mode]["binary"]==rows["repair"][mode]["binary"],mode)
            if "text" in group[mode]:
                require((group[mode]["text"]!=rows["path"][mode]["text"])==(step=="edit"), mode)
        write(root/"progress.json",report)
    require(lib.read_bytes()==original and rows["edit"]["stock"]["output"]!=rows["path"]["stock"]["output"], lib)
    for policy in ("resolved","typed"):
        mode=policy+"-gpu"
        for fault in ("wrong","typeck"):
            bad=mode+"-"+fault
            wrong=root/"attempts"/("edit-"+mode)/"native.o"
            rows[bad] = build(root,cargo,config,mode,bad,shared=shared,changed={"unicode_xid","bench_input"},
                              error="LPB1 stale input" if fault=="wrong" else "host body type check",
                              wrong=wrong if fault=="wrong" else None,probe="typeck" if fault=="typeck" else None)
        rows["recover-"+mode]=build(root,cargo,config,mode,"recover-"+mode,shared=shared,traps=True)


def benchmark(root,cargo,report,driver=None):
    start=clock()
    cfg=cargo.setup(root)
    cfg.update(trailer=report["trailer"],schema=report["schema"])
    report.update(pin_ns=clock()-start,config=cfg,command=cargo.BUILD,sessions={})
    screen(root,cargo,cfg,report)
    with ExitStack() as stack:
        shared={m:stack.enter_context(cargo.delivery.session(root,m,cfg["xid"],report["sessions"]))
                for m in ("cpu","gpu")}
        if driver:
            cfg.update(driver=stack.enter_context(driver(root,cfg,shared,report)))
        screen(root,cargo,cfg,report,shared)
        edit(root,cargo,cfg,shared,report)
    expected = {"cpu": [], "gpu": []}
    for path in (root/"attempts").glob("*/receipt.json"):
        cfg = json.loads(path.with_name("config.json").read_text())
        if cfg.get("socket"):
            expected[Path(cfg["worker"]).name].append((cfg["policy"], str(path.with_name("native.o"))))
    for mode, detail in report["sessions"].items():
        actual = [(r["nonce"], r["output"]) for r in detail["requests"]]
        require(sorted(actual) == sorted(expected[mode]), mode)
