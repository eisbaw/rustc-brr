"""Measure resident scalar specialization on the pinned original lexer graph."""

from collections import Counter
import json
import os
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
attrs = runpy.run_path(str(HERE.parent / "lexer-attributes/run.py"))
exports, lib, runtime = (attrs[k] for k in ("exports", "lib", "runtime"))
consumers, clients, LLVM = (attrs[k] for k in ("consumers", "clients", "LLVM"))
CASES, POLICIES, CLIENTS = (attrs[k] for k in ("CASES", "POLICIES", "CLIENTS"))
from inputs import FORK, invoke, require, sha, write
from mutations import Reader, reseal
import measure


class Located(Reader):
    def __init__(self, data):
        self.offsets = {}
        super().__init__(data)

    def block(self):
        pos = self.pos
        block = super().block()
        self.offsets[id(block)] = pos
        return block


def expected(x):
    if x.op != 22 or x.imm[0] != 2:
        return None
    target = x.imm[1]
    if target in (48189, 48190, 7149):
        return {48189: 23, 48190: 24, 7149: 27}[target]
    if target in (3937, 30978):
        a = x.params[0][1]
        if target == 3937 and a[:2] in ((1, 0), (3, 0), (4, 0)):
            return 25
        if target == 30978 and a[:2] == (9, 0) and a[4][1][1][:2] in ((1, 0), (4, 0)):
            return 26
    return None


def verify(control, obj, final_usage=None):
    # Reconstruct the expected byte delta from the independent direct worker.
    # This includes the call witnesses, successors, locals, attributes and ELF.
    r = Located(control.read_bytes())
    edits = {}
    sites = []
    for owner, b in r.bodies.items():
        for pc, x in b.code.items():
            if op := expected(x):
                edits[r.offsets[id(x)]] = op
                sites.append([owner, pc, x.site, x.imm[1], op])
    require(Counter(edits.values()) == {23: 6, 24: 1, 25: 18, 26: 15, 27: 1}, sites)
    if final_usage:
        final_usage(r, edits)
    require(reseal(r.raw, edits) == obj.read_bytes(), ("bad opcode delta", obj))
    return sites


def workers(root, direct, kernels, report, final_usage=None):
    first = json.loads((root / "measurements.json").read_text())
    shared = direct / "shared"
    shared.mkdir(parents=True)
    report["control_workers"] = lib["lower"].compile_workers(
        shared, HERE.parent / "lexer-attributes/worker.cu"
    )
    for case in (*CASES, "mutable"):
        bad = case == "mutable"
        report[case] = {}
        for policy in POLICIES:
            src = root / case / policy
            dest = direct / case / policy
            dest.mkdir(parents=True)
            (dest / "input.qin").hardlink_to(src / "input.qin")
            row = report[case][policy] = {}
            work = row["workers"] = {}
            for device in ("cpu", "gpu"):
                work[device] = first[case][policy][device]
                work["direct-" + device] = lib["compile_one"](
                    direct, dest, policy, device, invalid=bad, extra_kernels=kernels
                )
            require(all(x["error"] == (499 if bad else 0) for x in work.values()), dest)
            if not bad:
                require(work["direct-cpu"]["sha"] == work["direct-gpu"]["sha"], dest)
                row["sites"] = verify(dest / "gpu.o", src / "gpu.o", final_usage)
                print(
                    case,
                    policy,
                    "worker warm us",
                    {k: v["warm_us"] for k, v in work.items()},
                    flush=True,
                )
    write(root / "progress.json", report)


def negatives(root, folder, case, policy, obj):
    r = Located(obj.read_bytes())
    probes = {}
    for b in r.bodies.values():
        for x in b.code.values():
            if x.op >= 23:
                probes.setdefault(x.op, r.offsets[id(x)])

    def reject(name, path, mode, reason):
        return exports["publication"](
            root,
            folder / name,
            case,
            policy,
            FORK,
            path,
            "metadata,link",
            direct_unwind=mode,
            attributes=True,
            reject=reason,
        )

    results = {"disabled": reject("disabled", obj, True, "unknown opcode")}
    for op, pos in probes.items():
        path = folder / f"wrong-{op}.o"
        path.write_bytes(
            reseal(r.raw, {pos: {23: 24, 24: 27, 25: 26, 26: 25, 27: 23}[op]})
        )
        results[str(op)] = reject(
            f"reject-{op}", path, "specialize", "LRM1 specialization identity"
        )
    return results


def stock(root, case, report):
    ref = root / case
    data = report[case]["stock"] = lib["clients"](ref, root / "libunicode_xid.rlib")
    data["scaled"] = measure.build(root, ref, lib["module"]["PROFILE"])
    originals = {k: consumers.concrete(root, ref, k) for k in CLIENTS}
    graphs = {k: LLVM(ref / (k + ".ll")) for k in CLIENTS}
    for k in CLIENTS:
        data[k]["code"] = measure.inventory(ref, k, graphs[k])
    # Capture the stock optimized bodies for attribution only after device export.
    cmd = json.loads((ref / "stock.json").read_text())["cmd"]
    cmd[cmd.index("-o") + 1] = ref / "optimized.mir"
    cmd[cmd.index("--emit=link")] = "--emit=mir"
    invoke(ref, "optimized", cmd)
    return originals, graphs


def compare(root, direct, case, policy, dep, originals, graphs, full, report, seed, *, timeout=8):
    ref = root / case
    source = ref / policy
    path = root / "comparison" / case / policy
    row = report[case][policy]
    for mode, obj in (
        ("direct", direct / case / policy / "gpu.o"),
        ("cpu", source / "cpu.o"),
        ("gpu", source / "gpu.o"),
    ):
        dest = path / mode
        current = row[mode] = exports["trial"](
            root,
            dest,
            case,
            policy,
            FORK,
            obj,
            originals,
            direct_unwind=True if mode == "direct" else "specialize",
            attributes=True,
        )
        if not full:
            for kind in ("metadata", "link"):
                full[kind] = attrs["encoded"](
                    ref / "provider" / kind, dest / kind / "publish.json", dep=dep
                )
            require(
                full["link"][1]
                == attrs["payloads"](ref / "import-graph.out", "attrs "),
                "wrong provider attributes",
            )
        device = Reader(obj.read_bytes()).attributes
        attrs["attributes"](dest, current, full, device, {})
        require(
            not any(current["publication_delta"].values())
            and current["imported"] == device,
            dest,
        )
        link = dest / "link"
        for k in CLIENTS:
            c = current["clients"][k]
            c["calls"] = clients["compare"](
                link,
                k,
                c["specializations"],
                graphs[k],
                row["direct"]["clients"][k]["specializations"],
                LLVM,
            )
            c["code"] = measure.inventory(link, k, LLVM(link / (k + ".ll")))
            if mode != "cpu":
                seed += 1
                c["process"] = clients["quality"](ref, link, k, seed, timeout=timeout)
        current["surplus"] = sum(
            len(current["clients"][k]["calls"]["extra"]) for k in CLIENTS
        )
        print(
            case,
            policy,
            mode,
            "extra",
            current["surplus"],
            "attribute differences",
            len(current["link"]["payload_delta"]["different"]),
            flush=True,
        )
        if mode != "cpu":
            current["scaled"] = measure.build(root, link, lib["module"]["PROFILE"])
            seed += 1
            current["vs_stock"] = measure.scaled(ref, link, seed)
        if mode == "gpu":
            seed += 1
            current["vs_direct"] = measure.scaled(path / "direct/link", link, seed)
        write(root / "progress.json", report)
    for kind in ("metadata", "link"):
        require(
            row["cpu"][kind]["metadata"] == row["gpu"][kind]["metadata"], (path, kind)
        )
    for k in CLIENTS:
        require(
            row["cpu"]["clients"][k]["calls"] == row["gpu"]["clients"][k]["calls"],
            (path, k),
        )
    row["reject"] = negatives(root, path, case, policy, source / "gpu.o")
    require(row["direct"]["surplus"] == 43, path)
    return seed


def main(candidate=HERE, final_usage=None):
    kernels = list(runtime["KERNELS"])
    kernels.insert(kernels.index("runtimeLayout"), "runtimeAttributes")
    kernels.insert(kernels.index("runtimeBlocks"), "runtimeInline")
    root = runtime["main"](candidate, extra_kernels=kernels)
    direct = root / "direct"
    report = dict(compiler=sha(FORK.read_bytes()))
    before = os.sched_getaffinity(0)
    try:
        os.sched_setaffinity(0, {6})
        workers(root, direct, kernels, report, final_usage)
        dep = direct / "libunicode_xid.rlib"
        src = lib["resolved"]["derive"]["unicode_source"]("unicode-xid", "0.2.6")
        flags = [
            "-Cpanic=unwind" if f == "-Cpanic=abort" else f for f in lib["pub"]["FLAGS"]
        ]
        invoke(direct, "full-dependency", [FORK, *flags, src, "-o", dep])
        seed = 180
        for case in CASES:
            originals, graphs = stock(root, case, report)
            full = {}
            for policy in POLICIES:
                seed = compare(
                    root,
                    direct,
                    case,
                    policy,
                    dep,
                    originals,
                    graphs,
                    full,
                    report,
                    seed,
                    timeout=None if final_usage else 8,
                )
                write(root / "progress.json", report)
        for policy in POLICIES:
            require(
                report["original"][policy]["gpu"]["vs_stock"]["digest"]
                != report["edited"][policy]["gpu"]["vs_stock"]["digest"],
                ("ineffective scaled edit", policy),
            )
        write(root / "results.json", report)
        print(root / "results.json", flush=True)
    finally:
        os.sched_setaffinity(0, before)
    return root


if __name__ == "__main__":
    main()
