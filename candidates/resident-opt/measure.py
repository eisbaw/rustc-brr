"""Diagnostic GX10 runs for the resident MIR optimizer. See README for controls."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "whole-backend"))
import check
from check import UNICODE, RUSTC, WORKER, require, sha


def metrics(stderr, crate=None):
    line, *other = stderr.decode().splitlines()
    if crate is None:
        require(not other, other)
    else:
        require(len(other) == 1 and other[0].startswith(f"GPU receipt crate={crate} "), other)
    require(line.startswith("GPU whole "), "missing worker metrics")
    return dict(field.split("=") for field in line.split()[2:])


def replay(directory):
    """Same bytes, same compiler, change only the device layout schedule."""
    data = (directory / "request").read_bytes()
    expected = (directory / "reply").read_bytes()
    samples = []
    for mode in ("serial", "parallel", "parallel", "serial") * 2:
        env = check.env_for(directory)
        if mode == "serial":
            env["GPU_SERIAL_PLAN"] = "1"
        start = time.monotonic_ns()
        worker = subprocess.run([WORKER], input=data, capture_output=True, timeout=30,
                                env=env, check=True)
        elapsed = time.monotonic_ns() - start
        require(worker.stdout == expected, "non-deterministic object or serial layout mismatch")
        fields = metrics(worker.stderr)
        require(int(fields["plan_threads"]) == (1 if mode == "serial" else 128), mode)
        upload, opt, lower, plan, write, publish = map(float, fields["times_ms"].split(","))
        samples.append(dict(mode=mode, worker_ns=elapsed, upload_ms=upload, optimize_ms=opt,
                            lower_ms=lower, plan_ms=plan, emit_ms=write, publish_ms=publish))
    return samples


def compare(directory, name, source, exports):
    early = check.compare(directory, name, source, exports, early=True)
    require(int(early["packed"]) < int(early["locals"]) and int(early["dead"]) > 0,
            "optimizer produced no dead stores or no frame savings")
    require(name != UNICODE or int(early["proved"]) > 0, "assertions missing at early cut")
    late = directory / "late"
    late.mkdir()
    client = directory / "consumer.rs"
    expected = (directory / "control/values").read_bytes()
    timings = {}
    for mode in ("llvm", "gpu", "record"):
        rlib, timings[mode] = check.build(late, name, source, mode)
        require(check.execute(rlib, client) == expected, mode)
    baseline = check.inspect(rlib.parent, rlib, exports)
    require(int(early["ops"]) > int(baseline["ops"]) and early["object"] != baseline["object"],
            "MIR cut did not change")
    # Include process startup and stdout. Time the same linked consumers in both orders.
    runtimes = {}
    cases = ["control", "llvm", "gpu", "late/llvm", "late/gpu"]
    for mode in cases + cases[::-1]:
        start = time.monotonic_ns()
        values = subprocess.check_output([directory / mode / "client"], timeout=30)
        runtimes.setdefault(mode, []).append(time.monotonic_ns() - start)
        require(values == expected, mode)
    return dict(early=early, late=dict(baseline, rustc_ns=timings), consumer_ns=runtimes,
                replay=replay(directory / "record"))


def edge_cases(directory):
    client = directory / "client.rs"
    client.write_text("""use std::io::Write;
fn main() {
    let mut out = Vec::new();
    for x in (0u64..128).chain(u64::MAX - 127..=u64::MAX) {
        for n in 0..32 {
            out.extend_from_slice(&subject::decide(x, n).to_le_bytes());
        }
    }
    std::io::stdout().write_all(&out).unwrap();
}
""")
    oracle = bytearray()
    mask = 2**64 - 1
    for x in [*range(128), *range(2**64 - 128, 2**64)]:
        a = x
        for n in range(32):
            oracle.extend(struct.pack("<Q", (a + (x % 64 in (0, 63))) & mask))
            a = ((a + 195) ^ (a >> 1)) & mask
    for mode in ("control", "llvm", "gpu"):
        rlib, _ = check.build(directory, "edge", Path(__file__).with_name("edge.rs"), mode,
                              early=True)
        require(check.execute(rlib, client) == oracle, f"wide and branch oracle {mode}")
    counters = metrics((rlib.parent / "stderr").read_bytes(), crate="edge")
    require(int(counters["branches"]) and int(counters["removed_blocks"]), counters)
    return dict(values=sha(oracle), cases=len(oracle) // 8, **counters)


def reject(directory):
    path = directory / "probe.rs"
    path.write_text("pub fn divide(x:u64, y:u64)->u64{x/y}")
    check.build(directory, "probe", path, "gpu", early=True,
                reject="unproven reachable assertion")
    # Both CPU and GPU selectors must have selected the earlier cut before codegen.
    for mode in ("llvm", WORKER):
        folder = directory / ("inferred-" + Path(mode).name)
        folder.mkdir()
        check.run(folder, [RUSTC, "-O", "-Cembed-bitcode=no", "--crate-type=rlib", "--out-dir", folder,
                           "-Zcross-crate-inline-threshold=never", path],
                  env=check.env_for(folder, "probe", mode, early=True),
                  reject="requires explicit --crate-name")
        require(not list(folder.glob("*.rlib")), "inferred-name bypass")
    path.write_text("pub fn unsupported(y:i64)->i64{y}")
    check.build(directory, "probe", path, "unsupported", early=True,
                reject="unsupported local type i64")
    return ["unproved assertion", "implicit cut selection", "unsupported MIR"]


def corrupt_reply(directory, source):
    record = directory / "record"
    response = bytearray((record / "reply").read_bytes())
    # Keep both receipts unchanged while corrupting the first native instruction.
    text, = struct.unpack_from("<Q", response, 64 + 64 + 24)
    response[text] ^= 1
    bad = record / "corrupt"
    bad.write_bytes(response)
    check.build(directory, "table", source, "corrupt", stale=bad, early=True,
                options=["-Zprint-mono-items=yes"], reject="wrong whole crate response")
    require((directory / "corrupt/request").read_bytes() == (record / "request").read_bytes(),
            "object corruption test changed request")
    return "rejected"


def bad_width(directory):
    data = bytearray((directory / "record/request").read_bytes())
    items, = struct.unpack_from("<I", data, 8)
    for i in range(items):
        kind, _, _, _, body, count = struct.unpack_from("<6I", data, 24 + i * 48)
        if kind != 1:
            continue
        for pc in range(count):
            off = 4 * body + 80 * pc
            op, _, _, width = struct.unpack_from("<4I", data, off)
            if (op, width) == (10, 128):  # Change Shl to unsupported Shr.
                struct.pack_into("<I", data, off, 11)
                folder = directory / "bad-width"
                folder.mkdir()
                check.run(folder, [WORKER], input=data, reject="unsupported wide operation")
                return "rejected"
    raise RuntimeError("no u128 operation to mutate")


def main():
    root = check.begin("resident-opt-")
    for name in (UNICODE, "table", "edge", "cargo"):
        (root / name).mkdir()
    results = dict(reject=reject(root), edge=edge_cases(root / "edge"))
    results[UNICODE] = compare(root / UNICODE, UNICODE, check.unicode_source(), 2)
    results["wide"] = bad_width(root / UNICODE)
    table = root / "table"
    source = check.stress(table)
    results["table"] = compare(table, "table", source, check.EXPORTS)
    results["corrupt"] = corrupt_reply(table, source)
    results["malformed"] = check.invalid_call(table)
    results["mutation"] = check.mutate(table, source, results["table"]["early"], early=True)
    results["cargo"] = check.cargo(root / "cargo", early=True)
    (root / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(root / "results.json")


if __name__ == "__main__":
    main()
