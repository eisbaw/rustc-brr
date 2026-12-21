"""Release diagnostics on unmodified compiler and generated 16-library source graphs."""
from collections import Counter
import json
from pathlib import Path
import random
import subprocess
import tempfile
import traceback

import journey
from source_graph import (Service, graph, check, require, control, sha, graphs, corpus,
                          FROZEN, GENERATED, CRATES, WIDE, selected, invoke, inspect,
                          baseline, environment)
import resident
import sampling
import tracing
import confirmation


def save(path, data):
    path.write_text(json.dumps(data, indent=2)+"\n")


def restore(root):
    """Use only the pristine local upstream plus the distributed delta bundle."""
    fork = control.FORK
    fresh = root/"restored"
    bundle = fork.with_suffix(".bundle")
    subprocess.run(["git","clone","-q","--shared","--no-checkout",control.SOURCE,fresh],check=True)
    subprocess.run(["git","bundle","verify",bundle],cwd=fresh,check=True)
    subprocess.run(["git","fetch",bundle,"refs/heads/gpu/resident-mir"],cwd=fresh,check=True)
    subprocess.run(["git","switch","-q","--detach","FETCH_HEAD"],cwd=fresh,check=True)
    control.require_clean(fresh,"restored")
    actual = control.source(fresh)
    require(actual == control.source(fork), "restored fork mismatch")
    return dict(bundle=sha(bundle.read_bytes()), source=actual)


def metadata(folder, package):
    """Retain the complete host event inventory, including declaration queries."""
    crox = control.ROOT/"runs/measureme/target/release/crox"
    subprocess.run([crox,"--dir",folder,"--minimum-duration","0"],cwd=folder,check=True)
    trace = folder/"chrome_profiler.json"
    data = json.loads(trace.read_text())
    names = {r["pid"]:r["args"]["name"] for r in data if r["name"]=="process_name"}
    counters = {n:Counter() for n in selected(package)}
    duration = {n:Counter() for n in counters}
    for event in data:
        if event["ph"] != "X":
            continue
        name = names[event["pid"]]
        if name in counters:
            counters[name][event["name"]] += 1
            duration[name][event["name"]] += event["dur"]
    for name, count in counters.items():
        require(count["gpu_worker"] == 1 and count["write_crate_metadata"] and
                not count["LLVM_module_codegen_emit_obj"],(name,count))
        if name != WIDE:
            forbidden = {"parse_crate","typeck_root","mir_built","mir_borrowck","optimized_mir",
                         "collect_and_partition_mono_items","codegen_unit"}
            require(not forbidden.intersection(count), (name,forbidden.intersection(count)))
    return dict(events=counters,inclusive_us=duration,trace=sha(trace.read_bytes()))


def service_args(package):
    return dict(slots=4 if package == GENERATED else 2,large=package == GENERATED)


def trace(folder, work, package, expected):
    folder.mkdir()
    out = {}
    for mode in ("serial","live","host"):
        where = folder/mode
        where.mkdir()
        target = where/"target"
        profile = mode == "host"
        with Service(where/"daemon",mode="serial" if mode=="serial" else "live",
                     warm=True,trace=not profile,**service_args(package)) as service:
            row = invoke(where,work,target,package,"gpu",service,profile=profile)
        inspect(row,where,target,package,"gpu",expected,requests=service.rows())
        if profile:
            row["metadata"] = metadata(where,package)
        else:
            row["activity"] = tracing.inspect(service,row["wall_ns"])
            print(package,mode,"overlap us",row["activity"]["overlap_us"],flush=True)
        row["service"] = service.stats
        out[mode] = row
        save(where/"result.json",row)
    require(out["serial"]["objects"] == out["live"]["objects"],"schedule changed object")
    return out


def evaluate(folder, work, package, expected, mode, shared):
    """One clean target. Keep the validation and native timings outside service timing."""
    folder.mkdir()
    target = folder/"target"
    worker = mode == "warm"
    if worker:
        shared.check_identity()
    begin = len(shared.rows()) if worker else 0
    role = "gpu" if worker else mode
    row = invoke(folder,work,target,package,role,shared if worker else None)
    if worker:
        requests = shared.completed(begin+len(selected(package)))[begin:]
    else:
        requests = []
    inspect(row,folder,target,package,role,expected,requests=requests)
    return row


def compare(root, package):
    root.mkdir()
    if package == FROZEN:
        work,_ = graph.workspace(root/"trial")
        expected = 0
    else:
        work = root/"workspace"
        expected = graphs.extra(work,"hir")
    profiles = trace(root/"profiles",work,package,expected)
    results = {}
    for mode in ("cold","stock","disabled","llvm"):
        folder = root/mode
        if mode == "cold":
            folder.mkdir()
            target = folder/"target"
            with Service(folder/"daemon",**service_args(package)) as s:
                row = invoke(folder,work,target,package,"gpu",s)
            inspect(row,folder,target,package,"gpu",expected,requests=s.rows())
            require(row["objects"] == profiles["live"]["objects"], "cold object mismatch")
            row.update(service=s.stats,cold_ns=s.stats["elapsed_ns"])
        else:
            row = evaluate(folder,work,package,expected,mode,None)
        results[mode] = row
        save(folder/"result.json",row)

    # Persistent trials are a separate experiment. Initial cold samples above are diagnostic only.
    rounds = []
    modes = ["stock","llvm","warm"]
    with Service(root/"shared",warm=True,**service_args(package)) as shared:
        for i, order in enumerate(confirmation.orders(random.Random(520023), modes)):
            block = {}
            for mode in order:
                folder = root/f"{i}-{mode}"
                row = evaluate(folder,work,package,expected,mode,shared)
                if mode=="warm":
                    require(row["objects"] == results["cold"]["objects"],"unstable GPU output")
                binary = folder/"target/release"/package
                if package == FROZEN:
                    native = confirmation.native(binary,*corpus.cases()[package])
                    quality = native["runtime_ns"]
                else:
                    native = sampling.runtime(binary,expected)
                    quality = native["median_ns"]
                row.update(quality_ns=quality,native=native)
                save(folder/"result.json",row)
                block[mode] = row
            print(package,i,{k:round(r["wall_ns"]/1e6,2) for k,r in block.items()},flush=True)
            rounds.append(block)
    summaries = {}
    for mode in modes[:2]:
        summaries[mode] = dict(
            build=sampling.summary([b[mode]["wall_ns"]/b["warm"]["wall_ns"] for b in rounds[1:]]),
            quality=sampling.summary([b["warm"]["quality_ns"]/b[mode]["quality_ns"] for b in rounds[1:]]))
    return dict(service=shared.stats,profiles=profiles,diagnostics=results,rounds=rounds,
                summary=summaries)


def main():
    root = check.begin("source-cargo-")
    try:
        worker = resident.identity()
        check.unicode_source("rustc_lexer","0.1.0")
        check.unicode_source("unicode-xid","0.2.6")
        env = environment(FROZEN,root/"probe","gpu")
        require(Path(subprocess.check_output([check.RUSTC,"--print=sysroot"],env=env,
                    text=True).strip()).samefile(check.RUSTC.parents[1]), "wrong sysroot")
        results = dict(worker=worker,snapshot=baseline.snapshot(),restore=restore(root),
                       cargo_home=str(baseline.check_cargo_config(root)))
        for key, action in [("frozen",journey.frozen),("replace",journey.replace),
                            ("generated",journey.generated),
                            (FROZEN,lambda r:compare(r,FROZEN)),(GENERATED,lambda r:compare(r,GENERATED))]:
            print(key,flush=True)
            results[key] = action(root/key)
            save(root/"results.json",results)
        require(worker == resident.identity(),"worker changed during sampling")
        print(root,flush=True)
    except (Exception,SystemExit):
        (root/"failure.log").write_text(traceback.format_exc())
        raise


if __name__ == "__main__":
    main()
