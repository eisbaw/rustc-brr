"""Run one-shot and resident whole-program linker controls on the same GX10 inputs."""

from contextlib import contextmanager, ExitStack
from pathlib import Path
import os
import random
import runpy
import sqlite3
from statistics import median
import struct
import subprocess
import sys
import tempfile
from time import perf_counter_ns as clock

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "program-runtime"
sys.path.insert(0, str(BASE))
gnu = runpy.run_path(str(BASE / "run.py"))
from runtime import identity, require, verify  # noqa: E402

ROOT = HERE.parents[1]
TOOLS = ROOT / "runs/program-link"
write = gnu["write"]
invoke = gnu["invoke"]
FROZEN = gnu["FROZEN"]
WORKERS = ("cpu", "gpu")


def command(data, dest):
    return "\t".join(str(p) for p in [*data, dest]) + "\n"


@contextmanager
def worker(args):
    with subprocess.Popen(
        args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as p:
        try:
            banner = p.stdout.readline().split()
            require(len(banner) == 3 and banner[0] == "ready", banner)
            yield p
        finally:
            p.stdin.close()
            require(p.wait() == 0, args)


def request(p, data, dest, *, reject=False):
    message = command(data, dest)
    start = clock()
    p.stdin.write(message)
    p.stdin.flush()
    reply = p.stdout.readline()
    stop = clock()
    fields = "error bytes objects imports fdes relocations main lexer upload service_ns".split()
    info = dict(zip(fields, map(int, reply.split()), strict=True))
    require(bool(info["error"]) == reject and dest.exists() != reject, (message, info))
    if not reject:
        require(
            info["upload"] == sum(i.stat().st_size for i in data)
            and info["objects"] == 3
            and info["bytes"] == dest.stat().st_size
            and 0 < info["service_ns"] <= stop - start,
            info,
        )
    return dict(info, begin_ns=start, end_ns=stop, total_ns=stop - start)


def inspect(path, row, folder):
    image = path.read_bytes()
    require(
        image[:6] == b"\x7fELF\x02\x01"
        and struct.unpack_from("<HH", image, 16) == (3, 183),
        "PIE",
    )
    entry, phoff = struct.unpack_from("<QQ", image, 24)
    size, n = struct.unpack_from("<HH", image, 54)
    ph = [struct.unpack_from("<IIQQQQQQ", image, phoff + i * size) for i in range(n)]
    rx, rw = [p for p in ph if p[0] == 1]
    require(
        rx[1] == 5
        and rw[1] == 6
        and rx[2] == rx[3] == 0
        and rx[5] == rx[6] <= rw[2] == rw[3]
        and rw[2] + rw[5] == len(image)
        and rw[5] <= rw[6]
        and all(p[7] == 65536 for p in (rx, rw)),
        "loads",
    )
    require(
        any(p[0] == 0x6474E551 and p[1] == 6 for p in ph)
        and any(p[0] == 0x6474E552 and p[3] == rw[3] and p[6] == rw[6] for p in ph),
        "stack and RELRO",
    )
    (hdr,) = [p for p in ph if p[0] == 0x6474E550]
    addr = hdr[2]
    version, frame, count = struct.unpack_from("<IiI", image, addr)
    require(
        version == 0x3B031B01 and count == row["fdes"] and hdr[5] == 12 + 8 * count,
        "unwind header",
    )
    slots = []
    for i in range(count):
        pc, fde = struct.unpack_from("<ii", image, addr + 12 + 8 * i)
        pc += addr
        fde += addr
        require(
            addr + 4 + frame <= fde < addr
            and 0 < pc < rx[5]
            and fde + 8 + struct.unpack_from("<i", image, fde + 8)[0] == pc,
            "unwind pc",
        )
        slots.append(pc)
    require(
        slots == sorted(set(slots)) and entry < row["main"] < row["lexer"] < rx[5],
        "PC order",
    )
    for sym in ("main", "lexer"):
        trap = folder / ("trap-" + sym)
        code = bytearray(image)
        struct.pack_into("<I", code, row[sym], 0xD4200000)
        trap.write_bytes(code)
        trap.chmod(0o700)
        p = subprocess.run(
            [trap, FROZEN], capture_output=True, env={}, timeout=5, cwd=folder
        )
        require(p.returncode == -5 and not p.stdout, ("unreached", sym, p.returncode))
    r = gnu["output"]("readelf", "-Wlrd", path)
    (folder / "readelf.txt").write_text(r)
    require(
        "TEXTREL" not in r
        and r.count("R_AARCH64_GLOB_DAT") == row["imports"]
        and "R_AARCH64_RELATIVE" in r
        and "R_AARCH64_ABS64" in r,
        "dynamic relocation table",
    )
    return dict(
        entry=entry,
        frames=len(slots),
        first=slots[0],
        last=slots[-1],
        brk=["main", "lexer"],
    )


def negatives(p, data, folder):
    b = data[0].read_bytes()
    off = struct.unpack_from("<Q", b, 40)[0]
    (table,) = struct.unpack_from("<Q", b, off + 3 * 64 + 24)
    wrong = bytearray(b)
    duplicate = bytearray(b)
    duplicate[table + 24 : table + 32] = b[table : table + 8]
    struct.pack_into("<Q", wrong, table, 0x1000000)
    corrupt = bytearray(b)
    struct.pack_into("<I", corrupt, table + 8, 65535)
    old = b"gpu_rust_62\0"
    require(b.count(old) == 1, "lexer import")
    cases = dict(
        range=wrong,
        type=corrupt,
        unresolved=b.replace(old, b"gpu_rust_00\0"),
        truncated=b[:-16],
    )
    cases["duplicate"] = duplicate
    result = {}
    for name, payload in cases.items():
        path = folder / (name + ".o")
        path.write_bytes(payload)
        result[name] = request(p, [path, *data[1:]], folder / name, reject=True)[
            "error"
        ]
    result["wrong_archive"] = request(
        p, [data[0], data[3], data[2], data[3]], folder / "missing", reject=True
    )["error"]
    return result


def profile(d, args, data, reference):
    d.mkdir()
    dest = d / "compiler"
    cmd = [
        "nsys",
        "profile",
        "--sample=none",
        "--trace=cuda",
        "--cpuctxsw=none",
        "--export=sqlite",
        "-o",
        "device",
        *args,
    ]
    p = subprocess.run(
        cmd,
        cwd=d,
        text=True,
        input=command(data, dest),
        capture_output=True,
        timeout=100,
    )
    (d / "profile.out").write_text(p.stdout + p.stderr)
    require(
        p.returncode == 0 and identity(dest)["sha256"] == reference,
        (d, p.stderr[-500:]),
    )
    with sqlite3.connect(f"file:{d}/device.sqlite?mode=ro", uri=True) as db:
        ops = db.execute(
            "select value,k.gridX,k.blockX,k.start,k.end,k.contextId from CUPTI_ACTIVITY_KIND_KERNEL k join StringIds on k.shortName=id order by k.start"
        ).fetchall()
        copies = db.execute(
            "select copyKind,bytes,start,end,contextId from CUPTI_ACTIVITY_KIND_MEMCPY order by start"
        ).fetchall()
    require(
        [k[0] for k in ops]
        == [
            "selectArchives",
            "catalogDefinitions",
            "resolveSymbols",
            "emitDynamic",
            "copySections",
            "applyRelocations",
            "indexFrames",
        ],
        ops,
    )
    require(
        len(copies) == 5
        and [c[0] for c in copies] == [1, 1, 1, 1, 2]
        and copies[3][1] == sum(i.stat().st_size for i in data)
        and copies[4][1] == 262176
        and copies[3][3] <= ops[0][3] < ops[-1][4] <= copies[4][2]
        and len({c[-1] for c in copies + ops}) == 1,
        copies,
    )
    return dict(
        kernels=ops, copies=copies, kernel_us={k[0]: (k[4] - k[3]) / 1000 for k in ops}
    )


def run(origin):
    root = Path(tempfile.mkdtemp(prefix="program-link-", dir=ROOT / "runs"))
    print(root, flush=True)
    objects, archives, std, static, stock, report = gnu["inputs"](origin, root)
    loader = Path(
        (Path(os.environ["NIX_BINTOOLS"]) / "nix-support/dynamic-linker")
        .read_text()
        .strip()
    )
    gcc = Path(gnu["output"]("gcc", "-print-file-name=libgcc_s.so.1").strip())
    libc = loader.parent / "libc.so.6"
    libs = [loader, std, gcc, libc]
    tools = {m: [TOOLS / m, *libs] for m in WORKERS}
    report["libraries"] = [identity(p) for p in libs]
    report["workers"] = {m: identity(a[0]) for m, a in tools.items()}
    report["cases"] = {}
    data = [objects["native"], *archives]
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        args = [FROZEN, "a", "αβ á", *gnu["EXTRA"], FROZEN * 2048]
        expected = [invoke(stock, [arg], tmp)[0].stdout for arg in args]
        for name, source in objects.items():
            case = report["cases"][name] = {}
            gnu_out, ref = gnu["link"](
                root / (name + "-gnu"),
                source,
                archives,
                std,
                static,
                True,
                diagnostic=True,
            )
            ref["runtime"] = verify(
                gnu_out, std, loader, gnu_out.parent, ref["allocators"]
            )
            case["gnu"] = ref
            for mode in WORKERS:
                d = root / (name + "-" + mode)
                d.mkdir()
                exe = d / "compiler"
                with worker(tools[mode]) as p:
                    guards = negatives(p, [source, *archives], d)
                    sample = request(p, [source, *archives], exe)
                case[mode] = dict(
                    sample,
                    guards=guards,
                    sha256=identity(exe)["sha256"],
                    elf=inspect(exe, sample, d),
                    runtime=verify(exe, std, loader, d, ref["allocators"]),
                )
                write(root, "progress.json", report)
            for entry in case.values():
                loaded = entry["runtime"]["libraries"].values()
                require(
                    sorted(loaded, key=lambda p: p["path"])
                    == sorted(report["libraries"], key=lambda p: p["path"]),
                    "changed DSO",
                )
            require(
                case["cpu"]["sha256"] == case["gpu"]["sha256"], "CPU and CUDA disagree"
            )
            for mode, exe in (
                ("gnu", gnu_out),
                ("gpu", root / (name + "-gpu/compiler")),
            ):
                for arg, oracle in zip(args, expected, strict=True):
                    run, _ = invoke(exe, [arg], tmp)
                    require(
                        run.stdout == oracle
                        and run.stderr.count(b"cleanup-marker")
                        == int(name == "cleanup"),
                        "runtime output",
                    )
                proc, _ = invoke(exe, ["panic"] if name == "cleanup" else [], tmp, True)
                message = proc.stderr.decode()
                require("panicked at" in message and not proc.stdout, "unwind")
                if name == "cleanup":
                    require(
                        message.count("cleanup-marker") == 1
                        and message.index("forced-after-input")
                        < message.index("cleanup-marker"),
                        "Drop",
                    )
                else:
                    require("unwrap()" in message and "None" in message, "unwrap")
                case[mode]["panic"] = message
        report["profile"] = profile(
            root / "trace",
            tools["gpu"],
            data,
            report["cases"]["native"]["gpu"]["sha256"],
        )
        print(report["profile"]["kernel_us"], flush=True)
        rng = random.Random(155)
        for phase in ("cold", "persistent"):
            rows = report[phase] = []
            with ExitStack() as stack:
                servers = {}
                if phase == "persistent":
                    report["startup_ns"] = {}
                    for key in WORKERS:
                        t = clock()
                        servers[key] = stack.enter_context(worker(tools[key]))
                        report["startup_ns"][key] = clock() - t
                for i in range(4):
                    group = {}
                    for key in rng.sample(["gnu", *WORKERS], 3):
                        d = root / f"{phase}-{i}-{key}"
                        if key == "gnu":
                            exe, row = gnu["link"](
                                d, data[0], archives, std, static, True
                            )
                        else:
                            d.mkdir()
                            exe = d / "compiler"
                            if phase == "cold":
                                start = clock()
                                with worker(tools[key]) as proc:
                                    row = request(proc, data, exe)
                                row.update(start_ns=start, exit_ns=clock())
                                row["through_output_ns"] = row["end_ns"] - start
                                row["total_ns"] = row["exit_ns"] - start
                            else:
                                row = request(servers[key], data, exe)
                        row["digest"] = identity(exe)["sha256"]
                        require(
                            row["digest"] == report["cases"]["native"][key]["sha256"],
                            "timed product",
                        )
                        for metric, arg, oracle in [
                            ("launch_ns", args[0], expected[0]),
                            ("scaled_ns", args[-1], expected[-1]),
                        ]:
                            p, row[metric] = invoke(exe, [arg], tmp)
                            require(p.stdout == oracle and not p.stderr, "timed output")
                        group[key] = row
                    rows.append(group)
                    write(root, "progress.json", report)
            report[phase + "_medians"] = {
                mode: dict(
                    wall_ms=median(g[mode]["total_ns"] for g in rows[1:]) / 1e6,
                    launch_ms=median(g[mode]["launch_ns"] for g in rows[1:]) / 1e6,
                    scaled_ms=median(g[mode]["scaled_ns"] for g in rows[1:]) / 1e6,
                    vs_gpu=median(
                        g[mode]["total_ns"] / g["gpu"]["total_ns"] for g in rows[1:]
                    ),
                )
                for mode in group
            }
            print(phase, report[phase + "_medians"], flush=True)
    write(root, "results.json", report)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
