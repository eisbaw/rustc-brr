"""Instrument captured device requests separately from the benchmark."""

import argparse
from pathlib import Path
import json
import runpy
import shutil
import sys
import tempfile

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "compiler-program"))
program = runpy.run_path(str(BASE / "compiler-program/run.py"))
from inputs import control, FORK, require, invoke, sha, write
import resident

sys.path.insert(0, str(BASE / "lexer-places"))
import events

read = program["read"]


def digest(path):
    return sha(path.read_bytes())


def clean(folder, tool):
    path = folder / "sanitizer.log"
    marker = (
        "RACECHECK SUMMARY: 0 hazards"
        if tool == "racecheck"
        else "ERROR SUMMARY: 0 errors"
    )
    log = path.read_text()
    require(marker in log and "ERROR:" not in log, log[-1200:])
    print(folder.name, marker, flush=True)
    return digest(path)


def inspect_places(out, root, tool, case, policy):
    d = out / (case + "-" + policy + "-" + tool)
    d.mkdir()
    original = root / case / policy
    sample = read(root / "measurements.json")[case][policy]
    qin = original / "input.qin"
    require(digest(qin) == sample["projection"]["input"], qin)
    expected = sample["gpu"]
    obj = d / "output.o"
    command = [
        "compute-sanitizer",
        "--tool",
        tool,
        "--error-exitcode",
        "42",
        "--log-file",
        d / "sanitizer.log",
        root / "shared/gpu",
    ]
    if policy == "typed":
        command.append("--typed")
    invoke(
        d,
        "test",
        [*command, qin, obj, "1"],
        extra={"LEXER_PLACES": "on"},
        code=int(bool(expected["error"])),
    )
    test = read(d / "test.out")
    for field in (
        "error",
        "owner",
        "at",
        "upload_bytes",
        "output_bytes",
        "event_bytes",
    ):
        require(test[field] == expected[field], (d, field, test[field]))
    require(obj.exists() == (not test["error"]), d)
    if obj.exists():
        require(digest(obj) == expected["sha"] == sample["cpu"]["sha"], d)
    sidecar = d / "output.o.lpl"
    ref = original / "cpu.o.lpl"
    require(digest(ref) == sample["cpu"]["table"], ref)
    events.compare(events.table(ref), events.table(sidecar))
    return dict(
        tool=tool,
        case=case,
        policy=policy,
        table=digest(sidecar),
        error=test["error"],
        log=clean(d, tool),
    )


def combined(out, programs, places, replay, tool):
    d = out / ("mixed-" + tool)
    attempts = out / ("inputs-" + tool)
    attempts.mkdir()
    srv = resident.Service(
        d, slots=1, executable=replay / "shared/gpu", sanitizer=tool, warm=True
    )
    srv.settings.update(LPB_ATTEMPTS=str(attempts), LEXER_LOCKED="1")
    rows = []

    def library(tag, policy, folder, expected):
        a = attempts / tag
        a.mkdir()
        if expected == 499:
            # The standalone loan experiment uses a different unicode-xid
            # build. Reproject its original edit with Cargo's locked dependency.
            prime = replay / "attempts/edit-0-prime-typed-gpu"
            cfg = read(prime / "config.json")
            cmd = read(prime / "receipt.json")["project"]["command"]
            require(Path(cmd[0]) == FORK and policy == "typed", cmd)
            dep = Path(cmd[cmd.index("--extern") + 1].split("=", 1)[1])
            require(digest(dep) == cfg["dep"]["hash"], dep)
            cmd[cmd.index(cfg["lib"])] = str(places / "mutable/src/lib.rs")
            cmd[cmd.index("--out-dir") + 1] = str(a)
            invoke(
                a,
                "project",
                cmd,
                extra=program["wrapper"].projection(cfg, a / "input.qin"),
            )
        else:
            shutil.copyfile(folder / "input.qin", a / "input.qin")
        row = {"tag": tag, "input": digest(a / "input.qin")}
        if not expected:
            require(row["input"] == read(folder / "receipt.json")["packet"], folder)
        elif expected == 95:
            require(
                row["input"]
                == read(places / "measurements.json")["mutable"][policy]["projection"][
                    "input"
                ],
                folder,
            )
        cfg = dict(socket=srv.env["GPU_WHOLE_SOCKET"], policy=policy)
        reply = program["submit"](srv, a, cfg, row)
        (a / "response").write_bytes(reply)
        body = json.loads(reply)
        obj = a / "native.o"
        require(body["error"] == expected and obj.exists() == (not expected), (a, body))
        row["error"] = expected
        if not expected:
            row["object"] = digest(obj)
            require(row["object"] == read(folder / "receipt.json")["object"], folder)
        rows.append(row)

    def executable(policy, broken=False):
        src = programs / "proof" / policy / "native"
        sample = read(programs / "results.json")["proof"][policy + "-native"]
        request = (src / "request").read_bytes()
        reply = (src / "reply").read_bytes()
        require(
            sha(request) == sample["sha256"]["request"]
            and sha(reply[:-16]) == sample["sha256"]["obj"],
            src,
        )
        name = "truncated" if broken else policy
        cmd = [resident.CLIENT]
        import subprocess

        r = subprocess.run(
            cmd,
            input=request[:-4] if broken else request,
            capture_output=True,
            timeout=60,
            env=dict(resident.check.env_for(d), **srv.env, GPU_SSA_MASK="31"),
        )
        (d / (name + ".err")).write_bytes(r.stderr)
        (d / (name + ".reply")).write_bytes(r.stdout)
        if broken:
            require(r.returncode and not r.stdout, (name, r.stderr))
        else:
            require(not r.returncode and r.stdout == reply, (name, r.stderr))
        rows.append(dict(program=name, exit=r.returncode, reply=sha(r.stdout)))

    with srv:
        library("first-resolved", "resolved", replay / "attempts/trace-resolved-gpu", 0)
        executable("resolved")
        library("wrong-dep-typed", "typed", places / "mutable/typed", 95)
        library("invalid-typed", "typed", places / "mutable/typed", 499)
        executable("stock", True)
        executable("stock")
        library(
            "edited-typed", "typed", replay / "attempts/edit-0-library-typed-gpu", 0
        )
        executable("typed")
        library("final-resolved", "resolved", replay / "attempts/trace-resolved-gpu", 0)
    lines = [
        x
        for x in srv.log.read_text().splitlines()
        if x.startswith(("library ", "request "))
    ]
    require(
        [l.split()[0] for l in lines]
        == [
            "library",
            "request",
            "library",
            "library",
            "request",
            "library",
            "request",
            "library",
        ],
        lines,
    )
    hits = [resident.fields(l) for l in lines]
    require(
        len({x["tid"] for x in hits}) == 1
        and len({x["nonce"] for x in hits}) == len(hits),
        hits,
    )
    for hit, r in zip(
        hits, [x for x in rows if x.get("program") != "truncated"], strict=True
    ):
        if "tag" in r:
            require(
                (hit["tag"], int(hit["nonce"]), int(hit["status"]))
                == (r["tag"], r["library_nonce"], int(bool(r["error"]))),
                hit,
            )
        else:
            import struct

            proof = struct.pack("<QQ", int(hit["request"], 16), int(hit["object"], 16))
            require(
                (d / (r["program"] + ".reply")).read_bytes()[-16:] == proof
                and hit["ok"] == "1",
                hit,
            )
    require(rows[0]["object"] == rows[-1]["object"] != rows[-3]["object"], rows)
    return dict(tool=tool, checks=rows, log=clean(d, tool))


def main():
    parser = argparse.ArgumentParser()
    for name in ("programs", "places", "replay"):
        parser.add_argument(name, type=Path)
    roots = {
        name: path.resolve(strict=True)
        for name, path in vars(parser.parse_args()).items()
    }
    pin = control.preflight()
    pin["candidate"] = control.verified_candidate(FORK, pin["fork"])
    out = Path(tempfile.mkdtemp(prefix="compiler-audit-", dir=control.ROOT / "runs"))
    print(out, flush=True)
    info = {}
    for name, path in roots.items():
        historical = read(path / "identity.json")
        for key in (
            "fork",
            "revision",
            "sysroot_sha256",
            "rustc_sha256",
            "corpus_sha256",
        ):
            require(historical[key] == pin[key], (path, key))
        require(historical["candidate"]["sha256"] == pin["candidate"]["sha256"], path)
        if name != "programs":
            require(
                historical["worker_sources_sha256"] == pin["worker_sources_sha256"]
                and digest(path / "shared/gpu")
                == historical["workers"]["gpu"]["sha256"],
                path,
            )
        info[name] = dict(
            root=path,
            pin=digest(path / "identity.json"),
            records=digest(
                path / ("measurements.json" if name == "places" else "results.json")
            ),
        )
    report = dict(pin=pin, inputs=info, combined=[], places=[])
    for tool in ("memcheck", "racecheck", "synccheck"):
        report["combined"].append(combined(out, **roots, tool=tool))
        for case, policy in (
            ("original", "resolved"),
            ("reborrow", "typed"),
            ("mutable", "typed"),
        ):
            report["places"].append(
                inspect_places(out, roots["places"], tool, case, policy)
            )
            write(out / "progress.json", report)
    write(out / "results.json", report)


if __name__ == "__main__":
    main()
