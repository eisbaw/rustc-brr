"""Measure LRA1 inference, independent rustc imports and downstream specialization."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import runpy
from statistics import median
import struct

HERE = Path(__file__).resolve().parent
inline = runpy.run_path(str(HERE.parent / "lexer-inline/run.py"))
clients = runpy.run_path(str(HERE / "clients.py"))
exports = inline["exports"]
runtime, lib = inline["runtime"], inline["lib"]
consumers, CLIENTS = inline["consumers"], inline["CLIENTS"]
LLVM = consumers.instances["LLVM"]
from inputs import FORK, invoke, require, sha, write
from reader import Reader

CASES = ("original", "edited")
POLICIES = ("typed", "resolved")
DEVICES = ("cpu", "gpu")
TABLE = "deduced_param_attrs"


def payloads(path, prefix):
    rows = {}
    for line in path.read_text().splitlines():
        if line.startswith(prefix):
            parts = re.fullmatch(prefix + r"(\d+) (-|\d+(?:,\d+)*)", line)
            require(parts and int(parts[1]) not in rows, (path, line))
            rows[int(parts[1])] = (
                [] if parts[2] == "-" else list(map(int, parts[2].split(",")))
            )
    return rows


def encoded(folder, job, *, dep=None):
    measurement = inline["metadata"](folder, job, full_dep=dep)
    defs, rows, stats = measurement
    values = payloads(folder / "profile.err", "GPU attrs ")
    owners = Counter({i: n for (i, _, table), n in rows.items() if table == TABLE})
    require(
        owners == Counter(values.keys()) and all(str(i) in defs for i in values),
        (folder, owners, values),
    )
    if not dep:
        require(
            stats["queries"].get(TABLE, 0) == len(values), (folder, stats["queries"])
        )
    return measurement, values


def compare(reference, actual, defs):
    # An empty attribute vector is a legitimate row. Never fill in missing rows.
    def owner(i):
        return dict(owner=i, path=defs.get(str(i)))

    return dict(
        missing=[
            dict(**owner(i), expected=reference[i])
            for i in sorted(reference.keys() - actual.keys())
        ],
        unexpected=[
            dict(**owner(i), actual=actual[i])
            for i in sorted(actual.keys() - reference.keys())
        ],
        different=[
            dict(**owner(i), expected=reference[i], actual=actual[i])
            for i in sorted(reference.keys() & actual.keys())
            if reference[i] != actual[i]
        ],
    )


def attributes(folder, report, full, device, groups):
    for mode in ("metadata", "link"):
        trace, actual = encoded(
            folder / ("profile-" + mode), folder / mode / "publish.json"
        )
        reference, expected = full[mode]
        report[mode]["tables"] = inline["differences"](reference, trace)
        report[mode]["encoded"] = actual
        report[mode]["payload_delta"] = compare(expected, actual, reference[0])
    defs = full["link"][0][0]
    stock = full["link"][1]
    measured = report["link"]["encoded"]
    imported = payloads(folder / "link/import-graph.out", "attrs ")
    report["imported"] = imported
    report["import_delta"] = compare(stock, imported, defs)
    if device is None:
        groups.update(
            previously_present=sorted(measured.keys() & stock.keys()),
            previously_missing=sorted(stock.keys() - measured.keys()),
        )
        require(
            [len(groups[k]) for k in ("previously_present", "previously_missing")]
            == [32, 34],
            groups,
        )
    else:
        report["device"] = device
        report["device_delta"] = compare(stock, device, defs)
        report["publication_delta"] = compare(device, measured, trace[0])
    report["by_owner"] = {
        group: [
            dict(
                owner=i,
                path=defs[str(i)],
                expected=stock[i],
                device=device.get(i) if device is not None else None,
                encoded=measured.get(i),
                imported=imported.get(i),
            )
            for i in ids
        ]
        for group, ids in groups.items()
    }


def altered_record(obj, *, clear_return=False):
    raw = obj.read_bytes()
    image = Reader(raw)
    pos = image.attribute_offset
    require(len(image.rows) == 74 and raw[pos : pos + 4] == b"LRA1", obj)
    offset = pos + 4 + 8 * list(image.rows).index(12)
    require(struct.unpack_from("<I", raw, offset) == (12,), obj)
    buf = bytearray(raw)
    if clear_return:
        require(buf[offset + 4] & 4, "missing return mutation flag")
        buf[offset + 4] &= ~4
    else:
        buf[offset] = 13
    # Deliberately skip Reader verification of the malformed packet. Its seal
    # must pass so that rustc itself has to reject the mismatched owner.
    lanes = [2166136261] * 32
    for i, b in enumerate(buf[:-136]):
        lanes[i % 32] = ((lanes[i % 32] ^ b) * 16777619) & 0xFFFFFFFF
    struct.pack_into("<32I", buf, len(buf) - 136, *lanes)
    return bytes(buf)


def negatives(root, out, case, policy, tool, objects):
    bad = out / "owner.o"
    bad.write_bytes(altered_record(objects["gpu"]))
    readonly = out / "readonly.o"
    readonly.write_bytes(altered_record(objects["gpu"], clear_return=True))
    return {
        name: exports["publication"](
            root,
            out / ("wrong-" + name),
            case,
            policy,
            tool,
            obj,
            "metadata,link",
            direct_unwind=direct,
            attributes=attrs,
            reject=reason,
            probe=probe,
        )
        for name, obj, direct, attrs, reason, probe in (
            ("disabled", objects["gpu"], True, False, "LRM1 attribute selection", None),
            (
                "enabled",
                objects["legacy"],
                True,
                True,
                "LRM1 attribute selection",
                None,
            ),
            ("owner", bad, True, True, "LRM1 attribute owner", None),
            ("return", readonly, True, True, "LRM1 attribute return", None),
            (
                "untracked",
                objects["gpu"],
                True,
                True,
                "LRM1 missing attribute owner",
                "attribute",
            ),
            ("keep", objects["gpu"], False, True, "unknown opcode 22", None),
            (
                "remove",
                objects["kept-gpu"],
                True,
                True,
                "unexpected cleanup block",
                None,
            ),
        )
    }


def workers(root, out, kernels, report):
    # Reuse the primary compiler flags verbatim for the cleanup-preserving pair.
    commands = json.loads((root / "identity.json").read_text())["workers"]
    keep = out / "kept"
    (keep / "shared").mkdir(parents=True)
    records = report["comparison_workers"] = {}
    for device in DEVICES:
        binary = keep / "shared" / device
        cmd = commands[device]["cmd"].copy()
        require(
            cmd[-3:] == [str(HERE / "worker.cu"), "-o", str(root / "shared" / device)],
            cmd,
        )
        cmd[-1] = binary
        cmd.insert(1, "-DGPU_KEEP_CLEANUP")
        invoke(
            keep,
            "build-" + device,
            cmd,
            extra={"PATH": "/usr/local/cuda/bin:/usr/bin:/bin"}
            if device == "gpu"
            else None,
        )
        records[device] = sha(binary.read_bytes())
    legacy = out / "legacy"
    invoke(
        out,
        "build-legacy",
        [
            "g++",
            "-x",
            "c++",
            "-std=c++17",
            "-O3",
            "-fno-strict-aliasing",
            HERE.parent / "lexer-inline/worker.cu",
            "-o",
            legacy,
        ],
    )
    records["legacy"] = sha(legacy.read_bytes())
    existing = json.loads((root / "measurements.json").read_text())
    before = os.sched_getaffinity(0)
    try:
        os.sched_setaffinity(0, {6})
        for case in (*CASES, "mutable"):
            bad = case == "mutable"
            report[case] = {}
            for policy in POLICIES:
                packet = root / case / policy
                path = keep / case / policy
                path.mkdir(parents=True)
                (path / "input.qin").hardlink_to(packet / "input.qin")
                row = report[case][policy] = {"workers": {}}
                for device in DEVICES:
                    row["workers"][device] = existing[case][policy][device]
                    record = lib["compile_one"](
                        keep, path, policy, device, invalid=bad, extra_kernels=kernels
                    )
                    row["workers"]["kept-" + device] = record
                require(
                    all(
                        s["error"] == (499 if bad else 0)
                        for s in row["workers"].values()
                    ),
                    path,
                )
                if bad:
                    continue
                require(
                    row["workers"]["kept-cpu"]["sha"]
                    == row["workers"]["kept-gpu"]["sha"],
                    path,
                )
                row["transform"] = inline["prove_transform"](
                    path / "gpu.o", packet / "gpu.o"
                )
                for prefix, d in (("", packet), ("kept-", path)):
                    cpu = row["workers"][prefix + "cpu"]
                    gpu = row["workers"][prefix + "gpu"]
                    samples = list(
                        map(
                            int,
                            re.findall(
                                r"^attributes_ns=(\d+)$",
                                (d / "cpu.err").read_text(),
                                re.M,
                            ),
                        )
                    )
                    require(
                        len(samples) == len(cpu["samples_us"]) and min(samples) > 0,
                        (d, samples),
                    )
                    cpu.update(
                        attributes_ns=samples, attributes_us=median(samples[1:]) / 1000
                    )
                    (kernel,) = [
                        k
                        for k in gpu["trace"]["kernels"]
                        if k[0] == "runtimeAttributes"
                    ]
                    gpu["attributes_us"] = (kernel[4] - kernel[3]) / 1000
                    require(gpu["attributes_us"] > 0, d)
                    print(
                        case,
                        policy,
                        prefix + "attributes_us",
                        cpu["attributes_us"],
                        gpu["attributes_us"],
                        flush=True,
                    )
                dest = out / "prior" / policy
                dest.mkdir(parents=True, exist_ok=True)
                invoke(
                    dest,
                    case,
                    [
                        legacy,
                        *(["--typed"] if policy == "typed" else []),
                        packet / "input.qin",
                        dest / (case + ".o"),
                        "1",
                    ],
                )
    finally:
        os.sched_setaffinity(0, before)
    write(root / "progress.json", report)


def run(development):
    tool = exports["DEV"] if development else FORK
    kernels = list(runtime["KERNELS"])
    kernels.insert(kernels.index("runtimeLayout"), "runtimeAttributes")
    direct = kernels.copy()
    direct.insert(direct.index("runtimeBlocks"), "runtimeInline")
    root = runtime["main"](HERE, extra_kernels=direct)
    out = root / "comparison"
    out.mkdir()
    report = dict(compiler=sha(tool.read_bytes()), development=development)
    workers(root, out, kernels, report)
    dep = out / "libunicode_xid.rlib"
    src = lib["resolved"]["derive"]["unicode_source"]("unicode-xid", "0.2.6")
    flags = [
        "-Cpanic=unwind" if f == "-Cpanic=abort" else f for f in lib["pub"]["FLAGS"]
    ]
    invoke(out, "full-dependency", [tool, *flags, src, "-o", dep])
    mismatches = []
    seed = 164
    for case in CASES:
        ref = root / case
        report[case]["stock"] = lib["clients"](ref, root / "libunicode_xid.rlib")
        originals = {k: consumers.concrete(root, ref, k) for k in CLIENTS}
        stock_graphs = {k: LLVM(ref / (k + ".ll")) for k in CLIENTS}
        imported = payloads(ref / "import-graph.out", "attrs ")
        require(len(imported) == 66, (ref, imported))
        full = {}
        for policy in POLICIES:
            path = out / case / policy
            path.mkdir(parents=True)
            row = report[case][policy]
            groups = row["groups"] = {}
            objects = {
                "legacy": out / "prior" / policy / (case + ".o"),
                **{d: ref / policy / (d + ".o") for d in DEVICES},
                **{
                    "kept-" + d: out / "kept" / case / policy / (d + ".o")
                    for d in DEVICES
                },
            }
            for mode, obj in objects.items():
                target = path / mode
                legacy = mode == "legacy"
                current = row[mode] = exports["trial"](
                    root,
                    target,
                    case,
                    policy,
                    tool,
                    obj,
                    originals,
                    direct_unwind=not mode.startswith("kept-"),
                    attributes=not legacy,
                )
                if not full:
                    for kind in ("metadata", "link"):
                        full[kind] = encoded(
                            out / case / "full" / kind,
                            target / kind / "publish.json",
                            dep=dep,
                        )
                    require(
                        not full["metadata"][1] and full["link"][1] == imported,
                        (case, compare(imported, full["link"][1], full["link"][0][0])),
                    )
                    report[case]["stock"]["attributes"] = imported
                attrs = Reader(obj.read_bytes()).attributes
                require(bool(attrs) != legacy, obj)
                attributes(target, current, full, None if legacy else attrs, groups)
                if not legacy and (
                    any(current["publication_delta"].values())
                    or current["imported"] != attrs
                ):
                    mismatches.append(str(target))
                for key in CLIENTS:
                    c = current["clients"][key]
                    c["calls"] = clients["compare"](
                        target / "link",
                        key,
                        c["specializations"],
                        stock_graphs[key],
                        row["legacy"]["clients"][key]["specializations"],
                        LLVM,
                    )
                    seed += 1
                    q = c["runtime"] = clients["quality"](
                        ref, target / "link", key, seed
                    )
                    print(
                        case,
                        policy,
                        mode,
                        key,
                        "lexer/other",
                        c["calls"]["lexer"],
                        c["calls"]["other"],
                        "runtime ratio",
                        round(q["ratio"], 3),
                        "CI95",
                        q["ci95"],
                        "PRD limit 1.05",
                        q["within_limit"],
                        flush=True,
                    )
                current["extra_keys"] = {
                    kind: sum(current["clients"][k]["calls"][kind] for k in CLIENTS)
                    for kind in ("lexer", "other")
                }
                print(
                    case,
                    policy,
                    mode,
                    "encoded",
                    len(current["link"]["encoded"]),
                    "missing/unexpected/different",
                    [
                        len(values)
                        for values in current["link"]["payload_delta"].values()
                    ],
                    "extra keys",
                    current["extra_keys"],
                    flush=True,
                )
                write(root / "progress.json", report)
            require(row["legacy"]["extra_keys"] == {"lexer": 7, "other": 36}, path)
            for prefix in ("", "kept-"):
                a, b = (row[prefix + d] for d in DEVICES)
                for kind in ("metadata", "link"):
                    require(
                        a[kind]["metadata"] == b[kind]["metadata"]
                        and a[kind]["encoded"] == b[kind]["encoded"],
                        (path, prefix, kind),
                    )
                for k in CLIENTS:
                    require(
                        a["clients"][k]["calls"] == b["clients"][k]["calls"],
                        (path, prefix, k),
                    )
            row["cleanup_delta"] = compare(
                row["gpu"]["device"], row["kept-gpu"]["device"], full["link"][0][0]
            )
            row["negative"] = negatives(root, path, case, policy, tool, objects)
            write(root / "progress.json", report)
    report["publication_failures"] = mismatches
    write(root / "results.json", report)
    require(not mismatches, ("published attributes differ from device", mismatches))
    print(root / "results.json", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", action="store_true")
    run(**vars(parser.parse_args()))
