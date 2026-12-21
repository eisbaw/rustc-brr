"""TASK-069. Fail closed on the current whole-library limit, including on an API edit."""
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "whole-cargo"))
import graph
from graph import baseline, check, control, corpus, require, sha

POLICIES = {"resolved": "RUSTC_GPU_QUERY_SYNTAX", "typed": "RUSTC_GPU_QUERY_TYPED"}
BUILD = corpus.build_command(graph.PACKAGE, "release")


def write(path, data):
    path.write_text(json.dumps(data, default=str, indent=2) + "\n")


def setup():
    identity = control.preflight()
    identity["candidate"] = control.verified_candidate(check.RUSTC, identity["fork"])
    root = Path(tempfile.mkdtemp(prefix="analysis-journey-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    identity["workers"] = {}
    for policy in POLICIES:
        worker = root / policy
        flags = ["-DTYPED_HIR"] if policy == "typed" else []
        cmd = ["/usr/local/cuda/bin/nvcc", "-ccbin", "/usr/bin/g++", "-arch=sm_121", "-O3",
               "-std=c++17", *flags, HERE.parent / "resident-analysis/worker.cu", "-o", worker]
        subprocess.run(cmd, check=True, env=dict(os.environ, PATH="/usr/local/cuda/bin:/usr/bin:/bin"))
        identity["workers"][policy] = dict(command=cmd, sha256=sha(worker.read_bytes()))
    write(root / "identity.json", identity)
    return root


def prepare(root):
    """Use one source path across all modes and an independent fresh target for each."""
    work = shutil.copytree(corpus.SUITE, root / "workspace")
    check.unicode_source("unicode-xid", "0.2.6")
    source = check.unicode_source("rustc_lexer", "0.1.0")
    lib = shutil.copytree(source.parents[1], root / "rustc_lexer")
    with (work / "Cargo.toml").open("a") as out:
        out.write('\n[patch.crates-io]\nrustc_lexer = { path = "../rustc_lexer" }\n')
    lock = work / "Cargo.lock"
    patched, count = re.subn(r'(name = "rustc_lexer"\nversion = "0.1.0"\n)source = .*\nchecksum = .*\n',
                             r'\1', lock.read_text())
    require(count == 1, "unexpected lexer lock entry")
    lock.write_text(patched)
    return lib / "src/lib.rs", work / "compiler/src/main.rs"


def edit(lexer, caller):
    with lexer.open("a") as out:
        out.write("\npub fn edit_delta() -> u64 { 13 }\n")
    text = caller.read_text()
    require(text.count("value + u64::") == 1, "unexpected caller")
    caller.write_text(text.replace("value + u64::", "value + rustc_lexer::edit_delta() + u64::"))


def client(folder, deps, archive, mode, edited):
    extra = "+ rustc_lexer::edit_delta()" if edited else ""
    src = folder / "client.rs"
    src.write_text('fn main(){println!("{}", rustc_lexer::first_token("alpha").len as u64 '
                   + extra + ')}\n')
    cmd = [control.RUSTC, "--edition=2021", src, "--extern", f"rustc_lexer={archive}",
           "-L", f"dependency={deps}", "-o", folder / "client"]
    p = subprocess.run(cmd, capture_output=True, timeout=60, env=graph.env(folder / "unused", "stock"))
    (folder / "client.err").write_bytes(p.stderr)
    if mode == "stock":
        require(not p.returncode, p.stderr)
        corpus.check_output(folder / "client", [], 18 if edited else 5)
    else:
        require(p.returncode and b"E0514" in p.stderr and not (folder / "client").exists(), p.stderr)
    return dict(command=cmd, exit=p.returncode)


def host(root, mode, step):
    path = root / mode
    folder, target = path / step, path / "target"
    rebuilt = {"clean": graph.UNITS, "edit": {"compiler", "rustc_lexer"}, "noop": set()}
    folder.mkdir(parents=True)
    row = baseline.invoke(BUILD, root / "workspace", graph.env(target, mode), folder / "cargo")
    row.update(graph.inspect(folder / "cargo", target, mode, rebuilt=rebuilt[step],
                             delta=0 if step == "clean" else 13))
    deps = target / "release/deps"
    archive, = deps.glob("librustc_lexer-*.rlib")
    row["archive"] = sha(archive.read_bytes())
    row["client"] = client(folder, deps, archive, mode, step != "clean")
    print(mode, step, row["wall_ns"] // 1000, "us", row["rebuilt"], "stock import", row["client"]["exit"])
    return row


def verify_dispatch(folder, target, step, lexer):
    names = {p.stem for p in folder.glob("*.dispatch")}
    require(names == (graph.UNITS - {"compiler"} if step == "clean" else {"rustc_lexer"}),
            f"{folder} unexpected compiler dispatch {names}")
    deps = target / "release/deps"
    dep, = deps.glob("libunicode_xid-*.rmeta")
    for name in names:
        dispatch = json.loads((folder / f"{name}.dispatch").read_text())
        cmd = dispatch["command"]
        if name != "rustc_lexer":
            require(cmd[0] == str(control.RUSTC) and not dispatch["extra"], dispatch)
            continue
        require(cmd[0] == str(check.RUSTC) and str(lexer) in cmd and f"unicode_xid={dep}" in cmd
                and cmd[cmd.index("--out-dir")+1] == str(deps), dispatch)
        require(not list(deps.glob("*rustc_lexer*")) and not list(deps.glob("compiler-*"))
                and not (target / "release/compiler").exists() and not (folder / "output.o").exists(),
                f"partial publication in {folder}")
    return sha(dep.read_bytes())


def inspect_worker(folder, policy, device, edited, diagnostic):
    image = (folder / "input.qin").read_bytes()
    magic, *counts = struct.unpack_from("<4s10I", image)
    require(magic == (b"QIN2" if policy == "resolved" else b"QIN3")
            and counts[3] == 74 + edited and counts[9] == 2, (magic, counts))
    require((b"edit_delta\0" in image) == edited, "wrong revision")
    worker = json.loads((folder / "worker.json").read_text())
    err = (folder / "worker.err").read_text()
    require(worker["exit"] == 3 and re.fullmatch(r"reject [1-9]\d* bodies, no object\n", err), err)
    row = dict(worker=worker, qin=sha(image), bytes=len(image), rejection=err.strip())
    if diagnostic:
        lines = (folder / "worker.out").read_text().splitlines()
        bodies = [s for s in lines if s.startswith("body ")]
        roots = [s for s in bodies if s.split()[1] == s.split()[2]]
        bad = [s for s in roots if " error=0 " not in s]
        require(len(bodies) == counts[3] and len(roots) == 67 + edited and bad, folder)
        require(any("'edit_delta'" in s and " error=0 " in s for s in roots) == edited, folder)
        if device == "gpu":
            require(sum(s.startswith("root_ns ") for s in lines) == len(roots), "missing CUDA roots")
        files = ["output.facts"] + (["output.facts.cfg"] if policy == "typed" else [])
        row.update(roots=len(roots), first=bad[0], failed=len(bad),
                   facts={f: sha((folder / f).read_bytes()) for f in files},
                   diagnostics=sha("\n".join(s for s in lines if s.startswith(
                       ("body ", "type ", "flow ", "control ", "substitution ", "external "))).encode()))
    return row


def attempt(root, lexer, policy, device, step):
    path = root / f"{policy}-{device}"
    folder, target = path / step, path / "target"
    folder.mkdir(parents=True)
    diagnostic = step.endswith("-trace")
    fault = ("host" if policy == "resolved" else "loan") if step == "hidden" else None
    sysroot = check.RUSTC.parents[1] if step == "wrong" else control.SYSROOT
    write(folder / "config.json", dict(policy=POLICIES[policy], device=device, worker=root / policy,
          stock=control.RUSTC, fork=check.RUSTC, pin=control.PIN[:9], sysroot=sysroot,
          diagnostic=diagnostic, fault=fault))
    env = graph.env(target, "stock")
    env.update(RUSTC_WRAPPER=str(HERE / "wrapper.py"), JOURNEY_ATTEMPT=str(folder))
    start = time.monotonic_ns()
    result = subprocess.run(BUILD, cwd=root / "workspace", env=env, capture_output=True, timeout=120)
    wall_ns = time.monotonic_ns() - start
    (folder / "cargo.jsonl").write_bytes(result.stdout)
    (folder / "cargo.stderr").write_bytes(result.stderr)
    require(b"jobserver" not in result.stderr, f"broken Cargo jobserver in {folder}")
    messages = [json.loads(line) for line in result.stdout.splitlines()]
    require(result.returncode == 101 and messages[-1] == dict(reason="build-finished", success=False)
            and not any(m.get("target", {}).get("name") in {"compiler", "rustc_lexer"}
                        for m in messages if m["reason"] == "compiler-artifact"), folder)
    dep = verify_dispatch(folder, target, step, lexer)
    row = dict(command=BUILD, exit=result.returncode, wall_ns=wall_ns, dependency=dep)
    if step in ("wrong", "hidden"):
        reason = "E0514" if step == "wrong" else "forbidden host query " + (
                 "typeck_root" if policy == "resolved" else "mir_borrowck")
        require(reason in result.stderr.decode() and not (folder / "input.qin").exists()
                and not list(folder.glob("worker.*")), f"expected {reason} in {folder}")
        row.update(rejection=reason)
    else:
        row.update(inspect_worker(folder, policy, device, not step.startswith("clean"), diagnostic))
    print(path.name, step, wall_ns // 1000, "us", row["rejection"], flush=True)
    return row


def compare(rows):
    for mode in ("stock", "disabled"):
        for field in ("archive", "binary"):
            clean, dirty, noop = (rows[mode][s][field] for s in ("clean", "edit", "noop"))
            require(clean != dirty == noop, f"{mode} stale {field}")
    for policy in POLICIES:
        cpu, gpu = (rows[f"{policy}-{device}"] for device in ("cpu", "gpu"))
        for step in ("clean", "edit"):
            ref = cpu[step + "-trace"]
            for field in ("facts", "diagnostics"):
                require(ref[field] == gpu[step + "-trace"][field], (policy, step, field))
            for samples in (cpu, gpu):
                for key in [step, step + "-trace"] + (["recover"] if step == "edit" else []):
                    match = samples[key]
                    require(match["command"] == BUILD and match["exit"] == 101
                            and match["worker"]["exit"] == 3, f"{policy} {key} process status")
                    require(match["qin"] == ref["qin"] and match["rejection"] == ref["rejection"],
                            f"{policy} {key} mismatch")
    require(len({sample["dependency"] for group in rows.values() for sample in group.values()
                 if "dependency" in sample}) == 1, "different stock dependency")


def main():
    root = setup()
    lexer, caller = prepare(root)
    rows = {}
    for step in ("clean", "edit"):
        if step == "edit":
            edit(lexer, caller)
        write(root / f"{step}.json", dict(lexer=sha(lexer.read_bytes()), caller=sha(caller.read_bytes())))
        for policy in POLICIES:
            for device in ("cpu", "gpu"):
                group = rows.setdefault(f"{policy}-{device}", {})
                steps = [step, step + "-trace"]
                if step == "edit":
                    steps += ["wrong", "hidden", "recover"]
                for key in steps:
                    group[key] = attempt(root, lexer, policy, device, key)
        for mode in ("stock", "disabled"):
            group = rows.setdefault(mode, {})
            group[step] = host(root, mode, step)
            if step == "edit":
                group["noop"] = host(root, mode, "noop")
    compare(rows)
    write(root / "results.json", rows)
    print("Both pre-MIR handoffs rejected the library. No candidate rlib or performance comparison.")


if __name__ == "__main__":
    main()
