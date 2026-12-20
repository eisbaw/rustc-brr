"""Verify direct Cargo builds through byte-for-byte comparison of native rlib members."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import control
import corpus
import oracle

WORKER = control.ROOT / "runs/worker"
LEAF = "rustc_lexer::is_whitespace"


def capture(root):
    """Observe the real CUDA process. Leave Cargo and the compiled source alone."""
    worker = root / "capture"
    worker.write_text(f"""#!/usr/bin/env python3
from pathlib import Path
import subprocess, sys
d = Path(__file__).parent
request = sys.stdin.buffer.read()
(d / "request").write_bytes(request)
run = subprocess.run([{str(WORKER)!r}], input=request, capture_output=True)
(d / "stderr").write_bytes(run.stderr)
sys.stderr.buffer.write(run.stderr)
if run.returncode:
    sys.exit(run.returncode)
with (d / 'worker.o').open('xb') as obj:
    obj.write(run.stdout)
sys.stdout.buffer.write(run.stdout)
""")
    worker.chmod(0o700)
    return worker


def run(cmd, env, cwd, record, reject=None):
    proc = subprocess.run(cmd, env=env, cwd=cwd, capture_output=True, timeout=180)
    (record / "stdout").write_bytes(proc.stdout)
    (record / "cargo.log").write_bytes(proc.stderr)
    events = [json.loads(line) for line in proc.stdout.splitlines()]
    if reject:
        errors = [event["message"]["message"] for event in events
                  if event["reason"] == "compiler-message" and event["message"]["level"] == "error"]
        if proc.returncode != 101 or len(errors) != 1 or reject not in errors[0]:
            raise RuntimeError(f"Unexpected rejection in {record}: {errors}")
        return []
    if proc.returncode:
        raise RuntimeError(f"Cargo exited {proc.returncode} in {record}: {proc.stderr[-1024:]}")
    return [event for event in events if event["reason"] == "compiler-artifact"]


def archive(record, rlib, mixed=False, capture_dir=None):
    """Verify a GPU archive against the captured worker output for this compiler."""
    if capture_dir is None:
        capture_dir = record
    listing = control.output("ar", "t", rlib).splitlines()
    objects = [name for name in listing if name.endswith(".o")]
    member, = [name for name in objects if name.endswith(".resident_gpu.rcgu.o")]
    if not {"lib.rmeta", "lib.rmeta-link"} <= set(listing) or (len(objects) > 1) != mixed:
        raise RuntimeError(f"Wrong rlib contents in {rlib}: {listing}")
    data = subprocess.check_output(["ar", "p", rlib, member])
    if data != (capture_dir / "worker.o").read_bytes() or b"GPU upload=" not in (capture_dir / "stderr").read_bytes():
        raise RuntimeError(f"No matching GPU object in {rlib}")
    symbols = control.output("readelf", "-Ws", rlib)
    (record / "symbols").write_text(symbols)
    names = re.findall(r"FUNC\s+GLOBAL\s+DEFAULT\s+\d+\s+(\S+)", symbols)
    result = dict(sha256=hashlib.sha256(data).hexdigest(), bytes=len(data), gpu=member,
                  cpu=[name for name in objects if name != member])
    if mixed:
        name, = [n for n in names if "is_whitespace" in n]
        relocations = control.output("readelf", "-Wr", rlib)
        (record / "relocs").write_text(relocations)
        calls = [l for l in relocations.splitlines() if name in l and "R_AARCH64_CALL26" in l]
        if not calls or name not in control.output("nm", capture_dir / "worker.o"):
            raise RuntimeError(f"No CPU relocation to GPU leaf in {rlib}")
        result.update(symbol=name, calls=len(calls))
    else:
        rust, = [name for name in names if "rust_pair" in name]
        if sorted(names) != sorted(["gpu_entry", "neighbor", rust]):
            raise RuntimeError(f"Unexpected exported pilot symbols {names}")
        result.update(symbol=rust)
    return result


def dependency(root):
    work = root / "app"
    lib = work / "pilot"
    (lib / "src").mkdir(parents=True)
    (work / "src").mkdir()
    (work / "Cargo.toml").write_text("""[package]
name = "app"
version = "0.1.0"
edition = "2021"
[dependencies]
pilot = { path = "pilot" }
[profile.release]
panic = "abort"
""")
    (lib / "Cargo.toml").write_text('[package]\nname="pilot"\nversion="0.1.0"\nedition="2021"\n')
    src = lib / "src/lib.rs"
    src.write_text((control.ROOT / "tools/oracle/kernel.rs").read_text() + """
#[no_mangle]
pub extern "C" fn neighbor(x:u64, n:u64) -> u64 { x+n+40 }
#[inline(never)]
pub fn rust_pair(x:u64, n:u64) -> u64 { x-n }
pub use gpu_entry as api;
""")
    (work / "src/main.rs").write_text("""fn main() {
    assert_eq!(pilot::rust_pair(0,1), u64::MAX);
    println!("{} {} {}", pilot::api(0,1), pilot::gpu_entry(0,1), pilot::neighbor(0,1));
}
""")
    wrapper = capture(root)
    results = {}
    cmd = ["cargo", "build", "--release", "--offline", "--message-format=json"]
    target = root / "target"

    def check(label, expected, dest=target, selector="pilot", reject=None, fresh=False):
        record = root / label
        record.mkdir()
        env = dict(corpus.build_env(dest), RUSTC=str(oracle.FORK))
        if selector:
            env.update(RUSTC_GPU_RLIB=selector, RUSTC_GPU_BACKEND=str(wrapper))
        events = run(cmd, env, work, record, reject)
        if reject or fresh or not selector:
            if (root / "worker.o").exists():
                raise RuntimeError(f"{label} unexpectedly dispatched a GPU request")
        if reject:
            return
        rebuilt = sorted(e["target"]["name"] for e in events if not e["fresh"])
        if rebuilt != ([] if fresh else ["app", "pilot"]):
            raise RuntimeError(f"{label} unexpected invalidation: {rebuilt}")
        result = control.output(dest / "release/app")
        if result != expected:
            raise RuntimeError(f"{label} got {result} expected {expected}")
        one = results[label] = dict(rebuilt=rebuilt, output=result)
        if fresh:
            return
        rlib, = (dest / "release/deps").glob("libpilot-*.rlib")
        if not selector:
            if "resident_gpu" in control.output("ar", "t", rlib):
                raise RuntimeError("CPU build reused GPU dependency")
            return
        for path in ("request", "worker.o", "stderr"):
            (root / path).rename(record / path)
        one.update(archive(record, rlib))
        if one["symbol"] not in control.output("nm", dest / "release/app"):
            raise RuntimeError(f"{label} missing Rust root in final binary")
        return one["sha256"]

    original = check("initial", "3 3 41")
    check("noop", "3 3 41", fresh=True)
    src.write_text(src.read_text().replace("x + 3", "x + 7"))
    edited = check("implementation", "7 7 41")
    if original == edited or edited != check("implementation-clean", "7 7 41", root / "clean"):
        raise RuntimeError("Implementation edit failed object comparison")
    # Change the dependency's public re-export only. Identical machine code now
    # requires a different call target in the unchanged downstream crate.
    src.write_text(src.read_text().replace("use gpu_entry", "use neighbor"))
    if edited != check("api", "41 7 41") or edited != check("api-clean", "41 7 41", root / "ref"):
        raise RuntimeError("Metadata-only re-export unexpectedly changed native code")
    check("cpu", "41 7 41", selector=None)
    check("gpu-again", "41 7 41")
    wrapper.write_text(wrapper.read_text() + "\n# Force a worker file edit.\n")
    check("worker-edit", "41 7 41")
    check("missing", "", selector="pilot::absent", reject="no root function absent")
    src.write_text(src.read_text().replace("x+n+40", "x*n+40"))
    check("unsupported", "", reject="Mul")
    print("Cargo path dependency, clean comparisons, edits and rejections passed", flush=True)
    return results


def truth_table(record, rlib):
    # Test the dependency's actual Rust ABI across every Unicode scalar.
    source = record / "truth.rs"
    source.write_text(r"""fn main() {
    let mut matched = 0;
    for c in (0..=0x10ffff).filter_map(char::from_u32) {
        let expected = matches!(c as u32, 9..=13 | 32 | 133 | 0x200e | 0x200f | 0x2028 | 0x2029);
        assert_eq!(rustc_lexer::is_whitespace(c), expected, "{c:?}");
        matched += 1;
    }
    println!("{matched}");
}
""")
    binary = record / "truth"
    subprocess.run([oracle.FORK, "--edition=2021", source, "--extern", f"rustc_lexer={rlib}",
                    "-L", f"dependency={rlib.parent}", "-o", binary], check=True)
    if control.output(binary) != "1112064":
        raise RuntimeError("Incomplete Unicode coverage")


def frozen(root):
    results = {}
    for case, (args, expected) in corpus.cases().items():
        record = root / case
        record.mkdir()
        # Cargo can skip dep-info checks for immutable registry packages. Each
        # measurement starts with a distinct empty target directory.
        with tempfile.TemporaryDirectory() as target:
            env = dict(corpus.build_env(target), RUSTC=str(oracle.FORK),
                       RUSTC_GPU_BACKEND=str(capture(record)), RUSTC_GPU_RLIB=LEAF)
            events = run(corpus.build_command(case, "release"), env, corpus.SUITE, record)
            binary = Path(target) / "release" / case
            corpus.check_output(binary, args, expected)
            units = results[case] = []
            for event in events:
                if event["fresh"]:
                    raise RuntimeError("Found stale Cargo artifacts")
                item = dict(package=event["package_id"], crate=event["target"]["name"],
                            kind=event["target"]["kind"], native="CPU")
                if item["crate"] == "rustc_lexer":
                    rlib, = [Path(f) for f in event["filenames"] if f.endswith(".rlib")]
                    item.update(archive(record, rlib, mixed=True), native="mixed")
                    if item["symbol"] not in control.output("nm", binary):
                        raise RuntimeError("Final binary missing GPU symbol")
                    truth_table(record, rlib)
                units.append(item)
            count = sum(u["native"] == "mixed" for u in units)
            if count != int(case == "compiler") or (record / "worker.o").exists() != bool(count):
                raise RuntimeError(f"{case} unexpected dispatch")
            print(f"{case}: {len(events)} Cargo artifacts, {count} mixed", flush=True)
    return results


def main():
    for key in ("RUSTC_GPU_BACKEND", "RUSTC_GPU_RLIB"):
        os.environ.pop(key, None)
    root = Path(tempfile.mkdtemp(prefix="gpu-cargo-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    manifest = dict(control.preflight(), worker=control.verified_worker(),
                    candidate=oracle.compiler_identity(oracle.FORK))
    (root / "identity.json").write_text(json.dumps(manifest, indent=2))
    results = dict(dependency=dependency(root), frozen=frozen(root))
    (root / "results.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
