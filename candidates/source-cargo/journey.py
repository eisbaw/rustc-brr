"""Causal checks for Cargo freshness, interface changes and request identity."""
import os
from collections import Counter
from pathlib import Path
import shutil
import subprocess
import sys

from source_graph import (CLIENT, Service, graph, check, require, control, sha, graphs, corpus,
                          FROZEN, GENERATED, CRATES, SOURCE, WIDE, selected, all_units, inspect,
                          invoke, physical, environment, member)


def build(root, label, work, target, package, expected, service=None, *, dirty=None, fail=False,
          backend=CLIENT, probes=False):
    mode = "gpu" if service else "stock"
    if service:
        service.check_identity()
    begin = len(service.rows()) if service else 0
    folder = root/label
    row = invoke(folder, work, target, package, mode, service, backend=backend,
                 failure=b"E0308" if fail else None)
    if dirty is None:
        dirty = all_units(package) - ({package} if fail else set())
    count = len(set(selected(package)) & dirty)
    requests = service.completed(begin + count)[begin:] if service else []
    return inspect(row, folder, target, package, mode, expected, requests=requests,
                   rebuilt=dirty, probes=probes, failed_client=fail)


def must_reject(test, reason):
    try:
        test()
    except RuntimeError as err:
        require(reason in str(err), err)
        return
    raise RuntimeError(f"mutation passed: {reason}")


def reconcile(service, builds):
    def key(r):
        return r["nonce"], r["request"], r["object"]

    physical = Counter(key(r) for row in builds for r in row.get("physical", {}).values())
    require(physical == Counter(map(key, service.rows())), "unaccounted physical request")


def frozen(root, *, worker=check.WORKER):
    root.mkdir()
    out = {}
    for case, dirty in (("leaf", {FROZEN}), ("public", {FROZEN, "bench_input"})):
        group = root/case
        work, target = graph.workspace(group)
        with Service(group/"service", warm=True, executable=worker) as server:
            prime = build(group,"prime",work,target,FROZEN,0,server,probes=True)
            noop = build(group,"noop",work,target,FROZEN,0,server,dirty=set())
            delta = corpus.edit(work,FROZEN,case)
            edited = build(group,"edited",work,target,FROZEN,delta,server,dirty=dirty)
            clean = build(group,"clean",work,group/"new",FROZEN,delta,server)
        reconcile(server, [prime, noop, edited, clean])
        stock = build(group,"stock",work,group/"ref",FROZEN,delta)
        require(prime["binary"] == noop["binary"] != edited["binary"] == clean["binary"],case)
        require(prime["objects"] == edited["objects"] == clean["objects"],"rebuilt dependencies")
        out[case] = dict(prime=prime, noop=noop, edited=edited, clean=clean, stock=stock)
    return out


def replace(root):
    work, target = graph.workspace(root)
    server = shutil.copy2(check.WORKER, root/"server")
    client = shutil.copy2(CLIENT, root/"client")
    out = {}
    for case in ("prime", "restart", "replace"):
        if case == "replace":
            # A different valid ELF, same path, mtime, socket protocol and unchanged client.
            stamp = server.stat()
            with server.open("ab") as f:
                f.write(b"replacement test")
            os.utime(server, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        dirty = {"prime":graph.UNITS, "restart":set(), "replace":{SOURCE,WIDE,FROZEN}}[case]
        with Service(root/case, executable=server) as s:
            row = build(root,case+"-build",work,target,FROZEN,0,s,dirty=dirty,backend=client)
            row.update(server=s.digest, client=sha(client.read_bytes()))
            if case == "replace":
                # Refuse reuse if the configured executable diverges from /proc.
                moved = server.with_suffix(".old")
                server.rename(moved)
                shutil.copy2(check.WORKER, server)
                must_reject(s.check_identity, "resident compiler replaced")
                moved.replace(server)
        out[case] = row
        reconcile(s, [row])
    require(out["prime"]["server"] == out["restart"]["server"] != out["replace"]["server"]
            and len({r["client"] for r in out.values()}) == 1, "invalid replacement")
    # Cargo must also detect a same-path change to the client itself.
    client.write_text("#!/bin/sh\nexit 1\n")
    with Service(root/"bad-client", executable=server) as s:
        s.check_identity()
        out["failure"] = invoke(root/"rejected", work, target, FROZEN, "gpu", s,
                                backend=client, failure=b"whole backend failed")
        require(not s.rows(),"invalid client submitted")
    return out


def stale(root, work, target, old_obj):
    """Simulate a valid envelope containing another version's typed ELF."""
    root.mkdir()
    # Ask for only one selected dependency, preserving its actual Cargo settings.
    fake = root/"worker"
    (root/"old.o").write_bytes(old_obj)
    fake.write_text(f"""#!{sys.executable}
from pathlib import Path
import sys
sys.path.insert(0,{str(check.WORKER.parents[1]/'candidates/whole-batch')!r})
import resident
raw=sys.stdin.buffer.read()
obj=Path(__file__).with_name('old.o').read_bytes()
Path(__file__).with_name('request').write_bytes(raw)
sys.stdout.buffer.write(obj+b''.join(int(resident.graph.fingerprint(blob),16).to_bytes(8,'little') for blob in (raw,obj)))
""")
    fake.chmod(0o700)
    env = environment(GENERATED,target,"gpu",fake)
    env["RUSTC_GPU_SOURCE_RLIB"] = CRATES[0]
    cmd = corpus.build_command(CRATES[0],"release")
    p = subprocess.run(cmd, env=env, cwd=work, capture_output=True, timeout=60)
    (root/"stderr").write_bytes(p.stderr)
    require(p.returncode == 101 and b"stale device namespace" in p.stderr and
            not list(target.rglob("libmodel00*.rlib")), p.stderr[-1500:])
    return dict(exit=p.returncode, request=sha((root/"request").read_bytes()), elf=sha(old_obj))


def stock_client(root, work, values, *, broken, worker):
    """Compile the real generated client with pristine rustc and the selected library.

    Cargo uses fork metadata throughout its mixed graph. Target the stock sysroot
    separately so this check cannot accidentally accept a fork-specific interface.
    """
    folder = root/("stock-rejection" if broken else "stock-repair")
    folder.mkdir()
    name = CRATES[0]
    env = check.env_for(folder)
    env.update(RUSTC_GPU_BACKEND=str(worker), RUSTC_GPU_SOURCE_RLIB=name,
               RUSTC_GPU_REQUIRE_SOURCE_RLIB="1", RUSTC_GPU_SOURCE_ABI=control.PIN[:9])
    cmd = [check.RUSTC,work/name/"lib.rs","--edition=2021",f"--crate-name={name}",
           "--crate-type=rlib","-O","-Ccodegen-units=1","-Cembed-bitcode=no",
           "--sysroot",control.SYSROOT,"--out-dir",folder]
    lib = subprocess.run(cmd,env=env,capture_output=True,timeout=60)
    require(lib.returncode == 0 and b"bodies=0 mir_keys=0 linked=1" in lib.stderr,lib.stderr)
    (folder/"library.log").write_bytes(lib.stderr)
    obj = member(folder/f"lib{name}.rlib")
    require(graph.fingerprint(obj).encode() in lib.stderr,"stock-targeted archive mismatch")
    client = [control.RUSTC,work/"main.rs","--edition=2021","-O","-o",folder/"client",
              "--extern",f"{name}={folder}/lib{name}.rlib"]
    for dependency in CRATES[1:]:
        archive, = (root/"private-ref/release/deps").glob(f"lib{dependency}-*.rlib")
        client.extend(["--extern",f"{dependency}={archive}"])
    result = subprocess.run(client,env=check.env_for(folder),capture_output=True,timeout=90)
    (folder/"client.log").write_bytes(result.stderr)
    if broken:
        require(result.returncode == 1 and b"E0308" in result.stderr
                and b"model00::model_1" in result.stderr, result.stderr)
    else:
        require(result.returncode == 0 and
                subprocess.check_output([folder/"client"],timeout=30) == values, result.stderr)
    return dict(exit=result.returncode,object=sha(obj))


def generated(root, *, worker=check.WORKER):
    root.mkdir()
    work, target = root/"workspace", root/"target"
    values = graphs.extra(work,"hir")
    name = CRATES[0]
    lib, driver = work/name/"lib.rs", work/"main.rs"
    # Change one private implementation while keeping the public signature.
    body = lib.read_text().replace("\n    x\n}", "\n    adjust(x)\n}", 1)
    lib.write_text("fn adjust(x:u64)->u64 { x ^ 0 }\n" + body)
    out = {}
    with Service(root/"service", slots=4, large=True, warm=True, executable=worker) as s:
        def run(key, dirty, **kwargs):
            out[key] = build(root,key,work,target,GENERATED,values,s,dirty=dirty,**kwargs)
        def clean(key, broken=False):
            out[key+"-stock"] = build(root,key+"-stock",work,root/(key+"-ref"),GENERATED,
                                      values,fail=broken)
            out[key+"-clean"] = build(root,key+"-clean",work,root/(key+"-fresh"),GENERATED,
                                      values,s,fail=broken)
            if not broken:
                require(out[key]["binary"] == out[key+"-clean"]["binary"],key)
        run("prime",None,probes=True)
        slow = out["prime"]
        records = {k:v["receipt"] for k,v in slow["libraries"].items()}
        log = (root/"prime/cargo.stderr").read_text()
        requests = list(slow["physical"].values())
        must_reject(lambda: physical(slow, requests[1:],log,records,all_units(GENERATED)),
                    "physical request count")
        must_reject(lambda: physical(slow,[dict(requests[0],nonce=0),*requests[1:]],log,
                                     records,all_units(GENERATED)), "wrong nonce")
        archive, = (target/"release/deps").glob("libmodel00-*.rlib")
        original = member(archive)
        run("noop",set())
        lib.write_text(lib.read_text().replace("x ^ 0", "x ^ 5", 1))
        values[0] ^= 5
        run("private",{name,GENERATED})
        archive, = (target/"release/deps").glob("libmodel00-*.rlib")
        private = member(archive)
        require(private != original, "private member unchanged")
        require(slow["objects"][name] != out["private"]["objects"][name], "private edit ignored")
        clean("private")
        out["stale-body"] = stale(root/"stale-body",work,root/"bad-body",original)
        lib.write_text(lib.read_text().replace("model_1(mut x:u64, mut n:usize)",
                                               "model_1(mut x:u64, mut n:u32)"))
        run("broken",{name},fail=True)
        clean("broken",True)
        out["stock-rejection"] = stock_client(root,work,values,broken=True,worker=worker)
        out["stale"] = stale(root/"stale",work,root/"bad-target",original)
        out["stale-private"] = stale(root/"stale-private",work,root/"bad-private",private)
        require(out["stale"]["request"] == out["stale-private"]["request"],
                "stale tests used different request identities")
        require(out["stale"]["request"] != out["stale-body"]["request"],
                "signature change kept stale request identity")
        driver.write_text(driver.read_text().replace("model00::model_1,",
            "(|x,n| model00::model_1(x,n as u32)) as fn(u64,usize)->u64,"))
        run("repair",{GENERATED})
        clean("repair")
        out["stock-repair"] = stock_client(root,work,values,broken=False,worker=worker)
        require(out["stock-rejection"]["object"] == out["stock-repair"]["object"],
                "stock repair changed library")
        run("last",set())
        require(out["repair"]["objects"][name] != out["private"]["objects"][name],
                "stale repaired interface")
    reconcile(s, out.values())
    return out
