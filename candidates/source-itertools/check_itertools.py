"""Audit and time whole-crate GPU7 compilation of the frozen generic graph."""
from collections import Counter
from array import array
import subprocess
import json
from pathlib import Path
import re
import sys
import tomllib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "source-args"))
import check_args
import check_programs as programs
from check_programs import (
    CLIENT, FLAT, LIB, Ownership, Service, baseline, check, control, corpus,
    execute, graph, one, patch, reject, require, resident, save, sha, tracing,
)

LIBRARY, BIN = NATIVE = ("itertools", "generic")
CONTROLS = (LIB, "either")
FEATURES = {
    LIBRARY: ["default", "use_alloc", "use_std"], BIN: [],
    LIB: [], "either": ["std", "use_std"],
}
LOCK = {
    "itertools": ("0.14.0", "2b192c782037fadd9cfa75548310488aabdbf3d2da73885b31bd0abd03351285"),
    "either": ("1.19.0", "0e9c71c2167ca323c882b99918929403426e2373ea17242ff5653e0d5e1058be"),
}
ARGS, VALUE = corpus.cases()[BIN]


def environment(target, backend=CLIENT, mask=31):
    env = graph.env(target, "disabled")
    env.update(RUSTC_GPU_WHOLE=LIBRARY, RUSTC_GPU_WIDE=LIBRARY,
               RUSTC_GPU_UNWIND=LIBRARY, RUSTC_GPU_INSTANCES="1",
               RUSTC_GPU_PROGRAM=BIN, RUSTC_GPU_BACKEND=str(backend))
    if backend != "llvm":
        env["GPU_SSA_MASK"] = str(mask)
    return env


def verify_units(units):
    group = {u["target"]["name"]: u for u in units}
    require(len(group) == len(units) and group.keys() == FEATURES.keys(), "unexpected unit set")
    for name, u in group.items():
        require(u["features"] == FEATURES[name], f"wrong features {name}")
        require(not u["fresh"] and u["profile"]["opt_level"] == "3", f"stale or unoptimized {name}")
        if name in LOCK:
            expected = f"registry+https://github.com/rust-lang/crates.io-index#{name}@{LOCK[name][0]}"
            require(u["package_id"] == expected, f"wrong package {name}")
    return group


def inline_scopes(directory):
    """Keep the caller's full pre/post scope inventory and count all library dumps."""
    result = {}
    for name in FEATURES:
        for phase in ("before", "after"):
            dumps = sorted(directory.glob(f"{name}.*.Inline.{phase}.mir"))
            scopes = {}
            for path in dumps:
                lines = [s.strip() for s in path.read_text().splitlines() if "(inlined " in s]
                if name in CONTROLS:
                    require(not any("itertools::" in s for s in lines), "inlined CPU specialization")
                scopes[path.name] = lines
            if name in NATIVE:
                require(dumps, f"missing {name} Inline {phase}")
            result[f"{name}-{phase}"] = dict(
                files=len(dumps), scopes=sum(map(len, scopes.values())),
                caller=scopes if name == BIN else {}, digest=sha(json.dumps(scopes).encode()))
    return result


def inventory(root, work, mask):
    """Compare CGU placements with two independent rustc builds before device selection."""
    wrapper = check_args.recorder(root / "device", *NATIVE)
    symbols, monos, inline = {}, {}, {}
    for mode in ("stock", "llvm", "device"):
        out = root / mode
        out.mkdir(exist_ok=True)
        target = out / "target"
        env = (environment(target, wrapper, mask) if mode == "device" else
               environment(target, "llvm") if mode == "llvm" else graph.env(target, "stock"))
        env["RUSTFLAGS"] = f"-Csave-temps -Zprint-mono-items=yes -Zdump-mir=Inline -Zdump-mir-dir={out}/mir"
        if mode == "llvm":
            env["RUSTFLAGS"] += " -Cno-prepopulate-passes -Zinline-llvm=no"
        check.run(out, corpus.build_command(BIN, "release"), env=env, cwd=work)
        lines = (out / "stdout").read_text().splitlines()
        verify_units([obj for s in lines if s.startswith("{") and
                      (obj := json.loads(s))["reason"] == "compiler-artifact"])
        rows = [s for s in lines if s.startswith("MONO_ITEM ")]
        inline[mode] = inline_scopes(out / "mir")
        monos[mode] = {}
        for name in FEATURES:
            monos[mode][name] = sorted(s for s in rows if f" @@ {name}." in s)
            if mode != "device":
                symbols.setdefault(mode, {})[name] = {
                    p.name: graph.text_symbols(p)
                    for p in (target / "release/deps").glob(f"{name}-*.o")
                }
        require(sum(map(len, monos[mode].values())) == len(rows), "unclassified mono items")
    require(monos["llvm"] == monos["device"], "different matched LLVM placements")
    require(inline["llvm"] == inline["device"], "different matched inlining scopes")
    for name in FEATURES:
        def identity(mode):
            return Counter(s.split(" @@ ")[0] for s in monos[mode][name])
        stock = identity("stock")
        if name == LIBRARY:
            # Matched rustc materializes these nine previously inline-only helpers.
            helpers = ["size_hint::" + s for s in ("add", "add_scalar", "max", "min", "mul", "mul_scalar", "sub_scalar")]
            helpers += ["tuple_impl::add_then_div", "k_smallest::k_smallest_general::sift_down::children_of"]
            stock.update("MONO_ITEM fn " + s for s in helpers)
        require(stock == identity("device"), f"unexpected pristine mono delta {name}")
    return dict(symbols=symbols, monos=monos, inline=inline)


def placements(audit, name):
    """Match the independent per-CGU mono counts to saved LLVM objects before DCE."""
    cgu = re.compile(name + r"\.[0-9a-f]+-cgu\.\d+")
    counts = Counter(unit for line in audit["monos"]["llvm"][name]
                     for unit in cgu.findall(line.split(" @@ ")[1]))
    emitted = {}
    adapters = []
    for path, names in audit["symbols"]["llvm"][name].items():
        if match := cgu.search(path):
            require(match[0] not in emitted, "duplicate CGU")
            emitted[match[0]] = len(names) - names.count("main")
        else:
            adapters.extend(names)
    require(counts == emitted, f"{name} placement counts {counts} != {emitted}")
    require(len(adapters) == (5 if name == BIN else 0), "unexpected non-CGU definitions")
    return sum(counts.values())


def captured(root, work, mask):
    root.mkdir()
    audit = inventory(root, work, mask)
    folder = root / "device"
    release = folder / "target/release"
    binary = release / BIN
    stderr = (folder / "stderr").read_text()
    native = graph.receipts(stderr, NATIVE)
    owners = {}
    linked = graph.text_symbols(binary)
    wide = [resident.fields(line[4:]) for line in stderr.splitlines() if line.startswith("GPU wide ")]
    for (name, rec), details in zip(native.items(), wide, strict=True):
        require(placements(audit, name) == int(details["placements"]), f"CGU mismatch {name}")
        directory = folder / name
        request = (directory / "request").read_bytes()
        reply = (directory / "reply").read_bytes()
        (obj,) = (release / "deps").glob(f"{name}*.resident_gpu*.o")
        require(obj.read_bytes() == reply[:-16] and rec["request"] == graph.fingerprint(request),
                f"{name} request or object differs")
        oracle = {symbol for names in audit["symbols"]["llvm"][name].values() for symbol in names}
        if name == LIBRARY:
            (archive,) = (release / "deps").glob("libitertools-*.rlib")
            require(graph.member(archive) == obj.read_bytes(), "substituted archive")
            probes = [graph.unique_root(oracle, linked, "9itertools", "16checked_binomial")]
        else:
            probes = [graph.unique_root(oracle, linked, "9itertools", "11unique_impl6unique")]
            (step,) = [s for s in oracle if s.startswith("_RNvX") and "9itertools8adaptors" in s
                       and "17TupleCombinations" in s and "Iterator4next" in s]
            probes.append(step)
        owner = owners[name] = Ownership(obj, probes[0] if name == LIBRARY else "main")
        owner.request = rec["request"]
        owner.counters = resident.verified_counter(one((directory / "metrics").read_text(), "ssa"), rec)
        require(rec["object"] == owner.obj, "wrong object")
        item = owner.audit(directory, obj, binary, request, oracle,
                           len(audit["monos"]["device"][name]), crate=BIN, args=ARGS, probes=probes)
        item.update(receipt=rec, counters=owner.counters, wide=details)
        audit[name] = item
        if mask:
            item["sanitizers"] = programs.replay(directory, request, reply)
    return owners, audit


def physical(row, stderr, requests, mask):
    return check_args.physical(row, stderr, requests, None, mask, NATIVE, None, None, native=NATIVE)


def verify_archive(archive, owner):
    require(graph.fingerprint(graph.member(archive)) == owner.obj, "changed archive")


def build(folder, work, mode, owners=None, service=None, *, mask=31, profile=False):
    target = folder / "target"
    row, units, stderr, service, requests = programs.timed_build(
        folder, work, mode, service, target, mask, profile, NATIVE, BIN, environment
    )
    group = verify_units(units)
    binary = target / "release" / BIN
    if service:
        events = row["receipts"] = physical(row, stderr, requests, mask)
        (archive,) = [Path(p) for p in group[LIBRARY]["filenames"] if p.endswith(".rlib")]
        verify_archive(archive, owners[LIBRARY])
        stats = [
            resident.fields(line[4:]) for line in (service.path / "stderr").read_text().splitlines()
            if line.startswith(("CPU ssa ", "GPU ssa "))
        ]
        row["ssa"] = [resident.verified_counter(r, events[name])
                      for name, r in zip(NATIVE, stats[-2:], strict=True)]
        for name, counters in zip(NATIVE, row["ssa"], strict=True):
            owner = owners[name]
            owner.linked(binary)
            require(events[name]["object"] == owner.obj and events[name]["request"] == owner.request,
                    f"native receipt changed for {name}")
            require(counters == owner.counters, f"optimizer schedule differs for {name}")
    else:
        require("GPU " not in stderr, "CPU dispatched")
    corpus.check_output(binary, ARGS, VALUE)
    row.update(executable=sha(binary.read_bytes()), bytes=binary.stat().st_size)
    return row


def copy_bounds(root):
    """Independently exhaust a directly addressed local or constant."""
    root.mkdir()
    src = root / "lib.rs"
    src.write_text(
        "#![no_std]\npub fn direct(a:[u8;128])->[u8;128]{a}\n"
        "pub fn quad(a:[u64;2])->[u64;2]{a}\n"
        'pub fn constant()->[u8;128]{*b"' + "abcdefgh"*16 + '"}\n'
    )
    env = environment(root / "target", check.capture(root))
    env.update(RUSTC_GPU_WHOLE="bulk", RUSTC_GPU_WIDE="bulk", RUSTC_GPU_UNWIND="bulk")
    check.run(root, [check.RUSTC, "--edition=2021", "--crate-name=bulk", "--crate-type=rlib",
                    "-Copt-level=3", "-Cembed-bitcode=no", src, "-o", root/"libbulk.rlib"], env=env)
    words = array("I", (root/"request").read_bytes())
    copies = [pc for d in range(6, 6 + 12*words[2], 12) if words[d] == 1
              for pc in range(words[d+4], words[d+4]+20*words[d+5], 20) if words[pc] == 1]
    pair, = [pc for pc in copies if words[pc+9] == 16]
    local, = [pc for pc in copies if words[pc+5] == 8 and words[pc+9] == 128]
    symbol, = [words[pc+6] for pc in copies if words[pc+5] == 2]
    for mode in ("local", "constant", "destination", "mismatched"):
        for width, offset in ((128, 0), (129, 0), (128, 1)):
            trial = words[:]
            if mode == "mismatched":
                trial[pair+7] = trial[pair+9] = 8
                reason = "wide copy width"
            else:
                reason = "wide constant copy extent" if mode == "constant" else "wide local copy extent"
                if mode == "constant":
                    trial[local+5], trial[local+6] = 3, symbol
                trial[local+9] = trial[local+19] = width
                trial[local+(17 if mode == "destination" else 7)] = offset
            for worker in (check.WORKER, FLAT):
                result = subprocess.run([worker], input=trial.tobytes(), env=check.env_for(root),
                                        capture_output=True, timeout=60)
                if mode != "mismatched" and width + offset == 128:
                    require(result.returncode == 0 and result.stdout.startswith(b"\x7fELF"), result.stderr)
                else:
                    require(result.returncode > 0 and not result.stdout and reason.encode() in result.stderr,
                            (mode, worker, width, offset, result.stderr))
            if mode == "mismatched":
                break


def guard(root):
    root.mkdir()
    copy_bounds(root / "bounds")
    env = environment(root / "target", check.capture(root))
    env.update(RUSTC_GPU_WHOLE="large", RUSTC_GPU_WIDE="large", RUSTC_GPU_UNWIND="large")
    rustc = control.CANDIDATE_RUSTC
    archive = root / "liblarge.rlib"
    check.run(root, [rustc, "--edition=2021", "--crate-name=large", "--crate-type=rlib",
                     "-Copt-level=3", "-Cembed-bitcode=no", HERE / "large.rs", "-o", archive], env=env)
    rec = graph.receipts((root / "stderr").read_text(), ["large"])["large"]
    require(graph.fingerprint(graph.member(archive)) == rec["object"], "wrong large result object")
    client = root / "caller"
    client.mkdir()
    check.run(client, [rustc, "--edition=2021", "-Copt-level=3", "--extern", f"large={archive}",
                       HERE / "canary.rs", "-o", client / "canary"], env=graph.env(root, "disabled"))
    require(execute(client / "canary", []) == (0, b"", b""), "320-byte result guard corrupted")
    return rec


def substitutions(root, owners, binary, cpu, units):
    from native_owner import code

    # Transplant an actual LLVM NEON leaf with no PC-relative instructions.
    owner = owners[BIN]
    (symbol,) = [s for s in owner.names if s.endswith("7vorr_u8")]
    _, body = code(cpu, {symbol})[symbol]
    require(body == bytes.fromhex("001ca10ec0035fd6"), "unexpected LLVM orr/ret")
    substituted = root / "cpu-copy"
    offset = patch(binary, substituted, symbol, trap=False)
    with substituted.open("r+b") as output:
        output.seek(offset)
        output.write(body)
    corpus.check_output(substituted, ARGS, VALUE)
    rejected = {"cpu": reject(lambda: owner.linked(substituted), "substituted instruction")}
    wrong_call = root / "wrong-call"
    owner.retarget_call(binary, wrong_call)
    rejected["call"] = reject(lambda: owner.linked(wrong_call), "substituted call target")
    wrong = root / "wrong"
    (main,) = [s for s in owner.names if s.endswith("7generic4main")]
    patch(binary, wrong, main, trap=False)
    require(execute(wrong, ARGS) == (0, b"", b""), "wrong-result mutant failed to execute")
    rejected["wrong"] = reject(lambda: owner.linked(wrong), "substituted instruction")
    rejected["oracle"] = reject(
        lambda: require(execute(wrong, ARGS) == (0, f"{VALUE}\n".encode(), b""), "wrong output"),
        "wrong output")
    (stale,) = (root.parents[1] / "capture-0/device/target/release/deps").glob("libitertools-*.rlib")
    rejected["stale"] = reject(lambda: verify_archive(stale, owners[LIBRARY]), "changed archive")
    # Keep every descriptor except the feature list. Cargo still reports success.
    unit = verify_units(units)[LIBRARY]
    unit["features"] = ["use_alloc"]
    rejected["features"] = reject(lambda: verify_units(units), "wrong features")
    return rejected


def perimeter(n):
    # Independent Pythagorean oracle, no tuple generator or Rust implementation.
    from math import isqrt
    sums = set()
    for a in range(1, n):
        for b in range(a + 1, n):
            c = isqrt(a*a + b*b)
            if c <= n and a*a + b*b == c*c:
                sums.add(a+b+c)
    return sum(sorted(sums)[:10]) + 1


def diagnostics(root, work, owners):
    root.mkdir()
    results = {mode: build(root / mode, work, mode) for mode in ("stock", "disabled", "llvm")}
    stock = root / "stock/target/release" / BIN
    samples = [0, 4, 5, 25, 30, 100, 200, 500]
    cases = [[str(n)] for n in samples] + [[], ["-1"], ["4294967296"], ["α"], ["+"],
                                              ["+30"], ["005"], ["12", "ignored"]]
    for mode in ("host", "nsys", "flat", "off"):
        mask = 0 if mode == "off" else 31
        folder = root / mode
        folder.mkdir()
        with Service(folder / "daemon", warm=True, trace=mode == "nsys",
                     executable=FLAT if mode == "flat" else check.WORKER) as s:
            row = build(folder, work, mode, owners[mask], s, mask=mask, profile=mode=="host")
        if mode == "host":
            row["host"] = programs.host_profile(folder, row, BIN, (LIBRARY,), CONTROLS)
        binary = folder / "target/release" / BIN
        if mode == "nsys":
            row["activity"] = tracing.inspect(s, row["wall_ns"])
            stderr = (folder / "cargo.stderr").read_text()
            row["missing"] = [
                reject(lambda i=i: physical(row, stderr, s.rows()[i:i+1], mask),
                       "missing or duplicate") for i in range(2)
            ]
            units = [m for m in map(json.loads, (folder / "cargo.jsonl").read_text().splitlines())
                     if m["reason"] == "compiler-artifact"]
            # Ordinary LLVM O3 inlines this leaf. The independent matched
            # inventory retains its real instructions for the transplant.
            cpu = root.parent / "capture-31/llvm/target/release" / BIN
            row["substitutions"] = substitutions(folder, owners[mask], binary, cpu, units)
        row.update(service=s.stats, differential=programs.outputs(binary, stock, cases))
        for n in samples:
            corpus.check_output(binary, [str(n)], perimeter(n))
        results[mode] = row
    return results


def main():
    root = check.begin("source-itertools-")
    worker = resident.identity()
    require(control.output(FLAT, "--version") == worker["native"], "stale CPU schedule")
    worker["flat"] = sha(FLAT.read_bytes())
    work, _ = graph.workspace(root / "trial")
    lock = tomllib.loads((work / "Cargo.lock").read_text())
    require({p["name"]: (p["version"], p["checksum"]) for p in lock["package"]
             if p["name"] in LOCK} == LOCK, "changed dependency")
    sources = {name: sha(check.unicode_source(name, version).read_bytes())
               for name, (version, _) in LOCK.items()}
    results = dict(worker=worker, before=baseline.snapshot(), inputs=LOCK, sources=sources,
                   cargo_home=str(baseline.check_cargo_config(root)), guard=guard(root / "guard"))
    owners = {}
    for mask in (0, 31):
        print(f"capture-{mask}", flush=True)
        owners[mask], results[f"capture-{mask}"] = captured(root / f"capture-{mask}", work, mask)
        save(root / "results.json", results)
    print("diagnostics", flush=True)
    results["diagnostics"] = diagnostics(root / "diagnostics", work, owners)
    save(root / "results.json", results)
    for name in ("cold", "warm"):
        print(name, flush=True)
        results[name] = programs.compare(root / name, work, owners, name == "cold", package=BIN, run=build)
        save(root / "results.json", results)
    require(worker == dict(resident.identity(), flat=sha(FLAT.read_bytes())), "worker changed")
    results["after"] = baseline.snapshot()
    save(root / "results.json", results)
    print(root, flush=True)


if __name__ == "__main__":
    main()
