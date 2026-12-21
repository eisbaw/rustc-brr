"""One-device compiler ablations. Native quality loops use the original TASK-048 clock."""

from collections import Counter
import json
from pathlib import Path
import random
import re
import statistics
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE.parent / x) for x in ("coverage-model", "source-cargo", "typed-mir", "whole-lexer")
]
import quality
import source_graph as sg
import check_typed as typed
import check_lexer as lexer
from check_typed import check, control, memory, require, sha, harden
from quality import confirm, graph, graphs

GROUPS = {"calls": 1, "scalars": 2, "loops": 4, "registers": 8, "schedule": 16}
COUNTERS = {
    "calls": ["inlined"],
    "scalars": ["promoted", "propagated", "erased"],
    "loops": ["threaded", "reduced", "fallthrough"],
    "registers": ["direct"],
    "schedule": ["reordered"],
}
MASKS = {"off": 0, "on": 31, **{"without_" + k: 31 ^ v for k, v in GROUPS.items()}}
MODES = ["stock", "llvm", *MASKS]
SEED = 520053


def trial_state():
    repeat = 50_000
    timer = (
        (quality.HERE / "timer.rs").read_text()
        + """
fn workload(repeat: usize, seed: u64) -> (u64, u64, Vec<u64>) {
    let mut state = state::State { total: seed, count: 0, tag: 0 };
    let mut data = [1u32, 5, 11, 42, 97];
    let mut sum = 0u64;
    let start = now_ns();
    for j in 0..repeat {
        let i = black_box(j%5);
        let (a,b) = state::update(&mut state, black_box(&mut data), i);
        sum += a as u64 + b as u64;
        unsafe { state::swap_at(data.as_mut_ptr(), i); }
    }
    let stop = now_ns();
    (start, stop, vec![state.total, state.count as u64, state.tag as u64,
                      sum, data.iter().map(|&x|x as u64).sum()])
}
"""
    )
    total, check_sum, data = SEED, 0, [1, 5, 11, 42, 97]
    for j in range(repeat):
        data = [n + i for i, n in enumerate(data)]
        total += sum(data)
        k = j % 5
        check_sum += total % (1 << 32) + data[k] + 1
        data[0], data[k] = data[k], data[0]
    return (
        timer,
        [str(repeat), str(SEED)],
        struct.pack("<5Q", total, repeat * 5 % 65536, 49, check_sum, sum(data)),
    )


def record(root, name, mode, src, deps):
    folder = root / name / mode
    folder.mkdir(parents=True)
    mask = MASKS.get(mode)
    cfg = "record" if mask is not None else "pristine" if mode == "stock" else mode
    if name in ("state", "adler2"):
        return typed.build(folder, name, src, "control" if cfg == "pristine" else cfg, mask=mask)
    if name == "unicode_xid":
        if mask is not None:
            return sg.check_unicode.build(folder, cfg, src, native=True, mask=mask)
        return lexer.compile_lib(folder, name, src, cfg)
    return lexer.compile_lexer(folder, cfg, deps["unicode_xid"], src, mask=mask)


def checks(name, lib, deps, data, expected):
    if name in ("state", "adler2"):
        path = memory.HERE / ("state_client.rs" if name == "state" else "adler_client.rs")
        rows, _ = typed.run(typed.link(lib, path))
        err = b""
        if name == "state":
            _, err = typed.run(typed.link(lib, typed.HERE / "unwind_client.rs"))
            require(b"the len is 3 but the index is 4" in err and b"mid > len" in err, err)
            err = re.sub(rb"thread 'main' \(\d+\)", b"main", err)
        values = sha(rows), err.decode()
    elif name == "unicode_xid":
        pristine, _ = sg.check_unicode.tables(check.unicode_source("unicode-xid", "0.2.6"))
        values = sha(
            sg.check_unicode.reference.check_client(lib, sg.check_unicode.CLIENT, pristine)[0]
        )
    else:
        (rows, panic), _ = lexer.execute(lib, deps["unicode_xid"], data, None)
        values = sha(rows), panic.decode()
    require(expected is None or expected == values, f"differential failure {name} {lib}")
    return values


def counters(log, requests=None):
    rows = sg.resident.counter_rows(log, "gpu", requests)
    for row in rows:
        del row["request"]
    return rows


def policy_checks(folder, data, reply):
    results = {}
    for key in ("32", "-1", "", "+", "1a", " 1", "4294967296", "+00031"):
        env = dict(check.env_for(folder), GPU_SSA_MASK=key)
        for binary in [check.WORKER, sg.CLIENT]:
            if key == "+00031" and binary == sg.CLIENT:
                continue
            raw = subprocess.run([binary], input=data, env=env, capture_output=True, timeout=60)
            results[f"{binary.name}/{key}"] = raw.returncode
            if key == "+00031":
                require(raw.returncode == 0 and raw.stdout == reply, "decimal SSA mask")
            else:
                require(
                    raw.returncode and not raw.stdout and b"expected GPU_SSA_MASK" in raw.stderr,
                    raw.stderr,
                )
    return results


def replay(folder, name, mode, obj):
    mask = MASKS[mode]
    data = (folder / "request").read_bytes()
    reply = (folder / "reply").read_bytes()
    require(reply[:-16] == obj, "archive identity")
    log = (folder / "metrics").read_text()
    (stats,) = counters(log)
    require(stats["mask"] == mask, stats)
    result = dict(
        compiler=typed.metrics(log),
        counts=stats,
        request=sha(data),
        object=sha(obj),
        upload=len(data),
    )
    if mode == "on":
        kwargs = dict(early=True, memory=True)
        if name == "unicode_xid":
            kwargs.update(bundle=True)
        elif name == "models":
            kwargs.update(source=True)
        elif name == "rustc_lexer":
            kwargs = dict(wide=True)
        result["trace"] = check.profile(folder, result["compiler"], **kwargs, mask=mask)
        result["sanitizer"] = harden.replay(folder, data, reply, mask=mask)
        # Re-run all passes disabled on the identical request. This is a
        # control on worker policy even for mode-bound rustc symbol names.
        raw = subprocess.run(
            [check.WORKER],
            input=data,
            env=check.env_for(folder),
            capture_output=True,
            check=True,
            timeout=60,
        )
        baseline = raw.stdout
        result["baseline"] = sha(baseline[:-16])
        probe = subprocess.run(
            [check.WORKER],
            input=data,
            env=dict(check.env_for(folder), GPU_SSA_MASK="0"),
            capture_output=True,
            check=True,
            timeout=60,
        )
        require(
            probe.stdout == baseline and b"GPU ssa mask=0 " in probe.stderr,
            "instrumentation changed off object or receipt",
        )
        if name == "state":
            result["parser"] = policy_checks(folder, data, reply)
        require(raw.stdout[:-16] != obj, f"no effect on {name}")
        disabled = dict(check.env_for(folder), GPU_STACK_ONLY="1", GPU_TYPED_NO_OPT="1")
        raw = subprocess.run(
            [check.WORKER], input=data, env=disabled, capture_output=True, check=True, timeout=60
        )
        result["unoptimized"] = sha(raw.stdout[:-16])
        require(raw.stdout[:-16] != obj and b"regalloc=0" in raw.stderr, "no unoptimized control")
    return result


def models(folder, work, mode, expected):
    folder.mkdir()
    target = folder / "target"
    mask = MASKS.get(mode)
    service = None
    if mask is not None:
        with sg.Service(folder / "service", large=True, slots=4, warm=True) as service:
            service.check_identity()
            row = sg.invoke(folder, work, target, sg.GENERATED, "gpu", service, mask=mask)
            sg.inspect(
                row,
                folder,
                target,
                sg.GENERATED,
                "gpu",
                expected,
                requests=service.completed(len(sg.CRATES)),
                mask=mask,
            )
        stats = counters((service.path / "stderr").read_text(), service.rows())
        require(len(stats) == len(sg.CRATES) and all(t["mask"] == mask for t in stats), stats)
        row["counts"] = dict(
            sum((Counter(t) for t in stats), Counter()),
            mask=mask,
            largest=max(t["largest"] for t in stats),
        )
        row["service"] = service.stats
    else:
        row = sg.invoke(folder, work, target, sg.GENERATED, mode)
        sg.inspect(row, folder, target, sg.GENERATED, mode, expected)
    libs = {}
    for name in sg.CRATES:
        (libs[name],) = (target / "release/deps").glob(f"lib{name}-*.rlib")
    if mode == "on":
        name = sg.CRATES[0]
        request = sg.source_bytes(
            name, work / name / "lib.rs", row["libraries"][name]["scope"].encode()
        )
        (folder / "request").write_bytes(request)
        run = subprocess.run(
            [check.WORKER],
            input=request,
            capture_output=True,
            check=True,
            timeout=60,
            env=dict(check.env_for(folder), GPU_SSA_MASK="31"),
        )
        (folder / "metrics").write_bytes(run.stderr)
        (folder / "reply").write_bytes(run.stdout)
        row["replay"] = replay(folder, "models", mode, sg.member(libs[name]))
    return libs, row


def native(root, mode, name, libraries, src, args):
    folder = root / name / mode
    executable = folder / "timer"
    rustc = control.RUSTC if mode == "stock" else check.RUSTC
    selected = sg.CRATES if name == "models" else [name]
    opts = [item for n in selected for item in ("--extern", f"{n}={libraries[n]}")]
    if name == "rustc_lexer":
        opts += ["-L", libraries["unicode_xid"].parent]
    check.run(
        folder,
        [rustc, "--edition=2021", "-O", "-Ccodegen-units=1", src, *opts, "-o", executable],
        env=check.env_for(folder),
    )
    compiled = dict(binary=sha(executable.read_bytes()), bytes=executable.stat().st_size)
    # Disassemble the actual library members. This excludes duplicate sysroot
    # symbols from static instruction counts. LLVM may inline work in the client.
    # All model functions have their address taken by the timer. Measure
    # those 8192 linked symbols since stock materializes them downstream.
    models = name == "models"
    objects = [executable] if models else [libraries[n] for n in selected]
    with (folder / "code.asm").open("w") as out:
        subprocess.run(["objdump", "-d", *objects], stdout=out, check=True)
    counts = Counter()
    frames = []
    active = False
    with (folder / "code.asm").open() as stream:
        for line in stream:
            if re.match(r"^[0-9a-f]+ <", line):
                active = not models or bool(re.search(r"model_[0-9]+>:$", line))
                if active:
                    frames.append(0)
            if not active or not re.match(r"^\s*[0-9a-f]+:\s+[0-9a-f]{8}", line):
                continue
            counts["instructions"] += 1
            if re.search(r"\b(ld|st)\w+\s", line):
                counts["memory_ops"] += 1
                counts["sp_access"] += int("[sp" in line)
            if m := re.search(r"\bsub\s+sp, sp, #0x(\w+)(, lsl #12)?", line):
                frames[-1] += int(m[1], 16) * (4096 if m[2] else 1)
            if m := re.search(r"\[sp, #-(\d+)\]!", line):
                frames[-1] += int(m[1])
    compiled.update(counts, peak_frame=max(frames, default=0), functions=len(frames))
    compiled["text_bytes"] = sum(
        int(fields[1])
        for line in control.output("size", "-A", *(libraries[n] for n in selected)).splitlines()
        if (fields := line.split()) and fields[0].startswith(".text")
    )
    compiled["archive_text_bytes"] = compiled["text_bytes"]
    if mode in MASKS:
        # Object sections, before link. Symbol names include the pass mask,
        # so a different archive hash alone is not evidence of changed code.
        def text(lib):
            member = sg.member(lib)
            offset, length = struct.unpack_from("<QQ", member, 64*2+24)
            require(length and offset + length <= len(member), "bad ELF text extent")
            return sha(member[offset:offset+length])
        compiled["opcodes"] = [text(libraries[n]) for n in selected]
    if models:
        sizes = [
            int(cols[1], 16)
            for line in control.output("nm", "-S", "--defined-only", executable).splitlines()
            if (cols := line.split()) and re.search(r"model_[0-9]+$", cols[-1])
        ]
        require(
            len(sizes) == len(frames) == len(selected) * graphs.MODELS, (len(sizes), len(frames))
        )
        compiled["text_bytes"] = sum(sizes)
    require(compiled["text_bytes"] > 0, compiled)
    if mode in MASKS:
        witness = dict(
            models="_model_0",
            state="update",
            adler2="adler32_slice",
            rustc_lexer="first_token",
            unicode_xid="is_xid_start",
        )[name]
        names = {n: graph.text_symbols(libraries[n]) for n in selected}
        # Mode-specific namespaces make off/on metadata non-interchangeable.
        normalized = {
            n: sorted(re.sub("^g32[0-9a-f]{32}_", "g32_", s) for s in syms)
            for n, syms in names.items()
        }
        compiled["symbols"] = sha(json.dumps(normalized, sort_keys=True).encode())
        match = [s for s in names[selected[0]] if witness in s]
        require(len(match) == 1, match)
        compiled["trap"] = graph.require_trap(executable, folder / "trap", match[0], args)
        (folder / "trap").unlink()
    return [executable, *args], compiled


def sample(commands, values):
    rng = random.Random(SEED)
    rounds = []
    with quality.pinned({9}):
        for order in confirm.confirmation.orders(rng, MODES):
            group = {}
            for mode in order:
                row = quality.execute(commands[mode], values, quality.checksum(values))
                group[mode] = row["loop"]
            rounds.append(group)
    timings = rounds[1:]

    def ratio(a, b):
        return confirm.stats.paired([v[a] / v[b] for v in timings], rng)

    return dict(
        raw=rounds,
        median_ns={k: statistics.median(v[k] for v in timings) for k in MODES},
        on_over={m: ratio("on", m) for m in MODES if m != "on"},
        off_over_stock=ratio("off", "stock"),
    )


def mutation(binary, oracle):
    # The strength reduction for x*3 emits ADD xD,xR,xR,lsl #1. Change
    # its shift to #2 in a private executable. No control or address edit.
    path = binary[0]
    asm = control.output("objdump", "-d", path)
    (text,) = [
        line.split()
        for line in control.output("objdump", "-h", path).splitlines()
        if line.split()[1:2] == [".text"]
    ]
    block = next(b for b in asm.split("\n\n") if b and "_model_0>" in b.splitlines()[0])
    pc, raw = re.search(
        r"^\s*([0-9a-f]+):\s+([0-9a-f]+)\s+add\s+x\d+, x(\d+), x\3, lsl #1$", block, re.M
    ).groups()[:2]
    off = int(text[5], 16) + int(pc, 16) - int(text[3], 16)
    data = bytearray(path.read_bytes())
    require(struct.unpack_from("<I", data, off)[0] == int(raw, 16), pc)
    struct.pack_into("<I", data, off, int(raw, 16) + (1 << 10))
    clone = path.with_name("wrong-shift")
    clone.write_bytes(data)
    clone.chmod(0o700)
    try:
        quality.execute([clone, *binary[1:]], oracle, quality.checksum(oracle))
    except RuntimeError as err:
        require("checksum mismatch" in str(err), err)
        return dict(offset=off, word=raw, caught=True)
    raise RuntimeError("wrong strength reduction escaped differential test")


def pressure(root):
    """Keep 20 loads live across the loop, one inlined and one escaping call."""
    root.mkdir()
    src, client = root/"pressure.rs", root/"client.rs"
    values = [f"v{i}" for i in range(20)]
    loads = "".join(f"let {v}=input[{i}];" for i, v in enumerate(values))
    src.write_text("""#![no_std]
#[inline(never)] fn step(v:u64)->u64{v ^ 239}
#[inline(never)] fn alter(pair:&mut (u64,u64), n:u64)->u64 {
    pair.0 += n;
    pair.0 ^ pair.1
}
pub fn stress(input:&[u64;20], mut n:u64)->u64 {
""" + loads + """
    let mut x = n;
    while n > 0 {
        let mut pair = (step(x), n);
        let z = alter(&mut pair, n);
        x = z + pair.0;
        n -= 1;
    }
    x + """ + " + ".join(values) + "}\n")
    client.write_text("""fn main(){
        for n in 0..128 {
            let a = std::array::from_fn(|i| n * 79 + (i*i) as u64);
            println!("{}", subject::stress(&a,n));
        }
    }""")
    expected = []
    for n in range(128):
        x = n
        for i in range(n, 0, -1):
            v = (x ^ 239) + i
            x = ((v ^ i) + v) % (1 << 64)
        expected.append(str((x + sum(n*79 + j*j for j in range(20))) % (1 << 64)))
    result = {}
    for mode in ("control", "off", "on"):
        folder = root/mode
        folder.mkdir()
        lib, _ = typed.build(folder, "pressure", src, "control" if mode == "control" else "record",
                             mask=MASKS.get(mode))
        lines, _ = typed.run(typed.link(lib, client))
        require(lines.decode().splitlines() == expected, f"pressure mismatch {mode}")
        if mode == "control":
            continue
        metrics, = counters((lib.parent/"metrics").read_text())
        reloc = control.output("readelf", "-rW", lib)
        calls = [line for line in reloc.splitlines() if "R_AARCH64_CALL26" in line]
        require(any("alter" in line for line in calls) and
                any("step" in line for line in calls) == (mode == "off"), calls)
        if mode == "on":
            require(metrics["inlined"] and metrics["spills"] and not metrics["promoted"], metrics)
        result[mode] = metrics
    return result


def main():
    root = check.begin("device-ssa-")
    (root/"pressure.json").write_text(json.dumps(pressure(root/"pressure"), indent=2))
    result = {}
    _, data = lexer.cases()
    libraries = {m: {} for m in MODES}
    inputs = {
        "state": memory.HERE / "state.rs",
        "adler2": memory.adler_source(),
        "unicode_xid": check.unicode_source("unicode-xid", "0.2.6"),
        "rustc_lexer": check.unicode_source("rustc_lexer", "0.1.0"),
        "models": None,
    }
    totals = Counter()
    for name, src in inputs.items():
        area = root / name
        area.mkdir()
        expected = None
        if name == "models":
            expected = graphs.extra(area / "work", "hir")
        text, args, values = trial_state() if name == "state" else quality.stimulus(name, expected)
        timer = area / "timer.rs"
        timer.write_text(text)
        rows, commands = {}, {}
        for mode in MODES:
            print(name, mode, flush=True)
            deps = libraries[mode]
            if name == "models":
                libs, row = models(area / mode, area / "work", mode, expected)
                deps.update(libs)
            else:
                lib, ns = record(root, name, mode, src, deps)
                deps[name] = lib
                expected = checks(name, lib, deps, data, expected)
                row = dict(wall_ns=ns, correctness=expected)
                if mode in MASKS:
                    row.update(replay(lib.parent, name, mode, sg.member(lib)))
            commands[mode], row["native"] = native(root, mode, name, deps, timer, args)
            quality.execute(commands[mode], values, quality.checksum(values))
            if mode in MASKS:
                for group, bit in GROUPS.items():
                    if not MASKS[mode] & bit:
                        require(
                            not any(row["counts"].get(k, 0) for k in COUNTERS[group]),
                            f"disabled pass ran {mode} {row['counts']}",
                        )
                if mode != "off":
                    require(
                        row["native"]["symbols"] == rows["off"]["native"]["symbols"],
                        f"changed symbols {name} {mode}",
                    )
                if mode == "on":
                    totals.update(row["counts"])
            rows[mode] = row
        result[name] = dict(modes=rows, **sample(commands, values))
        if name == "models":
            result[name]["mutation"] = mutation(commands["on"], values)
        print(name, result[name]["on_over"]["stock"], result[name]["on_over"]["off"], flush=True)
        (root / "result.json").write_text(json.dumps(result, indent=2))
    for metric in sum(COUNTERS.values(), []):
        require(totals[metric] > 0, f"vacuous pass {metric}")
    for group in GROUPS:
        require(any(row["modes"]["on"]["native"]["opcodes"] !=
                    row["modes"]["without_" + group]["native"]["opcodes"]
                    for row in result.values()), f"no changed .text for {group}")


if __name__ == "__main__":
    main()
