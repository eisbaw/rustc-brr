"""Build the 32-lease CPU and GPU workers from verified graph-bulk sources."""

from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import tempfile

PIN = "c7b844e03c5c06749c4864e0dc4c595a8dcb7726"
HERE = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replace(path, old, new):
    src = path.read_text()
    if src.count(old) != 1:
        raise ValueError((path, old))
    path.write_text(src.replace(old, new))


def instrument(src):
    # Instrumented and uninstrumented kernels share a worker executable.
    # No extra device recording when trace==nullptr.
    replace(
        src / "graph-resident/state.hpp", "builds.size() >= 8", "builds.size() >= 32"
    )
    path = src / "lexer-mir/compile.cuh"
    replace(
        path,
        "Module m, Header h, const Tick *refused) {",
        "Module m, Header h, const Tick *refused, bool *participant=nullptr) {",
    )
    replace(
        path,
        "U lanes=__syncthreads_count(used);",
        "if (participant) *participant=used;\n    U lanes=__syncthreads_count(used);",
    )
    path = src / "lexer-wide/schedule.cuh"
    replace(
        path,
        "    dataflow::Workload work;",
        """    dataflow::Workload work;
    U stage, grid_x, masks[8];""",
    )
    replace(
        path,
        "lanes=lowerBody(b,w.q,j.info,w.m,j.header,j.refused);",
        "lanes=lowerBody(b,w.q,j.info,w.m,j.header,j.refused,&active);",
    )
    replace(
        path,
        "j.runtime().blocks(b,lane,blockDim.x);\n        active=true;",
        """j.runtime().blocks(b,lane,blockDim.x);
        if (trace) active=j.rows[b].kind && lane<w.reach[b].count;""",
    )
    replace(
        path,
        "j.runtime().encode(b,lane,blockDim.x);\n        active=true;",
        """j.runtime().encode(b,lane,blockDim.x);
        if (trace) active=j.rows[b].kind && lane<w.reach[b].count;""",
    )
    replace(
        path,
        "if (!lane) trace[b*gridDim.x+blockIdx.x]={start,now(),lanes,b,j.nonce,work};",
        """auto &v=trace[b*gridDim.x+blockIdx.x];
        if (!lane) {
            v.start=start; v.end=now(); v.lanes=lanes; v.ordinal=b;
            v.nonce=j.nonce; v.work=work; v.stage=U(S); v.grid_x=blockIdx.x;
        }
        // Every lane reaches the ballot. The single-thread kernels
        // have a partial warp, which votes using its launch mask.
        U mask=__ballot_sync(0xffffffffu,active);
        if (!(lane%32)) v.masks[lane/32]=mask;""",
    )
    path = src / "lexer-cohort/trace.cuh"
    replace(
        path,
        "        U offset=0;",
        """        static_assert(sizeof(Block)==88);
        check(launch.width==1,"activity requires one grid per request");
        auto path=std::string(getenv("LPB_ATTEMPTS"))+"/lanes-"+std::to_string(items[0]->job.nonce)+".bin";
        FILE *out=fopen(path.c_str(),"wbx");
        check(out && fwrite(host.data(),sizeof(Block),host.size(),out)==host.size()
              && fclose(out)==0,"writing lane records");
        U offset=0;""",
    )
    replace(
        path,
        "v.ordinal==b && v.start",
        "v.ordinal==b && v.stage==s && v.grid_x==x && v.start",
    )


def build():
    if subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True
    ).strip() != PIN or subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=all"]
    ):
        raise ValueError("use the pristine graph-bulk checkout")
    root = Path(tempfile.mkdtemp(dir=Path.cwd() / "runs", prefix="activity-worker-"))
    print(root, flush=True)
    src = root / "candidates"
    files = (
        subprocess.check_output(["git", "ls-files", "-z", "candidates"])
        .decode()
        .split("\0")
    )
    for f in files:
        p = Path(f)
        if p.suffix in (".h", ".hpp", ".cpp", ".cu", ".cuh", ".inc", ".inl"):
            (root / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, root / p)
    instrument(src)
    changes = {
        str(p.relative_to(root)): sha(p)
        for p in src.rglob("*")
        if p.is_file() and sha(p) != sha(p.relative_to(root))
    }
    version = hashlib.sha256(
        json.dumps([PIN, changes], sort_keys=True).encode()
    ).hexdigest()
    common = [
        "-O3",
        "-std=c++17",
        "-DGPU_COMPILER_PROGRAM",
        "-DGPU_COMPILER_PIE",
        "-DGPU_GRAPH_XID",
        f'-DWHOLE_VERSION="{version}"',
    ]
    cmds = [
        ["g++", *common, "candidates/whole-batch/client.cpp", "-o", "client"],
        [
            "g++",
            *common,
            "-fno-strict-aliasing",
            "-pthread",
            "-x",
            "c++",
            "candidates/original-program/library.cu",
            "candidates/source-flat-cpu/worker.cpp",
            "-o",
            "cpu",
        ],
        [
            "nvcc",
            "-ccbin",
            "/usr/bin/g++",
            "-arch=sm_121",
            "-lineinfo",
            *common,
            "-DGPU_LEXER_COHORT",
            "-DGPU_LEXER_DATAFLOW",
            "--default-stream",
            "per-thread",
            "-Xcompiler",
            "-fno-strict-aliasing",
            "candidates/lexer-cohort/library.cu",
            "candidates/whole-backend/worker.cu",
            "-o",
            "gpu",
        ],
    ]
    for cmd in cmds:
        env = (
            dict(
                os.environ, PATH="/usr/local/cuda/bin:/usr/bin:/bin", LD_LIBRARY_PATH=""
            )
            if cmd[0] == "nvcc"
            else os.environ
        )
        subprocess.run(cmd, cwd=root, check=True, env=env)
    manifest = dict(
        pin=PIN,
        version=version,
        changes=changes,
        commands=cmds,
        builder=sha(Path(__file__)),
        hashes={key: sha(root / key) for key in ["cpu", "gpu", "client"]},
    )
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(root, flush=True)


if __name__ == "__main__":
    build()
