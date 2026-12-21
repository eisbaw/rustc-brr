"""Independent links bound per-process peak memory, no cross-module pointers."""
from pathlib import Path
import subprocess
import sys
import os

SRC=Path(__file__).resolve().parent
SYSTEM=dict(os.environ,PATH="/usr/local/cuda/bin:/usr/bin:/bin")

def link(work,objects,width,i):
    header=(work/"regions.hpp").read_text().splitlines()
    start=header.index("__device__ L (*regions[])(State*,L*,U)={")
    entries=header[start+1:-1]
    sections=width*16
    lo=i*sections
    hi=min(lo+sections,len(entries))
    directory=work/f"bank{i}"
    directory.mkdir(exist_ok=True)
    declarations={line.split("region")[1].split("(")[0]:line for line in header[1:start]}
    (directory/"regions.hpp").write_text("\n".join([
        header[0],f"constexpr U Bank={i}, BankWidth={sections}, RegionCount={len(entries)};",
        *(declarations[str(j)] for j in range(lo,hi) if str(j) in declarations),
        header[start],*entries[lo:hi],"};",""]))
    runtime=directory/"runtime.o"
    subprocess.run(["nvcc","-dc","-ccbin","/usr/bin/g++","-arch=sm_121","-O2","-std=c++17",
        "--fmad=false","-I"+str(directory),SRC/"runtime.cu","-o",runtime],env=SYSTEM,check=True)
    subprocess.run(["nvlink","-arch=sm_121",runtime,*objects[i*width:(i+1)*width],
        "-L/usr/local/cuda/lib64","-lcudadevrt","-o",work/f"rustc{i}.cubin"],env=SYSTEM,check=True)
    print("linked",i,flush=True,file=sys.stderr)
