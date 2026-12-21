"""Balanced throughput gate for complete source→object translation. No Cargo here."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import json
import threading
import random
import re
import sampling
import subprocess
import time

from resident import CLIENT, Service, graph, check, control, require, sha
from graphs import CRATES, MODELS, SEED, models
import tracing


def rustc(root, work, name, gpu, env):
    obj = root/f"{name}.o"
    command = [check.RUSTC if gpu else control.RUSTC, work/name/"lib.rs", f"--crate-name={name}",
               "--crate-type=lib","--edition=2021","-O","-Ccodegen-units=1","--emit=obj","-o",obj]
    if not gpu:
        command.append("-Zcross-crate-inline-threshold=never")
    with (root/f"{name}.log").open("xb") as err:
        # Popen.wait(timeout) polls at up to 50 ms intervals. Keep the
        # watchdog on a separate thread and block on process completion.
        with subprocess.Popen(command, env=env, stderr=err) as process:
            timer = threading.Timer(120,process.kill)
            timer.start()
            try:
                require(process.wait() == 0, f"source compilation failed: {obj}")
            finally:
                timer.cancel()


def link(root, expected, gpu):
    """Call every symbol via Rust ABI. Feed the exact measured objects to the linker."""
    defs, funcs, args = [], [], []
    for i, name in enumerate(CRATES):
        obj = root/f"{name}.o"
        args.append(f"-Clink-arg={obj}")
        symbols = graph.text_symbols(obj)
        require(len(symbols)==MODELS,(name,len(symbols)))
        found = {}
        for sym in symbols:
            m = re.search(r"model_(\d+)$", sym)
            require(m is not None, sym)
            j = int(m[1])
            if gpu:
                require(sym == f"g07{name}_model_{j}", sym)
            else:
                require(name in sym,sym)
            found[j] = sym
        for j in range(MODELS):
            f = f"f{i}_{j}"
            funcs.append(f)
            defs.append(f'#[link_name="{found[j]}"] fn {f}(x:u64,n:usize)->u64;')
    client = root/"consumer.rs"
    client.write_text('unsafe extern "Rust" {\n'+"\n".join(defs)+"""
}
fn main(){
    use std::io::Write;
    let mut out=Vec::new();
    let funcs:[unsafe fn(u64,usize)->u64;"""+str(len(funcs))+"]=["+",".join(funcs)+"""];
    for (i,f) in funcs.into_iter().enumerate() {
        let v = unsafe { f((i%512+i/512) as u64,1+i%64) };
        out.extend_from_slice(&v.to_le_bytes());
    }
    std::io::stdout().write_all(&out).unwrap();
}
""")
    binary = root/"consumer"
    subprocess.run([control.RUSTC,client,"--edition=2021","-O",*args,"-o",binary],
                   check=True,timeout=120)
    output = subprocess.check_output([binary],timeout=30)
    require(output == expected, "source native mismatch")
    if gpu:
        graph.require_trap(binary,root/"trap","g07model15_model_511")
    return dict(sha=sha(output),quality=sampling.runtime(binary,output))


def trial(root, work, mode, shared=None, trace=False):
    root.mkdir()
    gpu = mode != "stock"
    env = check.env_for(root)
    if gpu:
        env.update(RUSTC_GPU_SOURCE="1",RUSTC_GPU_REQUIRE_SOURCE="1",
                   RUSTC_GPU_BACKEND=str(check.WORKER if mode=="direct" else CLIENT))
    own = not shared and mode in ("live","serial")
    server = Service(root/"service",slots=4,large=True,trace=trace,warm=trace,
                     mode=mode) if own else nullcontext(shared)
    offset = len(shared.rows()) if shared else 0
    with server as s:
        if s:
            env.update(s.env)
        start = time.monotonic_ns()
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda name:rustc(root,work,name,gpu,env), CRATES))
        wall = time.monotonic_ns()-start
    objects = [(root/f"{name}.o").read_bytes() for name in CRATES]
    logs = [(root/f"{name}.log").read_text() for name in CRATES]
    for log in logs:
        require(("GPU source accepted" in log) == gpu, log)
    data = dict(mode=mode,wall_ns=wall,objects=list(map(sha,objects)),bytes=sum(map(len,objects)))
    if s:
        rows = s.completed(offset + len(CRATES))[offset:]
        require(len(rows)==len(CRATES),rows)
        indexed = {r["nonce"]:r for r in rows}
        for obj, line in zip(objects,logs):
            nonce, = re.findall(r"^GPU resident nonce=(\d+) ",line,re.M)
            r = indexed.pop(int(nonce))
            require(r["object"]==graph.fingerprint(obj) and r["elf"]==len(obj) and
                    r["flags"]==0 and r["magic"]=="31435253","wrong source request")
        data.update(rows=rows)
        if own:
            data["stats"] = s.stats
        if trace:
            data["trace"] = tracing.inspect(s,wall)
            print("source",mode,"overlap us",data["trace"]["overlap_us"],flush=True)
    (root/"result.json").write_text(json.dumps(data))
    print(mode,round(wall/1e6,2),flush=True)
    return data


def compare(root):
    root.mkdir()
    work = root/"work"
    work.mkdir()
    expected = b"".join(v.to_bytes(8,"little") for i,n in enumerate(CRATES)
                        for v in models(work/n,i))
    result = {}
    for mode in ("direct","live","serial"):
        d = result[mode] = trial(root/mode,work,mode)
        require(d["objects"] == result["direct"]["objects"],"cold byte mismatch")
    for mode in ("live","serial"):
        d = result["trace-"+mode] = trial(root/("trace-"+mode),work,mode,trace=True)
        require(d["objects"] == result["direct"]["objects"],"traced byte mismatch")
    orders = [("stock","warm"), ("warm","stock")]*5
    random.Random(SEED).shuffle(orders)
    pairs = []
    with Service(root/"shared",slots=4,large=True,warm=True) as server:
        for i, order in enumerate([("stock","warm")]+orders):
            pair = {}
            for mode in order:
                output = root/f"{i}-{mode}"
                d = trial(output,work,mode,server if mode=="warm" else None)
                pair[mode] = d["wall_ns"]
                if i == 0:
                    result[mode] = d
                    result[mode]["oracle"] = link(output,expected,mode=="warm")
                require(d["objects"]==result[mode]["objects"],"unstable object digest")
                if mode=="warm":
                    require(d["objects"]==result["direct"]["objects"],"resident byte mismatch")
            if i:
                pairs.append(pair)
    require(len(server.rows()) == len(CRATES)*11, "missing or extra submission")
    ratios = [r["stock"]/r["warm"] for r in pairs]
    result.update(pairs=pairs,service=server.stats, **sampling.summary(ratios))
    return result
