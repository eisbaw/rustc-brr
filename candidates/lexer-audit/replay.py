"""Read-only replay of archived Cargo events, service lifetimes and cache controls."""
from collections import defaultdict
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import runpy
from statistics import median
import sys

BASE = Path(__file__).resolve().parents[1]
summary = runpy.run_path(str(BASE/"lexer-replay/summarize.py"))
MODES, UNITS = summary["MODES"], summary["UNITS"]
NATIVE = {m for m in MODES if "-" in m}
CHANGED = {"rustc_lexer", "compiler"}
FAULTS = {"wrong":"LPB1 stale input", "typeck":"host body type check"}


def check(condition, reason, *where):
    if not condition:
        raise ValueError(reason, *where)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def attempts(r):
    """Derive target reuse and cache hits from the experimental design."""
    for phase in ("cold","steady"):
        for i,group in enumerate(r[phase]):
            for mode in MODES:
                tag = f"{phase}-{i}-{mode}"
                yield group[mode], mode, tag, tag, phase, UNITS
    for step in ("path","edit","revert","breaking","repair","noop"):
        built = {"path":UNITS,"breaking":{"rustc_lexer"},"noop":set()}.get(step,CHANGED)
        for mode in MODES:
            yield r["edits"][step][mode], mode, step+"-"+mode, "path-"+mode, step, built
    for mode in ("typed-gpu","resolved-gpu"):
        for step in (*FAULTS,"recover"):
            tag = "recover-"+mode if step=="recover" else mode+"-"+step
            yield r["edits"][tag], mode, tag, tag, step, (UNITS-CHANGED if step in FAULTS else UNITS)
    for i,trial in enumerate(r["primed"]):
        for step in ("prime","delta","reference"):
            for mode in MODES:
                suffix = f"-{i}-{mode}"
                tag = ("clean-edit" if step=="reference" else step)+suffix
                target = tag if step=="reference" else "primed"+suffix
                yield trial[step][mode], mode, tag, target, step, CHANGED if step=="delta" else UNITS


def transitions(r):
    edits = r["edits"]
    check(len(r["primed"])==3, "missing edit trial")
    for mode in MODES:
        baseline, delta = edits["path"][mode], edits["edit"][mode]
        check(baseline["output"]==edits["path"]["stock"]["output"] and
              delta["output"]==edits["edit"]["stock"]["output"]!=baseline["output"], "edit result",mode)
        for step in ("revert","repair","noop"):
            row = edits[step][mode]
            check((row["binary"],row["output"])==(baseline["binary"],baseline["output"]),
                  "repair or no-op changed product",mode,step)
        for trial in r["primed"]:
            a,b,c = (trial[k][mode] for k in ("prime","delta","reference"))
            check(a["start_ns"]+a["elapsed_ns"] < b["start_ns"] and b["start_ns"]+b["elapsed_ns"] < c["start_ns"]
                  and a["binary"]==baseline["binary"] and b["binary"]==c["binary"]==delta["binary"]
                  and a["output"]==baseline["output"] and b["output"]==c["output"]==delta["output"],
                  "unprimed or crossed edit",mode)
        check(r["edit_ms"][mode]==median(x["delta"][mode]["elapsed_ns"] for x in r["primed"])/1e6,
              "edit timing",mode)
        if mode.endswith("-gpu"):
            recovery = edits["recover-"+mode]
            check(all(edits[mode+"-"+f]["start_ns"] < recovery["start_ns"] for f in FAULTS) and
                  recovery["output"]==baseline["output"] and recovery["binary"]==baseline["binary"],
                  "recovery",mode)


def cargo(d, target, row, step, rebuilt):
    tag = d.name
    check(read(d/"sample.json")=={k:v for k,v in row.items() if k!="startup_ns"}, "archived row",tag)
    raw = (d/"cargo.out").read_text()
    events = list(map(json.loads,raw.splitlines()))
    error = FAULTS.get(step,"E0603" if step=="breaking" else None)
    check(events[-1]==dict(reason="build-finished",success=not error) and row["exit"]==(101 if error else 0)
          and (not error or error in raw+(d/"cargo.err").read_text()), "cargo completion",tag)
    artifacts = [x for x in events if x["reason"]=="compiler-artifact"]
    names = [x["target"]["name"] for x in artifacts]
    missing = CHANGED if step in FAULTS else {"compiler"} if step=="breaking" else set()
    check(len(set(names))==len(names) and set(names)==UNITS-missing and
          [n for n,x in zip(names,artifacts) if not x["fresh"]]==row["rebuilt"] and
          set(row["rebuilt"])==rebuilt and all(x["filenames"] and
          all(Path(f).is_relative_to(target/"release") for f in x["filenames"]) for x in artifacts),
          "cargo cache or target",tag)
    sent = {f.stem:read(f) for f in d.glob("*.dispatch")}
    expected = rebuilt | ({"rustc_lexer"} if step in FAULTS else {"compiler"} if step=="breaking" else set())
    check(set(sent)==(expected if row["mode"] in NATIVE else set()) and
          row["dispatch"]=={k:v["begin_ns"] for k,v in sent.items()}, "dispatch set",tag)
    for name,item in sent.items():
        cmd = item["command"]
        check(cmd[cmd.index("--crate-name")+1]==name and Path(cmd[cmd.index("--out-dir")+1])==target/"release/deps"
              and row["start_ns"]<=item["begin_ns"]<row["start_ns"]+row["elapsed_ns"],"dispatch",tag,name)
    check(("receipt" in row)==("rustc_lexer" in sent)==(d/"receipt.json").exists(), "unexpected delivery",tag)


def receipt(d, cfg, row, step, req, process):
    q, tag = row["receipt"], d.name
    dispatch = read(d/"rustc_lexer.dispatch")
    check(read(d/"receipt.json")==q and dispatch["cwd"]==q["cwd"] and
          q["begin_ns"]==dispatch["begin_ns"]<q["accepted_ns"]<q["finished_ns"],"receipt",tag)
    w = q["worker"]
    check(req["response"]==w==read(d/"worker.out") and w["error"]==0 and
          len(w["bodies"])==len(set(w["bodies"]))==71 and len(w["samples_us"])==1 and
          0 < 1000*(w["setup_us"]+w["samples_us"][0]) <= req["wall_ns"] <= q["finished_ns"]-q["accepted_ns"],
          "worker interval or result",tag)
    check(digest(d/"input.qin")==q["packet"] and (d/"input.qin").stat().st_size==w["upload_bytes"],
          "worker packet",tag)
    end = row["start_ns"]+row["elapsed_ns"]
    for stage,limit in (("project",q["accepted_ns"]-q["begin_ns"]),
                        ("encode",q.get("published_ns",end)-q["finished_ns"])):
        x = q[stage]
        probe = step=="typeck" and stage=="encode"
        cmd = list(dispatch["command"])
        cmd[0] = cfg["fork"]
        cmd[cmd.index("--out-dir")+1] = str(Path(req["image"]).parent/("projection" if stage=="project" else "stage"))
        if stage=="project":
            cmd[cmd.index("--emit=dep-info,metadata,link")] = "--emit=metadata"
        else:
            cmd.append("-Zmetadata-crate-hash")
        check(x["command"]==cmd+["--sysroot",cfg["sysroot"]] and 0 < x["elapsed_ns"] <= limit and
              x["code"]==int(stage=="encode" and step in FAULTS) and
              x.get("pid")== (None if probe else process[stage]),"driver command or interval",tag,stage)
    if step in FAULTS:
        check(not {"published_ns","archive","metadata","object"}.intersection(q) and
              FAULTS[step] in (d/"encode.err").read_text(), "published fault",tag)
    else:
        check(q["finished_ns"]<q["published_ns"]<=row["dispatch"]["compiler"] and
              row["service_ns"]==q["published_ns"]-q["begin_ns"] and
              row["worker_ns"]==q["finished_ns"]-q["accepted_ns"] and
              row["ready_to_consumer_ns"]==row["dispatch"]["compiler"]-q["published_ns"] and
              digest(d/"native.o")==q["object"] and digest(d/"code.bin")==row["text"]
              and (d/"native.o").stat().st_size==w["output_bytes"],"object or publication",tag)


def services(root, original, report, rows):
    pools = report["pools"]
    cold = {t for t,(_,step) in rows.items() if step=="cold"}
    check(set(pools)==cold|{"steady"},"launcher set")
    pids, tickets, sockets, seen = set(),set(),{},set()
    identities = {}
    for label,pool in pools.items():
        driver,workers = pool["driver"],pool["sessions"]
        modes = NATIVE if label=="steady" else {rows[label][0]["mode"]}
        ids = [w["pid"] for w in workers.values()]+[pid for pair in driver["processes"].values() for pid in pair.values()]
        times = [driver["startup_ns"]]+[w["startup_ns"] for w in workers.values()]
        check(pool["tools"]==report["tools"] and set(driver["processes"])==modes and
              set(workers)=={m.split("-")[1] for m in modes} and min(times)>0 and sum(times)<=pool["startup_ns"]
              and len(ids)==len(set(ids)) and not pids.intersection(ids),"launcher lifetime",label)
        pids.update(ids)
        tags = [t for t in rows if (label=="steady" and t not in cold) or t==label]
        tags.sort(key=lambda t:rows[t][0]["start_ns"])
        calls = [dict(folder=t,ticket=rows[t][0]["receipt"]["ticket"],
                      ok=rows[t][1] not in FAULTS) for t in tags]
        check(calls==driver["requests"],"driver tickets",label)
        for t in tags:
            ticket = rows[t][0]["receipt"]["ticket"]
            check(ticket and ticket not in tickets,"reused ticket",t)
            tickets.add(ticket)
        traces = defaultdict(bytes)
        for device,worker in workers.items():
            selected = [t for t in tags if rows[t][0]["mode"].endswith("-"+device)]
            check(len(selected)==len(worker["requests"]), "worker count",label,device)
            for tag,req in zip(selected,worker["requests"]):
                row,step = rows[tag]
                mode = row["mode"]
                seen.add(tag)
                base = original/"attempts"/tag
                d = root/"attempts"/tag
                cfg = read(d/"config.json")
                policy = mode.split("-")[0]
                check(req["image"]==str(base/"input.qin") and req["output"]==str(base/"native.o") and
                      req["nonce"]==cfg["policy"]==policy and cfg["worker"]==str(original/"shared"/device)
                      and cfg["probe"]==("typeck" if step=="typeck" else None)
                      and cfg["wrong"]==(str(original/"attempts"/("edit-"+mode)/"native.o") if step=="wrong" else None),
                      "crossed worker request",tag)
                for key in ("driver","socket"):
                    slot = (label,key,device if key=="socket" else None)
                    check(sockets.setdefault(slot,cfg[key])==cfg[key],"changed socket",tag)
                receipt(d,cfg,row,step,req,driver["processes"][mode])
                for stage in ("project","encode"):
                    if not (stage=="encode" and step=="typeck"):
                        traces[mode+"-"+stage+".stderr"] += (d/(stage+".err")).read_bytes()
                # A stale-output probe intentionally replaces native.o with the
                # edited object after the worker finishes, before publication.
                q = row["receipt"]
                source = "edit" if step in ("edit","delta","reference") else "broken" if step=="breaking" else "base"
                packet = "registry" if step in ("cold","steady") else source
                for key,value in ((("stamp",source),(d/"stamp").read_text()),
                                  (("packet",policy,packet),q["packet"]),
                                  (("object",policy,"edit" if step=="wrong" else packet),digest(d/"native.o"))):
                    check(identities.setdefault(key,value)==value,"stale identity",tag,key)
        for path,trace in traces.items():
            check((root/"services"/label/path).read_bytes()==trace,"process stderr",label,path)
    check(seen==rows.keys() and len(set(sockets.values()))==len(sockets),"service coverage")
    for policy in ("typed","resolved"):
        for field in ("object","packet"):
            check(len({identities[field,policy,k] for k in ("base","edit","broken")})==3,"unchanged identity",field)
    return dict(pools=len(pools),processes=len(pids),requests=len(tickets),cold_requests=len(cold),
                steady_requests=len(tickets)-len(cold))


def negative(report,root,original,rows):
    """Preserve the number of records while corrupting timing, routing and edits."""
    passed = []
    for kind in ("startup","worker","ticket","edit"):
        r = deepcopy(report)
        pool = r["pools"]["steady"]
        try:
            if kind=="startup":
                r["cold"][1]["typed-gpu"]["startup_ns"] = 0
                summary["summarize"](r)
            elif kind=="edit":
                r["primed"][0]["delta"]["typed-gpu"]["binary"] = r["primed"][0]["prime"]["typed-gpu"]["binary"]
                transitions(r)
            else:
                if kind=="ticket":
                    a,b = pool["driver"]["requests"][:2]
                    a["ticket"],b["ticket"] = b["ticket"],a["ticket"]
                else:
                    pool["sessions"]["gpu"]["requests"][0]["wall_ns"] = 1
                services(root,original,r,rows)
        except ValueError as exc:
            passed.append(dict(control=kind,reason=str(exc)))
        else:
            raise ValueError("missed control",kind)
    return passed


def audit(root):
    root = Path(root)
    r,info = read(root/"results.json"),read(root/"identity.json")
    checkout = r["checkout"]
    check(checkout["pristine"] and checkout["parent"]==info["parent_revision"] and
          all(info[k]==v for k,v in checkout["pin"].items()) and
          checkout["fork"]==info["candidate"]["revision"]==info["fork"]["revision"] and
          info["candidate"]["source_sha256"]==info["fork"]["sha256"] and
          r["config"]["stock"]==info["rustc"] and r["config"]["fork"]==info["candidate"]["rustc"] and
          digest(root/"core.out")==r["config"]["schema"]==r["schema"], "compiler or inventory identity")
    original = Path(info["workers"]["gpu"]["cmd"][-1]).parents[1]
    result = summary["summarize"](r)
    check(result==r["summary"],"summary drift")
    transitions(r)
    tags,rows = set(),{}
    for row,mode,tag,target,step,built in attempts(r):
        check(tag==row["tag"] and mode==row["mode"] and tag not in tags,"attempt identity",tag)
        tags.add(tag)
        cargo(root/"attempts"/tag,original/"targets"/target,row,step,built)
        if "receipt" in row:
            rows[tag] = row,step
    check(tags=={p.name for p in (root/"attempts").iterdir()},"attempt coverage")
    observed = services(root,original,r,rows)
    return dict(parent=checkout["parent"],summary_matches=True,placement=result["placement"],
                attempts=len(tags),services=observed,primed_edits=len(r["primed"])*len(MODES),
                rejection_controls=negative(r,root,original,rows),
                limits=["Only recorded intervals and retained files are checked.",
                        "The archive omits Cargo targets and compiler binaries. Setup excludes pool teardown."])


if __name__=="__main__":
    print(json.dumps(audit(Path(sys.argv[1])),indent=2))
