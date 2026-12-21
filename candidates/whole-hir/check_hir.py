"""Release GX10 gate for the resolved HIR compiler. Save every diagnostic and request."""
import json
from pathlib import Path
import random
import re
import struct
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / n) for n in ("whole-backend", "whole-memory")]
import check
from check import RUSTC, WORKER, control, require, sha
from check_memory import member
import harden

FLAGS = ["--edition=2021", "-O", "-Ccodegen-units=1", "-Zcross-crate-inline-threshold=never",
         "--crate-name=warehouse", "-Cembed-bitcode=no", "--crate-type=rlib"]
MASK = (1 << 64) - 1
SCALE = 512
SEED = 520044


def inventory(base=9):
    """Independent model with exact release wrapping and zero-trip behavior."""
    lines = []
    for cap in (0, 1, 23, 31, 32, 99, 4095, MASK):
        for days in (0, 1, 2, 6, 12, 31, 84, 365):
            for start in (0, cap, 9, 21, 64, MASK):
                stock, lost, projection, cycle = start, 0, start, start
                for day in range(days):
                    need = sum((base if day % 8 == 5 else 2) + (3 * day + i) % 8
                               for i in range(3))
                    lost += max(need - stock, 0)
                    stock = max(stock - need, 0)
                    if stock < cap % 32:
                        stock = min(cap, stock + min(day + 13, cap))
                    projection = min(cap, (2 * projection + 1) & MASK)
                    cycle = (3 * cycle + days - day) % 2**32
                demand = (base if days > 3 else 2) + (3 * days + start) % 8
                lines.append(f"{stock} {lost} {projection} {cycle % 2**32} {demand}\n")
    return "".join(lines).encode()


def scale(root):
    rng = random.Random(SEED)
    code, calls, lines = [], [], []
    for i in range(SCALE):
        k, x, trips = rng.getrandbits(64), rng.getrandbits(64), rng.randrange(0, 65)
        code.append(f"""pub fn model_{i}(mut x:u64, mut n:usize)->u64 {{
            while n > 0 {{
                if (x & 1) == 1 {{ x ^= {k}; }} else {{ x += {k}; }}
                x *= 3;
                n -= 1;
            }}
            x
        }}
""")
        calls.append(f'println!("{{}}", subject::model_{i}({x}, {trips}));\n')
        for _ in range(trips):
            x = ((x ^ k if x % 2 else x + k) * 3) & MASK
        lines.append(f"{x}\n")
    source, client = root / "models.rs", root / "client.rs"
    source.write_text("".join(code))
    client.write_text("fn main(){\n" + "".join(calls) + "}\n")
    return source, client, "".join(lines).encode()


def build(root, mode, source, *, capture=False, failure=None, stale=None, extra=()):
    folder = root / mode
    folder.mkdir()
    rustc = control.RUSTC if mode == "control" else RUSTC
    backend = {"control": None, "disabled": None, "llvm": "llvm"}.get(mode, WORKER)
    if capture or stale:
        backend = check.capture(folder, stale)
    env = check.env_for(folder, "warehouse", backend)
    if backend:
        env["RUSTC_GPU_HIR"] = "1"
    command = [rustc, source, *FLAGS, "--out-dir", folder, *extra]
    start = time.monotonic_ns()
    run = subprocess.run(command, env=env, timeout=120, capture_output=True)
    elapsed = time.monotonic_ns() - start
    (folder / "stdout").write_bytes(run.stdout)
    (folder / "stderr").write_bytes(run.stderr)
    log = run.stderr.decode()
    archive = folder / "libwarehouse.rlib"
    if failure:
        require(run.returncode == 1 and failure in log, (folder, run.returncode, log[-2500:]))
        require(not archive.exists() and not list(folder.glob("*.o")), f"partial output {folder}")
    else:
        require(run.returncode == 0 and archive.exists(), (folder, run.returncode, log[-2500:]))
        if backend and backend != "llvm":
            require(log.count("GPU HIR accepted") == 1 and log.count("full_analysis begin") == 1, log)
        else:
            require("GPU HIR" not in log and "GPU whole" not in log, log)
    return archive, log, elapsed


def digest(data):
    result = 0xcbf29ce484222325
    for byte in data:
        result = ((result ^ byte) * 0x100000001b3) & MASK
    return struct.pack("<Q", result)


def receipt(folder):
    data = (folder / "request").read_bytes()
    reply = (folder / "reply").read_bytes()
    require(data[:4] == b"HIR1" and reply[-16:] == digest(data) + digest(reply[:-16]),
            "invalid receipt")
    return data, reply


def scalar_metrics(log):
    return {key: float(re.search(fr"\b{key}=([0-9.]+)", log).group(1))
            for key in ("pack_us", "total_us", "check_lower_ms", "mir_ops", "blocks",
                        "locals", "reserved_ops", "reserved", "upload", "readback", "elf",
                        "full_analysis us")}


def compare(root, source, client, expected, count):
    root.mkdir()
    timings, links, metrics = {}, {}, {}
    for mode in ("control", "disabled", "llvm", "gpu"):
        archive, log, timings[mode] = build(root, mode, source)
        start = time.monotonic_ns()
        values = check.execute(archive, client)
        links[mode] = time.monotonic_ns() - start
        require(values == expected, (mode, "execution mismatch", sha(values), sha(expected)))
    metrics.update(scalar_metrics(log))
    record, log, _ = build(root, "record", source, capture=True, extra=["-Ztime-passes"])
    folder = record.parent
    data, reply = receipt(folder)
    obj = member(record)
    require(obj == reply[:-16] == member(archive), "recorded ELF differs from direct archive")
    path = folder / "device.o"
    path.write_bytes(obj)
    _, words, n, nodes, reserved1, reserved2 = struct.unpack_from("<6I", data)
    require(n == count and words * 4 == len(data) and not reserved1 and not reserved2, "HIR frame")
    asm = control.output("objdump", "-dr", path)
    names = {row.split()[-1] for row in control.output("nm", archive.parent / "client").splitlines()
             if row.strip()}
    for i in range(count):
        off, size = struct.unpack_from("<2I", data, 24 + i * 48)
        symbol = data[4 * off:4 * off + size - 1].decode()
        require(f"<{symbol}>:" in asm and symbol in names, f"unlinked symbol {symbol}")
    if count == 7:
        require(asm.count("R_AARCH64_CALL26") >= 5, "expected nested native calls")
    (folder / "device.asm").write_text(asm)
    events = ("gpu_hir", "type_check_crate", "MIR_checking", "generate_crate_metadata", "link_rlib")
    offsets = [log.index("\t" + tag) for tag in events]
    require(offsets == sorted(offsets) and "LLVM_passes" not in log, "unexpected host passes")
    (line,) = [row for row in log.splitlines() if row.startswith("GPU whole ")]
    info = dict(item.split("=") for item in line.split()[2:])
    profile = check.profile(folder, info, early=True, memory=True, hir=True)
    require(int(info["upload"]) == len(data) and int(info["ops"]) == metrics["mir_ops"], info)
    return dict(items=n, nodes=nodes, rustc_ns=timings, link_and_execute_ns=links,
                source_sha=sha(source.read_bytes()), values_sha=sha(expected), object_sha=sha(obj),
                profile=profile, metrics=metrics, sanitizer=harden.replay(folder, data, reply))


def span(log, code=None):
    rows = [json.loads(row) for row in log.splitlines() if row.startswith("{")]
    errors = [row for row in rows if row.get("level") == "error" and row.get("spans")]
    (error,) = errors
    if code:
        require(error["code"]["code"] == code, error)
    (primary,) = [where for where in error["spans"] if where["is_primary"]]
    return [primary[k] for k in ("file_name", "line_start", "column_start", "column_end")]


def device_error(folder, log, code):
    data, reply = receipt(folder)
    require("GPU HIR host full_analysis" not in log and "GPU HIR rejected" in log
            and reply[:4] == b"HIR!" and len(reply) == 32, "missing early device rejection")
    _, actual, node, fn = struct.unpack_from("<4I", reply)
    require(actual == code, (actual, code))
    first = struct.unpack_from("<I", data, 24 + fn * 48 + 40)[0]
    offset, count = struct.unpack_from("<2I", data, 24 + fn * 48 + 8)
    require(first <= node < first + count and
            struct.unpack_from("<I", data, offset * 4 + 24 * (node - first) + 4)[0] == node,
            "wrong diagnostic owner")
    return dict(node=node, function=fn, code=actual, request_sha=sha(data), reply_sha=sha(reply))


def negatives(root, valid):
    cases = {
        "mismatch": ("pub fn f()->u64 { if false { true } else { 8u64 } }", 1, "E0308"),
        "call": ("fn take(x:u64)->u64{x}\npub fn f()->u64{take(true)}", 1, "E0308"),
        "join": ("pub fn f(c:bool)->u64 { let x:u64; if c {x=2;} x }", 2, "E0381"),
        "loop": ("pub fn f(mut n:u64)->u64 { let mut x:u64; while n>0 {x=n; n-=1;} x }",
                 2, "E0381"),
        "move": ("pub fn f(p:&mut u64)->u64 { let q=p; *p+*q }", 3, "E0382"),
    }
    results = {}
    for case, (text, code, error) in cases.items():
        here = root / case
        here.mkdir()
        source = here / "lib.rs"
        source.write_text(text)
        spans, times = [], {}
        for mode in ("control", "disabled", "llvm", "record"):
            gpu = mode == "record"
            _, log, times[mode] = build(here, mode, source, capture=gpu,
                                        extra=["--error-format=json"],
                                        failure="GPU HIR: " if gpu else error)
            spans.append(span(log, None if gpu else error))
        folder = here / "record"
        require(all(s == spans[0] for s in spans), spans)
        results[case] = dict(device_error(folder, log, code), exit=1,
                             span=spans[0], host_code=error, rustc_ns=times)
        if case == "call":
            data, reply = receipt(folder)
            results[case]["sanitizer"] = harden.replay(folder, data, reply)
        if case == "move":
            data, _ = receipt(folder)
            forged = here / "forged"
            forged.write_bytes(valid + digest(data) + digest(valid))
            _, message, _ = build(here, "false-accept", source, stale=forged, failure=error)
            require("GPU HIR accepted" in message and "host full_analysis begin" in message,
                    "mutation failed to reach host analysis")
            try:
                device_error(here / "false-accept", message, code)
            except RuntimeError as err:
                require(str(err) == "missing early device rejection", err)
                results[case]["forged_acceptance_rejected"] = str(err)
            else:
                raise RuntimeError("CPU error masked missing GPU rejection")
    return results


def exclusions(root):
    source = root / "outside.rs"
    for label, text in {
        "inline": "#[inline] pub fn f(x:u64)->u64{x}",
        "placeholder": "pub fn f()->_{1u64}",
        "generic": "pub fn f<T>(x:T)->T{x}",
        "division": "pub fn f(x:u64)->u64{x/3}",
    }.items():
        source.write_text(text)
        build(root, label, source, capture=True, failure="GPU HIR unsupported")
        require(not (root / label / "request").exists(), "unexpected worker call")
    for label, args, result in [("siblings", "a:&mut u64,b:&mut u64", "p"),
                                ("two-phase", "a:&mut u64,b:u64", "*p")]:
        source.write_text(f"fn take({args}){{}} pub fn f(p:&mut u64){{take(p,{result});}}")
        stock = root / (label + "-stock")
        stock.mkdir()
        build(stock, "control", source, failure="E0499" if label == "siblings" else None)
        _, err, _ = build(root, label, source, capture=True, failure="overlapping mutable use")
        device_error(root / label, err, 5)
    source.write_text("pub fn f(unused:u64)->u64{1}")
    _, log, _ = build(root, "lint", source, capture=True, extra=["-Dunused-variables"],
                      failure="unused variable")
    require("GPU HIR accepted" in log and "host full_analysis begin" in log, log)


def edit(root, original):
    """Same symbol names, edited constants. Exercise receipt and execution independently."""
    source = root / "edit.rs"
    source.write_text((HERE / "inventory.rs").read_text().replace("fixed = 9;", "fixed = 7;"))
    client = HERE / "client.rs"
    archive, _, _ = build(root, "edited", source, capture=True)
    require(check.execute(archive, client) == inventory(7), "wrong edited result")
    before, old = receipt(original)
    after, new = receipt(archive.parent)
    require(before != after and old != new and len(before) == len(after), "edit was not measured")
    build(root, "stale", source, stale=original / "reply", failure="wrong whole crate response")
    # Bind the previous native response to a fresh request, bypassing the
    # stale-reply detector. Only the independent behavioral oracle should fail.
    forged = root / "wrong-result"
    forged.write_bytes(old[:-16] + digest(after) + old[-8:])
    wrong, _, _ = build(root, "forged-edit", source, stale=forged)
    values = check.execute(wrong, client)
    require(values == inventory() and values != inventory(7), "oracle missed wrong-result mutation")
    return dict(old=sha(old), edited=sha(new), stale_exit=1, mutation_values=sha(values))


def malformed(folder):
    data = bytearray((folder / "request").read_bytes())
    off, count = struct.unpack_from("<2I", data, 32)
    struct.pack_into("<I", data, off * 4 + 24 * (count - 1) + 8, count)
    run = subprocess.run([WORKER], input=data, capture_output=True, timeout=30)
    require(run.returncode and not run.stdout and b"HIR child order" in run.stderr, run.stderr)
    return run.stderr.decode().strip()


def main():
    root = check.begin("whole-hir-")
    results = {"inventory": compare(root / "inventory", HERE / "inventory.rs",
                                    HERE / "client.rs", inventory(), 7)}
    original = root / "inventory/record"
    results["edit"] = edit(root, original)
    results["invalid"] = negatives(root, (original / "device.o").read_bytes())
    results["malformed"] = malformed(original)
    exclusions(root)
    results["scale"] = compare(root / "scale", *scale(root), SCALE)
    (root / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(root / "results.json")


if __name__ == "__main__":
    main()
