"""Reconstruct raw-source timings and simultaneous requests from saved GX10 data."""

import hashlib
import json
from pathlib import Path
from statistics import median


def check(condition, why):
    if not condition:
        raise ValueError(why)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reject(reason, call, *args):
    try:
        call(*args)
    except ValueError as exc:
        if exc.args == (reason,):
            return reason
        raise
    raise ValueError(("missed control", reason))


def overlap(root, mode):
    trace = read(root / f"trace-{mode}.json")
    row = read(root / "attempts" / ("profile-" + mode) / "result.json")
    nonces = {r["nonce"] for r in row["requests"]}
    events = []
    for key, start, end, *_ in trace["kernels"]:
        check(key in nonces and start < end, "unowned kernel")
        events.extend([(start, -1, key), (end, 1, key)])
    check(len(nonces) == len({k for _, _, k in events}) == 8, "coverage")
    active = set()
    peak = union = shared = previous = 0
    # End before start on adjacent intervals. Count distinct requests, not kernels.
    for at, sign, key in sorted(events, key=lambda x: (x[0], -x[1])):
        if active:
            union += at - previous
        if len(active) >= 2:
            shared += at - previous
        if sign == 1:
            active.remove(key)
        else:
            check(key not in active, "parallel kernels on one request")
            active.add(key)
        peak = max(peak, len(active))
        previous = at
    check(
        not active
        and peak == trace["peak"]
        and union == trace["kernel_union_ns"]
        and shared / 1000 == trace["overlap_us"],
        "overlap",
    )
    return dict(peak=peak, active_ns=union, shared_ns=shared)


def elapsed(r, sample, launched):
    begin, end = r["begin_ns"], r["end_ns"]
    start = r["launch_ns"] if launched else begin
    check(
        start <= begin < end
        and end - begin == r["wall_ns"]
        and end - start == r["total_ns"]
        and (end - start) / 1e6 == sample["total_ms"],
        "startup accounting",
    )
    return (end - start) / 1e6


def generation(log, expected):
    check(log[0].endswith("version=" + expected), "service version")


def worker(dep, info, mode, runs):
    name = "source-flat" if mode in ("cpu4", "cpu8") else "whole"
    prefix = "# env-dep:"
    lines = [
        line[len(prefix) :] for line in dep.splitlines() if line.startswith(prefix)
    ]
    check(
        len(lines) == 4
        and dict(x.split("=", 1) for x in lines)
        == dict(
            GPU_WHOLE_DIGEST=info["binaries"][name],
            GPU_WHOLE_SERVER=str(runs / name),
            GPU_SSA_MASK=str(info["mask"]),
            RUSTC_WRAPPER=str(runs / "executable-driver"),
        ),
        "worker binary",
    )


def attempt(root, mode, phase, i, sample, info, models, reference):
    cold = phase == "cold"
    tag = f"{phase}{i}-{mode}"
    d = root / "attempts" / tag
    r = read(d / "result.json")
    check(r["mode"] == mode and r["tag"] == tag and not r["status"], tag)
    events = [json.loads(s) for s in (d / "cargo.out").read_text().splitlines()]
    artifacts = [x for x in events if x["reason"] == "compiler-artifact"]
    check(
        events[-1] == dict(reason="build-finished", success=True)
        and [x["target"]["name"] for x in artifacts if not x["fresh"]] == r["changed"]
        and len(r["changed"]) == len(artifacts) == 8
        and set(r["changed"]) == models == r["products"].keys(),
        "clean targets",
    )
    ms = elapsed(r, sample, cold and mode != "stock")
    for name, p in r["products"].items():
        check(
            digest(d / name) == p["digest"]
            and p["outputs"] == reference[name]["outputs"],
            "product or output",
        )
    if mode == "stock":
        check(not r.get("requests"), tag)
        return ms
    srv = root / f"cold{i}-service-{mode}"
    log = (srv / "service.log").read_text().splitlines()
    generation(log, info["native"])
    stats = read(srv / "stats.json")
    check(
        sample["ready_us"] == stats["ready_us"]
        and sample["launch_ns"] <= stats["begin_us"] * 1000 <= stats["ready_us"] * 1000
        and (not cold or sample["launch_ns"] == r["launch_ns"]),
        "service clock",
    )
    calls = {q["nonce"]: q for q in r["requests"]}
    raw = [
        dict(x.split("=", 1) for x in line.split()[1:])
        for line in log
        if line.startswith("request ")
    ]
    active = [x for x in raw if r["begin_ns"] <= int(x["sent"]) * 1000 < r["end_ns"]]
    check(
        len(raw) == 16
        and len(active) == len(r["requests"]) == len(calls) == 8
        and {int(x["nonce"]) for x in active} == calls.keys(),
        "service requests",
    )
    for fields in active:
        q = calls[int(fields["nonce"])]
        check(
            all(str(q[k]) == v for k, v in fields.items())
            and q["finish"] * 1000 <= r["end_ns"],
            "service log",
        )
    actions = sorted(
        [read(p) for p in (d / "actions").glob("*.json")], key=lambda a: a["begin_us"]
    )
    probes = [a["discovery"] for a in actions if a["kind"] == "probe"]
    check(probes == (["miss", "miss", "hit"] if cold else ["hit"] * 3), "discovery")
    selected = [a for a in actions if a["kind"] == "selected"]
    check(
        len(actions) == 11
        and len(calls) == len(selected) == 8
        and {a["nonce"] for a in selected} == calls.keys()
        and {a["crate"] for a in selected} == models,
        "requests",
    )
    for a in selected:
        q = calls[a["nonce"]]
        p = r["products"][a["crate"]]
        worker(p["dep_info"], info, mode, Path(a["cwd"]).parents[1])
        check(
            a["ok"]
            and q["ok"]
            and (q["request"], q["object"], q["elf"])
            == (a["request"], a["object"], p["size"])
            and stats["ready_us"] <= q["accepted"] <= q["complete"] <= q["finish"]
            and a["begin_us"] <= q["sent"] <= q["accepted"]
            and a["command"][0] == info["rustc"],
            "routing",
        )
    return ms


def audit(root):
    info, design, summary = [
        read(root / (n + ".json")) for n in ("inputs", "design", "summary")
    ]
    models = set(design["inputs"])
    for name, src in design["inputs"].items():
        check(
            digest(root / "project/src/bin" / (name + ".rs")) == src["digest"], "source"
        )
    report = {}
    products = 0
    for label, phase in (("cold", "cold"), ("persistent", "warm")):
        rows = summary[label]["samples"]
        check(len(rows) == 3 and design["exclude_first"], "pilot inclusion")
        groups = []
        for i, samples in enumerate(rows, 1):
            check(set(samples) == set(design["modes"]), "mode set")
            base = root / "attempts"
            stock = read(base / f"{phase}{i}-stock/result.json")["products"]
            cpu = read(base / f"{phase}{i}-cpu4/result.json")["products"]
            times = {}
            for mode, sample in samples.items():
                times[mode] = attempt(root, mode, phase, i, sample, info, models, stock)
                products += len(models)
                if mode != "stock":
                    check(
                        all(
                            digest(base / f"{phase}{i}-{mode}" / n) == cpu[n]["digest"]
                            for n in models
                        ),
                        "different generated executable",
                    )
            groups.append(times)
        ratios = {
            m: median(g[m] / g["packed"] for g in groups) for m in design["modes"]
        }
        check(ratios == summary[label]["relative_to_packed"], "paired ratios")
        report[label] = dict(
            packed_ms=median(g["packed"] for g in groups), ratios=ratios
        )
    r = read(root / "attempts/cold1-packed/result.json")
    controls = [
        reject(
            "worker binary",
            worker,
            r["products"]["model0"]["dep_info"],
            info,
            "cpu4",
            Path(info["rustc"]).parents[6],
        ),
        reject(
            "startup accounting", elapsed, r, dict(total_ms=r["wall_ns"] / 1e6), True
        ),
        reject(
            "service version",
            generation,
            (root / "cold1-service-packed/service.log").read_text().splitlines(),
            "stale",
        ),
    ]
    report.update(
        controls=controls,
        products=products,
        device={m: overlap(root, m) for m in ("serial", "managed", "packed")},
    )
    return report


if __name__ == "__main__":
    import sys

    print(json.dumps(audit(Path(sys.argv[1])), indent=2))
