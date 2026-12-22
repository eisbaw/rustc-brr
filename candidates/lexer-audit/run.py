"""Audit an executed LPB1 experiment without touching its inputs or artifacts."""
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-library"))
lib = runpy.run_path(str(HERE.parent / "lexer-library/run.py"))
from inputs import STOCK, FORK, control, invoke, require, write
from image import Image
import wrapper

itr = lib["itr"]
digest = wrapper.digest


def sanitize(root, out, policy, expected):
    d = out / policy
    d.mkdir()
    old = root / policy / "lexer"
    require(digest(old/"gpu.o") == expected["sha"] and
            digest(old/"input.qin") == expected["input"], old)
    cmd = [out/"shared/gpu", *(["--typed"] if policy == "typed" else []), old/"input.qin"]
    checks = {}
    for tool in ("memcheck", "racecheck", "synccheck"):
        obj = d / (tool + ".o")
        log = obj.with_suffix(".log")
        invoke(d, tool, ["compute-sanitizer", "--tool", tool, "--error-exitcode", "42",
                         "--log-file", log, *cmd, obj, "2"])
        marker = "RACECHECK SUMMARY: 0 hazards" if tool == "racecheck" else "ERROR SUMMARY: 0 errors"
        require(marker in log.read_text() and digest(obj) == expected["sha"], log)
        checks[tool] = dict(log=digest(log), object=digest(obj))
        print(policy, tool, marker, flush=True)
    return checks


def alias(d, args, policy, source):
    dest = d / "alias.rmeta"
    os.link(source, dest)
    before = digest(source)
    env = wrapper.publication(dict(policy=policy, pin=control.PIN[:9]), d/"gpu.o", d/"input.qin", d/"stamp")
    _, log = invoke(d, "alias", [FORK, *args, "--sysroot", control.SYSROOT, "--out-dir", d,
                     "--emit=metadata="+str(dest)], extra=env, code=1)
    require("aliased output" in log and dest.samefile(source) and digest(source) == before, log[-500:])
    return before


def trial(root, out, trailer, case):
    folder = out / case
    args = itr.source(folder/"original", "original", root/"libunicode_xid.rlib")
    args[args.index("-Cpanic=abort")] = "-Cpanic=unwind"
    args[-1] = "--crate-type=rlib"
    args[0] = shutil.copytree(args[0].parent, folder/"src") / "lib.rs"
    src = args[0].with_name("unescape.rs")
    error = None
    if case == "bound":
        itr.tokens.replace(args[0], *itr.BOUND)
        error = "lifetime may not live long enough"
    if case == "mutable":
        itr.tokens.replace(src, *lib["resolved"]["LOAN"])
        error = "E0499"
    if case == "shared":
        old = lib["resolved"]["OLD"]
        itr.tokens.replace(src, old, old + " let held = &chars; let other = &mut chars;"
                           " held.as_str(); other.next();")
        error = "E0502"
    if case in ("copy", "predicate"):
        head, tail = src.read_text().split("fn unescape_str_or_byte_str<F>")
        bound = "F: FnMut(Range<usize>, Result<char, EscapeError>)"
        change = " + Copy" if case == "copy" else ", F: Copy"
        require(bound in tail, case)
        src.write_text(head + "fn unescape_str_or_byte_str<F>" + tail.replace(bound, bound+change, 1))
        error = "E0277"
    result = {}
    if error:
        _, log = invoke(folder, "stock", [STOCK, *args, "--error-format=json", "--emit=metadata",
                        "-o", folder/"unexpected.rmeta"], code=1)
        require(error in log and not (folder/"unexpected.rmeta").exists(), log[-500:])
        result["stock"] = error
        if error in ("E0499", "E0502"):
            result["span"] = itr.tokens.native.guards.primary(log, error, src)
    for policy in lib["POLICIES"]:
        if policy == "typed" and error == "E0277":
            # QIN5 requires successful upstream type checking.
            continue
        d = folder / policy
        row = result[policy] = {"projection": lib["project"](d, args, policy, trailer)}
        q = Image(d/("QIN5.qin" if policy == "typed" else "QIN4.qin"))
        if not error:
            shutil.copyfile(root/policy/"lexer/gpu.o", d/"gpu.o")
            row["alias"] = alias(d, args, policy, src)
            if policy == "typed":
                lib["module"]["crossed"](d, q)
                for name in ("crossed", "stale"):
                    bad = d/name
                    bad.mkdir()
                    shutil.copyfile(d/(name+".qin"), bad/"input.qin")
                    row[name] = lib["compile_one"](out, bad, policy, "gpu", True)
            continue
        for mode in ("cpu", "gpu"):
            obj = row[mode] = lib["compile_one"](out, d, policy, mode, True)
            if "span" in result:
                start, = [a for a, _, f, _ in q.files if q.text(f) == str(src)]
                require(obj["error"] == int(error[1:]) and
                        [v-start for v in q.nodes[obj["at"]][3:5]] == result["span"], obj)
        require(row["cpu"]["error"] == row["gpu"]["error"], case)
    print(case, result.get("span", error), flush=True)
    return result


def main():
    root = Path(sys.argv[1]).resolve(strict=True)
    info = json.loads((root/"identity.json").read_text())
    run = json.loads((root/"results.json").read_text())
    current = control.preflight()
    require(info["candidate"] == control.verified_candidate(FORK, current["fork"]), "stale compiler")
    for mode in ("cpu", "gpu"):
        require(digest(root/"shared"/mode) == info["workers"][mode]["sha256"], mode)
    require(digest(root/"libunicode_xid.rlib") == info["dependency"], "stale dependency")
    out = Path(tempfile.mkdtemp(prefix="lexer-audit-", dir=control.ROOT/"runs"))
    print(out, flush=True)
    report = dict(root=root, results=digest(root/"results.json"), identity=info)
    # Rebuild the current schedule. Use the original input and binary hash
    # for the equivalence checks even when auditing a diagnostic fix.
    selected = Path(info["workers"]["gpu"]["cmd"][-3]).parent.name
    require(selected in ("lexer-quality", "lexer-library"), selected)
    (out/"shared").mkdir()
    report["current_workers"] = lib["lower"].compile_workers(out/"shared", HERE.parent/selected/"worker.cu")
    for case in ("copy", "predicate", "bound", "mutable", "shared", "valid"):
        report[case] = trial(root, out, bytes.fromhex(run["trailer"]), case)
        write(out/"progress.json", report)
    for policy in lib["POLICIES"]:
        row = run[policy]
        report[policy] = sanitize(root, out, policy, dict(sha=row["gpu"]["sha"], input=row["projection"]["input"]))
    write(out/"results.json", report)


if __name__ == "__main__":
    main()
