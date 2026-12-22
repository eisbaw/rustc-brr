"""TASK-083. Compile a reduced library, then consume its metadata with pristine rustc."""
from pathlib import Path
import json
import os
import random
import re
from statistics import median
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / n) for n in ("whole-backend", "resolved-declarations")]
from check import control, require, sha, unicode_source
from image import Image
import traces

FLAGS = ["--edition=2021", "-Copt-level=3", "-Ccodegen-units=1", "-Cpanic=abort",
         "-Cembed-bitcode=no", "-Zcross-crate-inline-threshold=never"]
LIB = ["--crate-type=rlib", "--crate-name=subject", "-Cmetadata=study83"]
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("GPU_", "RUSTC_GPU_"))}
STOCK = control.RUSTC
FORK = control.CANDIDATE_RUSTC


def write(path, value):
    path.write_text(json.dumps(value, default=str, indent=2) + "\n")


def invoke(folder, name, cmd, *, extra=None, fail=None):
    start = time.monotonic_ns()
    run = subprocess.run(cmd, capture_output=True, timeout=120, env={**ENV, **(extra or {})})
    us = (time.monotonic_ns() - start) / 1000
    write(folder / (name + ".json"), dict(cmd=cmd, extra=extra, us=us, status=run.returncode))
    (folder / (name + ".out")).write_bytes(run.stdout)
    (folder / (name + ".err")).write_bytes(run.stderr)
    log = run.stderr.decode(errors="replace")
    if fail:
        require(run.returncode and fail in log and "internal compiler error" not in log,
                (folder, fail, run.returncode, log[-1200:]))
    else:
        require(run.returncode == 0, (folder, name, log[-1500:]))
    return us, log


def build_worker(root):
    worker = root / "worker"
    cmd = ["/usr/local/cuda/bin/nvcc", "-ccbin", "/usr/bin/g++", "-arch=sm_121", "-O3",
           "-std=c++17", HERE / "worker.cu", "-o", worker]
    invoke(root, "build", cmd, extra={"PATH": "/usr/local/cuda/bin:/usr/bin:/bin"})
    return worker


def subject(delta=1):
    original = unicode_source("rustc_lexer", "0.1.0").read_text()
    start = original.index("pub fn is_whitespace(")
    white = original[start:original.index("\n}", start) + 2]
    return white + f"\npub fn mix(x:u64)->u64 {{ x + {delta}u64 }}\n"


def settings(worker, mode):
    return dict(RUSTC_GPU_SOURCE_RLIB="subject", RUSTC_GPU_SOURCE_ABI=control.PIN[:9],
                RUSTC_GPU_REQUIRE_SOURCE_RLIB="1", RUSTC_GPU_BACKEND=str(worker),
                RUSTC_GPU_ANALYSIS_RLIB=mode)


def member(path):
    archive = control.output("ar", "t", path).splitlines()
    objects = [name for name in archive if name.endswith(".o")]
    require(len(objects) == 1 and "lib.rmeta" in archive, archive)
    return subprocess.check_output(["ar", "p", path, objects[0]])


def symbols(path, flag):
    return sorted(line.split()[-1] for line in control.output("nm", flag, path).splitlines()
                  if re.search(r"(?:^|\s)[TU] gq[0-9a-f]{32}_", line))


def compile_lib(root, name, mode, *, meta=False, diagnostic=False, fault=None, fail=None):
    out = root / name
    out.mkdir()
    source = root / "lib.rs"
    worker = root / "worker"
    archive = out / "libsubject.rlib"
    metadata = out / "libsubject.rmeta"
    deps = out / "subject.d"
    formats = "dep-info,metadata" + ("" if meta else ",link")
    selected = mode in ("gpu", "cpu")
    compiler = STOCK if mode == "stock" else FORK
    args = [compiler, source, *LIB, *FLAGS, "--out-dir", out, "--emit=" + formats]
    extra = {}
    if selected:
        extra = settings(worker, mode)
        args.extend(["--sysroot", control.SYSROOT])
    if diagnostic:
        extra.update(GPU_ANALYSIS_INPUT=str(out / "input"), GPU_ANALYSIS_DUMP=str(out / "reply"))
        args = ["strace", "-f", "-s", "512", "-e", "trace=execve", "-o", out / "exec",
                *args, f"-Zself-profile={out}"]
    us, log = invoke(out, "compiler", args, extra={**extra, **(fault or {})}, fail=fail)
    if fail:
        # Stock writes dependency paths before checking function arguments.
        # Both selected schedules must reject before any file publication.
        require(deps.exists() == (mode == "stock"), f"unexpected dep-info state in {out}")
        require(not archive.exists() and not metadata.exists() and not list(out.glob("*.o")),
                f"partial publication in {out}")
        return
    require(archive.exists() != meta and metadata.is_file() and deps.is_file(), f"wrong outputs {out}")
    row = dict(wall_us=us, rmeta=sha(metadata.read_bytes()), rmeta_bytes=metadata.stat().st_size)
    if not meta:
        obj = member(archive)
        row.update(rlib_bytes=archive.stat().st_size, object_bytes=len(obj), elf=sha(obj))
    require(log.count("GPU library scope=") == int(selected), log)
    if selected:
        require(f"analysis backend={mode} bodies=2 " in log and f"bodies=0 mir_keys=0 linked={int(not meta)}" in log
                and log.count("GPU receipt crate=subject ") == 1, log)
        require(f"{worker}:" in deps.read_text() and f"{source}:" in deps.read_text(), deps.read_text())
        scope = re.search(r"GPU library scope=([a-f0-9]{32}) exports=2 ", log)[1]
        phases = {k: float(v) for k, v in re.findall(r"(\w+_us)=([\d.]+)", log)}
        require({"pack_us", "setup_us", "region_us", "worker_us", "decode_us", "metadata_us", "archive_us"}
                <= phases.keys(), log)
        row.update(scope=scope, phases=phases)
        if diagnostic:
            row["trace"] = traces.process(out, compiler, worker)
            row["record"] = receipt(out, scope, None if meta else obj)
    return row


def receipt(out, scope, obj):
    raw = (out / "input").read_bytes()
    reply = (out / "reply").read_bytes()
    magic, words, size, width, a, b = struct.unpack_from("<4s5I", raw)
    require((magic, words * 4, width, a, b) == (b"HIR4", len(raw), 32, 0, 0)
            and raw[24:56] == scope.encode() and len(raw) == 56 + size, "bad HIR4 request")
    path = out / "input.qin"
    path.write_bytes(raw[56:])
    q = Image(path)
    require(q.magic == b"QIN4" and not q.typed and len(q.bodies) == 2, "wrong boundary")
    require(reply[:32] == scope.encode() and struct.unpack_from("<I", reply, 32) == (2,), "bad reply")
    api = {}
    for j, body in enumerate(q.bodies):
        decl, name, argc, ret, arg, *padding = struct.unpack_from("<12I", reply, 36 + 48*j)
        require(decl == body[3] and q.nodes[decl][8] == name and argc == 1 and not any(padding)
                and q.decls[decl][:3] == (body[0], 0, 0xffffffff), "bad export")
        api[q.text(name)] = (arg, ret)
    require(api == {"is_whitespace": (2, 1), "mix": (4, 4)}, api)
    elf = reply[132:]
    require(elf.startswith(b"\x7fELF") and (obj is None or elf == obj), "ELF mismatch")
    (out / "result.o").write_bytes(elf)
    expected = sorted(f"gq{scope}_{name}" for name in api)
    require(symbols(out / "result.o", "-g") == expected, "symbol scope")
    return dict(request=sha(raw), response=sha(reply), elf=sha(elf), api=api, symbols=expected)


def exercise(root, builds):
    # Both native functions are invoked for every valid Unicode scalar. A
    # pristine ordinary Rust binary is the oracle, including overflow cases.
    main = root / "main.rs"
    main.write_text("""
fn main() {
    let mut found = 0;
    for c in char::MIN..=char::MAX {
        let v = std::hint::black_box(c);
        if subject::is_whitespace(v) {
            found += 1;
            println!("space {}", v as u32);
        }
        let x = u64::MAX - v as u64;
        if subject::mix(x) != x.wrapping_add(2) { std::process::exit(1); }
    }
    assert_eq!(found, 11);
}
""")
    truth = None
    for mode in ("stock", "disabled", "cpu", "gpu"):
        out = root / mode
        compiler = FORK if mode == "disabled" else STOCK
        cmd = [compiler, *FLAGS, main, "--extern", f"subject={out}/libsubject.rlib",
               "--emit=obj,link", "--out-dir", out]
        us, _ = invoke(out, "link", cmd)
        elapsed = []
        for i in range(4):
            t, _ = invoke(out, f"exec-{i}", [out / "main"])
            elapsed.append(t)
            observed = (out / f"exec-{i}.out").read_bytes()
            if truth is None:
                truth = observed
            require(observed == truth, f"caller differs {mode}")
        if mode in ("cpu", "gpu"):
            require(symbols(out / "main.o", "-u") == symbols(out / "main", "-g")
                    == builds["capture"]["record"]["symbols"], f"unused declarations {mode}")
        builds[mode].update(caller_us=us, runtime_samples_us=elapsed, runtime_us=median(elapsed[1:]),
                            binary_bytes=(out / "main").stat().st_size, output=sha(truth))


def metadata_link(root, api):
    # Only the entry of this Rust caller uses C ABI. The two imported
    # functions are ordinary Rust calls checked from the isolated .rmeta.
    source = root / "consumer.rs"
    source.write_text("""
#[no_mangle]
pub extern "C" fn check(x: u64) -> u64 {
    subject::mix(x) + subject::is_whitespace(' ') as u64
        + 2 * subject::is_whitespace('x') as u64
}
""")
    obj = root / "consumer.o"
    invoke(root, "consumer", [STOCK, *FLAGS, source, "--crate-type=lib", "--emit=obj", "-o", obj,
                              "--extern", f"subject={root}/metadata/libsubject.rmeta"])
    require(symbols(obj, "-u") == api, "metadata-only import has wrong symbols")
    main = root / "entry.c"
    main.write_text("extern unsigned long check(unsigned long);\n"
                    "int main(void) { return check(100)!=103 || check(~0UL)!=2; }\n")
    for mode in ("gpu", "old"):
        archive = root / mode / "libsubject.rlib"
        out = root / f"linked-{mode}"
        _, err = invoke(root, f"abi-{mode}", ["cc", main, obj, archive, "-o", out],
                        fail=api[0] if mode == "old" else None)
        if mode == "gpu":
            invoke(root, "execute-current", [out])
        else:
            require(all(name in err for name in api) and not out.exists(), "stale archive linked")
    return sha(obj.read_bytes())


def failures(root):
    # Keep the new scope, declaration identity and ELF intact. Substituting
    # a u32 argument for u64 must fail independently of namespace checks.
    changed = bytearray((root / "capture/reply").read_bytes())
    offset = 36 + 48 + 16
    require(struct.unpack_from("<I", changed, offset) == (4,), "expected mix(u64)")
    struct.pack_into("<I", changed, offset, 3)
    (root / "mismatched-row").write_bytes(changed)
    for meta in (False, True):
        compile_lib(root, f"changed-row-{int(meta)}", "gpu", meta=meta,
                    fault={"GPU_ANALYSIS_STALE_DECL": str(root / "mismatched-row")},
                    fail="stale analysis declarations")
        for env, err in [("GPU_ANALYSIS_STALE_DECL", "stale analysis declarations"),
                         ("GPU_ANALYSIS_STALE_OBJECT", "stale analysis object"),
                         ("RUSTC_GPU_QUERY_FAULT", "QIN1 forbidden host query mir_built")]:
            label = f"{env}-{int(meta)}"
            data = "mir" if env == "RUSTC_GPU_QUERY_FAULT" else str(root / "old/reply")
            compile_lib(root, label, "gpu", meta=meta, fault={env: data}, fail=err)
    for kind, variant in [
        ("private", subject(2).replace("pub fn mix", "pub(crate) fn mix")),
        ("unsafe", subject(2).replace("pub fn mix", "pub unsafe fn mix")),
        ("reference", "pub fn load(x: &mut u64) -> u64 { *x }"),
    ]:
        d = root / kind
        d.mkdir()
        (d / "lib.rs").write_text(variant)
        (d / "worker").symlink_to(root / "worker")
        compile_lib(d, "control", "gpu", fail="analysis requires public root functions")
    for code, signature in [("E0308", "ref x"), ("E0005", "x @ 1")]:
        d = root / code
        d.mkdir()
        (d / "lib.rs").write_text(f"pub fn bad({signature}:u64)->u64{{x}}")
        (d / "worker").symlink_to(root / "worker")
        compile_lib(d, "control", "stock", fail=code)
        for mode in ("cpu", "gpu"):
            compile_lib(d, mode, mode, fail="analysis requires public root functions")


def experiment(root):
    print(root, flush=True)
    worker = build_worker(root)
    src = root / "lib.rs"
    src.write_text(subject(1))
    (root / "previous.rs").write_bytes(src.read_bytes())
    old = compile_lib(root, "old", "gpu", diagnostic=True)
    src.write_text(subject(2))
    builds = {"old": old}
    for name in ("capture", "metadata"):
        builds[name] = compile_lib(root, name, "gpu", meta=name == "metadata", diagnostic=True)
    proof = builds["capture"]["record"]
    require(proof == builds["metadata"]["record"], "metadata-only and combined requests differ")
    require(old["scope"] != builds["capture"]["scope"], "body edit reused symbol namespace")
    modes = ["stock", "disabled", "cpu", "gpu"]
    rng = random.Random(83)
    rounds = []
    for i in range(3):
        row = {}
        for mode in rng.sample(modes, len(modes)):
            name = mode if i == 0 else f"{mode}-{i}"
            row[mode] = compile_lib(root, name, mode)
            if mode in ("cpu", "gpu"):
                require(row[mode]["elf"] == proof["elf"], f"archive changed {name}")
        rounds.append(row)
    builds.update(rounds[0])
    exercise(root, builds)
    caller = metadata_link(root, proof["symbols"])
    failures(root)
    device = traces.profile(root, worker)
    medians = {mode: median(row[mode]["wall_us"] for row in rounds) for mode in modes}
    report = dict(worker=sha(worker.read_bytes()), source=sha(src.read_bytes()), caller=caller,
                  builds=builds, rounds=rounds, device=device, wall_us=medians)
    write(root / "results.json", report)
    print(medians, builds["gpu"]["phases"], flush=True)


if __name__ == "__main__":
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="analysis-rlib-", dir=control.ROOT / "runs"))
    write(root / "identity.json", info)
    experiment(root)
