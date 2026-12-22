"""Offline audit of the registered TASK-147 generated graphs, independent of the runner."""

from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import random
import re
import runpy
from statistics import median
import struct
import sys
import tomllib

SOURCE = Path(__file__).resolve().parents[1] / "source-executable"
programs = runpy.run_path(str(SOURCE / "programs.py"))
inspect_elf = runpy.run_path(str(SOURCE / "inspect_elf.py"))["inspect"]
SLOTS = dict(cpu4=4, cpu8=8, serial=4, packed=4)
GPU = ("serial", "packed")
MODES = ["stock", *SLOTS]
ARGS = (1, 2, 9, 36, 103)
# Frozen identity of the three archived GX10 screens. This binds the tools and
# both stage 1 sysroots even when the working tree has since moved on.
IDENTITY = "dcad5df7f14514ea556907821d4f567c10bdc9d1e4d1d53f897ca08e9a38121f"
PIPELINE = """lex_lines parse_entry mark_tiles catalog_tiles evaluate_constants
parse_bodies seal_offsets resolve_entry compile optimize transform pack_offsets
lower_memory plan_executable link_executable publish""".split()


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def reject(reason, call, *args):
    try:
        call(*args)
    except ValueError as exc:
        if exc.args == (reason,):
            return reason
        raise
    raise ValueError(("missed negative control", reason))


def read(path):
    return json.loads(path.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(raw):
    value = 0xCBF29CE484222325
    for byte in raw:
        value = (value ^ byte) * 0x100000001B3 & ((1 << 64) - 1)
    return f"{value:016x}"


def identity(raw):
    check(sha(raw) == IDENTITY, "wrong toolchain identity")
    return json.loads(raw)


def run_dir(info):
    return next(folder for folder in Path(info["rustc"]).parents if folder.name == "runs")


@lru_cache(None)
def fixture(i):
    name = f"model{i}".encode()
    src = programs["models"](i).encode()
    payload = name + src
    words = 6 + (len(payload) + 3) // 4
    request = struct.pack("<4s5I", b"SRC6", words, len(src), len(name), 0, 0)
    request += payload.ljust(4 * words - 24, b"\0")
    outputs = {str(n): programs["value"](n, i) for n in ARGS}
    check(len(set(outputs.values())) > 1, "constant output")
    return src, fingerprint(request), len(request), outputs


def inputs(root, size):
    info = identity((root / "inputs.json").read_bytes())
    design = read(root / "design.json")
    rng = random.Random(520023 + size)
    orders = [rng.sample(MODES, len(MODES)) for _ in range(4)]
    check(design["model_count"] == size and design["slots"] == SLOTS
          and design["orders"] == orders and design["modes"] == MODES
          and design["mask"] == info["mask"] == 30 and design["exclude_first"]
          and design["cold"] == design["persistent"] == 3
          and design["command"] == ["cargo", "build", "--release", "--frozen", "--bins",
                                    "-j8", "--message-format=json-render-diagnostics"]
          and design["settings"] == dict(GPU_SOURCE_SCAN="1", GPU_COLD_ARENA="device",
                                          GPU_COLD_PACK="1"), "wrong experiment")
    project = root / "project"
    manifest = tomllib.loads((project / "Cargo.toml").read_text())
    check(manifest == {"package": dict(name="models", version="0.1.0", edition="2021"),
                       "profile": {"release": {"codegen-units": 1}}}, "unexpected manifest")
    models = {}
    for i in range(size):
        name = f"model{i}"
        src, request, length, outputs = fixture(i)
        check((project / "src/bin" / (name + ".rs")).read_bytes() == src
              and design["inputs"][name] == dict(seed=520023 + i, digest=sha(src),
                                                 source_bytes=len(src)), name)
        elf = (root / "attempts/trace-packed" / name).read_bytes()
        parsed = inspect_elf(elf, src.decode(), name)
        check(parsed["reached"] == 1023, name)
        models[name] = dict(outputs=outputs, digest=sha(elf), size=len(elf), elf=parsed,
                            request=request, upload=length, object=fingerprint(elf))
    check(models.keys() == design["inputs"].keys() ==
          {p.stem for p in (project / "src/bin").glob("*.rs")}, "target set")
    return info, models, orders


def timing(row):
    begin, end = row["begin_ns"], row["end_ns"]
    launch = row.get("launch_ns", begin)
    cold = row["phase"].startswith("cold") and row["mode"] != "stock"
    check(("launch_ns" in row) == cold and launch <= begin < end
          and row["total_ns"] == end - launch and row["wall_ns"] == end - begin
          and row["startup_ns"] == 0, "wrong timing boundary")
    return launch


def artifact(event, remote, tag):
    target = event["target"]
    name = target["name"]
    project = remote / "project"
    exe = str(remote / "targets" / tag / "release" / name)
    check(event["reason"] == "compiler-artifact" and event["fresh"] is False
          and target["kind"] == target["crate_types"] == ["bin"]
          and event["executable"] == exe and event["filenames"] == [exe]
          and event["manifest_path"] == str(project / "Cargo.toml")
          and target["src_path"] == str(project / "src/bin" / (name + ".rs"))
          and event["profile"]["opt_level"] == "3", "wrong Cargo artifact")
    return name


def native_action(action, info, remote, row, models, req):
    name = action["crate"]
    p, model = row["products"][name], models[name]
    c = action["command"]
    base = remote.parent
    out = remote / "targets" / row["tag"] / "release/deps"
    suffix, = [a.split("=-")[1] for a in c if a.startswith("extra-filename=-")]
    binary = out / (name + "-" + suffix)
    check(re.fullmatch("[0-9a-f]{16}", suffix) and action["output"] == str(binary)
          and action["dep_info"] == str(binary.with_suffix(".d"))
          and action["cwd"] == str(remote / "project") and action["ok"]
          and c[:5] == [info["rustc"], "--crate-name", name, "--edition=2021", f"src/bin/{name}.rs"]
          and c[c.index("--out-dir") + 1] == str(out) and "--extern" not in c
          and [c[i + 1] for i, v in enumerate(c) if v == "-C"] ==
          ["opt-level=3", "embed-bitcode=no", "codegen-units=1", c[21],
           "extra-filename=-" + suffix, "strip=debuginfo"]
          and re.fullmatch("metadata=[0-9a-f]{16}", c[21])
          and "--emit=dep-info,link" in c, "wrong selected compiler command")
    worker = "whole" if row["mode"] in GPU else "source-flat"
    deps = p["dep_info"].splitlines()
    files = f"src/bin/{name}.rs {base}/executable-driver {base}/{worker}"
    check(deps[0] == f"{binary}.d: {files}" and deps[2] == f"{binary}: {files}"
          and [s for s in deps if s.startswith("# env-dep:")] == [
              "# env-dep:GPU_WHOLE_DIGEST=" + info["binaries"][worker],
              "# env-dep:GPU_SSA_MASK=30", f"# env-dep:GPU_WHOLE_SERVER={base}/{worker}",
              f"# env-dep:RUSTC_WRAPPER={base}/executable-driver",
              f"# env-dep:GPU_MODEL_COUNT={len(models)}"], "wrong worker binding")
    check(action["nonce"] == req["nonce"] and req["flags"] == 240
          and req["magic"] == "36435253" and req["ok"] == 1
          and req["request"] == action["request"] == model["request"]
          and req["object"] == action["object"] == model["object"]
          and req["upload"] == model["upload"] and req["elf"] == action["bytes"] == model["size"]
          and row["begin_ns"] // 1000 <= action["begin_us"] <= req["sent"]
          <= req["accepted"] <= req["received"] <= req["begin"] <= req["complete"]
          <= action["end_us"] <= row["artifacts_ns"][name] // 1000, "crossed worker response")


def attempt(root, tag, info, models, stock, queues):
    folder = root / "attempts" / tag
    remote = run_dir(info) / root.name
    row = read(folder / "result.json")
    start = timing(row)
    check(row["tag"] == tag == row["phase"] + "-" + row["mode"]
          and not row["status"] and not row["fresh"] and row["products"].keys() == models.keys(), tag)
    events = list(map(json.loads, (folder / "cargo.out").read_text().splitlines()))
    arrivals = read(folder / "arrivals.json")
    check(events[-1] == dict(reason="build-finished", success=True)
          and len(events) == len(arrivals) == len(models) + 1
          and arrivals == sorted(arrivals) and row["begin_ns"] <= arrivals[0]
          and arrivals[-2] <= row["end_ns"], "wrong artifact timing")
    names = [artifact(a, remote, tag) for a in events[:-1]]
    check(sorted(names) == sorted(models) and names == row["changed"]
          and dict(zip(names, arrivals[:-1])) == row["artifacts_ns"], tag)
    native = row["mode"] != "stock"
    for name in names:
        p = row["products"][name]
        check(p["outputs"] == models[name]["outputs"] and len(p["runtime_ns"]) == len(ARGS)
              and min(p["runtime_ns"]) > 0, "runtime or output")
        if native:
            check(all(p[k] == models[name][k] for k in ("digest", "size", "elf")), "wrong native ELF")
        else:
            pair = p["digest"], p["size"]
            check(re.fullmatch("[0-9a-f]{64}", pair[0]) and pair[1] > 0
                  and stock.setdefault(name, pair) == pair, "stock binary drift")
    actions = [read(path) for path in (folder / "actions").glob("*.json")]
    hits = {r["nonce"]: r for r in row.get("requests", [])}
    if native:
        selected = [a for a in actions if a["kind"] == "selected"]
        probes = sorted((a for a in actions if a["kind"] == "probe"), key=lambda a: a["begin_us"])
        check(len(selected) == len(hits) == len(models) == len(row["requests"])
              and len(actions) == len(selected) + 3 and sorted(a["crate"] for a in selected) == sorted(models)
              and [a["command"][1] for a in probes] == ["-vV", "-", "-vV"]
              and [a["discovery"] for a in probes] ==
              (["hit"] * 3 if tag.startswith("warm") else ["miss", "miss", "hit"]), tag)
        for action in selected:
            native_action(action, info, remote, row, models, hits[action["nonce"]])
        points = []
        for hit in hits.values():
            intervals = [(hit["sent"], hit["accepted"]), (hit["received"], hit["begin"])]
            check(sum(b - a for a, b in intervals) == hit["queue_us"], tag)
            for a, b in intervals:
                points.extend([(a, 1), (b, -1)])
        peak = active = 0
        for _, change in sorted(points):
            active += change
            peak = max(active, peak)
        check(peak == queues[tag]["peak_waiting"], "queue depth")
    else:
        check(not actions and not hits, "native work in stock")
    tail = (row["end_ns"] - arrivals[-2]) / 1e6
    check(queues[tag]["exit_tail_ms"] == tail and not queues[tag]["reader_lag_ms"], tag)
    metrics = dict(
        total_ms=(row["end_ns"] - start) / 1e6, cargo_ms=row["wall_ns"] / 1e6,
        first_ms=(arrivals[0] - start) / 1e6, last_ms=(arrivals[-2] - start) / 1e6,
        exit_tail_ms=tail, bodies_per_second=1024 * len(models) * 1e9 / row["total_ns"],
        runtime_ms=median(t for p in row["products"].values() for t in p["runtime_ns"]) / 1e6,
        bytes=sum(p["size"] for p in row["products"].values()),
    )
    if native:
        req = row["requests"]
        first = min(h["sent"] for h in req)
        last = max(h["finish"] for h in req)
        check(last * 1000 <= row["end_ns"] and row["span_us"] == last - first, tag)
        metrics.update(
            first_sent_ms=(1000 * first - start) / 1e6,
            queue_ms=median(h["queue_us"] for h in req) / 1000,
            max_queue_ms=max(h["queue_us"] for h in req) / 1000,
            service_ms=median(h["complete"] - h["begin"] for h in req) / 1000,
            slots_used=len({h["slot"] for h in req}),
            request_span_ms=(last - first) / 1000,
        )
    return row, metrics


def fields(line):
    return dict(word.split("=", 1) for word in line.split() if "=" in word)


def service(folder, mode, info, rows, reported=None):
    stats = read(folder / "stats.json")
    lines = (folder / "service.log").read_text().splitlines()
    worker = "whole" if mode in GPU else "source-flat"
    checksum, data = (folder / "discovery/version").read_bytes().split(b"\n", 1)
    version = data.decode().splitlines()
    base = run_dir(info)
    check(checksum.decode() == fingerprint(data) and version[0] == "discovery1 " + info["native"]
          and [x.split()[0] for x in version[1:4]] ==
          [info["rustc"], str(base / "executable-driver"), str(base / worker)]
          and version[4:8] == [info["binaries"][worker], info["rustc"], "-vV", ""]
          and "\n".join(version[8:]) == info["version"], "worker discovery")
    listen, = [fields(line) for line in lines if line.startswith("listening ")]
    ready, = [fields(line) for line in lines if line.startswith("ready ")]
    start, = [fields(line) for line in lines if line.startswith("startup ")]
    check(listen == dict(pid=str(stats["pid"]), version=info["native"])
          and all(str(stats[k]) == v for k, v in (ready | start).items())
          and int(ready["slots"]) == SLOTS[mode]
          and ready["mode"] == ("serial" if mode == "serial" else "live")
          and int(ready["device"]) == (4 * (192 << 20) if mode in GPU else 0), folder)
    if mode in GPU:
        arena, = [fields(line) for line in lines if line.startswith("arena ")]
        check(arena["policy"] == "device", "arena layout")
    hits = [h for row in rows for h in row["requests"]]
    records = [fields(line) for line in lines if line.startswith("request ")]
    check(len(records) == len(hits) == len({h["nonce"] for h in hits}), folder)
    threads, previous = {}, {}
    for hit, record in zip(hits, records):
        check(record == {k: str(v) for k, v in hit.items() if k != "queue_us"}, "worker receipt")
        slot = hit["slot"]
        check(0 <= slot < SLOTS[mode] and threads.setdefault(slot, hit["tid"]) == hit["tid"]
              and previous.get(slot, stats["ready_us"]) <= hit["accepted"]
              and hit["complete"] <= hit["finish"], "slot reuse")
        previous[slot] = hit["finish"]
    check(len(threads) == len(set(threads.values())), "thread reuse")
    err = (folder / "stderr").read_text().splitlines()
    prefix = "GPU ssa " if mode in GPU else "CPU ssa "
    ssa = [fields(line) for line in err if line.startswith(prefix)]
    check(len(ssa) == len(hits) and all(t["mask"] == "30" for t in ssa)
          and {(int(t["nonce"]), t["request"]) for t in ssa} ==
          {(h["nonce"], h["request"]) for h in hits}, "optimizer coverage")
    if mode == "serial":
        windows = sorted((h["begin"], h["complete"]) for h in hits)
        check(all(a[1] <= b[0] for a, b in zip(windows, windows[1:])), "serial lock")
    if len(rows) == 2:
        first, warm = rows
        launch = first["launch_ns"]
        check(all(reported[k] == v for k, v in stats.items())
              and reported["ready_ms"] == (stats["ready_us"] * 1000 - launch) / 1e6,
              "wrong startup attribution")
        if mode in GPU:
            check(all(reported[k] == int(v) for k, v in arena.items() if k != "policy"),
                  "wrong CUDA startup")
        check(launch <= stats["begin_us"] * 1000 <= stats["ready_us"] * 1000
              and launch + stats["listen_ns"] <= first["begin_ns"]
              and first["end_ns"] < warm["begin_ns"]
              and warm["end_ns"] <= launch + stats["elapsed_ns"] - stats["shutdown_ns"], folder)
        return launch + stats["elapsed_ns"]


def overlap(trace, row):
    hits = {h["nonce"]: h for h in row["requests"]}
    streams = trace["slots"]
    check(set(streams) == {"0", "1", "2", "3"} and len({v[0] for v in streams.values()}) == 4,
          "trace slot coverage")
    names = defaultdict(list)
    launches = []
    totals, last, marks = Counter(), {}, []
    for nonce, begin, end, stream, kernel, grid, block in trace["kernels"]:
        check(nonce in hits, "unknown trace nonce")
        hit = hits[nonce]
        check(streams[str(hit["slot"])] == [stream, hit["tid"]], "crossed kernel stream")
        if kernel == PIPELINE[0]:
            launches.append(nonce)
        check(0 < grid and 0 < block and last.get(stream, 0) <= begin < end, "kernel ordering")
        last[stream] = end
        names[nonce].append(kernel)
        totals[kernel] += end - begin
        marks.extend(((begin, 1, nonce), (end, -1, nonce)))
    check(launches == list(hits) and all(v == PIPELINE for v in names.values()), "pipeline")
    active = set()
    union = shared = prior = peak = 0
    for at, delta, nonce in sorted(marks):
        if active:
            union += at - prior
        if len(active) > 1:
            shared += at - prior
        check((nonce in active) == (delta < 0), "invalid kernel interval")
        if delta < 0:
            active.remove(nonce)
        else:
            active.add(nonce)
        peak = max(peak, len(active))
        prior = at
    check((shared > 0) == (row["mode"] == "packed") and not active
          and re.fullmatch("[0-9a-f]{64}", trace["trace"])
          and union == trace["kernel_union_ns"] and trace["overlap_us"] == shared / 1000
          and trace["totals_ns"] == totals and trace["fraction"] == union / row["wall_ns"],
          "wrong device overlap")
    return dict(peak=peak, overlap_us=shared / 1000, union_us=union / 1000,
                overlap_fraction=(shared / 1000) * 1000 / union,
                cargo_fraction=union / row["wall_ns"], totals_ns=dict(totals))


def paired(summary, name, groups, rows):
    samples = summary[name]["samples"]
    check(len(samples) == len(groups) == 3, name)
    runtime = defaultdict(list)
    for group, sample in zip(groups, samples):
        for mode, value in group.items():
            value.update(
                speedup_vs_stock=group["stock"]["total_ms"] / value["total_ms"],
                speedup_of_packed=value["total_ms"] / group["packed"]["total_ms"],
                runtime_vs_stock=value["runtime_ms"] / group["stock"]["runtime_ms"],
                gap_10x_ms=value["total_ms"] - group["stock"]["total_ms"] / 10,
            )
            check(all(sample[mode][k] == v for k, v in value.items()), ("sample", name, mode))
        gpu, stock = [rows[sample[m]["tag"]]["products"] for m in ("packed", "stock")]
        for crate in gpu:
            runtime[crate].append(median(gpu[crate]["runtime_ns"]) / median(stock[crate]["runtime_ns"]))
    med = {m: {k: median(g[m][k] for g in groups) for k in groups[0][m]} for m in MODES}
    for mode, metrics in med.items():
        check(all(summary[name]["medians"][mode][k] == v for k, v in metrics.items()),
              ("medians", name, mode))
    return dict(
        total_ms={m: t["total_ms"] for m, t in med.items()},
        packed_speedup={m: med[m]["speedup_of_packed"] for m in MODES if m != "packed"},
        wins={m: sum(g[m]["total_ms"] > g["packed"]["total_ms"] for g in groups)
              for m in MODES if m != "packed"},
        gap_10x_ms=med["packed"]["gap_10x_ms"], runtime_vs_stock=med["packed"]["runtime_vs_stock"],
        worst_bin_median=max(map(median, runtime.values())),
        bins_over_1_05=[k for k, v in runtime.items() if median(v) > 1.05],
        bins_with_any_pair_over_1_05=sum(max(v) > 1.05 for v in runtime.values()),
    )


def screen(root, size):
    info, models, orders = inputs(root, size)
    summary = read(root / "summary.json")
    queues = read(root / "queues.json")
    check(summary["size"] == size and summary["generated"], root)
    rows, stock, groups = {}, {}, {"cold": [], "persistent": []}
    boundary = 0
    for i, order in enumerate(orders):
        for g in groups.values():
            g.append({})
        for mode in order:
            pair = []
            for name, prefix in (("cold", "cold"), ("persistent", "warm")):
                tag = f"{prefix}{i}-{mode}"
                row, measurements = attempt(root, tag, info, models, stock, queues)
                rows[tag] = row
                sample = (summary[name]["samples"][i - 1] if i else summary["warmup"][name])[mode]
                check(sample["tag"] == tag and all(sample[k] == v for k, v in measurements.items()), tag)
                groups[name][-1][mode] = measurements
                pair.append(row)
            check(boundary <= timing(pair[0]) and pair[0]["end_ns"] < pair[1]["begin_ns"], "trial order")
            reported = summary["services"][i - 1] if i else summary["warmup"]["services"]
            boundary = (service(root / f"pair{i}-{mode}", mode, info, pair, reported[mode])
                        if mode != "stock" else pair[1]["end_ns"])
    result = {k: paired(summary, k, v[1:], rows) for k, v in groups.items()}
    for mode in GPU:
        tag = "trace-" + mode
        row, _ = attempt(root, tag, info, models, stock, queues)
        rows[tag] = row
        service(root / ("profile-" + mode), mode, info, [row])
        trace = read(root / (tag + ".json"))
        metrics = overlap(trace, row)
        check(all(summary["traces"][mode][k] == v for k, v in metrics.items()), tag)
        del metrics["totals_ns"]
        result[tag] = metrics
    check(rows.keys() == {p.name for p in (root / "attempts").iterdir()}, "attempt population")
    guards = queues["guards"]
    row = rows["trace-packed"]
    trace = read(root / "trace-packed.json")
    actions = [read(f) for f in (root / "attempts/trace-packed/actions").glob("*.json")]
    by_name = {a["crate"]: a for a in actions if a["kind"] == "selected"}
    by_nonce = {h["nonce"]: h for h in row["requests"]}
    first, second = [by_name[n] for n in guards["crossed"]]
    a, b = [by_nonce[act["nonce"]] for act in (first, second)]
    check([a["slot"], b["slot"]] == guards["slots"] and a["slot"] != b["slot"]
          and guards["rejected_target"] == f"model{size}", "negative control slots")
    remote = run_dir(info) / root.name
    altered = [list(k) for k in trace["kernels"]]
    altered[0][3] = 0
    wrong = dict(info, binaries=dict(info["binaries"], whole=info["binaries"]["source-flat"]))
    forged = (root / "inputs.json").read_bytes().replace(
        info["binaries"]["whole"].encode(), wrong["binaries"]["whole"].encode()
    )
    cold = rows["cold1-packed"]
    first_event = json.loads((root / "attempts/trace-packed/cargo.out").read_text().splitlines()[0])
    result["rejected"] = [
        reject("wrong toolchain identity", identity, forged),
        reject("wrong timing boundary", timing, dict(cold, total_ns=cold["wall_ns"])),
        reject("wrong Cargo artifact", artifact, dict(first_event, fresh=True), remote, row["tag"]),
        reject("wrong worker binding", native_action, first, wrong, remote, row, models, a),
        reject("crossed worker response", native_action, first, info, remote, row, models, b),
        reject("crossed kernel stream", overlap, dict(trace, kernels=altered), row),
    ]
    result["builds"] = len(rows)
    result["requests"] = sum(len(r.get("requests", [])) for r in rows.values())
    result["artifacts"] = sum(len(r["products"]) for r in rows.values())
    return result


def audit(roots):
    by_size = {read(root / "design.json")["model_count"]: root for root in roots}
    check(len(roots) == 3 and set(by_size) == {8, 32, 64}, "registered graphs")
    return dict(
        generated={size: screen(by_size[size], size) for size in sorted(by_size)},
        limits=[
            "Three measured pairs per graph. No frozen-suite or 95% runtime gate claim.",
            "Only packed trace ELFs retained. Other outputs and runtime rely on trial records.",
            "Worker identity uses archived tool hashes, discovery records and dep-info. No worker files.",
            "Kernel overlap uses exported intervals. Nsight databases and raw transfer events unavailable.",
        ],
    )


if __name__ == "__main__":
    print(json.dumps(audit([Path(x) for x in sys.argv[1:]]), indent=2))
