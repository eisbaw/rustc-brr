"""Materialize native rustc on first use. Never cache Rust input or outputs."""
import concurrent.futures
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from audit import audit,require

SRC=Path(__file__).resolve().parent
PROJECT=SRC.parents[1]
CACHE=PROJECT/"runs/native-rustc-jit"
GUEST=PROJECT/"runs/resident-rustc"
WASM=GUEST/"resident.wasm"
PIN="e635ed009104a9aebb3447316b694055f9c3ad86f620e153f4d82a95956e8882"
SYSTEM=dict(os.environ,PATH="/usr/local/cuda/bin:/usr/bin:/bin")
SHARED=SRC.parent/"resident-rustc"
NVCC=["nvcc","-ccbin","/usr/bin/g++","-arch=sm_121","-O2","-std=c++17","--fmad=false"]

def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()

def identity():
    require(sha(WASM)==PIN,"rustc.wasm identity")
    # Include GPU7 transitive sources. Exclude unrelated build products.
    paths=sorted(p for p in (PROJECT/"candidates").glob("*/*")
                 if p.suffix in (".cu",".h",".cuh",".hpp",".cpp") or
                    (p.parent==SRC and p.name in ("audit.py","jit.py")))
    versions={t:subprocess.check_output([t,"--version"],env=SYSTEM,text=True)
              for t in ["ptxas","nvlink","nvcc","g++"]}
    device=subprocess.check_output(["nvidia-smi","--query-gpu=name,compute_cap,driver_version","--format=csv,noheader"],env=SYSTEM,text=True)
    require("12.1" in device,"GX10 sm_121 required")
    return dict(guest=PIN,tools=versions,device=device,
                sources={str(p.relative_to(PROJECT)):sha(p) for p in paths})

def run(args,cwd,**kw):
    subprocess.run(args,cwd=cwd,check=True,env=SYSTEM,**kw)

def build(work,ident):
    start=time.monotonic()
    def report(label):
        print(f"{label} elapsed_s={time.monotonic()-start:.3f}",flush=True,file=sys.stderr)
    run(["/usr/bin/python3","-c","import sys; sys.path.insert(0,'engine'); import wasmtime as w; w.Module.validate(w.Engine(),open('resident.wasm','rb').read())"],GUEST)
    run(["g++","-O3","-std=c++17",SRC/"emit.cpp","-o","emit"],work)
    run(["./emit",WASM,work],work)
    report("PTX")
    counts=audit(WASM,work)
    print(counts,file=sys.stderr,flush=True)
    report("inventory")
    parts=sorted(work.glob("part*.ptx"))
    def assemble(part):
        obj=part.with_suffix(".o")
        run(["ptxas","-c","-O1","-arch=sm_121",part,"-o",obj],work)
        return obj
    with concurrent.futures.ThreadPoolExecutor(14) as pool:
        compilation=[pool.submit(assemble,p) for p in parts]
        run(NVCC+["-dc","-I.",SRC/"runtime.cu","-o","runtime.o"],work)
        run(NVCC+[SRC/"launch.cu",SHARED/"native.cu","-lcuda","-o","launch"],work)
        objects=[]
        for i,job in enumerate(compilation,1):
            objects.append(job.result())
            if i%100==0: report(f"assembled {i}/{len(parts)}")
    report("assembled")
    run(["nvlink","-arch=sm_121","runtime.o",*objects,"-o","rustc.cubin"],work)
    report("linked")
    run(["./launch",work,"load"],work)
    report("loaded")
    require(identity()==ident,"compiler inputs changed during JIT")
    outputs={p:sha(work/p) for p in ["launch","rustc.cubin","layout.bin"]}
    manifest=dict(inputs=ident,outputs=outputs,counts=counts,elapsed_s=time.monotonic()-start)
    (work/"manifest.json").write_text(json.dumps(manifest,indent=2))
    report("sealed")

def verify(work,ident):
    manifest=json.loads((work/"manifest.json").read_text())
    require(manifest["inputs"]==ident,"stale compiler")
    for path in ["launch","rustc.cubin","layout.bin"]:
        require(sha(work/path)==manifest["outputs"][path],"corrupt cached "+path)

def prepare():
    CACHE.mkdir(parents=True,exist_ok=True)
    with (CACHE/"jit.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        ident=identity()
        key=hashlib.sha256(json.dumps(ident,sort_keys=True).encode()).hexdigest()
        target=CACHE/key
        if not target.exists():
            work=Path(tempfile.mkdtemp(prefix="build-",dir=CACHE))
            print("JIT miss",work,file=sys.stderr,flush=True)
            build(work,ident)
            work.rename(target)
        else:
            verify(target,ident)
            print("JIT hit",target,file=sys.stderr,flush=True)
        return target

if __name__=="__main__":
    cache=prepare()
    os.execve(cache/"launch",["launch",str(cache),*sys.argv[1:]],SYSTEM)
