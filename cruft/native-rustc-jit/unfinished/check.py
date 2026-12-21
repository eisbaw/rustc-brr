"""Independent metadata imports and linked execution through the native JIT."""
import importlib.util
import json
import re
import secrets
import shutil
import sqlite3
import time

from jit import CACHE, PROJECT, SHARED, GUEST, SRC, identity, prepare, require, sha, verify

# Reuse CPU and linker fixture code only. No interpreter invocation.
spec=importlib.util.spec_from_file_location("oracles",SHARED/"check.py")
test=importlib.util.module_from_spec(spec)
spec.loader.exec_module(test)
run=test.run
OUT=test.OUT

def expect_failure(action,diagnostic):
    try:
        action()
    except RuntimeError as err:
        require(diagnostic in str(err),str(err))
    else: raise RuntimeError("mutation accepted: "+diagnostic)

def check_cache(cache,ident):
    expect_failure(lambda:verify(cache,dict(ident,guest="wrong")),"stale compiler")
    bad=OUT/"bad-cache"
    bad.mkdir()
    shutil.copyfile(cache/"manifest.json",bad/"manifest.json")
    (bad/"launch").write_bytes(b"bad")
    expect_failure(lambda:verify(bad,ident),"corrupt cached launch")
    require(b"resident_wasm_start" not in (cache/"launch").read_bytes(),"embedded WASM")
    require(prepare()==cache,"cache miss")
    return json.loads((cache/"manifest.json").read_text())

def metadata(cache):
    seed=secrets.randbelow(900000)+1
    sources=[]
    for i in range(3):
        value=str(seed+i) if i<2 else "true"
        sources.append(test.stage(f"in-{i}",{
            "test.rs":"#![no_std]\nmod choose;\nmacro_rules! query { () => { choose::maximum("+value+", 0u32) }; }\npub fn value()->u32 { query!() }\npub use choose::maximum;\n",
            "choose.rs":"pub fn maximum<T:Ord>(x:T,y:T)->T { if x>y { x } else { y } }\n"}))
    args=[p for i,s in enumerate(sources) for p in (s,OUT/f"out-{i}")]
    trace=OUT/"exec.log"
    result=run("/usr/bin/strace","-f","-e","trace=execve,execveat","-o",trace,
         cache/"launch",cache,"metadata",*args,expected=1,env=test.POISON)
    require(sum("execve" in x for x in trace.read_text().splitlines())==1,"host exec")
    require("E0308" in result.stderr and not args[5].exists(),result.stderr)
    run("/usr/bin/python3",SHARED/"reference.py",*sources[:2],cwd=GUEST,env={"PYTHONPATH":str(GUEST/"engine")})
    outputs=[]
    for i,s in enumerate(sources):
        cpu=run(test.RUSTC,"--edition=2021","--crate-type=rlib","--emit=metadata",
            "--crate-name=sample",s/"test.rs","-o",OUT/f"cpu-{i}.rmeta",expected=int(i==2))
        if i==2:
            require("E0308" in cpu.stderr,cpu.stderr)
            break
        lib=OUT/f"lib{i}.rmeta"
        shutil.copyfile(args[2*i+1]/"result.rmeta",lib)
        outputs.append(sha(lib))
        client=OUT/"client.rs"
        client.write_text("fn main(){ let _: u32 = sample::maximum(sample::value(), 8u32); }")
        run(test.RUSTC,"--edition=2021",client,"--extern",f"sample={lib}","--emit=metadata")
    def oracle(rows):
        require(rows==[sha(s/"result.rmeta") for s in sources[:2]],"metadata mismatch")
    expect_failure(lambda:oracle(outputs[::-1]),"metadata mismatch")
    oracle(outputs)
    return dict(outputs=outputs,log=result.stderr)

def check_trace(path):
    with sqlite3.connect(path) as db:
        kernels=list(db.execute("""select value,start,end,gridX,blockX from CUPTI_ACTIVITY_KIND_KERNEL k
                               join StringIds s on s.id=k.shortName order by start"""))
        copies=list(db.execute("select start,end,copyKind,bytes from CUPTI_ACTIVITY_KIND_MEMCPY order by start"))
    expected=["compile","depend","compile","finish","validate_compilation","simplify","lower_wide","plan","write_object"]
    require([k[0].split("::")[-1] for k in kernels]==expected,kernels)
    begin=kernels[0][1]
    end=kernels[-1][2]
    require(any(k==1 for _,_,k,_ in copies) and any(k==2 for _,_,k,_ in copies),copies)
    require(all((b<=begin and k==1) or (a>=end and k==2) for a,b,k,_ in copies),copies)
    return dict(kernels=kernels,copies=copies)

def graph(cache,i,bias):
    folder=test.stage(f"graph-{i}",{})
    shutil.copyfile(PROJECT/"benchmarks/tiny/src/main.rs",folder/"main.rs")
    src=PROJECT/"benchmarks/bench-input/src/lib.rs"
    if i==0:shutil.copyfile(src,folder/"lib.rs")
    else:(folder/"lib.rs").write_text(f"pub const BIAS: u32 = {bias};\n")
    dest=OUT/f"native-{i}"
    trace=OUT/"graph"
    command=[cache/"launch",cache,"graph",folder,dest]
    if i:
        result=run(*command,env=test.POISON)
        timeline={}
    else:
        result=run("nsys","profile","--sample=none","--cpuctxsw=none","--trace=cuda","--export=sqlite",
            "-o",trace,"/usr/bin/env",*[f"{k}={v}" for k,v in test.POISON.items()],*command)
        timeline=check_trace(trace.with_suffix(".sqlite"))
    require(list(dest.iterdir())==[dest/"result.o"],"published intermediate")
    binary=test.link(dest)
    stock=OUT/f"stock-{i}"
    rlib=OUT/f"libbench_input{i}.rlib"
    flags=["--edition=2021","-O","-Cembed-bitcode=no"]
    run(test.RUSTC,*flags,"--crate-name=bench_input","--crate-type=rlib",folder/"lib.rs","-o",rlib)
    run(test.RUSTC,*flags,"--crate-name=tiny","--extern",f"bench_input={rlib}",folder/"main.rs","-o",stock)
    for args,status in [(["0"],0),(["123"],0),(["4096"],0),([],101),(["invalid"],101)]:
        actual=run(binary,*args,expected=status)
        expected=run(stock,*args,expected=status)
        def panic(err):
            return re.sub(r"thread 'main' \(\d+\)","thread 'main'",err.replace(str(folder),""))
        require((actual.stdout,panic(actual.stderr))==(expected.stdout,panic(expected.stderr)),args)
        if args==["123"]:require(actual.stdout==f"{7626+bias}\n","wrong dependency")
    return dict(log=result.stderr,native=sha(dest/"result.o"),timeline=timeline)

def main():
    start=time.monotonic()
    cache=prepare()
    print(cache,flush=True)
    data=dict(cache=str(cache),startup_s=time.monotonic()-start)
    data["manifest"]=check_cache(cache,identity())
    data["metadata"]=metadata(cache)
    data["graph"]=graph(cache,0,1)
    data["edited"]=graph(cache,1,2+secrets.randbelow(10000))
    require(data["graph"]["native"]!=data["edited"]["native"],"stale native result")
    (OUT/"results.json").write_text(json.dumps(data,indent=2))
    print("verified",OUT,flush=True)

if __name__=="__main__":
    main()
