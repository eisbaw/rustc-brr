"""Fresh GX10 stock imports, generic consumers, failures and the frozen Cargo graph."""
import importlib.util
import json
import os
from pathlib import Path
import re
import runpy
import shutil
from statistics import median
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-resolved"))
resolved = runpy.run_path(str(HERE.parent / "lexer-resolved/run.py"))
pub = runpy.run_path(str(HERE.parent / "lexer-publication/run.py"))
module = resolved["module"]
itr = resolved["itr"]
lower = resolved["lower"]
from inputs import STOCK, FORK, control, invoke, require, sha, write
import wrapper

spec = importlib.util.spec_from_file_location("cargo", HERE.parent / "iterator-cargo/run.py")
cargo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cargo)


POLICIES = ("resolved", "typed")


def project(d, args, policy, trailer):
    d.mkdir(parents=True)
    typed = policy == "typed"
    tag = "QIN5" if typed else "QIN4"
    row = lower.projection.project(d, FORK, args, tag, tag,
        extra={"RUSTC_GPU_QUERY_FAST": "1"} if typed else {"RUSTC_GPU_QUERY_CANONICAL": "1"})
    qin = d / "input.qin"
    qin.write_bytes((d / (tag+".qin")).read_bytes() + (b"" if typed else trailer))
    (d / "stamp").write_text(wrapper.stamp(args[0]))
    row.update(input=wrapper.digest(qin), bytes=qin.stat().st_size)
    return row


def compile_one(root, d, policy, mode, invalid=False, *, extra_kernels=()):
    obj = d / (mode+".o")
    qin = d / "input.qin"
    cmd = [root / "shared" / mode, *(["--typed"] if policy == "typed" else []), qin]
    us, _ = invoke(d, mode, [*cmd, obj, "1" if invalid else "12"], code=int(invalid))
    row = json.loads((d / (mode+".out")).read_text())
    row["wall_us"] = us
    require(row["upload_bytes"] == qin.stat().st_size and obj.exists() != invalid, d)
    if invalid:
        require(row["error"] and not row["output_bytes"], row)
        return row
    require(sorted(row["bodies"]) == module["BODIES"] and row["output_bytes"] == obj.stat().st_size, row)
    invoke(d, mode+"-text", ["objcopy", "-O", "binary", "--only-section=.text", obj, d/(mode+".bin")])
    row.update(sha=wrapper.digest(obj), text=wrapper.digest(d/(mode+".bin")),
               warm_us=median(row["samples_us"][1:]))
    if mode == "gpu":
        invoke(d, "nsys", ["nsys", "profile", "--trace=cuda", "--sample=none",
            "--cpuctxsw=none", "--export=sqlite", "-o", d/"device", *cmd, d/"trace.o", "1"])
        require(row["sha"] == wrapper.digest(d/"trace.o"), "changed traced object")
        head = (["mirrorSites", "loadSchema", "signatures", "inferOwners", "publishAdjustments",
                 "propagateErrors", "lowerBodies"] if policy == "resolved" else module["KERNELS"][:3])
        names = head + module["KERNELS"][3:] + ["exportLibrary", *extra_kernels]
        row["trace"] = lower.check_profile(d, qin, row["terminal_bytes"], names)
    return row


def publish(d, args, policy, tag, *, mode="link", probe=None, failure=None, trace=False, wrong=None):
    out = d / tag
    out.mkdir()
    flags = [FORK, *args, "--sysroot", control.SYSROOT, "-Zmetadata-crate-hash",
             "--out-dir", out, "--emit=metadata,link" if mode == "link" else "--emit=metadata"]
    env = wrapper.publication(dict(policy=policy, pin=control.PIN[:9]), d/"gpu.o", d/"input.qin", d/"stamp")
    if probe:
        env["RUSTC_GPU_ITERATOR_PROBE"] = probe
    if wrong:
        env.update(wrong)
    if trace:
        flags.extend([f"-Zself-profile={out}", "-Zself-profile-events=query-provider,query-keys"])
        env["RUSTC_GPU_META_TRACE"] = "1"
    us, log = invoke(out, "publish", flags, extra=env, code=int(bool(failure)))
    meta = out / "librustc_lexer.rmeta"
    lib = meta.with_suffix(".rlib")
    if failure:
        require(failure in log and not (lib.exists() or meta.exists()), log[-600:])
        return failure
    require(meta.is_file() and lib.exists() == (mode == "link"), out)
    row = dict(wall_us=us, rmeta=wrapper.digest(meta), metadata_bytes=meta.stat().st_size)
    row.update({k: int(v) for k, v in re.findall(r"(\w+_us)=(\d+)", log)})
    if lib.exists():
        member = subprocess.check_output(["ar", "p", lib, "rustc_lexer.resident_gpu.rcgu.o"])
        require(member == (d/"gpu.o").read_bytes(), "ELF mismatch")
        row.update(rlib=wrapper.digest(lib), archive_bytes=lib.stat().st_size)
    if trace:
        inv = row["inventory"] = pub["profile"](out, log)
        banned = pub["DENY"] - {"optimized_mir"}
        require(not banned.intersection(inv["queries"]) and not inv["allocations"], out)
        require(inv["generic"] == 1 and inv["nongeneric"] == 32, inv["exports"])
        require(inv["tables"].get("optimized_mir", 0) == 4 * (mode == "link")
                and inv["tables"]["trivial_const"] == 1, inv["bodies"])
    return row


def clients(d, dep, *, reference=None):
    lib = d / "librustc_lexer.rlib"
    frozen = wrapper.digest(lib)
    # Materialize the downstream crate only after the combined rlib is closed.
    client = d / "novel.rs"
    shutil.copyfile(HERE / "client.rs", client)
    result = dict(archive=frozen)
    for name, src in [("multi", HERE.parent/"lexer-module/client.rs"), ("novel", client)]:
        exe = d / ("exe-"+name)
        cmd = [STOCK, *module["PROFILE"], "--cfg", "pristine", "-Zprint-mono-items=yes",
               src, "--extern", f"rustc_lexer={lib}", "-L", f"dependency={dep.parent}", "-o", exe]
        us, _ = invoke(d, name+"-build", cmd)
        invoke(d, name, ["timeout", "8", exe])
        data = (d / (name+".out")).read_bytes()
        items = (d/(name+"-build.out")).read_text().splitlines()
        generics = [s for s in items if "unescape_str::<" in s or "unescape_byte_str::<" in s]
        if name == "novel":
            require(any("collect::<7>" in r for r in items) and any("collect::<11>" in r for r in items), d)
        else:
            events = list(map(json.loads, data.splitlines()))
            require(len(events) == 157 and all(r[:2] == [4,i] and len(r[2]) == 3 and
                    r[3] == [1,2,3,0] for i,r in enumerate(events[:4])), d)
        row = result[name] = dict(stream=sha(data), build_us=us, instances=generics,
                                  binary=wrapper.digest(exe), size=exe.stat().st_size)
        if reference:
            require(row["stream"] == reference[name]["stream"], (d,name,"output mismatch"))
            probes = ([24,28,31,33,63,65] if name=="multi" else [62,226,229,235])
            row["traps"] = [itr.require_trap(exe, d/f"trap-{name}-{n}", f"gpu_rust_{n}") for n in probes]
    require(wrapper.digest(lib) == frozen, "consumer changed archive")
    return result


def cargo_consumer(d,dep):
    # A standalone Cargo target with only the already frozen archive available.
    # Disable MIR inlining solely in this diagnostic to expose the instance list.
    unit=d/"link/librustc_lexer.rlib"
    frozen=wrapper.digest(unit)
    project=d/"consumer"
    (project/"src").mkdir(parents=True)
    (project/"Cargo.toml").write_text(
        '[package]\nname="novel"\nversion="0.1.0"\nedition="2021"\n[workspace]\n')
    shutil.copyfile(d/"link/novel.rs",project/"src/main.rs")
    target=project/"target"
    env=cargo.delivery.build_env(target)
    env.update(RUSTC=str(STOCK))
    cmd=["cargo","rustc","--offline","--release","--jobs","8","--",
         "--extern",f"rustc_lexer={unit}","-L",f"dependency={dep.parent}",
         "-Zmir-opt-level=0","-Zprint-mono-items=yes"]
    p=subprocess.run(cmd,cwd=project,env=env,capture_output=True,timeout=90)
    (project/"cargo.out").write_bytes(p.stdout)
    (project/"cargo.err").write_bytes(p.stderr)
    require(not p.returncode and wrapper.digest(unit)==frozen, p.stderr[-1300:])
    items=[s for s in p.stdout.decode().splitlines() if s.startswith("MONO_ITEM fn rustc_lexer::unescape::unescape")]
    require(len(items)==4 and sum("byte_str::<" in s for s in items)==2,items)
    exe=target/"release/novel"
    invoke(project,"linked",[exe])
    require((project/"linked.out").read_bytes()==(d/"link/novel.out").read_bytes(),project)
    return dict(command=cmd,instances=items,archive=frozen,exe=wrapper.digest(exe),
                trap=itr.require_trap(exe,project/"trap-generic","gpu_rust_24"))


def import_controls(d, dep):
    src = d/"link/novel.rs"
    for tag in ("metadata", "link"):
        out = d/tag
        unit = out / ("librustc_lexer.rmeta" if tag == "metadata" else "librustc_lexer.rlib")
        flags = [STOCK, "--emit=metadata", "--edition=2021", "--extern", f"rustc_lexer={unit}",
                 "-L", f"dependency={dep.parent}"]
        invoke(out, "import", [*flags, src, "-o", out/"client.rmeta"])
        _, err = invoke(out, "escape", [*flags, itr.HERE/"escape.rs", "-o", out/"escaped.rmeta"], code=1)
        require("E0597" in err and not (out/"escaped.rmeta").exists(), err)
    out = d/"omit"
    _, err = invoke(out, "missing", [STOCK,*module["PROFILE"],src,"--extern",
                        f"rustc_lexer={out}/librustc_lexer.rlib","-L",f"dependency={dep.parent}",
                        "-o",out/"exe-unexpected"], code=1)
    require("unescape_str" in err and not (out/"exe-unexpected").exists(), err[-500:])
    return ["metadata", "link", "E0597", "missing generic rejected"]


def direct(root, dep, trailer, report, *, compile_request=compile_one):
    args = itr.source(root/"source/lexer", "original", dep)
    args[args.index("-Cpanic=abort")] = "-Cpanic=unwind"
    args[-1] = "--crate-type=rlib"
    stock = root / "stock"
    report["stock"] = pub["emit"](stock, args, "link", {}, compiler=STOCK)
    oracle = report["stock"]["clients"] = clients(stock, dep)
    for policy in POLICIES:
        d = root / policy / "lexer"
        row = report[policy] = dict(projection=project(d,args,policy,trailer))
        for mode in ("cpu","gpu"):
            row[mode] = compile_request(root,d,policy,mode)
        require(row["cpu"]["sha"] == row["gpu"]["sha"], d)
        for tag in ("metadata","link"):
            row[tag] = publish(d,args,policy,tag,mode=tag,trace=True)
        row["clients"] = clients(d/"link",dep,reference=oracle)
        row["cargo_consumer"] = cargo_consumer(d,dep)
        row["omit"] = publish(d,args,policy,"omit",probe="omit")
        row["imports"] = import_controls(d,dep)
        for key, reason in [("typeck","host body type check"),("mir","host MIR construction")]:
            row[key] = publish(d,args,policy,key,probe=key,failure=reason)
        other = "typed" if policy=="resolved" else "resolved"
        row["wrong"] = publish(d,args,other,"wrong",failure="LPB1 wrong entry policy")
        obj = bytearray((d/"gpu.o").read_bytes())
        obj[320] ^= 1
        (d/"damaged.o").write_bytes(obj)
        row["corrupt"] = publish(d,args,policy,"corrupt",failure="LPB1 corrupt object",
                                 wrong=dict(RUSTC_GPU_BACKEND=str(d/"damaged.o")))
        row["fresh"] = [publish(d,args,policy,f"wall-{i}") for i in range(4)]
        print(policy, row["gpu"]["warm_us"], row["cpu"]["warm_us"],
              [v["wall_us"] for v in row["fresh"]], flush=True)
        write(root/"progress.json",report)
    require(report["typed"]["gpu"]["text"] == report["resolved"]["gpu"]["text"], "different native code")


def main(candidate=HERE, extra_kernel=None):
    if extra_kernel:
        kernels = module["KERNELS"]
        kernels.insert(kernels.index("sizeBodies"), extra_kernel)
    before = os.sched_getaffinity(0)
    root, dep = resolved["derive"]["setup"](candidate, panic="unwind", worker_subdir="shared")
    trailer, report = resolved["declarations"](root)
    direct(root,dep,trailer,report)
    os.sched_setaffinity(0,before)
    from journey import benchmark
    benchmark(root,cargo,report)
    write(root/"results.json",report)


if __name__ == "__main__":
    main()
