"""Fixed-order counterfactuals for the four-unit Cargo experiment.

Validate the raw service and host receipts with graph-bulk/audit.py first.
Keep unobserved gaps fixed, including time lost to host contention. Durations
are wall intervals, not CPU utilization or device occupancy. The measured
service interval includes transfers. Releasing a slot earlier can also
shorten a later request's queue wait, even across Cargo clients.

Startup is worker launch through client preparation start (single client
through lease start). Discovery includes all time from Cargo start to the
first wrapper dispatch. Unit prepare and finish are the host intervals
around each request inside rustc, including host MIR for the program.
Only the lexer separates projection and metadata encoding, using its session
milestones. Publication ends at wrapper completion. All requests removes
send through worker finish (lexer through completion), keeping dependencies.
All cuts are independent except for the explicitly combined cuts.
"""

from collections import defaultdict
from graphlib import TopologicalSorter
from pathlib import Path
import runpy
from statistics import median

bulk = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "graph-bulk/critical.py")
)
PARENTS, check = bulk["PARENTS"], bulk["check"]
CPU, GPU = "cpu-indexed", "gpu-dataflow"
LEX = "rustc_lexer"
COMMANDS = {
    "bench_input": ("bench_input", "35435253"),
    "unicode_xid": ("unicode_xid", "34435253"),
    LEX: ("session", None),
    "compiler": ("program", "32454950"),
}


class Timeline:
    """A node ends at an observed timestamp, starting when all parents finish."""

    def __init__(self, start):
        self.stamps = {"start": start}
        self.edges = {"start": ()}
        self.region = {"start": None}

    def add(self, key, region, stamp, *parents):
        check(key not in self.stamps and type(stamp) is int and parents, key)
        self.stamps[key] = stamp
        self.region[key] = region
        self.edges[key] = parents
        return key

    def analyze(self, wall):
        order = list(TopologicalSorter(self.edges).static_order())
        duration = {"start": 0}
        for key in order[1:]:
            deps = self.edges[key]
            duration[key] = self.stamps[key] - max(self.stamps[k] for k in deps)
            check(duration[key] >= 0, ("overlap or clock reversal", key, deps))

        def replay(removed):
            ends = {"start": 0}
            for key in order[1:]:
                ends[key] = max(ends[k] for k in self.edges[key])
                if self.region[key] not in removed:
                    ends[key] += duration[key]
                if not removed:
                    check(ends[key] == self.stamps[key] - self.stamps["start"], key)
            return ends["cargo_exit"]

        check(replay(set()) == wall, "baseline replay")
        key = "cargo_exit"
        path = []
        while key != "start":
            if duration[key]:
                path.append([key, self.region[key], duration[key]])
            key = max(self.edges[key], key=self.stamps.__getitem__)
        check(sum(ns for _, _, ns in path) == wall, "broken critical path")
        cuts = {name: {name} for name in sorted(set(self.region.values()) - {None})}
        service = {k for k in cuts if k.endswith("_service")}
        cuts["all_services"] = service
        cuts["all_requests"] = service | {"queue_gap", "ingress", "reply"}
        remaining = {name: replay(parts) for name, parts in cuts.items()}
        check(all(0 <= n <= wall for n in remaining.values()), "invalid replay")
        return dict(
            wall_ns=wall,
            critical_path=path[::-1],
            remaining_ns=remaining,
            savings_ns={k: wall - ns for k, ns in remaining.items()},
        )


def _clocks(s):
    """Cold charge includes pre-worker launch and, at eight, client preparation."""
    width, targets, label = s["width"], s["targets"], s["label"]
    check(width in (1, 8) and len(targets) == width, (label, "unsupported width"))
    check(s["mode"] == s["arm"] and label.endswith("-" + s["mode"]), label)
    phase = label.split("-")[0]
    check(phase in ("warm", "cold") and label.startswith(f"{phase}-{width}-"), label)
    clock = s if width == 8 else targets[0]
    start, gate = clock["charge_start_ns"], clock["start_ns"]
    prep = s["preparation_start_ns"] if phase == "cold" and width == 8 else gate
    if width == 8:
        cmd = s["command"]
        check(cmd.count("--jobs") == 1 and cmd[cmd.index("--jobs") + 1] == "1", label)
        check(gate - s["preparation_start_ns"] == s["preparation_ns"] > 0, label)
        check(
            s["last_cargo_exit_ns"] == max(t["cargo_exit_ns"] for t in targets), label
        )
    check(start <= prep <= gate, (label, "startup"))
    check((start < prep) == (phase == "cold" and s["mode"] != "stock"), label)
    for i, t in enumerate(targets):
        tag = label if width == 1 else f"{label}-{i}"
        check(
            t["tag"] == tag
            and set(t["units"]) == PARENTS.keys()
            and t["charge_start_ns"] == (t["start_ns"] if width == 8 else start)
            and t["cargo_exit_ns"] - t["charge_start_ns"] == t["total_ns"]
            and t["cargo_exit_ns"] - t["cargo_start_ns"] == t["cargo_ns"] > 0
            and t["cargo_start_ns"] - t["start_ns"] == t["open_ns"] >= 0
            and t["start_ns"] >= gate
            and t["end_ns"] - t["cargo_exit_ns"] == t["close_ns"] >= 0,
            (tag, "client clock"),
        )
    check(
        max(t["cargo_exit_ns"] for t in targets) - start == s["through_cargo_ns"],
        (label, "wall"),
    )
    return start, prep, gate


def _requests(sample):
    """Order only by actual slot use. A slot serves one thread at a time."""
    slots, threads = {}, {}
    children, nonces, graphs = set(), set(), set()
    occupied = defaultdict(list)
    first = sample["targets"][0]
    for t in sample["targets"]:
        tag = t["tag"]
        check(
            t["service"] == sample["label"]
            and t["variant"] == sample["mode"]
            and t["graph_id"] > 0
            and t["graph_id"] not in graphs
            and t["worker_pid"] == first["worker_pid"] > 0
            and t["server_pid"] == first["server_pid"] > 0
            and set(t["physical"]) == PARENTS.keys()
            and t["dispatch"] == {k: u["begin_ns"] for k, u in t["units"].items()}
            and t["first_ns"] == min(t["dispatch"].values()) - t["cargo_start_ns"]
            and t["host"]["phases_ns"]["launch"] == t["start_ns"] - t["charge_start_ns"]
            and sum(t["host"]["phases_ns"].values()) == t["total_ns"],
            (tag, "client identity"),
        )
        graphs.add(t["graph_id"])
        retained = {int(r["role"]): r["checksum"] for r in t["retained"]}
        check(
            len(t["retained"]) == 3
            and all(int(r["graph"]) == t["graph_id"] for r in t["retained"])
            and retained
            == {
                i: t["products"][k]
                for i, k in enumerate((LEX, "unicode_xid", "bench_input"))
            },
            (tag, "crossed products"),
        )
        check(
            t["physical"]["bench_input"]["interface"] == t["products"]["bench_input"]
            and t["physical"]["unicode_xid"]["object"] == t["products"]["unicode_xid"],
            (tag, "changed dependencies"),
        )
        for name, u in t["units"].items():
            key = f"{tag}/{name}"
            event = t["physical"][name]
            nonce, slot, tid = (int(event[k]) for k in ("nonce", "slot", "tid"))
            check(
                nonce > 0
                and nonce not in nonces
                and tid > 0
                and 0 <= slot < (2 if sample["width"] == 1 else 4)
                and threads.setdefault(slot, tid) == tid
                and slots.setdefault(tid, slot) == slot,
                (key, "request or slot identity"),
            )
            nonces.add(nonce)
            (child,) = u["starts"]
            role, magic = COMMANDS[name]
            check(
                child["tag"] == role
                and child["pid"] > 0
                and child["pid"] not in children
                and child["end_ns"] - child["start_ns"] == child["elapsed_ns"] > 0
                and [int(event[k]) for k in ("sent", "begin", "complete")]
                == [u[k] for k in ("sent_us", "worker_begin_us", "worker_complete_us")]
                and int(event["sent"])
                <= int(event["accepted"])
                <= int(event["received"])
                <= int(event["begin"])
                <= int(event["complete"]),
                (key, "physical request"),
            )
            # The CPU constant request can complete within one microsecond
            # tick. Keep the recorded zero duration, including the slot edge.
            if int(event["begin"]) == int(event["complete"]):
                check(sample["mode"] == CPU and name == "bench_input", key)
            children.add(child["pid"])
            if name == LEX:
                check(
                    event["tag"] == tag
                    and int(event["status"]) == int(event["typed"]) == 0
                    and u["worker_nonce"] == nonce
                    and u["source_sha256"] == u["product"]["source_sha256"],
                    key,
                )
            else:
                check(
                    event["magic"] == magic
                    and int(event["ok"]) == 1
                    and int(event["upload"]) == u["request_bytes"]
                    and int(event["finish"]) >= int(event["complete"]),
                    key,
                )
            occupied[slot].append((int(event["accepted"]), key))
    previous = {}
    for jobs in occupied.values():
        jobs.sort()
        for (_, a), (_, b) in zip(jobs, jobs[1:]):
            previous[b] = a + "/released"
    return previous


def _unit(graph, t, name, parents, previous):
    tag = t["tag"]
    key = f"{tag}/{name}"
    u, event = t["units"][name], t["physical"][name]
    (child,) = u["starts"]
    launch = graph.add(key + "/dispatch", "dispatch_gap", u["begin_ns"], *parents)
    prep = graph.add(key + "/child", "fork", child["start_ns"], launch)
    end = child["end_ns"]
    if name == LEX:
        host = t["host"]
        ready = child["start_ns"] + host["lexer_projection_ns"]
        end -= host["lexer_encode_ns"]
        check(
            0 < host["lexer_projection_ns"]
            and 0 < host["lexer_encode_ns"]
            and end - ready == host["lexer_exchange_ns"] > 0,
            key,
        )
        prep = graph.add(key + "/projected", "lexer_projection", ready, prep)
    sent = graph.add(key + "/sent", name + "_prepare", u["sent_us"] * 1000, prep)
    # Only the residual delay after both send and slot availability is a
    # free queue gap. Recompute any wait for the predecessor in each replay.
    deps = [sent]
    if key in previous:
        deps.append(previous[key])
    accepted = graph.add(
        key + "/accepted", "queue_gap", int(event["accepted"]) * 1000, *deps
    )
    begin = graph.add(
        key + "/service", "ingress", u["worker_begin_us"] * 1000, accepted
    )
    done = graph.add(
        key + "/complete", name + "_service", u["worker_complete_us"] * 1000, begin
    )
    # The lexer logs completion before sending the reply. Its unmeasured
    # delivery time remains in host exchange, outside the known slot interval.
    release = graph.add(
        key + "/released",
        "reply",
        int(event.get("finish", event["complete"])) * 1000,
        done,
    )
    stop = graph.add(key + "/returned", name + "_finish", end, release)
    if name == LEX:
        stop = graph.add(key + "/encoded", "lexer_encode", child["end_ns"], stop)
    return graph.add(key + "/published", "publication", u["published_ns"], stop)


def schedule(sample):
    """Replay one native arm through the last successful Cargo exit."""
    check(sample["mode"] in (CPU, GPU), "requires native receipts")
    start, prep, gate = _clocks(sample)
    previous = _requests(sample)
    g = Timeline(start)
    launch = g.add("prepared", "startup", prep, "start")
    ready = g.add("gate", "client_preparation", gate, launch)
    exits = []
    for t in sample["targets"]:
        tag = t["tag"]
        opened = g.add(tag + "/open", "launch_skew", t["start_ns"], ready)
        cargo = g.add(tag + "/cargo", "lease", t["cargo_start_ns"], opened)
        units = t["units"]
        order = sorted(units, key=lambda k: units[k]["begin_ns"])
        discover = g.add(
            tag + "/first", "discovery", units[order[0]]["begin_ns"], cargo
        )
        published = {}
        for i, name in enumerate(order):
            deps = set(PARENTS[name])
            if i and sample["width"] == 8:
                deps.add(order[i - 1])
            check(deps <= published.keys(), (tag, name, "dependency order"))
            parents = [published[k] for k in sorted(deps)] or [discover]
            published[name] = _unit(g, t, name, parents, previous)
        exits.append(
            g.add(
                tag + "/exit", "cargo_tail", t["cargo_exit_ns"], published["compiler"]
            )
        )
    wall = sample["through_cargo_ns"]
    g.add("cargo_exit", "join", start + wall, *exits)
    model = g.analyze(wall)
    model["slot_predecessors"] = previous
    return model


def _files(t, k):
    # Per-target trees have different absolute directories.
    return sorted(
        (Path(p).name, digest) for p, digest in t["units"][k]["sources"].items()
    )


def _parity(group):
    stock, cpu, gpu = (group[k] for k in ("stock", CPU, GPU))
    for st, a, b in zip(stock["targets"], cpu["targets"], gpu["targets"], strict=True):
        check(
            st.get("bias") == a.get("bias") == b.get("bias")
            and a["binary"] == b["binary"]
            and a["units"][LEX]["product"] == b["units"][LEX]["product"]
            and a["products"] == b["products"],
            (a["tag"], "output or edit mismatch"),
        )
        for k in PARENTS:
            check(
                _files(st, k) == _files(a, k) == _files(b, k) and _files(st, k),
                (a["tag"], k, "different inputs"),
            )


def report(groups):
    """Paired budgets in ns. Positive required savings indicate a miss."""
    check(groups, "empty groups")
    pairs = []
    seen = set()
    phase = groups[0][GPU]["label"].split("-")[:2]
    for group in groups:
        check(set(group) == {"stock", CPU, GPU}, "expected three matched arms")
        stem = group[GPU]["label"].removesuffix("-" + GPU)
        check(stem.split("-")[:2] == phase and stem not in seen, stem)
        seen.add(stem)
        for k, s in group.items():
            check(s["mode"] == k and s["label"] == f"{stem}-{k}", (stem, k))
            _clocks(s)
        _parity(group)
        cpu, gpu = (schedule(group[k]) for k in (CPU, GPU))
        stock = group["stock"]["through_cargo_ns"]
        budget = dict(
            matched_cpu_win=cpu["wall_ns"] - 1,
            stock_2x=stock // 2,
            stock_10x=stock // 10,
        )
        pairs.append(
            dict(
                label=stem,
                stock_ns=stock,
                cpu=cpu,
                gpu=gpu,
                budget_ns=budget,
                required_savings_ns={k: gpu["wall_ns"] - v for k, v in budget.items()},
            )
        )

    def medians(key):
        return {k: median(p[key][k] for p in pairs) for k in pairs[0][key]}

    return dict(
        pairs=pairs,
        median_budget_ns=medians("budget_ns"),
        median_required_savings_ns=medians("required_savings_ns"),
        median_gpu_savings_ns={
            k: median(p["gpu"]["savings_ns"][k] for p in pairs)
            for k in pairs[0]["gpu"]["savings_ns"]
        },
        unmodeled=[
            "32-client load",
            "fused graph",
            "changes to CPU contention or slot assignment",
        ],
    )
