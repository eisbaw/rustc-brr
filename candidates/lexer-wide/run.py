"""Measure resident whole-module scheduling separately from stock consumption."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
import runpy
import shutil
import sqlite3
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"lexer-library"))
lib = runpy.run_path(str(HERE.parent/"lexer-library/run.py"))
batch = runpy.run_path(str(HERE.parent/"iterator-batch/run.py"))
from inputs import STOCK, invoke, require, sha, write
from image import Image
from wrapper import digest

itr = lib["itr"]
module = lib["module"]
REPEATS = 9
WIDTHS = (1, 2, 4, 8)
clock = time.monotonic_ns


def consume(d, dep):
    exe = d/"exe-client"
    command = [STOCK, *module["PROFILE"], HERE/"client.rs", "--extern",
               f"rustc_lexer={d}/librustc_lexer.rlib", "-L", f"dependency={dep.parent}", "-o", exe]
    us, _ = invoke(d, "link", command)
    invoke(d, "execute", [exe])
    return dict(link_us=us, stream=digest(d/"execute.out"), binary=digest(exe))


def single(root, d, policy, mode, invalid):
    obj = d/(mode+".o")
    qin = d/"input.qin"
    cmd = [root/"shared"/mode, *(["--typed"] if policy == "typed" else []), qin, obj, "1"]
    wall, _ = invoke(d, mode, cmd, code=int(invalid))
    row = json.loads((d/(mode+".out")).read_text())
    require(row["upload_bytes"] == qin.stat().st_size and obj.exists() != invalid, d)
    row["wall_us"] = wall
    if invalid:
        require(row["error"] == 499 and not row["output_bytes"], row)
    else:
        require(not row["error"] and sorted(row["bodies"]) == module["BODIES"] and
                row["output_bytes"] == obj.stat().st_size, d)
        row["sha"] = digest(obj)
    return row


def prepare(root, dep, trailer):
    rows = []
    for i in range(9):
        d = root/"sources"/str(i)
        invalid = i == 8
        case = "loan" if invalid else "edited" if i else "original"
        args = itr.source(d/"lexer", case, dep)
        args[args.index("-Cpanic=abort")] = "-Cpanic=unwind"
        args[-1] = "--crate-type=rlib"
        if 1 < i < 8:
            itr.tokens.replace(args[0], itr.EDIT[1], f"if input.len() <= {i} {{")
        row = dict(id=i, args=args, source=digest(args[0]))
        if invalid:
            _, err = invoke(d, "invalid", [STOCK,*args,"--error-format=json","--emit=metadata",
                            "-o",d/"unexpected.rmeta"], code=1)
            row["span"] = itr.tokens.native.guards.primary(err, "E0499", args[0])
        else:
            row["stock"] = lib["pub"]["emit"](d/"stock",args,"link",{},compiler=STOCK)
            row["client"] = consume(d/"stock",dep)
        for policy in lib["POLICIES"]:
            work = d/policy
            item = row[policy] = dict(id=i, file=work/"input.qin",
                projection=lib["project"](work,args,policy,trailer))
            for mode in ("gpu","cpu"):
                result = item[mode] = single(root,work,policy,mode,invalid)
                if invalid:
                    q = Image(work/("QIN5.qin" if policy=="typed" else "QIN4.qin"))
                    start, = [a for a,_,f,_ in q.files if q.text(f)==str(args[0])]
                    require([v-start for v in q.nodes[result["at"]][3:5]] == row["span"], result)
            require(item["cpu"].get("sha") == item["gpu"].get("sha"), d)
        rows.append(row)
        print("prepared",i,flush=True)
    require(len({r["client"]["stream"] for r in rows[:-1]})==8, "edits indistinguishable")
    for policy in lib["POLICIES"]:
        require(len({r[policy]["gpu"]["sha"] for r in rows[:-1]})==8, policy)
    return rows


def stages(policy):
    prefix = ["mirrorSites","resolvePlaces"] if policy=="typed" else [
        "mirrorSites","loadSchema","signatures","inferOwners","publishAdjustments","propagateErrors"]
    return prefix+["lowerBodies","visit","collect","obligations","requests","select",
                   "verifyFixups","optimizeIterator","sizeBodies","linkObject","encode",
                   "deriveBodies","assembleDerives","exportLibrary"]


def trial(root, policy, tag, mode, items, reps):
    out = root/policy/tag/mode
    out.mkdir(parents=True)
    wait = 500 if len(items)==5 else 0
    cmd = [root/mode, out, str(reps), *[row["file"] for row in items]]
    wall, _ = invoke(out,"batch",cmd,extra={"BATCH_ADMISSION_US":str(wait)})
    raw = json.loads((out/"batch.out").read_text())
    result = batch["analyze"](out,raw,items,mode,reps,variants=(0,),
                              bodies=module["BODIES"],kernels=stages(policy))
    result.update(process_us=wall, inputs=[r["id"] for r in items], affinity=raw["affinity"])
    print(policy,tag,mode,{k:round(p["wall_us"]) for k,p in result["policies"].items()},flush=True)
    return result


def profile(root, policy, items):
    d = root/policy/"trace"
    d.mkdir()
    invoke(d,"nsys",["nsys","profile","--trace=cuda","--sample=none","--cpuctxsw=none",
        "--export=sqlite","-o",d/"device",root/"gpu",d,"1",*[r["file"] for r in items]],
        extra={"BATCH_ADMISSION_US":"0"})
    with sqlite3.connect(f"file:{d}/device.sqlite?mode=ro",uri=True) as db:
        ops = db.execute("""
            SELECT value,gridX,gridY,blockX,k.start,k.end,k.contextId,k.streamId
            FROM CUPTI_ACTIVITY_KIND_KERNEL k JOIN StringIds ON shortName=id
            ORDER BY k.start""").fetchall()
        copies = db.execute("""
            SELECT copyKind,bytes,start,end,streamId FROM CUPTI_ACTIVITY_KIND_MEMCPY
            ORDER BY start""").fetchall()
    # Two units, three schedules. Warmup, measured run, then one trace per schedule.
    n = len(stages(policy))
    require(len({op[6] for op in ops})==1 and Counter(op[1] for op in ops)=={1:12*n,2:3*n},
            (len(ops),Counter(op[1] for op in ops)))
    require(len(copies)==39,len(copies))
    pair = Counter((kind,r["gpu"][key]) for r in items
                   for kind,key in [(1,"upload_bytes"),(2,"terminal_bytes")])
    for offset in [0,4,8,12,16,20,24,29,34]:
        require(Counter(tuple(c[:2]) for c in copies[offset:offset+4])==pair,offset)
        if offset>=24:
            require(copies[offset+4][0]==2, "diagnostic readback")
    return dict(kernels=ops,copies=copies,sha=digest(d/"device.nsys-rep"))


def deliver(root, dep, policy, rows, mode):
    # One fresh, uninstrumented batch. Measure until every archive is ready.
    # There is no dependency between these eight separate lexer revisions.
    d = root/policy/"publication"/mode
    d.mkdir(parents=True)
    label = "grouped" if mode=="gpu" else "multicore"
    start = clock()
    wall, _ = invoke(d,"once",[root/mode,d,"1",*[r[policy]["file"] for r in rows]],
                     extra={"LEXER_WIDE_ONCE":label,"BATCH_ADMISSION_US":"0"})
    raw = json.loads((d/"once.out").read_text())
    require(len(raw["samples"])==1 and raw["samples"][0]["policy"]==label and
            not raw["traces"] and len(raw["units"])==len(rows), "extra work in cold run")

    def publish(i):
        item = rows[i]
        work = d/str(i)
        work.mkdir()
        original = item[policy]
        qin = original["file"]
        shutil.copyfile(qin,work/"input.qin")
        shutil.copyfile(qin.with_name("stamp"),work/"stamp")
        obj = d/f"{label}-0-{i}.o"
        require(digest(obj)==original[mode]["sha"], obj)
        os.link(obj,work/"gpu.o")
        row = lib["publish"](work,item["args"],policy,"link")
        row["ready_us"] = (clock()-start)/1000
        return row

    with ThreadPoolExecutor(max_workers=8) as pool:
        archives = list(pool.map(publish, range(len(rows))))
    elapsed = (clock()-start)/1000
    for i, row in enumerate(archives):
        folder = d/str(i)/"link"
        row["client"] = consume(folder,dep)
        require(row["client"]["stream"] == rows[i]["client"]["stream"], folder)
        if i==0:
            row["trap"] = itr.require_trap(folder/"exe-client",folder/"trap-tokenize","gpu_rust_63")
    rejection = lib["publish"](d/"0",rows[0]["args"],policy,"swap",
        failure="LPB1 stale input",wrong={"RUSTC_GPU_BACKEND":str(d/f"{label}-0-1.o")})
    return dict(process_us=wall,ready_to_publication_us=elapsed,archives=archives,swap=rejection)


def summarize(cases):
    """First observed lower median, with no assumption of monotonicity."""
    winners = {}
    for control in ("serial","streams","multicore"):
        mode = "cpu" if control=="multicore" else "gpu"
        # All GPU labels launch the same schedule with a single input.
        distinct = WIDTHS if mode=="cpu" else WIDTHS[1:]
        winners[control] = next((width for width in distinct if
            cases[str(width)]["gpu"]["policies"]["grouped-0"]["wall_us"] <
            cases[str(width)][mode]["policies"][control+"-0"]["wall_us"]),None)
    return winners


def main():
    before = os.sched_getaffinity(0)
    root, dep = lib["resolved"]["derive"]["setup"](HERE,panic="unwind",worker_subdir="shared",
                    worker_source=HERE.parent/"lexer-quality/worker.cu")
    trailer, report = lib["resolved"]["declarations"](root)
    os.sched_setaffinity(0,before)
    report["workers"] = lib["lower"].compile_workers(root,HERE/"worker.cu",threads=True)
    rows = report["inputs"] = prepare(root,dep,trailer)
    write(root/"progress.json",report)
    rng = random.Random(118)
    for policy in lib["POLICIES"]:
        entry = report[policy] = dict(cases={})
        cases = entry["cases"]
        inputs = [r[policy] for r in rows]
        for width in rng.sample((*WIDTHS,5),5):
            tag = str(width)
            cases[tag] = {m:trial(root,policy,tag,m,inputs[:width],REPEATS)
                          for m in rng.sample(["gpu","cpu"],2)}
            write(root/"progress.json",report)
        mixed = inputs[:3]+[inputs[8]]+inputs[4:8]
        cases["mixed"] = {m:trial(root,policy,"mixed",m,mixed,2) for m in ("gpu","cpu")}
        entry["first_lower_median"] = summarize(cases)
        entry["device"] = profile(root,policy,inputs[:2])
        entry["publication"] = {m:deliver(root,dep,policy,rows[:-1],m) for m in ("gpu","cpu")}
        write(root/"progress.json",report)
    write(root/"results.json",report)


if __name__=="__main__":
    main()
