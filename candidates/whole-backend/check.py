"""GX10 native correctness and diagnostic profiles for the whole-rlib backend."""

import hashlib
import json
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import control
import corpus

WORKER = control.ROOT / "runs/whole"
RUSTC = control.CANDIDATE_RUSTC
UNICODE = "unicode_ident"
EXPORTS = 1024


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(output, command, *, env=None, reject=None, **options):
    start = time.monotonic_ns()
    result = subprocess.run(command, env=env, capture_output=True, timeout=300, **options)
    elapsed = time.monotonic_ns() - start
    (output / "stdout").write_bytes(result.stdout)
    (output / "stderr").write_bytes(result.stderr)
    message = result.stderr.decode(errors="replace")
    if reject:
        require(result.returncode and reject in message, f"expected {reject}: {message[-2000:]}")
    elif result.returncode:
        raise RuntimeError(f"{command} in {output} failed: {message[-2000:]}")
    return elapsed


def capture(directory, stale=None):
    """Exclusive creation catches multiple worker invocations per crate."""
    path = directory / "record"
    response = (f"reply = Path({str(stale)!r}).read_bytes()" if stale else f"""
result = subprocess.run([{str(WORKER)!r}], input=data, capture_output=True)
(root/'metrics').write_bytes(result.stderr)
sys.stderr.buffer.write(result.stderr)
result.check_returncode()
reply = result.stdout""")
    path.write_text(f"""#!{sys.executable}
from pathlib import Path
import subprocess, sys
root = Path(__file__).parent
data = sys.stdin.buffer.read()
with (root/'request').open('xb') as f:
    f.write(data)
{response}
(root/'reply').write_bytes(reply)
sys.stdout.buffer.write(reply)
""")
    path.chmod(0o755)
    return path


def env_for(directory, name=None, backend=None, *, early=False):
    env = {k: v for k, v in corpus.build_env(directory / "target").items()
           if not k.startswith(("RUSTC", "GPU_"))}
    if backend:
        env.update(RUSTC_GPU_WHOLE=name, RUSTC_GPU_BACKEND=str(backend))
        if early:
            env["RUSTC_GPU_OPTIMIZE"] = "1"
    return env


def members(rlib):
    return control.output("ar", "t", rlib).splitlines()


def inspect(directory, rlib, exports, *, early=False):
    """Prove that this archive has exactly the worker's native definitions."""
    names = members(rlib)
    require(len(names) == 3 and set(names[:2]) == {"lib.rmeta", "lib.rmeta-link"}
            and names[2].endswith(".resident_gpu.rcgu.o"), names)
    obj = subprocess.check_output(["ar", "p", rlib, names[2]])
    require(obj == (directory / "reply").read_bytes()[:-16], "wrong archive member")
    path = directory / "result.o"
    path.write_bytes(obj)
    sections = control.output("readelf", "-hSWsr", path)
    (directory / "readelf").write_text(sections)
    data = (directory / "request").read_bytes()
    magic, words, n, ops, cgus, local = struct.unpack_from("<6I", data)
    require(magic == (0x32555047 if early else 0x31555047) and words * 4 == len(data) and n - local == exports,
            "wrong mono partition")
    # ELF64 section headers, then one symbol per mono item in wire order.
    headers = [struct.unpack_from("<IIQQQQIIQQ", obj, 64 + 64 * i) for i in range(7)]
    rodata, symbols, strings = [headers[i][4] for i in (2, 4, 5)]
    require(headers[4][5] == (n + 1) * 24 and headers[4][7] == local + 1, "symbol count")
    statics, functions = {}, []
    for i in range(n):
        kind, off, length, visibility, body, count, alignment = struct.unpack_from(
            "<7I", data, 24 + i * 48)
        expected = data[4 * off:4 * off + length - 1].decode()
        start, info, vis, section, offset, size = struct.unpack_from(
            "<IBBHQQ", obj, symbols + (i + 1) * 24)
        actual = obj[strings + start:].split(b"\0", 1)[0].decode()
        require(actual == expected and vis == visibility and info >> 4 == int(i >= local),
                f"symbol mismatch {i} {actual}")
        if kind == 2:
            raw = data[4 * body:4 * body + count]
            require(info & 15 == 1 and section == 2 and count == size and
                    headers[2][8] >= alignment and (rodata + offset) % alignment == 0 and
                    obj[rodata + offset:rodata + offset + size] == raw, actual)
            statics[actual] = [count, alignment, sha(raw)]
        else:
            require(info & 15 == 2 and section == 1 and size and size % 4 == 0, actual)
            functions.append(actual)
    relocs = {kind: sections.count("R_AARCH64_" + kind) for kind in
              ("ADR_PREL_PG_HI21", "ADD_ABS_LO12_NC", "CALL26")}
    require(relocs["ADR_PREL_PG_HI21"] == relocs["ADD_ABS_LO12_NC"] > 0 and
            sum(relocs.values()) * 24 == headers[3][5], relocs)
    if exports == 2:
        require(n == 5 and len(statics) == 3 and len(functions) == 2, functions)
        require(all(name in sections.split("Symbol table")[0] for name in statics),
                "missing relocation for data")
    else:
        require(len(statics) == 1 and relocs["CALL26"] >= exports, relocs)
    metrics = (directory / "metrics").read_text().splitlines()
    require(len(metrics) == 1 and metrics[0].startswith("GPU whole "), metrics)
    fields = dict(field.split("=") for field in metrics[0].split()[2:])
    for key, value in dict(items=n, grid=n, ops=ops, cgus=cgus, upload=len(data),
                           readback=len(obj) + 8 + (48 if early else 0), elf=len(obj)).items():
        require(int(fields[key]) == value, fields)
    return dict(text_bytes=headers[1][5], members=names, request=sha(data), object=sha(obj), statics=statics,
                functions=len(functions), relocations=relocs, **fields)


def stress(root):
    source = root / "table.rs"
    table = [((i * 197 + 101) ^ (i >> 2)) & 255 for i in range(256)]
    lines = ["#![no_std]", f"static TABLE: [u8;256] = {table};",
             "#[inline(never)] fn mix(x:u64, y:u64, k:u64) -> u64 { x ^ (y * k) }"]
    for i in range(EXPORTS):
        op = ["+", "-", "^", "|"][i % 4]
        lines.append(f"""
pub fn step{i}(x:u64, mut y:u64) -> u64 {{
    let mut z = (x {op} {i + 7}) * {3 * i + 17};
    while y > 0 {{ z = mix(z, y, {i * 7 + 3}); y -= 1; }}
    let t = unsafe {{ *TABLE.get_unchecked(z as usize & 255) }};
    (z >> {i % 63}) + t as u64
}}""")
    source.write_text("\n".join(lines))
    return source


def arithmetic_oracle(changed=False):
    """Compute each result independently, folding the loop in ascending order."""
    mask = 2**64 - 1
    for i in range(EXPORTS):
        for x in (0, 1, 0x76543210fedcba98, mask):
            k = i + 7
            z = (x + k, x - k, x ^ k, x | k)[i % 4] * (3 * i + 17) & mask
            for y in range(16):
                z ^= y * (7 * i + 3)
                index = z % 256
                table = ((index * 197 + 101) ^ (index >> 2)) % 256
                if changed and index == 0:
                    table += 1
                yield struct.pack("<Q", ((z >> (i % 63)) + table) & mask)


def consumer(root, name):
    if name == UNICODE:
        body = """for c in char::MIN..=char::MAX {
            out.push(subject::is_xid_start(c) as u8 | (subject::is_xid_continue(c) as u8) << 1);
        }"""
    else:
        array = ", ".join(f"subject::step{i}" for i in range(EXPORTS))
        body = f"""let funcs: [fn(u64,u64)->u64; {EXPORTS}] = [{array}];
        for f in funcs {{
            for x in [0, 1, 0x76543210fedcba98, u64::MAX] {{
                for y in 0..16 {{ out.extend_from_slice(&f(x,y).to_le_bytes()); }}
            }}
        }}"""
    path = root / "consumer.rs"
    path.write_text(f"""use std::io::Write;
fn main() {{
    let mut out = Vec::new();
    {body}
    std::io::stdout().write_all(&out).unwrap();
}}""")
    return path


def build(root, name, source, mode, *, reject=None, options=(), stale=None, early=False):
    folder = root / mode
    folder.mkdir()
    backend = {"control": None, "llvm": "llvm", "gpu": WORKER}.get(mode)
    if mode not in ("control", "llvm", "gpu"):
        backend = capture(folder, stale)
    compiler = control.RUSTC if mode == "control" else RUSTC
    command = [compiler, "--edition=2021", "--crate-name", name, "--out-dir", folder,
               "-Cembed-bitcode=no", "--crate-type=rlib", "-O", "-Ccodegen-units=1", source, *options]
    elapsed = run(folder, command, env=env_for(folder, name, backend, early=early), reject=reject)
    rlib = folder / f"lib{name}.rlib"
    if reject:
        require(not rlib.exists() and (stale is not None or not (folder / "request").exists()),
                f"partial fallback {folder}")
    return rlib, elapsed


def execute(rlib, client):
    compiler = control.RUSTC if rlib.parent.name == "control" else RUSTC
    binary = rlib.parent / "client"
    subprocess.run([compiler, "--edition=2021", "-O", client, "--extern", f"subject={rlib}",
                    "-o", binary], env=env_for(rlib.parent), check=True, timeout=120)
    output = subprocess.check_output([binary], timeout=30)
    (rlib.parent / "values").write_bytes(output)
    return output


def profile(record, info, *, early=False, memory=False, hir=False, instances=False, wide=False, source=False, templates=False, bundle=False, mask=None):
    report = record / "profile"
    report.mkdir()
    env = env_for(report)
    if mask is not None:
        env['GPU_SSA_MASK'] = str(mask)
    run(report, ["nsys", "profile", "--trace=cuda", "--sample=none", "--cpuctxsw=none",
                 "--export=sqlite", "-o", "device", "/bin/bash", "-c",
                 'exec "$0" <../request >replay', WORKER], cwd=report, env=env)
    require((report / "replay").read_bytes() == (record / "reply").read_bytes(),
            "worker replay diverged")
    with sqlite3.connect(report / "device.sqlite") as db:
        ops = db.execute("""
            SELECT value,gridX,blockX,end-start FROM CUPTI_ACTIVITY_KIND_KERNEL
            JOIN StringIds ON shortName=id ORDER BY start""").fetchall()
        copies = db.execute("""
            SELECT copyKind,bytes,end-start FROM CUPTI_ACTIVITY_KIND_MEMCPY
            ORDER BY start""").fetchall()
    require(len(copies) == 1 and copies[0][:2] == (1, int(info["upload"])), copies)
    kernels = ["lower_memory" if memory else "lower", "plan", "write_object", "publish"]
    if early:
        kernels.insert(0, "optimize")
    if wide:
        kernels[:1] = ["simplify", "lower_wide"]
    if instances:
        kernels[:0] = ["discover", "specialize", "check_typed"]
        require([k[1:3] for k in ops[:3]] == [(1, 128), (int(info["items"]), 128),
                                              ((int(info["items"]) + 63) // 64, 64)], ops)
    if hir:
        kernels.insert(0, "compile")
        require(ops and ops[0][1:3] == ((int(info["items"]) + 63) // 64, 64), ops)
    if bundle:
        kernels[:0] = ["frame", "lex_files", "resolve_modules", "lower_bundle"]
        require([row[1:3] for row in ops[:4]] == [(1, 1), ((int(info["upload"]) - 56 + 255) // 256, 256), (1, 1), (1, 32)], ops)
    if templates:
        kernels[:0] = ["lex_lines", "index_items", "instantiate_source", "seal", "compile"]
        grid = (int(info["items"]) + 63) // 64
        require([row[1:3] for row in ops[1:5]] == [(1, 1), (1, 128), (1, 1), (grid, 64)], ops)
    if source:
        kernels[:0] = ["lex_lines", "catalog", "evaluate_constants", "parse_bodies", "seal", "compile"]
        grid = (int(info["items"]) + 63) // 64
        require([row[1:3] for row in ops[1:6]] ==
                [(1, 256), (1, 256), (grid, 64), (1, 1), (grid, 64)], ops)
    if mask and (mask & 22 or (mask & 1 and not wide)):
        kernels[-4:-4] = (["summaries"] if mask & 1 and not wide else []) + ["transform"]
    require([row[0] for row in ops] == kernels, ops)
    for kernel, grid, threads, _ in ops:
        if kernel in ("optimize", "simplify", "transform", "lower", "lower_memory", "lower_wide", "write_object"):
            require((grid, threads) == (int(info["items"]), 128), ops)
        if kernel == "plan":
            require((grid, threads) == (1, 128), ops)
    return dict(kernel_grid_threads_ns=ops, copy_kind_bytes_ns=copies,
                sqlite_sha=sha((report / "device.sqlite").read_bytes()),
                trace_sha=sha((report / "device.nsys-rep").read_bytes()))


def compare(root, name, source, exports, *, early=False):
    client = consumer(root, name)
    timings = {}
    for mode in ("control", "llvm", "gpu"):
        rlib, timings[mode] = build(root, name, source, mode, early=early)
        values = execute(rlib, client)
        if mode == "control":
            expected = values
        require(values == expected and len(values) == (1112064 if name == UNICODE else
                                                       8 * 64 * EXPORTS), mode)
    if name != UNICODE:
        require(expected == b"".join(arithmetic_oracle()), "arithmetic oracle disagrees")
    options = ["-Zprint-mono-items=yes"]
    record, _ = build(root, name, source, "record", options=options, early=early)
    info = inspect(record.parent, record, exports, early=early)
    require((record.parent / "stdout").read_bytes().count(b"MONO_ITEM ") == int(info["items"]),
            "wrong mono count")
    require(members(rlib) == info["members"] and sha(subprocess.check_output(
        ["ar", "p", rlib, info["members"][-1]])) == info["object"], "diagnostic mismatch")
    client_symbols = control.output("nm", rlib.parent / "client").splitlines()
    exports_in_client = {line.split()[-1] for line in client_symbols if line.strip()}
    for line in control.output("nm", "-g", record.parent / "result.o").splitlines():
        require(line.split()[-1] in exports_in_client, f"unused definition {line}")
    if name == UNICODE:
        llvm = root / "llvm" / rlib.name
        symbols = control.output("nm", llvm)
        for line in control.output("nm", record.parent / "result.o").splitlines():
            require(line.split()[-1] in symbols, f"unmatched definition {line}")
    return dict(info, rustc_ns=timings, consumer_bytes=len(expected), consumer_sha=sha(expected),
                source_sha=sha(source.read_bytes()), profile=profile(record.parent, info, early=early))


def mutate(directory, source, evidence, *, early=False):
    # Change one byte of a private static while keeping every symbol and shape.
    src = source.read_text()
    require(src.count("= [101,") == 1, "mutation site")
    source = directory / "changed.rs"
    source.write_text(src.replace("= [101,", "= [102,"))
    final = directory / "record"
    build(directory, "table", source, "stale", stale=final / "reply", early=early,
          reject="wrong whole crate response")
    changed, _ = build(directory, "table", source, "changed", early=early)
    stats = inspect(changed.parent, changed, EXPORTS, early=early)
    values = execute(changed, directory / "consumer.rs")
    require(stats["object"] != evidence["object"] and sha(values) != evidence["consumer_sha"],
            "mutation failed to propagate")
    # Use independently compiled LLVM for the positive half of the mutation test.
    sub = directory / "fresh"
    sub.mkdir()
    llvm, _ = build(sub, "table", source, "llvm")
    require(values == execute(llvm, directory / "consumer.rs") == b"".join(arithmetic_oracle(True)),
            "mutated values")
    return dict(object=stats["object"], consumer_sha=sha(values), stale="rejected")


def invalid_call(directory):
    data = bytearray((directory / "record/request").read_bytes())
    _, _, items = struct.unpack_from("<3I", data)
    descs = [struct.unpack_from("<6I", data, 24 + i * 48) for i in range(items)]
    static = next(i for i, d in enumerate(descs) if d[0] == 2)
    for kind, _, _, _, body, count in descs:
        if kind != 1:
            continue
        for pc in range(count):
            off = 4 * body + 80 * pc
            op, _, nargs = struct.unpack_from("<3I", data, off)
            if op == 21 and nargs == 3:
                # A call with three addresses would need seven relocations.
                for j in range(3):
                    struct.pack_into("<2I", data, off + 20 * (1 + j), 2, static)
                folder = directory / "bad-wire"
                folder.mkdir()
                run(folder, [WORKER], input=data, reject="non-scalar call argument")
                return "rejected"
    raise RuntimeError("no three-argument call")


def rejection(root):
    source = root / "unsupported.rs"
    source.write_text("pub fn valid(x:u64)->u64{x+1} pub fn signed(x:i64)->i64{x}")
    build(root, "bad", source, "unsupported", reject="unsupported local type i64")
    build(root, "bad", source, "mixed", options=["--crate-type=cdylib"],
          reject="requires absolute worker")
    source.write_text("pub fn widen()->u64{(-1i8) as u64}")
    build(root, "bad", source, "signed", reject="unsupported cast from i8",
          options=["-Copt-level=0", "-Cdebug-assertions=no", "-Coverflow-checks=no"])
    return ["unsupported MIR", "mixed crate types", "signed cast"]


def cargo(root, *, early=False):
    name = "derive-json"
    args, expected = corpus.cases()[name]
    timings = {}
    for mode in ("llvm", "record"):
        directory = root / mode
        directory.mkdir()
        worker = "llvm" if mode == "llvm" else capture(directory)
        env = dict(env_for(directory, UNICODE, worker, early=early), RUSTC=str(RUSTC))
        # Cargo defaults host dependencies of proc macros to O0 even for release.
        command = [*corpus.build_command(name, "release"), "--config",
                   "profile.release.package.unicode-ident.opt-level=3"]
        timings[mode] = run(directory, command, env=env, cwd=corpus.SUITE)
        output = directory / "target/release"
        corpus.check_output(output / name, args, expected)
    (rlib,) = (output / "deps").glob("libunicode_ident-*.rlib")
    return dict(inspect(directory, rlib, 2, early=early), cargo_ns=timings, consumer=name, result=expected)


def unicode_source(name="unicode-ident", version="1.0.27"):
    import tarfile
    import tomllib
    lock = tomllib.loads((corpus.SUITE / "Cargo.lock").read_text())
    (entry,) = [p for p in lock["package"] if p["name"] == name]
    require(entry["version"] == version, f"unexpected {name} version")
    package = f"{name}-{version}"
    home = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo")) / "registry"
    (src,) = (home / "src").glob(f"*/{package}")
    archive = home / "cache" / src.parent.name / (package + ".crate")
    require(sha(archive.read_bytes()) == entry["checksum"], "bad Cargo package checksum")
    with tarfile.open(archive) as tar:
        for member in tar:
            if member.isfile() and member.name.startswith(package + "/src/"):
                require((src.parent / member.name).read_bytes() == tar.extractfile(member).read(),
                        f"modified source {member.name}")
    return src / "src/lib.rs"


def begin(prefix):
    identity = control.preflight()
    identity["candidate"] = control.verified_candidate(RUSTC, identity["fork"])
    require(control.output(WORKER, "--version") == identity["worker_sources_sha256"],
            "stale whole worker")
    identity["whole_sha256"] = sha(WORKER.read_bytes())
    root = Path(tempfile.mkdtemp(dir=control.ROOT / "runs", prefix=prefix))
    print(root, flush=True)
    (root / "identity.json").write_text(json.dumps(identity, indent=2))
    return root


def main():
    root = begin("whole-")
    results = {}
    for name in (UNICODE, "table", "cargo"):
        (root / name).mkdir()
    results["reject"] = rejection(root)
    results[UNICODE] = compare(root / UNICODE, UNICODE, unicode_source(), 2)
    table = root / "table"
    source = stress(table)
    results["table"] = compare(table, "table", source, EXPORTS)
    results["mutation"] = mutate(table, source, results["table"])
    results["malformed"] = invalid_call(table)
    results["cargo"] = cargo(root / "cargo")
    (root / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(root / "results.json")


if __name__ == "__main__":
    main()
