"""Audit current CUDA schedules on pre-existing inputs. No timings from instrumentation."""

import argparse
import json
from pathlib import Path
import runpy
import struct
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE / "lexer-instances"))
wide = runpy.run_path(str(BASE / "lexer-wide/run.py"))
from inputs import invoke, write, require, sha, control, FORK
import payload

loans = runpy.run_path(str(BASE / "lexer-loans/compare.py"))
build = wide["lib"]["lower"].compile_workers
TOOLS = ("memcheck", "racecheck", "synccheck")


def read(path):
    return json.loads(path.read_bytes())


def checked(path, digest):
    require(sha(path.read_bytes()) == digest, path)
    return path


def sanitize(d, tool, command, extra=None):
    d.mkdir()
    log = d / "sanitizer.log"
    invoke(
        d,
        "run",
        [
            "compute-sanitizer",
            "--tool",
            tool,
            "--error-exitcode",
            "42",
            "--log-file",
            log,
            *command,
        ],
        extra=extra,
    )
    marker = (
        "RACECHECK SUMMARY: 0 hazards"
        if tool == "racecheck"
        else "ERROR SUMMARY: 0 errors"
    )
    require(marker in log.read_text(), log)
    print(d.relative_to(d.parents[2]), marker, flush=True)
    return dict(tool=tool, log=sha(log.read_bytes()))


def masks(out, root):
    history = read(root / "measurements.json")
    report = {}
    for case in ("original", "reborrow", "mutable"):
        d = out / case
        d.mkdir()
        qin = checked(
            root / case / "typed/input.qin",
            history[case]["typed"]["projection"]["input"],
        )
        # Bit numbers may vary between GPU invocations. Decode them to the
        # corresponding loan records before comparing all active masks.
        image = loans["Image"](qin)
        expected = loans["read"](root / case, image, "cpu")
        rows = report[case] = []
        for tool in TOOLS:
            test = d / tool
            row = sanitize(test, tool, [out / "gpu", qin, test / "gpu.bin"])
            require(loans["read"](test, image, "gpu") == expected, ("loan masks", test))
            rows.append(row)
    return report


def templates(out, root):
    history = read(root / "results.json")
    report = {}
    for policy in ("typed", "resolved"):
        d = out / policy
        d.mkdir()
        old = root / policy / "lexer"
        qin = checked(old / "input.qin", history[policy]["projection"]["input"])
        flags = ["--typed"] if policy == "typed" else []
        rows = report[policy] = []
        for tool in TOOLS:
            test = d / tool
            obj = test / "gpu.lix"
            row = sanitize(test, tool, [out / "gpu", *flags, qin, obj, "1"])
            item = history[policy]["gpu"]
            packet = checked(obj, item["packet"]).read_bytes()
            require(sha(payload.decode(packet)[0]) == item["sha"], obj)
            rows.append(dict(row, packet=item["packet"]))
    return report


def mismatched(src, dest):
    # Keep a well-formed graph and change just one dependency identity word.
    data = bytearray(src.read_bytes())
    (count,) = struct.unpack_from("<I", data, 4)
    (offset,) = [
        p
        for p in range(44, 44 + 20 * count, 20)
        if struct.unpack_from("<I", data, p)[0] == 20
    ]
    data[offset + 4] ^= 1
    dest.write_bytes(data)
    return dest


def grouped(out, root):
    history = read(root / "results.json")
    report = {}
    for policy in ("typed", "resolved"):
        d = out / policy
        d.mkdir()
        ids = (0, 8, 1, 2)
        refs = [history["inputs"][i][policy] for i in ids]
        paths = [
            checked(
                root / "sources" / str(i) / policy / "input.qin",
                r["projection"]["input"],
            )
            for i, r in zip(ids, refs, strict=True)
        ]
        paths[-1] = mismatched(paths[-1], d / "wrong.qin")
        result = report[policy] = dict(
            inputs=[sha(p.read_bytes()) for p in paths], runs=[]
        )
        for name in ("cpu", "gpu", *TOOLS):
            test = d / name
            command = [out / ("cpu" if name == "cpu" else "gpu"), test, "1", *paths]
            if name in TOOLS:
                row = sanitize(test, name, command, {"LEXER_WIDE_ONCE": "grouped"})
                schedules = ["grouped"]
            else:
                test.mkdir()
                invoke(test, "run", command)
                schedules = (
                    ["serial", "multicore"]
                    if name == "cpu"
                    else ["serial", "streams", "grouped"]
                )
                row = dict(schedule=name)
            raw = read(test / "run.out")
            require({s["policy"] for s in raw["samples"]} == set(schedules), test)
            errors = [u["error"] for u in raw["units"]]
            require(errors == [0, 499, 0, 95], (test, errors))
            require(
                all(raw["units"][1][k] == refs[1]["gpu"][k] for k in ("at", "owner")),
                test,
            )
            for i, (u, ref) in enumerate(zip(raw["units"], refs, strict=True)):
                require(u["upload_bytes"] == paths[i].stat().st_size, (i, test))
                for schedule in schedules:
                    obj = test / f"{schedule}-0-{i}.o"
                    if u["error"]:
                        require(not obj.exists() and not u["output_bytes"], obj)
                    else:
                        checked(obj, ref["gpu"]["sha"])
                        require(u["output_bytes"] == obj.stat().st_size, obj)
            result["runs"].append(dict(row, errors=errors, schedules=schedules))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("loans", "instances", "wide", "replay"):
        parser.add_argument(key, type=Path)
    roots = {k: p.resolve(strict=True) for k, p in vars(parser.parse_args()).items()}
    pin = control.preflight()
    pin["candidate"] = control.verified_candidate(FORK, pin["fork"])
    dest = Path(tempfile.mkdtemp(prefix="lexer-checks-", dir=control.ROOT / "runs"))
    print(dest, flush=True)
    report = dict(pin=pin, inputs={})
    for key, root in roots.items():
        identity = read(root / "identity.json")
        for field in ("fork", "revision", "sysroot_sha256", "rustc_sha256"):
            require(identity[field] == pin[field], (root, field))
        require(identity["candidate"]["sha256"] == pin["candidate"]["sha256"], root)
        report["inputs"][key] = dict(
            root=root,
            identity=sha((root / "identity.json").read_bytes()),
            records=sha(
                (
                    root / ("measurements.json" if key == "loans" else "results.json")
                ).read_bytes()
            ),
        )
    for key, unit, check in (
        ("instances", "worker.cu", templates),
        ("wide", "worker.cu", grouped),
        ("loans", "observe.cu", masks),
    ):
        out = dest / key
        out.mkdir()
        row = report[key] = dict(
            workers=build(out, BASE / ("lexer-" + key) / unit, threads=key == "wide")
        )
        row["checks"] = check(out, roots[key])
        write(dest / "progress.json", report)
    report["timing"] = runpy.run_path(str(HERE / "replay.py"))["audit"](roots["replay"])
    write(dest / "results.json", report)
    print("verified", dest, flush=True)


if __name__ == "__main__":
    main()
