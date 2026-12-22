"""Replay the consumer against each real archive. These checks are outside timings."""

from pathlib import Path
import os
import struct
import subprocess

from inputs import STOCK, FORK, control, write, require
import resident
import manifest

CLEANUP = """struct Witness;
impl Drop for Witness {
    fn drop(&mut self) { eprintln!("cleanup-marker"); }
}
let _witness = Witness;
if input == "panic" { panic!("forced-after-input"); }"""
ABI = "GPU source ABI requires 520023de9"
FAILURES = {
    "wrong-pin": ABI,
    "relative": ABI,
    "isolation": "E0514",
    "no-pin": "E0514",
    "stale": "wrong whole crate response",
    "missing": "whole backend failed",
}


def panic(d, exe, cleanup=False):
    p = subprocess.run(
        [exe, *(["panic"] if cleanup else [])], capture_output=True, timeout=10
    )
    text = p.stderr.decode()
    (d / "panic.err").write_bytes(p.stderr)
    require(p.returncode == 101 and not p.stdout and "panicked at" in text, text)
    if cleanup:
        require(
            text.count("cleanup-marker") == 1
            and text.index("forced-after-input") < text.index("cleanup-marker"),
            text,
        )
    else:
        require("unwrap()" in text and "None" in text, text)
    return dict(exit=p.returncode, diagnostic=text)


def checksum(data):
    h = 0xCBF29CE484222325
    for byte in data:
        h = ((h ^ byte) * 0x100000001B3) % (1 << 64)
    return h


def probe(root, report, run):
    base = root / "proof"
    base.mkdir()
    cargo = run.cargo
    stats = {}

    def one(name, case):
        d = base / name / case
        d.mkdir(parents=True)
        reference = report["traces"]["typed" if name == "stock" else name]["row"]
        tag = reference["tag"]
        invocation = run.read(root / "attempts" / tag / "compiler.dispatch")
        cwd = Path(invocation["cwd"])
        cmd = invocation["command"]
        cmd[0] = str(FORK)
        cmd[cmd.index("--out-dir") + 1] = str(d)
        if name == "stock":
            cmd = [
                x.replace("/targets/" + tag + "/", "/targets/steady-0-stock/")
                for x in cmd
            ]
        deps = [
            Path(x.split("=", 1)[1])
            for x in cmd
            if x.startswith(("bench_input=", "rustc_lexer="))
        ]
        require(len(deps) == 2, deps)
        sysroot = str(control.SYSROOT)
        env = cargo.delivery.build_env(d)
        extra = run.program_env("llvm")
        if case == "wrong-pin":
            extra["RUSTC_GPU_SOURCE_ABI"] = "wrong"
        elif case == "relative":
            sysroot = os.path.relpath(sysroot, cwd)
        elif case == "isolation":
            extra = {}
        elif case == "no-pin":
            del extra["RUSTC_GPU_SOURCE_ABI"]
        elif case in ("stale", "missing", "native", "cleanup"):
            stale = base / "stock/native/reply" if case == "stale" else None
            if case == "missing":
                stale = d / "empty"
                stale.touch()
            extra.update(run.program_env(resident.check.capture(d, stale)))
        if case in ("cleanup", "cleanup-stock"):
            (i,) = [i for i, a in enumerate(cmd) if a.endswith(".rs")]
            src = (cwd / cmd[i]).read_text()
            require(src.count("let value =") == 1, src)
            (d / "cleanup.rs").write_text(
                src.replace("let value =", CLEANUP + "\nlet value =")
            )
            cmd[i] = str(d / "cleanup.rs")
            if case == "cleanup-stock":
                cmd[0] = str(STOCK)
                extra = {}
        else:
            cmd.extend(
                ["-Zprint-mono-items=yes", "-Zverbose-internals=yes", "-Cstrip=none"]
            )
        cmd += ["--sysroot", sysroot]
        result = subprocess.run(
            cmd, cwd=cwd, env={**env, **extra}, capture_output=True, timeout=90
        )
        (d / "out").write_bytes(result.stdout)
        (d / "err").write_bytes(result.stderr)
        err = result.stderr.decode()
        row = stats[name + "-" + case] = dict(
            command=cmd,
            env=extra,
            exit=result.returncode,
            deps={p.name: manifest.digest(p) for p in deps},
        )
        write(d / "command.json", row)
        binaries = [x for x in d.glob("compiler-*") if not x.suffix]
        require("internal compiler error" not in err, err[-1200:])
        if case in FAILURES:
            require(
                result.returncode == 1 and not binaries and FAILURES[case] in err,
                (case, err[:1200]),
            )
            if case in ("stale", "missing"):
                require(
                    (d / "request").read_bytes()
                    == (base / name / "native/request").read_bytes(),
                    case,
                )
            row["error"] = FAILURES[case]
            return
        require(not result.returncode, (d, err[:1200]))
        (exe,) = binaries
        row["panic"] = panic(d, exe, case.startswith("cleanup"))
        if case.startswith("cleanup"):
            require(("GPU receipt crate=compiler" in err) == (case == "cleanup"), case)
            return
        cargo.check_binary(d, exe, row, 0, False, False, False)
        if case == "llvm":
            require(
                "GPU receipt" not in err and "GPU7_" not in result.stdout.decode(), case
            )
            return

        def inventory(path):
            return sorted(
                x for x in path.read_text().splitlines() if x.startswith("MONO_ITEM ")
            )

        require(
            inventory(d / "out") == inventory(d.parent / "llvm/out"),
            "different LLVM inventory",
        )
        request = (d / "request").read_bytes()
        reply = (d / "reply").read_bytes()
        obj = reply[:-16]
        require(
            reply[-16:] == struct.pack("<QQ", checksum(request), checksum(obj)),
            "bad reply",
        )
        (d / "out.gpu7").write_bytes(request)
        (d / "native.o").write_bytes(obj)
        folder = d / "manifest"
        folder.mkdir()
        record = manifest.verify(
            folder, d / "native.o", exe, d / "out",
            original_mir=name != "stock" and report["config"].get("original_mir"),
        )
        row.update(
            {k: record[k] for k in ("cgus", "placements", "functions", "sha256")}
        )
        if name != "stock":
            physical = reference["physical"]
            require(
                physical["request"] == f"{checksum(request):016x}"
                and physical["object"] == f"{checksum(obj):016x}",
                "changed service reply",
            )
            exe = root / "targets" / tag / "release/compiler"
            # Inspect the actual release link independently of the unstripped diagnostic.
            for section in (".text", ".data.rel.ro", ".gcc_except_table"):
                require(
                    manifest.native.section(exe, section)
                    == manifest.native.section(binaries[0], section),
                    section,
                )
            row["release"] = manifest.digest(exe)
        (main,) = [s for s in record["mono"] if s.endswith("8compiler4main")]
        row["traps"] = [
            cargo.require_trap(exe, d / ("trap-" + s), s, args=["abc"])
            for s in ("main", main)
        ]

    for name in ("stock", "typed", "resolved"):
        one(name, "llvm")
        one(name, "native")
    for case in FAILURES:
        one("typed", case)
    one("stock", "cleanup-stock")
    one("typed", "cleanup")
    row = report["steady"][0]["stock"]
    stats["pristine"] = panic(base, root / "targets" / row["tag"] / "release/compiler")
    return stats
